"""The library: what the user tracks, and the rules for progress."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from tempesttrack.core.errors import AppError
from tempesttrack.core.models import (
    RELEASE_STATUSES, UNIT, Meta, Relation, category_of, check_category, check_count, check_date, check_kind,
    check_moment, check_optional_count, check_status, check_text, fold, now, today)
from tempesttrack.services.settings import Settings
from tempesttrack.storage.database import Database

META_COLUMNS = ("description", "year", "start_date", "end_date", "release_status", "format", "country", "units",
                "volumes", "runtime", "studio", "site_score", "cover_url", "banner_url", "next_season", "next_unit",
                "next_at", "page_url")
# More episodes or chapters at once than this is the past being filled in.
CATCH_UP = 24
_CARD = """
    SELECT t.id, t.kind, t.name, t.year, t.start_date, t.release_status, t.format, t.country, t.units, t.volumes AS total_volumes,
           t.runtime, t.studio, t.site_score, t.cover_url, t.cover_file, t.banner_url, t.next_season, t.next_unit,
           t.next_at, t.source, t.fetched_at,
           e.status, e.progress, e.volumes, e.rating, e.favorite, e.repeats, e.rewatching, e.round, e.started,
           e.completed, e.edits, e.added_at, e.updated_at, e.progressed_at, e.notes <> '' AS has_notes,
           (SELECT group_concat(genre, char(31)) FROM title_genres g WHERE g.title_id = t.id) AS genres,
           (SELECT count(*) FROM episodes x WHERE x.title_id = t.id AND x.season > 0 AND t.kind = 'tv') AS listed
    FROM entries e JOIN titles t ON t.id = e.title_id
