"""Two-way synchronisation between the library and an account.

It always works in two steps: plan() only looks, apply() does what the plan says. Nothing is ever
deleted on either side. A title that is missing on one side after a sync was removed there on
purpose; it is listed in the plan and left alone.
"""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from uuid import uuid4

from tempestwatch.core.errors import AppError
from tempestwatch.core.models import now
from tempestwatch.services.library import Library
from tempestwatch.services.settings import Settings
from tempestwatch.storage.database import Database
from tempestwatch.sync.account import Account, RemoteEntry
from tempestwatch.sync.merge import State, merge

log = logging.getLogger(__name__)
Progress = Callable[[int, int], None]


@dataclass
class Step:
    action: str  # add_local, add_remote, update, settled, skipped
    kind: str
    name: str
    title_id: str | None = None
    remote_id: str | None = None
    remote: RemoteEntry | None = None
    to_local: State = field(default_factory=dict)
    to_remote: State = field(default_factory=dict)
    local: State = field(default_factory=dict)
    note: str = ""


@dataclass
class Plan:
    account: Account
    one_way: bool
    steps: list[Step]
    id: str = field(default_factory=lambda: str(uuid4()))

    def summary(self) -> dict[str, Any]:
        def view(step: Step) -> dict[str, Any]:
            there = step.remote.state if step.remote else {}
            return {"action": step.action, "kind": step.kind, "name": step.name, "note": step.note,
                    "local": [{"field": k, "from": step.local.get(k), "to": v} for k, v in step.to_local.items()],
                    "remote": [{"field": k, "from": there.get(k), "to": v} for k, v in step.to_remote.items()]}
        visible = [step for step in self.steps if step.action != "settled"]
        return {"id": self.id, "service": self.account.name, "one_way": self.one_way,
                "counts": {
                    "add_local": sum(s.action == "add_local" for s in visible),
                    "add_remote": sum(s.action == "add_remote" for s in visible),
                    "change_local": sum(s.action == "update" and bool(s.to_local) for s in visible),
                    "change_remote": sum(s.action == "update" and bool(s.to_remote) for s in visible),
                    "skipped": sum(s.action == "skipped" for s in visible),
                    "same": len(self.steps) - len(visible)},
                "steps": [view(step) for step in visible[:400]], "more": max(0, len(visible) - 400)}


