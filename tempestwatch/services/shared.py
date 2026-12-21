"""What TempestWatch shares with TempestHome: what is being watched, and the releases to come.

TempestHome never opens Watch's database. Instead Watch keeps a small file in the shared Tempest
folder up to date, which Home only reads (the activity contract of TempestHome):

    %APPDATA%\\Tempest\\activity\\tempestwatch.json
    {
      "activityFile": 1, "app": "tempestwatch", "updatedAt": "2026-12-21T09:00:00Z",
      "items":    [{"kind": "episode", "title": "Frieren", "subtitle": "Episode 12 of 28", "progress": 0.43, "at": "…Z"}],
      "releases": [{"kind": "episode", "title": "Severance", "subtitle": "S2 E5 · Trojan's Horse", "at": "2026-12-24"}]
    }

A release's "at" is a day (YYYY-MM-DD) when only the day is known, or a UTC moment ("…Z").
Releases cover two weeks back and eight weeks ahead, for titles being watched or planned.
Nothing is written when the user switches sharing off, and the file is removed then.
"""

from __future__ import annotations

import json
import logging
import os
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from tempestwatch.core.models import now

log = logging.getLogger(__name__)
APP_ID = "tempestwatch"
BACK = 14
AHEAD = 56
MOST_ITEMS = 30
MOST_RELEASES = 200


def _name(row: dict[str, Any]) -> str:
    return (row.get("own_name") or row["name"] or "").strip()[:300]


class Shared:
    def __init__(self, db: Any, settings: Any, root: Path) -> None:
        self._db = db
        self._settings = settings
        self.file = Path(root) / "activity" / f"{APP_ID}.json"
        self._last: str | None = None

    def items(self) -> list[dict[str, Any]]:
        rows = self._db.rows(
            """SELECT t.kind, t.name, t.units, e.edits ->> '$.name' AS own_name, e.progress,
                      coalesce(e.progressed_at, e.updated_at) AS at
               FROM entries e JOIN titles t ON t.id = e.title_id
               WHERE e.deleted_at IS NULL AND e.status = 'current'
               ORDER BY at DESC LIMIT ?""", MOST_ITEMS)
        found = []
        for row in rows:
            units, done = row["units"], row["progress"] or 0
            unit = "Chapter" if row["kind"] == "manga" else "Episode"
            if row["kind"] == "movie":
                subtitle = "Film"
            elif done:
                subtitle = f"{unit} {done}" + (f" of {units}" if units else "")
            else:
                subtitle = "Not started"
            found.append({"kind": "title" if row["kind"] in ("movie", "manga") else "episode", "title": _name(row),
                          "subtitle": subtitle, "progress": round(min(1, done / units), 3) if units else None, "at": row["at"]})
        return [item for item in found if item["title"]]

    def releases(self) -> list[dict[str, Any]]:
        first = (date.today() - timedelta(days=BACK)).isoformat()
        last = (date.today() + timedelta(days=AHEAD)).isoformat()
        rows = self._db.rows(
            """SELECT 'tv' AS kind, t.name, e.edits ->> '$.name' AS own_name, x.season, x.number, x.name AS episode, x.air_date AS at
               FROM episodes x JOIN titles t ON t.id = x.title_id JOIN entries e ON e.title_id = t.id
               WHERE t.kind = 'tv' AND x.season > 0 AND e.deleted_at IS NULL AND e.status IN ('current', 'planned', 'paused')
               AND x.air_date BETWEEN ? AND ?
               UNION ALL
               SELECT t.kind, t.name, e.edits ->> '$.name', t.next_season, t.next_unit, '', t.next_at
               FROM titles t JOIN entries e ON e.title_id = t.id
               WHERE t.kind IN ('anime', 'manga') AND e.deleted_at IS NULL AND e.status IN ('current', 'planned', 'paused')
               AND t.next_at BETWEEN ? AND ?
               UNION ALL
               SELECT t.kind, t.name, e.edits ->> '$.name', NULL, NULL, '', t.start_date
               FROM titles t JOIN entries e ON e.title_id = t.id
               WHERE e.deleted_at IS NULL AND e.status = 'planned' AND t.next_at IS NULL AND t.kind <> 'tv'
               AND length(t.start_date) = 10 AND t.start_date BETWEEN ? AND ?
               ORDER BY 7 LIMIT ?""", first, last, first, last + "T99", first, last, MOST_RELEASES)
        found = []
        for row in rows:
            kind, season, number = row["kind"], row["season"], row["number"]
            if kind == "tv":
                subtitle = f"S{season} E{number}" + (f" · {row['episode']}" if row["episode"] else "")
            elif number:
                subtitle = f"{'Chapter' if kind == 'manga' else 'Episode'} {number}"
            else:
                subtitle = {"movie": "Film release", "manga": "New chapter"}.get(kind, "Premiere" if season is None else "New episode")
            found.append({"kind": {"tv": "episode", "anime": "episode", "manga": "chapter", "movie": "film"}[kind],
                          "title": _name(row), "subtitle": subtitle[:300], "at": row["at"]})
        return [item for item in found if item["title"]]

    def write(self) -> bool:
        """Brings the shared file up to date. True when it was written or removed."""
        if not self._settings.get("home_share"):
            self._last = None
            if self.file.exists():
                self.file.unlink(missing_ok=True)
                return True
            return False
        content = {"items": self.items(), "releases": self.releases()}
        text = json.dumps(content, ensure_ascii=False, sort_keys=True)
        if text == self._last and self.file.exists():
            return False
        data = {"activityFile": 1, "app": APP_ID, "updatedAt": now(), **content}
        self.file.parent.mkdir(parents=True, exist_ok=True)
        part = self.file.with_name(f".{self.file.name}.{os.getpid()}.tmp")
        part.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(part, self.file)
        self._last = text
        return True
