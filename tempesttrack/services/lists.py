"""Lists of the user, and the fixed lists that follow from status and favourites."""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from tempesttrack.core.errors import AppError
from tempesttrack.core.models import check_text, now
from tempesttrack.storage.database import Database

FIXED = {
    "favorites": ("Favorites", "Titles you marked as favorites", "e.favorite = 1"),
    "watchlist": ("Watchlist", "Planned anime, shows and movies", "e.status = 'planned' AND t.kind <> 'manga'"),
    "reading-list": ("Reading List", "Planned manga", "e.status = 'planned' AND t.kind = 'manga'"),
    "watching": ("Currently Watching", "Anime and shows in progress", "e.status = 'current' AND t.kind <> 'manga'"),
    "reading": ("Currently Reading", "Manga in progress", "e.status = 'current' AND t.kind = 'manga'"),
    "completed": ("Completed", "Everything you finished", "e.status = 'completed'"),
}
_JOIN = "FROM entries e JOIN titles t ON t.id = e.title_id WHERE e.deleted_at IS NULL AND"


class Lists:
    def __init__(self, db: Database) -> None:
        self._db = db

    def all(self) -> dict[str, Any]:
        fixed = []
        for key, (name, text, rule) in FIXED.items():
            ids = self._ids(f"SELECT t.id {_JOIN} {rule} ORDER BY e.updated_at DESC")
            fixed.append({"id": key, "name": name, "description": text, "fixed": True, "cover_title_id": None,
                          "count": len(ids), "titles": ids[:4]})
        own = self._db.rows("SELECT id, name, description, cover_title_id, layout FROM lists "
                            "WHERE deleted_at IS NULL ORDER BY position, created_at")
        for row in own:
            ids = self._items(row["id"])
            row |= {"fixed": False, "count": len(ids), "titles": ids[:4]}
            if row["cover_title_id"] not in ids:
                row["cover_title_id"] = None
        return {"fixed": fixed, "own": own}

    def _ids(self, sql: str, *values: Any) -> list[str]:
        return [row["id"] for row in self._db.rows(sql, *values)]

    def _items(self, list_id: str) -> list[str]:
        return self._ids("SELECT i.title_id AS id FROM list_items i JOIN entries e ON e.title_id = i.title_id "
                         "WHERE i.list_id = ? AND e.deleted_at IS NULL ORDER BY i.position", list_id)

    def get(self, list_id: str) -> dict[str, Any]:
        if list_id in FIXED:
            name, text, rule = FIXED[list_id]
            return {"id": list_id, "name": name, "description": text, "fixed": True, "layout": "grid",
                    "titles": self._ids(f"SELECT t.id {_JOIN} {rule} ORDER BY e.updated_at DESC")}
        return {**self._own(list_id), "fixed": False, "titles": self._items(list_id)}

    def _own(self, list_id: str) -> dict[str, Any]:
        row = self._db.row("SELECT id, name, description, cover_title_id, layout FROM lists "
                           "WHERE id = ? AND deleted_at IS NULL", list_id)
        if not row:
            raise AppError("This list does not exist")
        return row

    def create(self, name: str, description: str = "") -> dict[str, Any]:
        name = check_text(name, "Name", 100, required=True)
        description = check_text(description, "Description", 1000)
        list_id = str(uuid4())
        position = self._db.value("SELECT coalesce(max(position), 0) + 1 FROM lists")
        self._db.insert("lists", {"id": list_id, "name": name, "description": description, "position": position,
                                  "created_at": now(), "updated_at": now()})
        return self.get(list_id)

    def update(self, list_id: str, changes: dict[str, Any]) -> dict[str, Any]:
        self._own(list_id)
        clean: dict[str, Any] = {}
        for key, value in changes.items():
            if key == "name":
                clean[key] = check_text(value, "Name", 100, required=True)
            elif key == "description":
                clean[key] = check_text(value, "Description", 1000)
            elif key == "layout" and value in ("grid", "list"):
                clean[key] = value
            elif key == "cover_title_id" and (value is None or value in self._items(list_id)):
                clean[key] = value
            else:
                raise AppError(f"Unsupported value for {key}")
        self._db.update("lists", "id", list_id, {**clean, "updated_at": now()})
        return self.get(list_id)

    def delete(self, list_id: str) -> None:
        self._own(list_id)
        self._db.update("lists", "id", list_id, {"deleted_at": now(), "updated_at": now()})

    def restore(self, list_id: str) -> None:
        self._db.update("lists", "id", list_id, {"deleted_at": None, "updated_at": now()})

    def put(self, list_id: str, title_id: str, inside: bool) -> None:
        self._own(list_id)
        with self._db.transaction():
            if inside:
                if not self._db.value("SELECT 1 FROM entries WHERE title_id = ? AND deleted_at IS NULL", title_id):
                    raise AppError("This title is not in your library")
                place = self._db.value("SELECT coalesce(max(position), 0) + 1 FROM list_items WHERE list_id = ?", list_id)
                self._db.run("INSERT OR IGNORE INTO list_items VALUES (?, ?, ?, ?)", list_id, title_id, place, now())
            else:
                self._db.run("DELETE FROM list_items WHERE list_id = ? AND title_id = ?", list_id, title_id)
            self._db.update("lists", "id", list_id, {"updated_at": now()})

    def reorder(self, list_id: str, title_ids: list[str]) -> None:
        self._own(list_id)
        if sorted(title_ids) != sorted(self._items(list_id)):
            raise AppError("The list has changed in the meantime. Please try again.")
        with self._db.transaction():
            for place, title_id in enumerate(title_ids, 1):
                self._db.run("UPDATE list_items SET position = ? WHERE list_id = ? AND title_id = ?", place, list_id, title_id)
            self._db.update("lists", "id", list_id, {"updated_at": now()})