class SyncEngine:
    def __init__(self, db: Database, library: Library, settings: Settings) -> None:
        self._db = db
        self._library = library
        self._settings = settings
        self._lock = threading.Lock()

    def plan(self, account: Account, user: str | None = None) -> Plan:
        """Compare the library with the account, or with the public list of `user`, which is only read."""
        steps: list[Step] = []
        for kind in account.kinds:
            remote = account.pull(kind, user)
            steps += self._compare(account, kind, remote, one_way=user is not None)
        return Plan(account, user is not None, steps)

    def _links(self, service: str) -> dict[str, dict[str, Any]]:
        return {row["title_id"]: row for row in self._db.rows("SELECT * FROM sync_links WHERE service = ?", service)}

    def _compare(self, account: Account, kind: str, remote: list[RemoteEntry], one_way: bool) -> list[Step]:
        links = self._links(account.id)
        cards = {card["id"]: card for card in self._library.cards(kind)}
        prefer = self._settings.get("sync_prefer")
        steps: list[Step] = []
        met: set[str] = set()
        # Sure matches first, so that a similar name cannot take their place.
        pairs = [(entry, self._library.find_by_ids(kind, entry.meta.all_ids())) for entry in remote]
        for entry, title_id in sorted(pairs, key=lambda pair: pair[1] is None):
            title_id = title_id or self._library.find_by_name(entry.meta)
            if title_id in met:
                steps.append(Step("skipped", kind, entry.meta.name, None, entry.meta.external_id, entry,
                                  note="Looks the same as another title of this list"))
                continue
            if not title_id:
                steps.append(Step("add_local", kind, entry.meta.name, None, entry.meta.external_id, entry, dict(entry.state)))
                continue
            met.add(title_id)
            card = cards.get(title_id)
            if not card:
                known = self._db.value("SELECT 1 FROM entries WHERE title_id = ?", title_id)
                steps.append(Step("skipped", kind, entry.meta.name, title_id, entry.meta.external_id, entry,
                                  note=f"Removed from your library, still on {account.name}") if known else
                             Step("add_local", kind, entry.meta.name, title_id, entry.meta.external_id, entry, dict(entry.state)))
                continue
            link = links.get(title_id)
            local = account.state_of(kind, card)
            winner = prefer if prefer != "newest" else \
                "local" if card["updated_at"] >= (entry.updated or "") else "remote"
            if one_way:
                winner = "remote"
            to_local, to_remote = merge(local, entry.state, json.loads(link["base_local"]) if link else None,
                                        json.loads(link["base_remote"]) if link else None, winner)
            if one_way:
                to_remote = {}
            steps.append(Step("update" if to_local or to_remote else "settled", kind, card["name"], title_id,
                              entry.meta.external_id, entry, to_local, to_remote, local))
        if not one_way:
            steps += self._only_here(account, kind, [card for title_id, card in cards.items() if title_id not in met], links)
        return steps

    def _only_here(self, account: Account, kind: str, cards: list[dict[str, Any]],
                   links: dict[str, dict[str, Any]]) -> list[Step]:
        steps = []
        for card in cards:
            state = account.state_of(kind, card)
            if card["id"] in links:
                steps.append(Step("skipped", kind, card["name"], card["id"], local=state,
                                  note=f"Removed on {account.name}, still in your library"))
                continue
            remote_id = self._db.value("SELECT external_id FROM external_ids WHERE provider = ? AND title_id = ?",
                                       account.id, card["id"])
            mal_id = None if remote_id else self._db.value(
                "SELECT external_id FROM external_ids WHERE provider = 'mal' AND title_id = ?", card["id"])
            if not remote_id and not mal_id:
                steps.append(Step("skipped", kind, card["name"], card["id"], local=state,
                                  note=f"Not known on {account.name}. Use “Find metadata” on its page."))
                continue
            changes = {name: value for name, value in state.items() if value or name == "status"}
            steps.append(Step("add_remote", kind, card["name"], card["id"], remote_id, None, {}, changes, state,
                              "" if remote_id else f"mal:{mal_id}"))
        return steps

    def apply(self, plan: Plan, report: Progress, stop: threading.Event) -> dict[str, Any]:
        """Carry out a plan. One failed title does not stop the others."""
        if not self._lock.acquire(blocking=False):
            raise AppError("A sync is running already")
        try:
            steps = [step for step in plan.steps if step.action != "skipped"]
            if any(step.action != "settled" for step in steps):
                self._db.snapshot("before-sync")
            problems = []
            done = 0
            # The library first: that part is quick, and it works even if the service stops answering.
            for step in steps:
                if step.action != "add_remote":
                    self._to_library(plan, step)
            for number, step in enumerate(steps):
                if stop.is_set():
                    break
                report(number, len(steps))
                try:
                    if step.to_remote and not plan.one_way:
                        self._to_service(plan.account, step)
                    done += step.action != "settled"
                except AppError as problem:
                    log.info("Sync of %s failed: %s", step.name, problem)
                    problems.append(f"{step.name}: {problem}")
                    if len(problems) >= 10:
                        problems.append("Stopped, because too many titles failed")
                        break
            if not plan.one_way:
                self._settings.set_note(f"sync.{plan.account.id}", {"at": now(), "problems": problems[:11]})
            return {"done": done, "problems": problems}
        finally:
            self._lock.release()

    def _to_library(self, plan: Plan, step: Step) -> None:
        entry = step.remote
        with self._db.transaction():
            if step.action == "add_local":
                step.title_id = self._library.import_new(entry.meta, entry.state, entry.updated)
                if entry.notes:
                    self._db.run("UPDATE entries SET notes = ? WHERE title_id = ? AND notes = ''", entry.notes, step.title_id)
            else:
                if step.to_local:
                    current = plan.account.state_of(step.kind, self._library.card(step.title_id))
                    # What the user changed since the plan was made is left for the next sync.
                    fresh = {k: v for k, v in step.to_local.items() if current[k] == step.local[k]}
                    if fresh:
                        self._library.import_entry(step.title_id, fresh, entry.updated, entry.updated)
                self._db.run("INSERT OR IGNORE INTO external_ids VALUES (?, ?, ?, ?)",
                             plan.account.id, step.kind, step.remote_id, step.title_id)
            if not plan.one_way:
                # Fields that still have to be sent keep their old base until the service has them.
                local = {**step.local, **step.to_local}
                before = self._db.row("SELECT base_local, base_remote FROM sync_links WHERE service = ? AND title_id = ?",
                                      plan.account.id, step.title_id)
                base_local, base_remote = dict(local), dict(entry.state)
                for name in step.to_remote:
                    base_local[name] = json.loads(before["base_local"]).get(name) if before else entry.state[name]
                self._link(plan.account, step, base_local, base_remote)

    def _to_service(self, account: Account, step: Step) -> None:
        if not step.remote_id:
            found = account.find(step.kind, step.note.removeprefix("mal:"))
            if not found:
                raise AppError(f"not found on {account.name}")
            step.remote_id = found
            self._db.run("INSERT OR IGNORE INTO external_ids VALUES (?, ?, ?, ?)", account.id, step.kind, found, step.title_id)
        again = self._library.card(step.title_id)["rewatching"]
        stored = account.push(step.kind, step.remote_id, step.to_remote, again)
        self._link(account, step, {**step.local, **step.to_local}, stored)

    def _link(self, account: Account, step: Step, base_local: State, base_remote: State) -> None:
        self._db.insert("sync_links", {
            "service": account.id, "title_id": step.title_id, "remote_id": step.remote_id,
            "base_local": json.dumps(base_local), "base_remote": json.dumps(base_remote), "synced_at": now()}, "INSERT OR REPLACE")

    def forget(self, service: str) -> None:
        self._db.run("DELETE FROM sync_links WHERE service = ?", service)
        self._settings.set_note(f"sync.{service}", None)
