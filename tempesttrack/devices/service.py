"""Keeps the libraries of a phone and a computer the same, directly between the two.

The computer waits, the phone asks. The phone sends what the user recorded, the computer puts both together with what they had
after the last sync (merge.py) and sends the result back. Titles that only one side has go along with their data.
"""

from __future__ import annotations

import base64
import json
import logging
import secrets
import threading
import time
import zlib
from collections.abc import Callable
from typing import Any
from uuid import uuid4

from tempesttrack.core.errors import AppError
from tempesttrack.core.models import Meta, fold, now
from tempesttrack.devices import link, state
from tempesttrack.devices.merge import merge_list, merge_title
from tempesttrack.services.library import Library
from tempesttrack.services.settings import Settings
from tempesttrack.storage.database import Database
from tempesttrack.system.secrets import Secrets

log = logging.getLogger(__name__)
OPEN_FOR = 600


class Devices:
    def __init__(self, db: Database, library: Library, settings: Settings, keys: Secrets, name: str,
                 changed: Callable[[], None] = lambda: None, port: int = link.PORT, host: str = "") -> None:
        """changed: the library got something from another device."""
        self._db = db
        self._library = library
        self._settings = settings
        self._keys = keys
        self._name = name[:60] or "Device"
        self._changed = changed
        self._port = port
        self._host = host
        self._listener: link.Listener | None = None
        self._problem: str | None = None
        self._code: tuple[str, bytes, float] | None = None
        self._lock = threading.Lock()  # the listener and the code
        self._one_at_a_time = threading.Lock()

    def _note(self, key: str) -> str:
        """Random names: "id" for this device, "library" for its library until that is replaced by a backup. The first one
        is kept beside the keys, because a backup can go to another device."""
        found = self._keys.get("device.own") if key == "id" else self._settings.note(f"device.{key}")
        if not found:
            found = str(uuid4())
            if key == "id":
                self._keys.set("device.own", found)
            else:
                self._settings.set_note(f"device.{key}", found)
        return found

    def library_replaced(self) -> None:
        """What is missing now was not deleted by the user, so the last syncs count no more."""
        self._settings.set_note("device.library", None)
        self._db.run("UPDATE devices SET base = NULL")

    def known(self) -> list[dict[str, Any]]:
        return self._db.rows("SELECT id, name, address, paired_at, synced_at FROM devices ORDER BY paired_at")

    def state(self) -> dict[str, Any]:
        with self._lock:
            code = self._code
            left = max(0, round(code[2] - time.monotonic())) if code else 0
            return {"name": self._name, "devices": self.known(), "code": code[0] if code and left else None, "left": left,
                    "addresses": link.addresses() if code and left else [], "listening": self._listener is not None,
                    "problem": self._problem}

    # The computer

    def listen(self) -> None:
        """Wait for devices if there are any, or if one is about to be connected. Nothing is open otherwise."""
        with self._lock:
            wanted = bool(self._code and self._code[2] > time.monotonic()) or bool(self.known())
            if not wanted and self._listener:
                self._listener.close()
                self._listener = None
            elif wanted and not self._listener:
                try:
                    self._listener = link.Listener(self._key, self._answer, self._about, self._port, self._host)
                    self._problem = None
                except AppError as problem:
                    self._problem = str(problem)
                    log.warning("%s", problem)

    @property
    def port(self) -> int | None:
        return self._listener and self._listener.port

    def _about(self) -> dict[str, Any]:
        return {"app": "TempestTrack", "id": self._note("id"), "name": self._name}

    def open_pairing(self) -> dict[str, Any]:
        code = link.new_code()
        with self._lock:
            self._code = code, link.key_of_code(code), time.monotonic() + OPEN_FOR
        self.listen()
        if self._problem:
            raise AppError(self._problem)
        later = threading.Timer(OPEN_FOR + 1, self.listen)  # closes again if nobody came
        later.daemon = True
        later.start()
        return self.state()

    def close_pairing(self) -> None:
        with self._lock:
            self._code = None
        self.listen()

    def forget(self, ident: str) -> None:
        """Both libraries stay as they are."""
        self._db.run("DELETE FROM devices WHERE id = ?", ident)
        self._keys.set(f"device.{ident}", None)

    def close(self) -> None:
        with self._lock:
            if self._listener:
                self._listener.close()
                self._listener = None

    def _key(self, name: str) -> bytes | None:
        if name == link.PAIRING:
            code = self._code
            return code[1] if code and code[2] > time.monotonic() else None
        if not self._db.value("SELECT 1 FROM devices WHERE id = ?", name):
            return None
        return self._stored(name)

    def _stored(self, ident: str) -> bytes | None:
        stored = self._keys.get(f"device.{ident}")
        return base64.b64decode(stored) if stored else None

    def _remember(self, ident: str, name: str, key: bytes, address: str | None, port: int | None) -> None:
        self._keys.set(f"device.{ident}", base64.b64encode(key).decode())
        self._db.run("INSERT OR REPLACE INTO devices (id, name, address, port, paired_at) VALUES (?, ?, ?, ?, ?)",
                     ident, name, address, port, now())

    def _answer(self, line: link.Line) -> None:
        message = line.receive()
        _same_version(message)
        if line.name == link.PAIRING:
            with self._lock:
                if not self._code:  # used by another device in the same moment
                    raise AppError("This code was used already")
                self._code = None
            ident, name = str(message["id"])[:60], _name(message.get("name"))
            key = secrets.token_bytes(32)
            self._remember(ident, name, key, None, None)
            line.send({"id": self._note("id"), "name": self._name, "key": base64.b64encode(key).decode()})
            log.info("Connected with a new device")
        else:
            self._host_sync(line, message)

    def _host_sync(self, line: link.Line, message: dict[str, Any]) -> None:
        theirs = state.check_state(self._db, message.get("state"))
        there = message.get("index")
        if not isinstance(there, dict) or set(theirs["titles"]) != set(there):
            raise AppError("The data of the other device does not fit. Please update TempestTrack on both devices.")
        state.check_kind_of(theirs, {ident: about["kind"] for ident, about in there.items()})
        names, left = self._match(there)
        here = state.index(self._db)
        wanted = [ident for ident in there if ident not in left
                  and (names.get(ident, ident) not in here or _newer(there[ident], here[names.get(ident, ident)]))]
        line.send({"wanted": wanted})
        data = state.check_data(self._db, line.receive().get("data"))
        lists = self._match_lists(theirs["lists"])
        _rename(theirs, names, lists, left)
        base = self._base(line.name, str(message.get("library")))
        if base is None:
            self._db.snapshot("before-device-sync")
        with self._db.transaction():
            result, changes = self._merge(theirs, {names.get(ident, ident): one for ident, one in data.items() if ident not in left}, base)
            if self._db.rows("PRAGMA foreign_key_check"):
                raise AppError("The library has changed in the meantime. Please sync again.")
        if changes:
            self._library.changed_elsewhere()
            self._changed()
        known = {names.get(ident, ident): about for ident, about in there.items() if ident not in left}
        news = {ident: state.read_data(self._db, ident) for ident, about in state.index(self._db).items()
                if ident in result["titles"] and (ident not in known or _newer(about, known[ident]))}
        line.send({"state": result, "data": news, "names": names, "lists": lists, "changes": changes,
                   "left": [there[ident]["name"] for ident in left][:20]})
        kept = line.receive().get("kept") or {}  # it is saved there as well
        for part in ("titles", "lists"):
            for ident in kept.get(part, []):  # changed there in the meantime, so the result was not taken over
                if ident in theirs[part]:
                    result[part][ident] = theirs[part][ident]
        self._save_base(line.name, str(message.get("library")), result)

    def _match(self, there: dict[str, dict[str, Any]]) -> tuple[dict[str, str], set[str]]:
        """Titles that have another id here, and titles that would be the same as another one."""
        taken = {ident for ident in there if self._db.value("SELECT 1 FROM entries WHERE title_id = ?", ident)}
        names: dict[str, str] = {}
        left: set[str] = set()
        for ident, about in there.items():
            if ident in taken:
                continue
            ids = {name: value for name, value in about["ids"].items() if name != "manual"}
            meta = Meta(about["kind"], about["source"], ids.get(about["source"], ""), about["name"], year=about["year"], format=about["format"])
            found = self._library.find_by_ids(about["kind"], ids) or self._library.find_by_name(meta)
            if found and found in taken:
                left.add(ident)
            elif found:
                names[ident] = found
                taken.add(found)
        return names, left

    def _match_lists(self, there: dict[str, Any]) -> dict[str, str]:
        """Lists of the same name, made on both devices before they met."""
        own = {fold(row["name"]): row["id"] for row in self._db.rows("SELECT id, name FROM lists WHERE deleted_at IS NULL") if row["id"] not in there}
        known = {row["id"] for row in self._db.rows("SELECT id FROM lists")}
        return {ident: own.pop(fold(side["list"]["name"])) for ident, side in there.items()
                if ident not in known and not side["list"]["deleted_at"] and fold(side["list"]["name"]) in own}

    def _merge(self, theirs: state.State, data: dict[str, Any], base: state.State | None) -> tuple[state.State, int]:
        mine = state.read(self._db)
        changes = 0
        for ident, one in data.items():
            if ident in mine["titles"] or not theirs["titles"][ident]["entry"]["deleted_at"]:
                state.write_data(self._db, ident, one)
        kinds = {row["id"]: row["kind"] for row in self._db.rows("SELECT id, kind FROM titles")}
        result: state.State = {"titles": {}, "lists": {}}
        for ident in {**mine["titles"], **theirs["titles"]}:
            here, there = mine["titles"].get(ident), theirs["titles"].get(ident)
            if here and there:
                merged = merge_title(kinds[ident], here, there, base and base["titles"].get(ident))
            else:
                merged = here or there
                if merged["entry"]["deleted_at"]:
                    continue  # nobody needs it
                if ident not in kinds:
                    raise AppError("The library has changed in the meantime. Please sync again.")
            if merged != here:
                state.write_title(self._db, ident, merged, here)
                changes += 1
            result["titles"][ident] = merged
        for ident in {**mine["lists"], **theirs["lists"]}:
            here, there = mine["lists"].get(ident), theirs["lists"].get(ident)
            merged = merge_list(here, there, base and base["lists"].get(ident)) if here and there else here or there
            if merged != here:
                state.write_list(self._db, ident, merged, here)
                changes += 1
            result["lists"][ident] = merged
        return result, changes

    def _base(self, ident: str, library: str) -> state.State | None:
        row = self._db.row("SELECT base, library FROM devices WHERE id = ?", ident)
        if not row or not row["base"] or row["library"] != f"{library} {self._note('library')}":
            return None
        return json.loads(zlib.decompress(row["base"]))

    def _save_base(self, ident: str, library: str, result: state.State) -> None:
        self._db.run("UPDATE devices SET base = ?, library = ?, synced_at = ? WHERE id = ?",
                     zlib.compress(json.dumps(result, ensure_ascii=False).encode()), f"{library} {self._note('library')}", now(), ident)

    # The phone

    def find(self) -> list[dict[str, Any]]:
        return link.find(self._port)

    def pair(self, address: str, code: str) -> str:
        """Connect with the computer that shows the code. Returns its name."""
        key = link.key_of_code(code)
        address, port = _place(address, self._port)
        line = link.connect(address, link.PAIRING, key, port)
        try:
            line.send({"version": link.VERSION, "id": self._note("id"), "name": self._name})
            answer = line.receive()
        finally:
            line.close()
        for row in self.known():  # one computer is enough
            self.forget(row["id"])
        self._remember(str(answer["id"]), _name(answer.get("name")), base64.b64decode(answer["key"]), address, port)
        return _name(answer.get("name"))

    def sync(self) -> dict[str, Any]:
        row = self._db.row("SELECT * FROM devices WHERE address IS NOT NULL")
        key = row and self._stored(row["id"])
        if not key:
            raise AppError("Connect a computer first")
        with self._one_at_a_time:
            line = self._reach(row, key)
            try:
                return self._guest_sync(line, row)
            finally:
                line.close()

    def _reach(self, row: dict[str, Any], key: bytes) -> link.Line:
        own = self._note("id")
        try:
            return link.connect(row["address"], own, key, row["port"])
        except AppError:
            for one in self.find():  # its address may have changed
                if one["id"] == row["id"] and (one["address"], one["port"]) != (row["address"], row["port"]):
                    line = link.connect(one["address"], own, key, one["port"])
                    self._db.run("UPDATE devices SET address = ?, port = ? WHERE id = ?", one["address"], one["port"], row["id"])
                    return line
            raise

    def _guest_sync(self, line: link.Line, row: dict[str, Any]) -> dict[str, Any]:
        with self._db.transaction():
            sent, about = state.read(self._db), state.index(self._db)
        line.send({"version": link.VERSION, "library": self._note("library"), "state": sent, "index": about})
        wanted = line.receive().get("wanted")
        if not isinstance(wanted, list) or not set(wanted) <= set(about):
            raise AppError("The computer sent something that cannot be read")
        line.send({"data": {ident: state.read_data(self._db, ident) for ident in wanted}})
        answer = line.receive()
        result, data = state.check_state(self._db, answer.get("state")), state.check_data(self._db, answer.get("data"))
        if not row["synced_at"]:
            self._db.snapshot("before-device-sync")
        names, lists = dict(answer["names"]), dict(answer["lists"])
        with self._db.transaction():
            for old, new in names.items():
                state.rename_title(self._db, old, new)
            for old, new in lists.items():
                state.rename_list(self._db, old, new)
            _rename(sent, names, lists, set())
            changes, kept = self._adopt(sent, result, data)
            if self._db.rows("PRAGMA foreign_key_check"):
                raise AppError("The library has changed in the meantime. Please sync again.")
            self._db.run("UPDATE devices SET synced_at = ? WHERE id = ?", now(), row["id"])
        line.send({"kept": kept})
        if changes or names or data:
            self._changed()
        return {"name": row["name"], "here": changes, "there": answer.get("changes", 0), "left": answer.get("left", [])}

    def _adopt(self, sent: state.State, result: state.State, data: dict[str, Any]) -> tuple[int, dict[str, list[str]]]:
        """Take over the result. What the user has changed since it was sent stays, and is part of the next sync."""
        mine = state.read(self._db)
        changes = 0
        kept: dict[str, list[str]] = {"titles": [], "lists": []}
        for ident, one in data.items():
            state.write_data(self._db, ident, one)
        known = {row["id"] for row in self._db.rows("SELECT id FROM titles")}
        for part, write in (("titles", state.write_title), ("lists", state.write_list)):
            for ident, side in result[part].items():
                here = mine[part].get(ident)
                if side == here or (part == "titles" and ident not in known):
                    continue
                if here != sent[part].get(ident):
                    kept[part].append(ident)
                    continue
                write(self._db, ident, side, here)
                changes += 1
        return changes, kept


