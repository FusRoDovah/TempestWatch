"""User settings, stored in the library so that a backup contains them."""

from __future__ import annotations

import json
from typing import Any

from tempesttrack.core.errors import AppError
from tempesttrack.core.models import KINDS, STATUSES
from tempesttrack.storage.database import Database

PAGES = ("dashboard", *KINDS, "lists", "discover", "statistics")
SORTS = ("progress", "name", "rating", "added", "year", "site")
SECTIONS = ("hero", "quick", "watching", "reading", "upcoming", "recommendations", "added", "completed", "activity")

DEFAULTS: dict[str, Any] = {
    "start_page": "dashboard",
    "theme": "dark",
    "ornaments": True,
    "motion": True,
    "card_size": "normal",
    "view": "grid",
    "sort": "progress",
    "kinds": list(KINDS),
    "add_status": "planned",
    "auto_complete": True,
    "auto_dates": True,
    "dashboard": [{"id": name, "on": True} for name in SECTIONS],
    "anime_provider": "kitsu",
    "refresh": "daily",
    "online": True,
    "country": "US",
    "sync_prefer": "newest",
    "sync_auto": False,
    "notify": "watching",
    "background": False,
    "player_sync": True,
    "read_sync": True,              # titles followed in TempestRead that AniList does not know
    "player_add": True,
    "home_share": True,
}
CHOICES: dict[str, tuple[Any, ...]] = {
    "start_page": PAGES, "theme": ("dark", "light", "system", "tempest"), "card_size": ("small", "normal", "large"),
    "view": ("grid", "list"), "sort": SORTS, "add_status": STATUSES, "anime_provider": ("kitsu", "anilist"),
    "refresh": ("daily", "weekly", "never"), "sync_prefer": ("newest", "local", "remote"), "notify": ("off", "watching", "planned"),
}


def validate(key: str, value: Any) -> Any:
    if key not in DEFAULTS:
        raise AppError(f"Unknown setting: {key}")
    good = True
    if isinstance(DEFAULTS[key], bool):
        good = isinstance(value, bool)
    elif key in CHOICES:
        good = value in CHOICES[key]
    elif key == "country":
        good = isinstance(value, str) and len(value) == 2 and value.isascii() and value.isalpha()
        value = value.upper() if good else value
    elif key == "kinds":
        good = isinstance(value, list) and bool(value) and all(kind in KINDS for kind in value)
        value = [kind for kind in KINDS if kind in value] if good else value
    elif key == "dashboard":
        good = isinstance(value, list) and all(isinstance(item, dict) for item in value)
        if good:
            known = {item.get("id"): bool(item.get("on")) for item in value if item.get("id") in SECTIONS}
            # A section that a newer version brings is added at the end.
            value = [{"id": name, "on": on} for name, on in known.items()] \
                + [{"id": name, "on": True} for name in SECTIONS if name not in known]
    if not good:
        raise AppError(f"Unsupported value for {key}")
    return value


class Settings:
    def __init__(self, db: Database) -> None:
        self._db = db

    def all(self) -> dict[str, Any]:
        found = dict(DEFAULTS)
        for row in self._db.rows("SELECT key, value FROM settings"):
            try:
                found[row["key"]] = validate(row["key"], json.loads(row["value"]))
            except (AppError, ValueError):
                continue  # outdated: the default counts
        return found

    def get(self, key: str) -> Any:
        return self.all()[key]

    def set(self, key: str, value: Any) -> dict[str, Any]:
        self._db.run("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", key, json.dumps(validate(key, value)))
        return self.all()

    # Notes of the program itself, which are no settings

    def note(self, key: str) -> Any:
        found = self._db.value("SELECT value FROM settings WHERE key = ?", f"note.{key}")
        return json.loads(found) if found else None

    def set_note(self, key: str, value: Any) -> None:
        if value is None:
            self._db.run("DELETE FROM settings WHERE key = ?", f"note.{key}")
        else:
            self._db.run("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", f"note.{key}", json.dumps(value))
