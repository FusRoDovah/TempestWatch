"""Pictures of titles, stored on this computer so that the library looks the same without internet."""

from __future__ import annotations

import logging
import threading
from pathlib import Path
from uuid import uuid4

from tempesttrack.core.errors import AppError, OfflineError
from tempesttrack.providers.http import Client
from tempesttrack.services.library import Library
from tempesttrack.storage.database import Database

log = logging.getLogger(__name__)
LIMIT = 15_000_000


def picture_type(data: bytes) -> str | None:
    if data[:3] == b"\xff\xd8\xff":
        return "jpg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    return None


class Covers:
    def __init__(self, db: Database, library: Library, folder: Path) -> None:
        self.folder = folder
        folder.mkdir(parents=True, exist_ok=True)
        self._db = db
        self._library = library
        self._client = Client("The picture service", 0.05)
        self._failed: set[str] = set()
        self._lock = threading.Lock()

    def load_missing(self, stop: threading.Event) -> int:
        """Download pictures that are not here yet. Returns how many were added."""
        if not self._lock.acquire(blocking=False):
            return 0
        try:
            return self._load_missing(stop)
        finally:
            self._lock.release()

    def _load_missing(self, stop: threading.Event) -> int:
        added = 0
        for row in self._db.rows("SELECT id, cover_url FROM titles WHERE cover_url IS NOT NULL AND cover_file IS NULL"):
            if stop.is_set():
                break
            if row["cover_url"] in self._failed or not row["cover_url"].startswith("https://"):
                continue
            try:
                data = self._client.fetch(row["cover_url"], limit=LIMIT, patience=30)
                name = self._store(data)
            except OfflineError:
                break
            except AppError as problem:
                log.info("No picture for %s: %s", row["id"], problem)
                self._failed.add(row["cover_url"])
                continue
            # The address may have changed in the meantime.
            if self._db.run("UPDATE titles SET cover_file = ? WHERE id = ? AND cover_url = ?", name, row["id"], row["cover_url"]):
                added += 1
        return added

    def _store(self, data: bytes) -> str:
        kind = picture_type(data)
        if not kind:
            raise AppError("This file is not a picture. JPG, PNG, WebP and GIF are supported.")
        name = f"{uuid4()}.{kind}"
        (self.folder / name).write_bytes(data)
        return name

    def set_own(self, title_id: str, data: bytes) -> None:
        self._library.card(title_id)
        self._library.set_cover(title_id, self._store(data))

    def clean(self) -> None:
        """Delete pictures that no title uses any more."""
        used = {row["f"] for row in self._db.rows(
            "SELECT cover_file AS f FROM titles WHERE cover_file IS NOT NULL UNION "
            "SELECT json_extract(edits, '$.cover_file') FROM entries WHERE json_extract(edits, '$.cover_file') IS NOT NULL")}
        for file in self.folder.iterdir():
            if file.name not in used:
                file.unlink(missing_ok=True)

    def check(self) -> None:
        """Forget pictures whose file is gone, for example after restoring a backup on another computer."""
        here = {file.name for file in self.folder.iterdir()}
        for row in self._db.rows("SELECT id, cover_file FROM titles WHERE cover_file IS NOT NULL"):
            if row["cover_file"] not in here:
                self._db.run("UPDATE titles SET cover_file = NULL WHERE id = ?", row["id"])
        for row in self._db.rows("SELECT title_id, json_extract(edits, '$.cover_file') AS f FROM entries "
                                 "WHERE json_extract(edits, '$.cover_file') IS NOT NULL"):
            if row["f"] not in here:
                self._db.run("UPDATE entries SET edits = json_remove(edits, '$.cover_file') WHERE title_id = ?", row["title_id"])
