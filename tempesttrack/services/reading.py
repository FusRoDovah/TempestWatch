"""What TempestRead tells TempestTrack, through files in one folder.

TempestRead creates the folder "TempestRead" in our data folder and writes notes/*.json there: titles that the user
follows online in TempestRead and that AniList does not know (titles on AniList arrive through the AniList account).
Each note has the title's key, name, category (manga, manhwa, manhua, webtoon or light novel) and the furthest
chapter read. The title is added to the library (once) and its progress moves forward, never back. Read notes are
deleted. Neither program needs the other to run.
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any

from tempesttrack.core.errors import AppError
from tempesttrack.core.models import CATEGORIES, Meta, fold
from tempesttrack.services.library import Library
from tempesttrack.storage.database import Database

log = logging.getLogger(__name__)
FORMAT = 1
LARGEST = 1024 * 1024
_COUNTRY = {"manhwa": "KR", "manhua": "CN"}


class Reading:
    def __init__(self, db: Database, library: Library, folder: Path) -> None:
        self._db = db
        self._library = library
        self._folder = folder

    def state(self) -> dict[str, Any]:
        return {"connected": self._folder.is_dir(),
                "titles": self._db.value("SELECT count(*) FROM read_links WHERE title_id IS NOT NULL")}

    def take_notes(self) -> bool:
        """Read the notes. Returns whether the library changed."""
        try:
            notes = sorted((self._folder / "notes").glob("*.json"))  # the names sort in the order they were written
        except OSError:
            return False
        changed = False
        for note in notes:
            try:
                if note.stat().st_size > LARGEST:
                    raise ValueError("too large")
                content = json.loads(note.read_text(encoding="utf-8"))
            except OSError:
                continue  # in use: next time
            except ValueError as problem:
                log.warning("A note of TempestRead is damaged: %s", problem)
                content = {}
            titles = content.get("titles") if isinstance(content, dict) and content.get("format") == FORMAT else None
            for title in titles if isinstance(titles, list) else []:
                try:
                    changed |= self._take(title)
                except AppError as problem:
                    log.warning("A title from TempestRead was not taken: %s", problem)
            try:
                note.unlink()
            except OSError:
                log.warning("A note of TempestRead could not be deleted")
        return changed

    def _take(self, title: Any) -> bool:
        if not isinstance(title, dict):
            return False
        key = str(title.get("key") or "")
        name = " ".join(str(title.get("name") or "").split())[:500]
        if not re.fullmatch(r"[0-9a-f]{8,64}", key) or not name:
            return False
        category = title.get("category") or title.get("kind")
        category = category if category in CATEGORIES else "manga"
        chapter = title.get("chapter")
        chapter = chapter if isinstance(chapter, int) and not isinstance(chapter, bool) and 0 <= chapter <= 100_000 else 0
        title_id = self._linked(key)
        if title_id is None:
            if title.get("following") is False:
                return False  # no longer followed and never added: nothing to do
            title_id = self._same_name(name) or self._add(title, name, category, chapter)
            self._db.run("INSERT OR REPLACE INTO read_links (key, title_id) VALUES (?, ?)", key, title_id)
            changed = True
        else:
            changed = False
        card = self._library.card(title_id)
        if chapter > card["progress"] and card["status"] != "completed":
            self._library.update(title_id, {"progress": chapter})
            changed = True
        return changed

    def _linked(self, key: str) -> str | None:
        """The title of a key, if it is still in the library."""
        title_id = self._db.value("SELECT title_id FROM read_links WHERE key = ?", key)
        if title_id and self._db.value("SELECT 1 FROM entries WHERE title_id = ? AND deleted_at IS NULL", title_id):
            return title_id
        return None

    def _same_name(self, name: str) -> str | None:
        """A manga of the library with exactly this name, if there is one and only one."""
        found = self._db.rows("""SELECT DISTINCT t.id FROM titles t JOIN title_names n ON n.title_id = t.id
                                 JOIN entries e ON e.title_id = t.id
                                 WHERE t.kind = 'manga' AND e.deleted_at IS NULL AND n.folded = ?""", fold(name))
        return found[0]["id"] if len(found) == 1 else None

    def _add(self, title: dict[str, Any], name: str, category: str, chapter: int) -> str:
        genres = [" ".join(str(g).split())[:60] for g in title.get("genres") or [] if isinstance(g, str) and g.strip()][:20]
        cover = str(title.get("cover_url") or "")
        website = str(title.get("website") or "")
        meta = Meta(kind="manga", provider="manual", external_id="", name=name, genres=genres,
                    format="NOVEL" if category == "lightnovel" else None, country=_COUNTRY.get(category),
                    cover_url=cover if cover.startswith("https://") else None,
                    page_url=website if website.startswith(("https://", "http://")) else None,
                    description=f"Followed in TempestRead{' on ' + str(title['source'])[:100] if title.get('source') else ''}.")
        title_id, _ = self._library.add(meta, "current" if chapter else "planned")
        if category in ("webtoon",):  # nothing in the metadata says so: kept as the user's choice
            self._library.update(title_id, {"edits": {"category": category}})
        return title_id
