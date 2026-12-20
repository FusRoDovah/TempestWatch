"""The list files that MyAnimeList exports and imports (https://myanimelist.net/panel.php?go=export)."""

from __future__ import annotations

import gzip
import re
import xml.etree.ElementTree as ET
import zlib
from collections import Counter
from typing import Any
from xml.sax.saxutils import escape

from tempestwatch.core.errors import AppError
from tempestwatch.core.models import Meta, check_date
from tempestwatch.providers.base import whole
from tempestwatch.services.library import Library
from tempestwatch.storage.database import Database

LIMIT = 80_000_000
_STATUS = {"watching": "current", "reading": "current", "completed": "completed", "on-hold": "paused",
           "dropped": "dropped", "plan to watch": "planned", "plan to read": "planned",
           "1": "current", "2": "completed", "3": "paused", "4": "dropped", "6": "planned"}
# kind: id, title, total, volumes, progress, read volumes, repeats
_TAGS = {"anime": ("series_animedb_id", "series_title", "series_episodes", None, "my_watched_episodes", None, "my_times_watched"),
         "manga": ("manga_mangadb_id", "manga_title", "manga_chapters", "manga_volumes", "my_read_chapters",
                   "my_read_volumes", "my_times_read")}


def _date(text: str) -> str | None:
    """MyAnimeList writes unknown parts as 00."""
    try:
        return check_date(re.sub(r"(-00)+$", "", text.strip()) if not text.startswith("0000") else None, "Date")
    except AppError:
        return None


def parse(data: bytes) -> list[tuple[Meta, dict[str, Any], str]]:
    """The titles of a file: metadata, personal fields and notes."""
    if data[:2] == b"\x1f\x8b":
        try:
            unpacker = zlib.decompressobj(31)
            data = unpacker.decompress(data, LIMIT)
            if unpacker.unconsumed_tail:
                raise AppError("This file is too large")
        except zlib.error:
            raise AppError("This file is damaged") from None
    if b"<!ENTITY" in data:
        raise AppError("This file is not a list of MyAnimeList")
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        raise AppError("This file is not a list of MyAnimeList") from None
    if root.tag != "myanimelist":
        raise AppError("This file is not a list of MyAnimeList")
    found = []
    for kind, (ident, title, total, volumes, progress, read, repeats) in _TAGS.items():
        for node in root.iter(kind):
            def text(tag: str | None) -> str:
                return (node.findtext(tag) or "").strip() if tag else ""
            if not text(ident).isdigit() or not text(title):
                continue
            meta = Meta(kind, "mal", text(ident), text(title), units=whole(text(total)), volumes=whole(text(volumes)))
            score = whole(text("my_score"))
            fields: dict[str, Any] = {
                "status": _STATUS.get(text("my_status").lower(), "planned"), "progress": whole(text(progress)) or 0,
                "rating": score * 10 if score and score <= 10 else None, "repeats": whole(text(repeats)) or 0,
                "started": _date(text("my_start_date")), "completed": _date(text("my_finish_date"))}
            if kind == "manga":
                fields["volumes"] = whole(text(read)) or 0
            found.append((meta, fields, text("my_comments")))
    if not found:
        raise AppError("This file contains no titles")
    return found


def preview(library: Library, rows: list[tuple[Meta, dict[str, Any], str]]) -> dict[str, Any]:
    new = [meta for meta, _, _ in rows if not library.find_by_ids(meta.kind, meta.all_ids())]
    return {"total": len(rows), "new": len(new), "known": len(rows) - len(new),
            "kinds": Counter(meta.kind for meta, _, _ in rows), "sample": [meta.name for meta in new[:12]]}


def load(db: Database, library: Library, rows: list[tuple[Meta, dict[str, Any], str]], overwrite: bool) -> int:
    """Add the titles. Known ones keep their data, unless `overwrite` is set."""
    db.snapshot("before-import")
    changed = 0
    with db.transaction():
        for meta, fields, notes in rows:
            title_id = library.find_by_ids(meta.kind, meta.all_ids())
            if not title_id:
                title_id = library.import_new(meta, fields, fetched=False)
            elif overwrite:
                library.import_entry(title_id, fields)
            else:
                continue
            changed += 1
            if notes:
                db.run("UPDATE entries SET notes = ? WHERE title_id = ? AND notes = ''", notes, title_id)
    return changed


def export(db: Database, library: Library, kind: str) -> tuple[bytes, int, int]:
    """A file that MyAnimeList can import. Returns it with the number of titles in it, and of those without an id there."""
    ident, title, total, volumes, progress, read, repeats = _TAGS[kind]
    names = {"current": "Watching" if kind == "anime" else "Reading", "completed": "Completed", "paused": "On-Hold",
             "dropped": "Dropped", "planned": "Plan to Watch" if kind == "anime" else "Plan to Read"}
    ids = {row["title_id"]: row["external_id"] for row in db.rows(
        "SELECT title_id, external_id FROM external_ids WHERE provider = 'mal' AND kind = ?", kind)}
    cards = library.cards(kind)
    lines = ['<?xml version="1.0" encoding="UTF-8" ?>', "<myanimelist>",
             f"<myinfo><user_export_type>{1 if kind == 'anime' else 2}</user_export_type></myinfo>"]
    for card in cards:
        if card["id"] not in ids:
            continue
        values = {ident: ids[card["id"]], title: card["name"], total: card["units"] or 0, progress: card["progress"],
                  "my_start_date": _full(card["started"]), "my_finish_date": _full(card["completed"]),
                  "my_score": max(1, int(card["rating"] / 10 + 0.5)) if card["rating"] else 0,
                  "my_status": names[card["status"]], repeats: card["repeats"], "update_on_import": 1}
        if kind == "manga":
            values |= {volumes: card["total_volumes"] or 0, read: card["volumes"]}
        lines.append(f"<{kind}>" + "".join(f"<{tag}>{escape(str(value))}</{tag}>" for tag, value in values.items()) + f"</{kind}>")
    lines.append("</myanimelist>")
    written = len(lines) - 4
    return gzip.compress("\n".join(lines).encode()), written, len(cards) - written


def _full(day: str | None) -> str:
    return (day or "0000") + "-00-00"[:10 - len(day or "0000")]
