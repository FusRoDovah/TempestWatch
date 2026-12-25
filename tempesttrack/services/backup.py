"""Export, backup and restore. The format is described in docs/backup-format.md."""

from __future__ import annotations

import csv
import io
import json
from collections import Counter
from typing import Any

from tempesttrack import APP_NAME, FORMER_NAME, __version__
from tempesttrack.core.errors import AppError
from tempesttrack.core.models import Meta, check_kind, check_status, now
from tempesttrack.services.library import Library
from tempesttrack.storage.database import Database

FORMAT = 1
# In an order that satisfies the links between the tables.
TABLES = ("titles", "title_names", "title_genres", "external_ids", "episodes", "relations", "entries", "history",
          "lists", "list_items", "sync_links", "video_links", "settings")
OF_TITLE = ("title_names", "title_genres", "external_ids", "episodes", "relations", "entries", "history", "video_links")


class Backup:
    def __init__(self, db: Database, library: Library) -> None:
        self._db = db
        self._library = library

    def export_json(self) -> bytes:
        with self._db.transaction():
            tables = {table: self._db.rows(f"SELECT * FROM {table}") for table in TABLES}
        return json.dumps({"app": APP_NAME, "format": FORMAT, "version": __version__, "exported_at": now(),
                           "tables": tables}, ensure_ascii=False, indent=1).encode()

    def export_csv(self) -> bytes:
        columns = ["kind", "name", "year", "status", "progress", "units", "volumes", "total_volumes", "rating", "repeats",
                   "favorite", "started", "completed", "added_at", "genres", "notes", "lists"]
        notes = {row["title_id"]: row["notes"] for row in self._db.rows("SELECT title_id, notes FROM entries")}
        lists: dict[str, list[str]] = {}
        for row in self._db.rows("SELECT i.title_id, l.name FROM list_items i JOIN lists l ON l.id = i.list_id "
                                 "WHERE l.deleted_at IS NULL ORDER BY l.name"):
            lists.setdefault(row["title_id"], []).append(row["name"])
        text = io.StringIO(newline="")
        writer = csv.DictWriter(text, columns, extrasaction="ignore")
        writer.writeheader()
        for card in sorted(self._library.cards(), key=lambda c: (c["kind"], c["name"].casefold())):
            row = card | {"rating": card["rating"] and card["rating"] / 10, "genres": "; ".join(card["genres"]),
                          "notes": notes.get(card["id"], ""), "lists": "; ".join(lists.get(card["id"], []))}
            writer.writerow({key: _harmless(value) for key, value in row.items()})
        return b"\xef\xbb\xbf" + text.getvalue().encode()  # the mark tells Excel that this is UTF-8

    # Restoring

    def read(self, data: bytes) -> dict[str, list[dict[str, Any]]]:
        """Check a backup completely before anything is changed."""
        try:
            backup = json.loads(data)
            if backup["app"] not in (APP_NAME, FORMER_NAME) or not isinstance(backup["tables"], dict):
                raise KeyError
        except (ValueError, KeyError, TypeError, RecursionError):
            raise AppError("This file is not a backup of TempestTrack") from None
        if not isinstance(backup.get("format"), int) or backup["format"] > FORMAT:
            raise AppError("This backup was made by a newer version of TempestTrack. Please update the program.")
        tables: dict[str, list[dict[str, Any]]] = {}
        for table in TABLES:
            rows = backup["tables"].get(table, [])
            allowed = set(self._db.columns(table))
            if not isinstance(rows, list) or not all(isinstance(row, dict) and row and set(row) <= allowed for row in rows):
                raise AppError(f"This backup is damaged: {table}")
            if any(not isinstance(value, (str, int, float, type(None))) for row in rows for value in row.values()):
                raise AppError(f"This backup is damaged: {table}")
            tables[table] = rows
        kinds = {}
        for row in tables["titles"]:
            kinds[row.get("id")] = check_kind(row.get("kind"))
            if row.get("cover_file") and not _plain_name(row["cover_file"]):
                raise AppError("This backup is damaged: pictures")
        for row in tables["entries"]:
            if row.get("title_id") not in kinds:
                raise AppError("This backup is damaged: entries")
            check_status(kinds[row["title_id"]], row.get("status"))
            try:
                edits = json.loads(row.get("edits") or "{}")
                cover = edits.get("cover_file")
            except (ValueError, AttributeError):
                raise AppError("This backup is damaged: entries") from None
            if cover is not None and not _plain_name(cover):
                raise AppError("This backup is damaged: pictures")
        return tables

    def preview(self, tables: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
        kinds = {row["id"]: row["kind"] for row in tables["titles"]}
        entries = [row for row in tables["entries"] if not row.get("deleted_at")]
        new = [row for row in entries if not self._match(tables, row["title_id"])]
        return {"total": len(entries), "new": len(new), "known": len(entries) - len(new),
                "kinds": Counter(kinds[row["title_id"]] for row in entries),
                "lists": sum(not row.get("deleted_at") for row in tables["lists"]),
                "current": sum(self._library.counts().values()),
                "sample": [row["name"] for row in tables["titles"] if row["id"] in {e["title_id"] for e in new}][:12]}

    def _match(self, tables: dict[str, list[dict[str, Any]]], title_id: str) -> str | None:
        if self._db.value("SELECT 1 FROM titles WHERE id = ?", title_id):
            return title_id
        if not hasattr(self, "_index") or self._index[0] is not tables:
            ids: dict[str, dict[str, str]] = {}
            for row in tables["external_ids"]:
                ids.setdefault(row["title_id"], {})[row["provider"]] = row["external_id"]
            self._index = (tables, ids, {row["id"]: row for row in tables["titles"]})
        title = self._index[2][title_id]
        known = self._index[1].get(title_id, {})
        return self._library.find_by_ids(title["kind"], known) or self._library.find_by_name(
            Meta(title["kind"], title["source"], known.get(title["source"], ""), title["name"], year=title.get("year"),
                 format=title.get("format")))

    def restore(self, tables: dict[str, list[dict[str, Any]]], replace: bool) -> int:
        """Replace the library, or add what is missing. A safety copy is made first."""
        self._db.snapshot("before-restore")
        with self._db.transaction():
            if replace:
                for table in reversed(TABLES):
                    self._db.run(f"DELETE FROM {table}")
                for table in TABLES:
                    for row in tables[table]:
                        self._db.insert(table, row)
                count = len(tables["entries"])
            else:
                count = self._add_missing(tables)
            if self._db.rows("PRAGMA foreign_key_check"):
                raise AppError("This backup is damaged: links between its parts are missing")
        return count

    def _add_missing(self, tables: dict[str, list[dict[str, Any]]]) -> int:
        here: dict[str, str] = {}  # title in the backup -> title in the library
        new: set[str] = set()
        for row in tables["titles"]:
            found = self._match(tables, row["id"])
            here[row["id"]] = found or row["id"]
            if not found:
                new.add(row["id"])
        for row in tables["titles"]:
            if row["id"] in new:
                self._db.insert("titles", row)
        for table in OF_TITLE:
            for row in tables[table]:
                if row["title_id"] in new:
                    self._db.insert(table, row, "INSERT OR IGNORE")
        for row in tables["lists"]:
            if not self._db.value("SELECT 1 FROM lists WHERE id = ?", row["id"]):
                cover = row.get("cover_title_id")
                self._db.insert("lists", {**row, "cover_title_id": here.get(cover) if cover else None})
        for row in tables["list_items"]:
            self._db.insert("list_items", {**row, "title_id": here[row["title_id"]]}, "INSERT OR IGNORE")
        return sum(row["title_id"] in new for row in tables["entries"])


def _plain_name(name: Any) -> bool:
    return isinstance(name, str) and name.replace("-", "").replace(".", "").isalnum() and ".." not in name


def _harmless(value: Any) -> Any:
    """Spreadsheets would run a text that starts like a formula."""
    return "'" + value if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r") else value