def _same_version(message: dict[str, Any]) -> None:
    if message.get("version") != link.VERSION:
        raise AppError("The two devices have different versions of TempestTrack. Please update both.")


def _name(value: Any) -> str:
    return " ".join(str(value or "").split())[:60] or "Device"


def _place(text: str, port: int) -> tuple[str, int]:
    address, _, own = text.strip().partition(":")
    if not address or (own and not own.isdigit()):
        raise AppError("Enter the address the computer shows, such as 192.168.1.20")
    return address, int(own or port)


def _newer(one: dict[str, Any], other: dict[str, Any]) -> bool:
    return (one["fetched_at"] or "") > (other["fetched_at"] or "")


def _rename(side: state.State, names: dict[str, str], lists: dict[str, str], left: set[str]) -> None:
    titles = lambda ident: names.get(ident, ident)  # noqa: E731
    side["titles"] = {titles(ident): one for ident, one in side["titles"].items() if ident not in left}
    found = {}
    for ident, one in side["lists"].items():
        ident = lists.get(ident, ident)
        row = {**one["list"], "id": ident, "cover_title_id": titles(one["list"]["cover_title_id"])}
        found[ident] = {"list": row, "items": {titles(title): item for title, item in one["items"].items() if title not in left}}
    side["lists"] = found