"""


def _release_status(value: Any) -> str | None:
    if value in (None, ""):
        return None
    if value not in RELEASE_STATUSES:
        raise AppError("Unknown release status")
    return value


def _genres(value: Any) -> list[str]:
    if not isinstance(value, list) or len(value) > 40:
        raise AppError("Genres must be a list")
    return sorted({check_text(item, "Genre", 60, required=True) for item in value})


# Metadata the user may correct, with the check for the value.
EDITABLE: dict[str, Callable[[Any], Any]] = {
    "name": lambda v: check_text(v, "Title", 500, required=True),
    "description": lambda v: check_text(v, "Description", 20_000),
    "year": lambda v: check_optional_count(v, "Year", 1850, 2200),
    "units": lambda v: check_optional_count(v, "Total", 1),
    "volumes": lambda v: check_optional_count(v, "Volumes", 1),
    "runtime": lambda v: check_optional_count(v, "Runtime", 1, 5000),
    "studio": lambda v: check_text(v, "Studio", 300),
    "start_date": lambda v: check_date(v, "Release date"),
    "release_status": _release_status,
    "genres": _genres,
    "category": check_category,  # manga, manhwa, manhua, webtoon or light novel; only for what is read
}


def _time(moment: str) -> datetime:
    """Viewings can have a date only."""
    found = datetime.fromisoformat(moment)
    return found if found.tzinfo else found.replace(tzinfo=timezone.utc)


def _hours(first: str, second: str) -> float:
    return (_time(second) - _time(first)).total_seconds() / 3600


def _local_day(moment: str) -> str:
    return _time(moment).astimezone().date().isoformat()


class Library:
    def __init__(self, db: Database, settings: Settings) -> None:
        self._db = db
        self._settings = settings
        self._listeners: list[Callable[[], None]] = []

    def on_change(self, listener: Callable[[], None]) -> None:
        self._listeners.append(listener)

    def _changed(self) -> None:
        for listener in self._listeners:
            listener()

    def changed_elsewhere(self) -> None:
        """Another device has changed the library."""
        self._changed()

    # Reading

    def cards(self, kind: str | None = None) -> list[dict[str, Any]]:
        where, values = "WHERE e.deleted_at IS NULL", []
        if kind:
            where += " AND t.kind = ?"
            values.append(check_kind(kind))
        names: dict[str, list[str]] = {}
        for row in self._db.rows("SELECT title_id, name FROM title_names"):
            names.setdefault(row["title_id"], []).append(row["name"])
        found = [self._card(row) for row in self._db.rows(f"{_CARD} {where}", *values)]
        for card in found:
            card["names"] = names.get(card["id"], [])
            card["next_episode"] = self._next_episode(card)
        return found

    def card(self, title_id: str, deleted: bool = False) -> dict[str, Any]:
        row = self._db.row(f"{_CARD} WHERE t.id = ?" + ("" if deleted else " AND e.deleted_at IS NULL"), title_id)
        if not row:
            raise AppError("This title is not in your library")
        card = self._card(row)
        card["next_episode"] = self._next_episode(card)
        return card

    @staticmethod
    def _card(row: dict[str, Any]) -> dict[str, Any]:
        edits = json.loads(row.pop("edits"))
        genres = (row.pop("genres") or "").split(chr(31))
        row["genres"] = sorted(g for g in genres if g)
        if "volumes" in edits:  # in a card, "volumes" is the progress
            row["total_volumes"] = edits["volumes"]
        row.update({key: value for key, value in edits.items() if key not in ("volumes", "description")})
        for key in ("favorite", "rewatching", "has_notes"):
            row[key] = bool(row[key])
        row["category"] = category_of(row["kind"], row.get("format"), row.get("country"), edits.get("category"))
        row["cover"] = f"covers/{row['cover_file']}" if row["cover_file"] else row["cover_url"]
        del row["cover_file"], row["cover_url"]
        return row

    def _next_episode(self, card: dict[str, Any]) -> dict[str, Any] | None:
        """The first regular episode of a show that was not watched yet."""
        return self._db.row(
            """SELECT x.season, x.number, x.name, x.air_date FROM episodes x
               WHERE x.title_id = ? AND x.season > 0 AND NOT EXISTS (
                   SELECT 1 FROM history h WHERE h.title_id = x.title_id AND h.round = ?
                   AND h.season = x.season AND h.first = x.number)
               ORDER BY x.season, x.number LIMIT 1""", card["id"], card["round"]) if card["listed"] else None

    def details(self, title_id: str) -> dict[str, Any]:
        card = self.card(title_id)
        more = self._db.row(
            "SELECT t.description, t.end_date, t.country, t.page_url, e.notes, e.edits FROM titles t "
            "JOIN entries e ON e.title_id = t.id WHERE t.id = ?", title_id)
        edits = json.loads(more.pop("edits"))
        card.update(more)
        card["description"] = edits.get("description", card["description"])
        card["edited"] = sorted(edits)
        card["names"] = [r["name"] for r in self._db.rows(
            "SELECT name FROM title_names WHERE title_id = ? ORDER BY name", title_id) if r["name"] != card["name"]]
        card["ids"] = self._db.rows(
            "SELECT provider, external_id FROM external_ids WHERE title_id = ? ORDER BY provider", title_id)
        card["episodes"] = self._db.rows(
            """SELECT x.season, x.number, x.name, x.air_date, x.runtime, h.id IS NOT NULL AS watched, h.at
               FROM episodes x LEFT JOIN history h ON h.title_id = x.title_id AND h.round = ?
                    AND h.season = x.season AND h.first = x.number
               WHERE x.title_id = ? GROUP BY x.season, x.number ORDER BY x.season = 0, x.season, x.number""",
            card["round"], title_id)
        card["relations"] = self._db.rows(
            """SELECT r.provider, r.external_id, r.kind, r.name, r.relation, r.cover_url,
                      (SELECT i.title_id FROM external_ids i JOIN entries e ON e.title_id = i.title_id
                       WHERE i.provider = r.provider AND i.kind = r.kind AND i.external_id = r.external_id
                       AND e.deleted_at IS NULL) AS title_id
               FROM relations r WHERE r.title_id = ? ORDER BY r.relation, r.name""", title_id)
        card["history"] = self._db.rows(
            "SELECT id, unit, season, first, last, round, at FROM history WHERE title_id = ? "
            "ORDER BY at IS NULL, at DESC, round DESC, season DESC, last DESC LIMIT 300", title_id)
        card["lists"] = [r["list_id"] for r in self._db.rows(
            "SELECT i.list_id FROM list_items i JOIN lists l ON l.id = i.list_id "
            "WHERE i.title_id = ? AND l.deleted_at IS NULL", title_id)]
        return card

    def counts(self) -> dict[str, int]:
        return {row["kind"]: row["n"] for row in self._db.rows(
            "SELECT t.kind, count(*) AS n FROM entries e JOIN titles t ON t.id = e.title_id "
            "WHERE e.deleted_at IS NULL GROUP BY t.kind")}

    # Finding a title that is already there

    def find_by_ids(self, kind: str, ids: dict[str, str]) -> str | None:
        for provider, external_id in ids.items():
            found = self._db.value("SELECT title_id FROM external_ids WHERE provider = ? AND kind = ? AND external_id = ?",
                                   provider, kind, str(external_id))
            if found:
                return found
        return None

    def find_by_name(self, meta: Meta) -> str | None:
        """The same name and the same year. Without a year the name alone is not enough, because
        remakes, seasons and adaptations often share it."""
        folded = {fold(name) for name in [meta.name, *meta.names]} - {""}
        if not folded or not meta.year:
            return None
        marks = ", ".join("?" * len(folded))
        for row in self._db.rows(
                f"""SELECT DISTINCT t.id, t.format, i.external_id FROM titles t
                    JOIN title_names n ON n.title_id = t.id JOIN entries e ON e.title_id = t.id
                    LEFT JOIN external_ids i ON i.title_id = t.id AND i.provider = ? AND i.kind = t.kind
                    WHERE t.kind = ? AND t.year = ? AND n.folded IN ({marks})""",
                meta.provider, meta.kind, meta.year, *folded):
            if row["external_id"] and row["external_id"] != meta.external_id:
                continue  # the same service lists them as two titles
            if row["format"] and meta.format and row["format"] != meta.format:
                continue
            return row["id"]
        return None

    def find(self, meta: Meta) -> str | None:
        return self.find_by_ids(meta.kind, meta.all_ids()) or self.find_by_name(meta)

    # Metadata

    def save_meta(self, meta: Meta, title_id: str | None = None, fetched: bool = True) -> str:
        """Store what a service knows. Personal data and corrections of the user stay as they are."""
        with self._db.transaction():
            row = {key: getattr(meta, key) for key in META_COLUMNS}
            row |= {"name": meta.name, "source": meta.provider, "fetched_at": now() if fetched else None}
            if title_id is None:
                title_id = str(uuid4())
                self._db.insert("titles", {"id": title_id, "kind": meta.kind, "created_at": now(), **row})
            else:
                old = self._db.row("SELECT cover_url FROM titles WHERE id = ?", title_id)
                # What this service does not know is kept, except for the next release, which passes.
                row = {key: value for key, value in row.items() if value not in (None, "") or key.startswith("next_")}
                if row.get("cover_url") and row["cover_url"] != old["cover_url"]:
                    row["cover_file"] = None  # loaded again by the cover service
                self._db.update("titles", "id", title_id, row)
            for name in {meta.name, *meta.names}:
                if name and name.strip():
                    self._db.run("INSERT OR IGNORE INTO title_names VALUES (?, ?, ?)", title_id, name, fold(name))
            if meta.genres:
                self._db.run("DELETE FROM title_genres WHERE title_id = ?", title_id)
                self._db.run_many("INSERT OR IGNORE INTO title_genres VALUES (?, ?)", [(title_id, g) for g in meta.genres])
            for provider, external_id in meta.all_ids().items():
                if provider != "manual":
                    self._db.run("INSERT OR IGNORE INTO external_ids VALUES (?, ?, ?, ?)",
                                 provider, meta.kind, str(external_id), title_id)
            if meta.episodes:
                self._save_episodes(title_id, meta)
            if meta.relations:
                self.save_relations(title_id, meta.relations)
            return title_id

    def save_relations(self, title_id: str, relations: list[Relation]) -> None:
        """Remember the related titles, and that a service was asked. Without any, the known ones stay."""
        with self._db.transaction():
            if relations:
                self._db.run("DELETE FROM relations WHERE title_id = ?", title_id)
                self._db.run_many("INSERT OR IGNORE INTO relations VALUES (?, ?, ?, ?, ?, ?, ?)",
                                  [(title_id, r.provider, r.external_id, r.kind, r.name, r.relation, r.cover_url)
                                   for r in relations])
            self._db.run("INSERT OR REPLACE INTO relations_checked VALUES (?, ?)", title_id, now())

    def _save_episodes(self, title_id: str, meta: Meta) -> None:
        had = self._db.value("SELECT count(*) FROM episodes WHERE title_id = ?", title_id)
        watched = {(r["season"], r["first"]) for r in self._db.rows(
            "SELECT DISTINCT season, first FROM history WHERE title_id = ? AND season IS NOT NULL", title_id)}
        known = {(e.season, e.number) for e in meta.episodes}
        # An episode that the service dropped disappears, unless the user watched it.
        for old in self._db.rows("SELECT season, number FROM episodes WHERE title_id = ?", title_id):
            spot = (old["season"], old["number"])
            if spot not in known and spot not in watched:
                self._db.run("DELETE FROM episodes WHERE title_id = ? AND season = ? AND number = ?", title_id, *spot)
        self._db.run_many("INSERT OR REPLACE INTO episodes VALUES (?, ?, ?, ?, ?, ?)",
                          [(title_id, e.season, e.number, e.name, e.air_date, e.runtime) for e in meta.episodes])
        entry = self._db.row("SELECT * FROM entries WHERE title_id = ?", title_id)
        if meta.kind == "tv" and entry:
            if not had and entry["progress"]:  # counted by number until now: turn that into ticks
                self._db.run("DELETE FROM history WHERE title_id = ? AND season IS NULL", title_id)
                for spot in self._regular(title_id)[:entry["progress"]]:
                    self._tick(entry, *spot, None)
            self._recount(title_id)

    def add(self, meta: Meta, status: str | None = None) -> tuple[str, bool]:
        """Put a title into the library. Returns its id, and False if it was there already."""
        check_kind(meta.kind)
        status = check_status(meta.kind, status or self._start_status(meta.kind))
        with self._db.transaction():
            title_id = self.find(meta)
            entry = self._db.row("SELECT deleted_at FROM entries WHERE title_id = ?", title_id) if title_id else None
            if entry and not entry["deleted_at"]:
                return title_id, False
            title_id = self.save_meta(meta, title_id)
            if entry:  # removed once: everything the user had recorded comes back
                self._db.update("entries", "title_id", title_id, {"deleted_at": None, "updated_at": now()})
            else:
                self._db.insert("entries", {"title_id": title_id, "status": "planned", "added_at": now(), "updated_at": now()})
                if status != "planned":
                    self._set_status(title_id, status)
        self._changed()
        return title_id, True

    def _start_status(self, kind: str) -> str:
        chosen = self._settings.get("add_status")
        return "planned" if kind == "movie" and chosen != "completed" else chosen

    def add_manual(self, kind: str, fields: dict[str, Any], status: str | None = None) -> tuple[str, bool]:
        check_kind(kind)
        unknown = set(fields) - set(EDITABLE)
        if unknown:
            raise AppError(f"Unknown field: {', '.join(sorted(unknown))}")
        clean = {key: EDITABLE[key](value) for key, value in fields.items()}
        if not clean.get("name"):
            raise AppError("Title is missing")
        clean = {key: value for key, value in clean.items() if value not in (None, "")}
        if kind == "movie":
            clean.pop("units", None)
        category = clean.pop("category", None) if kind == "manga" else None
        clean.pop("category", None)
        title_id, new = self.add(Meta(kind=kind, provider="manual", external_id="", **clean), status)
        if new and category:
            self._db.update("entries", "title_id", title_id, {"edits": self._corrected(title_id, {"category": category})})
        return title_id, new

    def merge_meta(self, title_id: str, meta: Meta) -> None:
        """Connect a title of the user with a title of a service."""
        if self.card(title_id)["kind"] != meta.kind:
            raise AppError("The categories do not match")
        other = self.find_by_ids(meta.kind, meta.all_ids())
        if other and other != title_id:
            raise AppError("This title is already in your library")
        self.save_meta(meta, title_id)
        self._changed()

    # Changes by the user

    def update(self, title_id: str, changes: dict[str, Any]) -> dict[str, Any]:
        """Change personal fields and corrections. Everything is checked before anything is saved."""
        card = self.card(title_id)
        personal: dict[str, Any] = {}
        edits: dict[str, Any] = {}
        special: dict[str, Any] = {}
        for key, value in changes.items():
            if key == "rating":
                personal[key] = check_optional_count(value, "Rating", 1, 100)
            elif key == "notes":
                personal[key] = check_text(value, "Notes", 50_000)
            elif key == "favorite":
                personal[key] = int(bool(value))
            elif key == "repeats" and card["kind"] != "movie":
                personal[key] = check_count(value, "Repeats", 0, 1000)
            elif key in ("started", "completed"):
                personal[key] = check_date(value, "Date")
            elif key == "edits" and isinstance(value, dict):
                for name, entry in value.items():
                    if name not in EDITABLE or (name == "category" and card["kind"] != "manga"):
                        raise AppError(f"Unknown field: {name}")
                    edits[name] = EDITABLE[name](entry)
            elif key == "status":
                special[key] = check_status(card["kind"], value)
            elif key == "progress" and card["kind"] != "movie":
                special[key] = check_count(value, "Progress")
            elif key == "volumes" and card["kind"] == "manga":
                personal[key] = check_count(value, "Volumes")
            else:
                raise AppError(f"Unknown field: {key}")
        with self._db.transaction():
            if edits:
                personal["edits"] = self._corrected(title_id, edits)
            if personal:
                self._db.update("entries", "title_id", title_id, {**personal, "updated_at": now()})
            if "progress" in special and special["progress"] != card["progress"]:
                self._set_progress(title_id, special["progress"])
            if "status" in special and special["status"] != self.card(title_id)["status"]:
                self._set_status(title_id, special["status"])
        self._changed()
        return self.card(title_id)

    def _corrected(self, title_id: str, edits: dict[str, Any]) -> str:
        stored = json.loads(self._db.value("SELECT edits FROM entries WHERE title_id = ?", title_id))
        original = self._db.row("SELECT * FROM titles WHERE id = ?", title_id)
        original["genres"] = [r["genre"] for r in self._db.rows(
            "SELECT genre FROM title_genres WHERE title_id = ? ORDER BY genre", title_id)]
        for name, value in edits.items():
            if (value or None) == (original.get(name) or None):
                stored.pop(name, None)  # the same as the service says: no correction needed
            else:
                stored[name] = value
        if "name" in edits:
            self._db.run("INSERT OR IGNORE INTO title_names VALUES (?, ?, ?)", title_id, edits["name"], fold(edits["name"]))
        return json.dumps(stored, ensure_ascii=False)

    def step(self, title_id: str, amount: int) -> dict[str, Any]:
        """One more episode or chapter, or one less."""
        if amount not in (1, -1):
            raise AppError("Unknown step")
        with self._db.transaction():
            card = self.card(title_id)
            if card["kind"] == "movie":
                raise AppError("Movies have no episodes")
            self._set_progress(title_id, max(0, card["progress"] + amount))
        self._changed()
        return self.card(title_id)

    def set_cover(self, title_id: str, file: str | None) -> None:
        """Use a picture of the user, or the one of the service again."""
        with self._db.transaction():
            self.card(title_id)
            edits = json.loads(self._db.value("SELECT edits FROM entries WHERE title_id = ?", title_id))
            edits.pop("cover_file", None)
            if file:
                edits["cover_file"] = file
            self._db.update("entries", "title_id", title_id, {"edits": json.dumps(edits), "updated_at": now()})

    def remove(self, title_id: str) -> None:
        self.card(title_id)
        self._db.update("entries", "title_id", title_id, {"deleted_at": now(), "updated_at": now()})
        self._changed()

    def restore(self, title_id: str) -> dict[str, Any]:
        self.card(title_id, deleted=True)
        self._db.update("entries", "title_id", title_id, {"deleted_at": None, "updated_at": now()})
        self._changed()
        return self.card(title_id)

    def removed(self) -> list[dict[str, Any]]:
        return self._db.rows("SELECT t.id, t.kind, t.name, e.deleted_at FROM entries e JOIN titles t ON t.id = e.title_id "
                             "WHERE e.deleted_at IS NOT NULL ORDER BY e.deleted_at DESC")

    def purge_removed(self) -> int:
        return self._db.run("DELETE FROM titles WHERE id IN (SELECT title_id FROM entries WHERE deleted_at IS NOT NULL)")

    # Progress

    def _touch(self, title_id: str, changes: dict[str, Any], progressed: bool = False) -> None:
        moment = now()
        self._db.update("entries", "title_id", title_id,
                        {**changes, "updated_at": moment, **({"progressed_at": moment} if progressed else {})})

    def _regular(self, title_id: str, aired: bool = False) -> list[tuple[int, int]]:
        return [(r["season"], r["number"]) for r in self._db.rows(
            "SELECT season, number FROM episodes WHERE title_id = ? AND season > 0 "
            "AND (? = 0 OR air_date IS NULL OR air_date <= ?) ORDER BY season, number", title_id, int(aired), today())]

    def _tick(self, entry: dict[str, Any], season: int, number: int, at: str | None) -> None:
        if not self._db.value("SELECT 1 FROM history WHERE title_id = ? AND round = ? AND season = ? AND first = ?",
                              entry["title_id"], entry["round"], season, number):
            self._record(entry["title_id"], "episode", number, number, entry["round"], at, season)

    def _untick(self, entry: dict[str, Any], season: int, number: int) -> None:
        self._db.run("DELETE FROM history WHERE title_id = ? AND round = ? AND season = ? AND first = ?",
                     entry["title_id"], entry["round"], season, number)

    def _record(self, title_id: str, unit: str, first: int, last: int, round_: int, at: str | None,
                season: int | None = None) -> None:
        self._db.insert("history", {"id": str(uuid4()), "title_id": title_id, "unit": unit, "season": season,
                                    "first": first, "last": last, "round": round_, "at": at, "created_at": now()})

    def _recount(self, title_id: str) -> int:
        """Progress of a show with a list of episodes is the number of its ticks."""
        count = self._db.value(
            "SELECT count(DISTINCT h.season * 100000 + h.first) FROM history h JOIN entries e ON e.title_id = h.title_id "
            "WHERE h.title_id = ? AND h.round = e.round AND h.season > 0", title_id)
        self._db.update("entries", "title_id", title_id, {"progress": count})
        return count

    def _count_to(self, entry: dict[str, Any], kind: str, new: int, at: str | None) -> None:
        """Extend or shorten the history of a title that is counted by number."""
        title_id, old = entry["title_id"], entry["progress"]
        if new > old:
            self._record(title_id, UNIT[kind], old + 1, new, entry["round"], at)
        elif new < old:
            self._db.run("DELETE FROM history WHERE title_id = ? AND round = ? AND season IS NULL AND first > ?",
                         title_id, entry["round"], new)
            self._db.run("UPDATE history SET last = ? WHERE title_id = ? AND round = ? AND season IS NULL AND last > ?",
                         new, title_id, entry["round"], new)
        self._db.update("entries", "title_id", title_id, {"progress": new})

    @staticmethod
    def _moment(count: int) -> str | None:
        """The time for `count` episodes or chapters. A large step is catching up on the past, not activity of today."""
        return now() if count <= CATCH_UP else None

    def _entry(self, title_id: str) -> dict[str, Any]:
        return self._db.row("SELECT * FROM entries WHERE title_id = ?", title_id)

    def _set_progress(self, title_id: str, new: int) -> None:
        card = self.card(title_id)
        entry = self._entry(title_id)
        old = entry["progress"]
        if card["listed"]:
            done = {(r["season"], r["first"]) for r in self._db.rows(
                "SELECT season, first FROM history WHERE title_id = ? AND round = ? AND season > 0", title_id, entry["round"])}
            if new > old:
                moment = self._moment(new - old)
                for spot in [s for s in self._regular(title_id) if s not in done][:new - old]:
                    self._tick(entry, *spot, moment)
            else:
                for spot in sorted(done, reverse=True)[:old - new]:
                    self._untick(entry, *spot)
            new = self._recount(title_id)
        else:
            if card["units"] and card["release_status"] == "finished":
                new = min(new, card["units"])
            self._count_to(entry, card["kind"], new, self._moment(new - old))
        if new != old:
            self._touch(title_id, {}, progressed=True)
            self._after_progress(title_id, new > old, self._moment(new - old) is not None)

    def _is_done(self, card: dict[str, Any]) -> bool:
        total = card["listed"] or card["units"]
        return bool(total) and card["progress"] >= total and card["release_status"] in (None, "finished", "canceled")

    def _after_progress(self, title_id: str, forward: bool, dated: bool = True) -> None:
        card = self.card(title_id)
        dates = dated and self._settings.get("auto_dates")
        changes: dict[str, Any] = {}
        if forward and card["status"] in ("planned", "paused", "dropped"):
            changes["status"] = "current"
        if forward and dates and not card["started"]:
            changes["started"] = today()
        if forward and card["status"] != "completed" and self._settings.get("auto_complete") and self._is_done(card):
            changes |= self._finish(card, dates)
        if not forward and card["status"] == "completed" and not self._is_done(card):
            changes |= {"status": "current", "completed": None if dates else card["completed"]}
        if changes:
            self._touch(title_id, changes)

    @staticmethod
    def _finish(card: dict[str, Any], dates: bool) -> dict[str, Any]:
        changes: dict[str, Any] = {"status": "completed"}
        if dates and (not card["completed"] or card["rewatching"]):
            changes["completed"] = today()
        if card["rewatching"]:
            changes |= {"rewatching": 0, "repeats": card["repeats"] + 1}
        if card["kind"] == "manga" and card["total_volumes"]:
            changes["volumes"] = card["total_volumes"]
        return changes

    def _set_status(self, title_id: str, status: str) -> None:
        card = self.card(title_id)
        dates = self._settings.get("auto_dates")
        if card["kind"] == "movie":
            if status == "completed" and not card["progress"]:
                self._add_viewing(title_id, now())
            else:
                self._touch(title_id, {"status": status})
            return
        if status != "completed":
            changes: dict[str, Any] = {"status": status}
            if status == "current" and dates and not card["started"]:
                changes["started"] = today()
            self._touch(title_id, changes)
            return
        # Everything that is out counts as seen. Nobody knows when, so it does not appear as activity.
        entry = self._entry(title_id)
        if card["listed"]:
            for spot in self._regular(title_id, aired=True):
                self._tick(entry, *spot, None)
            self._recount(title_id)
        elif card["units"] and card["units"] > card["progress"]:
            self._count_to(entry, card["kind"], card["units"], None)
        self._touch(title_id, self._finish(card, dates))

    def start_again(self, title_id: str) -> dict[str, Any]:
        """Begin another run. The history of the earlier ones stays."""
        with self._db.transaction():
            card = self.card(title_id)
            if card["kind"] == "movie":
                raise AppError("Add another viewing instead")
            if card["status"] != "completed":
                raise AppError("Only completed titles can be started again")
            self._touch(title_id, {"round": card["round"] + 1, "rewatching": 1, "progress": 0, "volumes": 0,
                                   "status": "current"}, progressed=True)
        self._changed()
        return self.card(title_id)

    def mark_episodes(self, title_id: str, season: int, number: int | None, watched: bool) -> dict[str, Any]:
        """Tick one episode, or everything of a season that is out if no number is given."""
        with self._db.transaction():
            card = self.card(title_id)
            spots = [r["number"] for r in self._db.rows(
                "SELECT number, air_date FROM episodes WHERE title_id = ? AND season = ?", title_id, season)
                if (r["number"] == number if number is not None
                    else not watched or not r["air_date"] or r["air_date"] <= today())]
            if card["kind"] != "tv" or not spots:
                raise AppError("There is no such episode")
            # Nobody knows when a whole season was watched, so it does not appear as activity.
            entry, moment = self._entry(title_id), now() if number is not None else None
            for spot in spots:
                if watched:
                    self._tick(entry, season, spot, moment)
                else:
                    self._untick(entry, season, spot)
            self._recount(title_id)
            self._touch(title_id, {}, progressed=True)
            self._after_progress(title_id, watched, number is not None)
        self._changed()
        return self.card(title_id)

    def watched_elsewhere(self, title_id: str, season: int, number: int, finished: bool, at: str | None) -> bool | None:
        """Take over what another program played. Progress only grows. `finished`: it was really played, not just
        marked. Returns whether this changed something, or None if the title has no such episode."""
        with self._db.transaction():
            card, entry = self.card(title_id), self._entry(title_id)
            if card["kind"] == "movie":
                latest = self._db.value("SELECT max(at) FROM history WHERE title_id = ?", title_id)
                again = finished and at and (not latest or _hours(latest, at) >= 12)
                if card["progress"] and not again:
                    return False
                self._add_viewing(title_id, at)
            elif card["listed"]:
                if not self._db.value("SELECT 1 FROM episodes WHERE title_id = ? AND season = ? AND number = ?",
                                      title_id, season, number):
                    return None
                if self._db.value("SELECT 1 FROM history WHERE title_id = ? AND round = ? AND season = ? AND first = ?",
                                  title_id, entry["round"], season, number):
                    return False
                self._tick(entry, season, number, at)
                self._recount(title_id)
            else:
                if card["kind"] == "manga" or season != 1 or number < 1:
                    return None
                if number <= card["progress"]:
                    return False
                at = at if number - card["progress"] <= CATCH_UP else None
                self._count_to(entry, card["kind"], number, at)
            if card["kind"] != "movie":
                self._touch(title_id, {}, progressed=True)
                self._after_progress(title_id, True, at is not None)
                if at:  # it can have happened on an earlier day
                    after = self.card(title_id)
                    days = {key: _local_day(at) for key in ("started", "completed") if after[key] != card[key]}
                    if days:
                        self._db.update("entries", "title_id", title_id, days)
        self._changed()
        return True

    def watched_spots(self) -> dict[str, set[tuple[int, int]]]:
        """The ticked episodes of the shows, in the current run."""
        result: dict[str, set[tuple[int, int]]] = {}
        for row in self._db.rows("SELECT h.title_id, h.season, h.first FROM history h JOIN entries e ON e.title_id = h.title_id "
                                 "WHERE h.season IS NOT NULL AND h.round = e.round"):
            result.setdefault(row["title_id"], set()).add((row["season"], row["first"]))
        return result

    # Movies

    def _add_viewing(self, title_id: str, at: str | None) -> None:
        self._record(title_id, "movie", 1, 1, 0, at)
        self._count_viewings(title_id)

    def add_viewing(self, title_id: str, at: str | None = None) -> dict[str, Any]:
        with self._db.transaction():
            if self.card(title_id)["kind"] != "movie":
                raise AppError("Only movies have viewings")
            self._add_viewing(title_id, check_moment(at, "Date") or now())
        self._changed()
        return self.card(title_id)

    def _count_viewings(self, title_id: str) -> None:
        count = self._db.value("SELECT count(*) FROM history WHERE title_id = ?", title_id)
        latest = self._db.value("SELECT max(at) FROM history WHERE title_id = ?", title_id)
        self._touch(title_id, {"progress": min(count, 1), "repeats": max(0, count - 1),
                               "status": "completed" if count else "planned", "completed": latest and latest[:10]},
                    progressed=True)

    def remove_viewing(self, history_id: str) -> dict[str, Any]:
        with self._db.transaction():
            row = self._db.row("SELECT title_id, unit FROM history WHERE id = ?", history_id)
            if not row or row["unit"] != "movie":
                raise AppError("This entry cannot be removed")
            self._db.run("DELETE FROM history WHERE id = ?", history_id)
            self._count_viewings(row["title_id"])
        self._changed()
        return self.card(row["title_id"])

    # Used by imports and synchronisation: values as another service has them

    def import_entry(self, title_id: str, fields: dict[str, Any], at: str | None = None,
                     updated: str | None = None) -> None:
        """Take over personal fields without the automatic changes. `at` is the time of new progress."""
        fields = dict(fields)
        with self._db.transaction():
            entry = self._entry(title_id)
            kind = self._db.value("SELECT kind FROM titles WHERE id = ?", title_id)
            progress = fields.pop("progress", None)
            if progress is not None and progress != entry["progress"]:
                self._count_to(entry, kind, progress, at)
                fields["progressed_at"] = updated or now()
            if fields.get("status") == "completed":
                fields["rewatching"] = 0
            self._db.update("entries", "title_id", title_id, {**fields, "updated_at": updated or now()})

    def import_new(self, meta: Meta, fields: dict[str, Any], updated: str | None = None, fetched: bool = True) -> str:
        with self._db.transaction():
            title_id = self.save_meta(meta, self.find_by_ids(meta.kind, meta.all_ids()), fetched)
            self._db.insert("entries", {"title_id": title_id, "status": "planned", "added_at": updated or now(),
                                        "updated_at": now()}, "INSERT OR IGNORE")
            self.import_entry(title_id, fields, None, updated)
            return title_id
