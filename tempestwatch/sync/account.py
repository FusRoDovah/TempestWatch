"""What the sync engine expects from a service with lists, and AniList as the first one."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from tempestwatch.core.errors import AppError
from tempestwatch.core.models import Meta, from_unix
from tempestwatch.providers.anilist import MEDIA, AniListApi, fuzzy, media_meta
from tempestwatch.sync.merge import State
from tempestwatch.system.secrets import Secrets

log = logging.getLogger(__name__)


@dataclass
class RemoteEntry:
    meta: Meta
    state: State
    updated: str | None = None
    notes: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


class Account:
    """A list at another service. A second service needs only another subclass."""

    id: str
    name: str
    kinds: tuple[str, ...]

    def user(self) -> str | None:
        raise NotImplementedError

    def pull(self, kind: str, user: str | None = None) -> list[RemoteEntry]:
        raise NotImplementedError

    def find(self, kind: str, mal_id: str) -> str | None:
        """The id of a title for which only the one of MyAnimeList is known."""
        raise NotImplementedError

    def state_of(self, kind: str, card: dict[str, Any]) -> State:
        """The personal fields of a title in the precision of the service."""
        raise NotImplementedError

    def push(self, kind: str, remote_id: str, changes: State, again: bool = False) -> State:
        """Change an entry or create it. Returns how the service stored it."""
        raise NotImplementedError


_STATUS = {"CURRENT": "current", "REPEATING": "current", "PLANNING": "planned", "COMPLETED": "completed",
           "DROPPED": "dropped", "PAUSED": "paused"}
_BACK = {"current": "CURRENT", "planned": "PLANNING", "completed": "COMPLETED", "dropped": "DROPPED", "paused": "PAUSED"}
_ENTRY = """id mediaId status score(format: POINT_100) progress progressVolumes repeat updatedAt notes
  startedAt { year month day } completedAt { year month day }"""


class AniListAccount(Account):
    id = "anilist"
    name = "AniList"
    kinds = ("anime", "manga")

    def __init__(self, api: AniListApi, secrets: Secrets) -> None:
        self._api = api
        self._secrets = secrets

    def user(self) -> str | None:
        return self._secrets.get("anilist.user") if self._secrets.get("anilist.token") else None

    def connect(self, token: str) -> str:
        token = token.strip()
        if "access_token=" in token:  # the whole address of the page was pasted
            token = token.split("access_token=", 1)[1].split("&", 1)[0]
        if token.count(".") != 2 or not token.isascii() or any(c.isspace() for c in token):
            raise AppError("This is not an access token of AniList")
        user = self._api.ask("query { Viewer { id name } }", {}, token)["Viewer"]
        self._secrets.set("anilist.token", token)
        self._secrets.set("anilist.user", user["name"])
        return user["name"]

    def disconnect(self) -> None:
        self._secrets.set("anilist.token", None)
        self._secrets.set("anilist.user", None)

    def pull(self, kind: str, user: str | None = None) -> list[RemoteEntry]:
        """The whole list: of the connected account, or the public one of `user`."""
        name = user or self.user()
        if not name:
            raise AppError("AniList is not connected")
        token = None if user else self._secrets.get("anilist.token")
        entries: dict[int, RemoteEntry] = {}
        chunk = 1
        while True:
            reply = self._api.ask(
                f"""query ($name: String, $type: MediaType, $chunk: Int) {{
                    MediaListCollection(userName: $name, type: $type, chunk: $chunk, perChunk: 500) {{
                        hasNextChunk lists {{ entries {{ {_ENTRY} media {{ {MEDIA} }} }} }} }} }}""",
                {"name": name, "type": kind.upper(), "chunk": chunk}, token, patience=90)["MediaListCollection"]
            for group in reply["lists"] or []:
                for row in group["entries"] or []:  # an entry may be in several lists
                    entries[row["mediaId"]] = RemoteEntry(media_meta(row["media"]), self._state(kind, row),
                                                          from_unix(row.get("updatedAt")), row.get("notes") or "")
            if not reply.get("hasNextChunk"):
                return list(entries.values())
            chunk += 1

    @staticmethod
    def _state(kind: str, row: dict[str, Any]) -> State:
        state: State = {
            "status": _STATUS.get(row.get("status") or "", "planned"), "progress": row.get("progress") or 0,
            "rating": round(row.get("score") or 0) or None, "repeats": row.get("repeat") or 0,
            "started": fuzzy(row.get("startedAt")), "completed": fuzzy(row.get("completedAt"))}
        if kind == "manga":
            state["volumes"] = row.get("progressVolumes") or 0
        return state

    def state_of(self, kind: str, card: dict[str, Any]) -> State:
        fields = ("status", "progress", "rating", "repeats", "started", "completed") + (("volumes",) if kind == "manga" else ())
        return {name: card[name] for name in fields}

    def find(self, kind: str, mal_id: str) -> str | None:
        """The id of a title for which only the one of MyAnimeList is known."""
        reply = self._api.ask("query ($mal: Int, $type: MediaType) { Page(perPage: 1) { media(idMal: $mal, type: $type) { id } } }",
                              {"mal": int(mal_id), "type": kind.upper()}, patience=90)
        rows = reply["Page"]["media"]
        return str(rows[0]["id"]) if rows else None

    def push(self, kind: str, remote_id: str, changes: State, again: bool = False) -> State:
        values: dict[str, Any] = {"mediaId": int(remote_id)}
        kinds = {"mediaId": "Int"}
        for name, value in changes.items():
            if name == "status":
                values["status"] = "REPEATING" if again and value == "current" else _BACK[value]
                kinds["status"] = "MediaListStatus"
            elif name == "rating":
                values["scoreRaw"], kinds["scoreRaw"] = value or 0, "Int"
            elif name in ("started", "completed"):
                values[f"{name}At"], kinds[f"{name}At"] = _fuzzy_input(value), "FuzzyDateInput"
            else:
                target = {"progress": "progress", "volumes": "progressVolumes", "repeats": "repeat"}[name]
                values[target], kinds[target] = value or 0, "Int"
        declared = ", ".join(f"${name}: {kind_}" for name, kind_ in kinds.items())
        passed = ", ".join(f"{name}: ${name}" for name in kinds)
        token = self._secrets.get("anilist.token")
        if not token:
            raise AppError("AniList is not connected")
        row = self._api.ask(f"mutation ({declared}) {{ SaveMediaListEntry({passed}) {{ {_ENTRY} }} }}",
                            values, token, patience=90)["SaveMediaListEntry"]
        return self._state(kind, row)


def _fuzzy_input(day: str | None) -> dict[str, int | None]:
    parts = [int(part) for part in day.split("-")] if day else []
    return dict(zip(("year", "month", "day"), [*parts, None, None, None]))
