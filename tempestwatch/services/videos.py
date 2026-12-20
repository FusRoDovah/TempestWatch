"""Video files in the folders of the user: which episodes and films they contain, and playing them.

Files are only read. Folders and the player belong to this computer, so they are not part of the library and of
its backups. A backup from somebody else must not be able to choose a program that the play button starts.
"""

from __future__ import annotations

import ctypes
import json
import logging
import os
import subprocess
import sys
import threading
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from tempestwatch.core.errors import AppError
from tempestwatch.services.library import Library
from tempestwatch.services.video_names import read_name, read_title, title_key
from tempestwatch.storage.database import Database

log = logging.getLogger(__name__)
ENDINGS = frozenset((".mkv", ".mp4", ".m4v", ".webm", ".avi", ".mov", ".wmv", ".ts", ".m2ts", ".mpg", ".mpeg", ".ogv", ".flv"))
FILMS = ("movie", "film")
SINGLE = (*FILMS, "ova", "ona", "special")


@dataclass
class Group:
    """The files of one season of a series, or of one film."""
    id: str
    kind: str
    title: str
    key: str
    season: int
    year: int | None
    files: dict[int, tuple[int, str]] = field(default_factory=dict)  # number -> size and path


Spots = dict[str, tuple[Group, int]]


class Videos:
    def __init__(self, db: Database, library: Library, store: Path) -> None:
        self._db = db
        self._library = library
        self._store = store
        self._scanning = threading.Lock()
        self._local: dict[str, Any] = {"folders": [], "player": None}
        try:
            found = json.loads(store.read_text(encoding="utf-8"))
            self._local = {"folders": [str(f) for f in found["folders"]], "player": found["player"] and str(found["player"])}
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError):
            log.warning("The video folders could not be read and have to be chosen again")

    # Folders and player

    def _save(self, **changes: Any) -> None:
        values = {**self._local, **changes}
        staged = self._store.with_suffix(".tmp")
        staged.write_text(json.dumps(values, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(staged, self._store)
        self._local = values

    def state(self) -> dict[str, Any]:
        player = self._local["player"]
        counts = self._db.row("SELECT count(*) AS files, count(CASE WHEN kind <> 'other' THEN 1 END) AS known FROM video_files")
        return {"folders": [{"path": folder, "there": os.path.isdir(folder)} for folder in self._local["folders"]],
                "player": player and {"path": player, "name": Path(player).stem, "there": os.path.isfile(player)},
                "scanning": self._scanning.locked(), **counts}

    def add_folder(self, folder: str) -> None:
        folder = os.path.abspath(folder)
        if not os.path.isdir(folder):
            raise AppError("This folder does not exist")
        if not any(_inside(folder, known) for known in self._local["folders"]):
            self._save(folders=[known for known in self._local["folders"] if not _inside(known, folder)] + [folder])

    def remove_folder(self, folder: str) -> None:
        """Forget a folder. Its files stay where they are."""
        rest = [known for known in self._local["folders"] if known != folder]
        self._save(folders=rest)
        with self._db.transaction():
            for row in self._db.rows("SELECT path FROM video_files"):
                if not any(_inside(row["path"], known) for known in rest):
                    self._db.run("DELETE FROM video_files WHERE path = ?", row["path"])

    def set_player(self, program: str | None) -> None:
        """Choose the program that plays, or None for the one that Windows uses."""
        if program is not None:
            program = os.path.abspath(program)
            if not program.lower().endswith(".exe") or not os.path.isfile(program):
                raise AppError("Choose a program, a file that ends with .exe")
        self._save(player=program)

    # Looking for files

    def scan(self, stop: threading.Event) -> bool:
        """Compare the folders with what is known. Returns whether something changed."""
        with self._scanning:
            return self._scan(stop)

    def _scan(self, stop: threading.Event) -> bool:
        # Files of a drive that is not connected right now stay known.
        here = [folder for folder in self._local["folders"] if os.path.isdir(folder)]
        known = {row["path"]: row["size"] for row in self._db.rows("SELECT path, size FROM video_files")}
        found: dict[str, int] = {}
        unread: list[str] = []
        for folder in here:
            for path, size in _walk(folder, unread):
                if stop.is_set():
                    return False
                found[path] = size
        gone = [path for path in known if path not in found and any(_inside(path, folder) for folder in here)
                and not any(_inside(path, folder) for folder in unread)]
        new = {path: size for path, size in found.items() if known.get(path) != size}
        if not gone and not new:
            return False
        with self._db.transaction():
            for path in gone:
                self._db.run("DELETE FROM video_files WHERE path = ?", path)
            for path, size in new.items():
                if any(_inside(path, folder) for folder in self._local["folders"]):  # not removed in the meantime
                    self._db.insert("video_files", describe(path, size), "INSERT OR REPLACE")
        log.info("Videos: %d new, %d gone", len(new), len(gone))
        return True

    # Which files belong to which title

    def _groups(self) -> dict[str, Group]:
        groups: dict[str, Group] = {}
        for row in self._db.rows("SELECT * FROM video_files WHERE kind <> 'other' ORDER BY path"):
            group = grouped(row["kind"], row["title"], row["season"], row["year"])
            group = groups.setdefault(group.id, group)
            for number in range(row["first"], min(row["last"], row["first"] + 50) + 1):
                # Of several files for the same episode, the largest is most likely the best.
                group.files[number] = max(group.files.get(number, (-1, "")), (row["size"], row["path"]))
        return groups

    def _match(self) -> dict[str, Spots]:
        """The files of every title: "3" for an episode, "2:3" with a season, and "1" for a film."""
        return self.match(self._groups())

    def match(self, groups: dict[str, Group]) -> dict[str, Spots]:
        if not groups:
            return {}
        cards = {card["id"]: card for card in self._library.cards() if card["kind"] != "manga"}
        links = {row["title_id"]: row for row in self._db.rows("SELECT * FROM video_links")}
        result: dict[str, Spots] = {}
        for ident, link in links.items():
            if ident not in cards or link["files"] not in groups:
                continue
            chosen = groups[link["files"]]
            same = [chosen]
            if cards[ident]["kind"] == "tv":  # all seasons of the show
                same = [group for group in groups.values() if (group.kind, group.key) == (chosen.kind, chosen.key)]
            for group in same:
                give(result, cards[ident], group, link["shift"])
        names = {ident: [card["name"]] for ident, card in cards.items() if ident not in links}
        for row in self._db.rows("SELECT title_id, name FROM title_names"):
            if row["title_id"] in names and row["name"] != cards[row["title_id"]]["name"]:
                names[row["title_id"]].append(row["name"])
        for card, group in _guess([cards[ident] for ident in names], names, groups.values()):
            give(result, card, group)
        return {ident: spots for ident, spots in result.items() if spots}

    def playable(self) -> dict[str, list[str]]:
        return {ident: list(spots) for ident, spots in self._match().items()}

    def details(self, title_id: str) -> dict[str, Any]:
        """Where the files of a title come from, and what else could be chosen."""
        spots = self._match().get(title_id, {})
        link = self._db.row("SELECT files, shift FROM video_links WHERE title_id = ?", title_id)
        used = {group.id for group, _ in spots.values()}
        groups = [{"id": g.id, "title": g.title, "kind": g.kind, "season": g.season, "year": g.year, "count": len(g.files),
                   "first": min(g.files), "last": max(g.files), "used": g.id in used,
                   "folder": str(Path(next(iter(g.files.values()))[1]).parent)} for g in self._groups().values()]
        return {"spots": list(spots), "chosen": link, "groups": sorted(groups, key=lambda g: (g["title"].casefold(), g["season"]))}

    def link(self, title_id: str, files: str | None, shift: int = 0) -> None:
        """Choose the files of a title by hand. None: this title has no files."""
        if self._library.card(title_id)["kind"] == "manga" or (files is not None and files not in self._groups()):
            raise AppError("These files are not there any more")
        if isinstance(shift, bool) or not isinstance(shift, int) or not 0 <= shift <= 100_000:
            raise AppError("The first episode is a number from 1")
        self._db.insert("video_links", {"title_id": title_id, "files": files or "", "shift": shift}, "INSERT OR REPLACE")

    def unlink(self, title_id: str) -> None:
        self._db.run("DELETE FROM video_links WHERE title_id = ?", title_id)

    # Playing

    def play(self, title_id: str, spot: str) -> str:
        """Open the file with the player. Returns the name of the program, or nothing for the one of Windows."""
        found = self._match().get(title_id, {}).get(spot)
        if not found:
            raise AppError("There is no file for this")
        group, number = found
        path = group.files[number][1]
        if not os.path.isfile(path):
            raise AppError("The file is not there any more, or its drive is not connected")
        player = self._local["player"]
        if player and not os.path.isfile(player):
            raise AppError(f"{Path(player).stem} is not there any more. Choose a player in the settings.")
        try:
            _open(player, path)
        except OSError as problem:
            log.warning("Playing failed: %s", problem)
            raise AppError("The video could not be opened") from None
        return Path(player).stem if player else ""


def grouped(kind: str, title: str, season: int, year: int | None) -> Group:
    """An empty group with the same id for all files of a season, or of a film."""
    key = title_key(title)
    return Group(f"{kind}|{(year or '') if kind == 'film' else season}|{key}", kind, title, key, season, year)


def describe(path: str, size: int) -> dict[str, Any]:
    name = read_name(path)
    kind = name.kind
    if kind == "episode" and name.episode != int(name.episode):
        kind = "other"  # libraries count whole episodes
    first = int(name.episode) if kind == "episode" else 1
    return {"path": path, "size": size, "kind": kind, "title": name.title, "key": title_key(name.title), "year": name.year,
            "season": name.season, "first": first, "last": name.last or first}


def give(result: dict[str, Spots], card: dict[str, Any], group: Group, shift: int = 0) -> None:
    spots = result.setdefault(card["id"], {})
    for number in sorted(group.files):
        own = number - shift
        if card["kind"] == "movie":
            spots.setdefault("1", (group, number))
        elif card["kind"] == "tv" and own >= 0:
            spots[f"{group.season}:{own}"] = (group, number)
        elif own >= 1 and (not card["units"] or own <= card["units"]):
            spots[str(own)] = (group, number)


def _near(card: dict[str, Any], year: int | None) -> bool:
    return not year or not card["year"] or abs(card["year"] - year) <= 1


def _format(card: dict[str, Any]) -> str:
    return (card["format"] or "").lower()


def _guess(cards: list[dict[str, Any]], names: dict[str, list[str]], groups: Iterable[Group]) -> Iterator[tuple[dict[str, Any], Group]]:
    """Find the title of each group. Only titles that are the same count as a match."""
    plain: dict[str, list[tuple[int, dict[str, Any]]]] = {}  # key -> shows and films, main names before others
    read: dict[tuple[str, int], list[tuple[int, int, dict[str, Any]]]] = {}  # key and season -> seasons of anime and their part
    firsts: dict[str, set[str]] = {}  # a name of a first season -> all its names
    for card in cards:
        own = [read_title(name) for name in names[card["id"]]]
        if card["kind"] != "anime" or _format(card) in SINGLE or card["units"] == 1:
            for rank, (name, title) in enumerate(zip(names[card["id"]], own)):
                keys = {title_key(name)}
                if title.year and title.part == 1 and title.readings[-1][1] == 1:  # "Show (2010)"
                    keys.add(title.readings[-1][0])
                for key in keys:
                    plain.setdefault(key, []).append((min(rank, 1), card))
        if card["kind"] == "anime" and _format(card) not in FILMS:
            part = max(title.part for title in own)
            for rank, title in enumerate(own):
                for reading in title.readings:
                    read.setdefault(reading, []).append((min(rank, 1), part, card))
            if all(title.readings[-1][1] == 1 for title in own) and part == 1:
                keys = {key for title in own for key, _ in title.readings}
                for key in keys:
                    firsts.setdefault(key, set()).update(keys)

    for group in groups:
        if group.kind == "film":
            for kind in ("movie", "anime"):
                fits = [(rank, abs(card["year"] - group.year) if card["year"] and group.year else 0, card["id"], card)
                        for rank, card in plain.get(group.key, []) if card["kind"] == kind and _near(card, group.year)]
                if fits:
                    yield min(fits, key=lambda fit: fit[:3])[3], group
            continue
        title = read_title(group.title)
        keys = [group.key] + ([title.readings[-1][0]] if title.year and len(title.readings) > 1 else [])
        shows = [(rank, card["id"], card) for key in keys for rank, card in plain.get(key, [])
                 if card["kind"] == "tv" and _near(card, title.year)]
        if shows:
            yield min(shows, key=lambda fit: fit[:2])[2], group
        wanted = [(group.key, group.season)]
        for key, season in title.readings[1:]:
            if season == 1 or group.season == 1:
                wanted.append((key, group.season if season == 1 else season))
        if group.season > 1:  # later seasons can be listed under another name of the first
            wanted += [(key, group.season) for key in sorted(firsts.get(group.key, ()))]
        seasons = [(at, rank, _format(card) != "tv", card["id"], card) for at, reading in enumerate(wanted)
                   for rank, part, card in read.get(reading, []) if part == title.part and _near(card, title.year)]
        if seasons:
            yield min(seasons, key=lambda fit: fit[:4])[4], group


def _open(player: str | None, path: str) -> None:
    if not player:
        os.startfile(path)
        return
    frozen = getattr(sys, "frozen", False)
    if frozen:  # otherwise the player would look for its libraries in our folder
        ctypes.windll.kernel32.SetDllDirectoryW(None)
    try:
        subprocess.Popen([player, path], cwd=os.path.dirname(player), close_fds=True,
                         creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    finally:
        if frozen:
            ctypes.windll.kernel32.SetDllDirectoryW(sys._MEIPASS)


def _inside(path: str, folder: str) -> bool:
    path, folder = os.path.normcase(path), os.path.normcase(folder)
    return path == folder or path.startswith(folder.rstrip("\\") + "\\")


def _walk(folder: str, unread: list[str]) -> Iterator[tuple[str, int]]:
    """All videos below a folder. Folders that could not be read are added to `unread`."""
    try:
        with os.scandir(folder) as entries:
            items = list(entries)
    except OSError:
        unread.append(folder)
        return
    for item in items:
        if item.name.startswith((".", "$")):
            continue
        try:
            if item.is_symlink() or item.is_junction():
                continue
            if item.is_dir():
                yield from _walk(item.path, unread)
            elif os.path.splitext(item.name)[1].lower() in ENDINGS:
                yield item.path, item.stat().st_size
        except OSError:
            unread.append(item.path)
