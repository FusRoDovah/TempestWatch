"""What TempestPlayer and TempestTrack tell each other, through files in one folder.

TempestPlayer creates the folder "TempestPlayer" in our data folder when the user switches the sync on there.

- notes/*.json, written by TempestPlayer: videos that were watched. Deleted here once they are in the library.
- library.json, written by TempestPlayer: the videos that it knows. Gone while the sync is switched off there.
- watched.json, written here: which of those count as watched in the library.

Neither program needs the other to run. The names of the videos decide what they are. What belongs to no title waits
until the user has answered. Nothing is added to the library without that.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from collections.abc import Callable
from threading import Event
from typing import Any

from tempesttrack.core.errors import AppError
from tempesttrack.core.models import check_moment, now
from tempesttrack.services.library import Library
from tempesttrack.services.video_names import title_key
from tempesttrack.services.videos import Group, Spots, Videos, describe, give, grouped
from tempesttrack.storage.database import Database

log = logging.getLogger(__name__)
FORMAT = 1
LARGEST = 64 * 1024 * 1024
Seen = tuple[str, str, int]  # kind, key and season


class Player:
    def __init__(self, db: Database, library: Library, videos: Videos, folder: Path) -> None:
        self._db = db
        self._library = library
        self._videos = videos
        self._folder = folder
        self._read: dict[str, dict[str, Any]] = {}  # what the names of files say
        self._told: tuple[Any, ...] | None = None
        self._looked: set[Seen] = set()  # looked up online already in this run

    def state(self) -> dict[str, Any]:
        return {"connected": self._library_file.is_file(),
                "ignored": self._db.value("SELECT count(*) FROM player_links WHERE title_id IS NULL")}

    @property
    def _library_file(self) -> Path:
        return self._folder / "library.json"

    # From TempestPlayer

    def take_notes(self) -> bool:
        """Read the notes. Returns whether something for the user to see changed."""
        try:
            notes = sorted((self._folder / "notes").glob("*.json"))
        except OSError:
            return False
        changed = False
        for note in notes:
            try:
                content = _load(note)
            except OSError:
                continue  # in use: next time
            except ValueError as problem:
                log.warning("A note of TempestPlayer is damaged: %s", problem)
                content = {}
            videos = content.get("videos")
            at = _moment(content.get("at"))
            for video in videos if isinstance(videos, list) else []:
                changed |= self._take(video, at)
            try:
                note.unlink()
            except OSError:
                log.warning("A note of TempestPlayer could not be deleted")
        return changed

    def _take(self, video: Any, at: str | None) -> bool:
        seen = _understand(video)
        if not seen:
            return False
        changed = False
        for number in seen["numbers"]:
            changed |= self._apply({**seen, "number": number, "at": at}) or False
        return changed

    def _apply(self, row: dict[str, Any], keep: bool = True) -> bool | None:
        """Put one episode or film into the library, or let it wait. Returns whether something changed,
        and None if it has to wait."""
        group = grouped(row["kind"], row["title"], row["season"], row["year"])
        group.files[row["number"]] = (0, "")
        found = self._match({group.id: group})
        if found is None:
            return False  # the user does not want it
        if not found and row["kind"] == "episode" and row["number"] == 1 and row["season"] == 1:
            # Websites list a film as episode 1.
            film = grouped("film", row["title"], 1, row["year"])
            film.files[1] = (0, "")
            found = self._match({film.id: film}) or {}
        changed, known = False, False
        for title_id, spots in found.items():
            for spot in spots:
                season, number = map(int, spot.split(":")) if ":" in spot else (1, int(spot))
                result = self._library.watched_elsewhere(title_id, season, number, bool(row["finished"]), row["at"])
                known |= result is not None
                changed |= bool(result)
        if known:
            return changed
        if keep:
            self._db.insert("player_waiting", {key: row[key] for key in (
                "kind", "title", "key", "year", "season", "number", "finished", "at")}, "INSERT OR REPLACE")
            return True
        return None

    # Which title

    def _match(self, groups: dict[str, Group]) -> dict[str, Spots] | None:
        """Like the files of a title, but with the answers of the user, and without guessing between films of the
        same name. None: the only group is one that the user does not want."""
        cards = {card["id"]: card for card in self._library.cards() if card["kind"] != "manga"}
        links = self._db.rows("SELECT * FROM player_links")
        exact = {(link["kind"], link["key"], link["season"]): link for link in links}
        # An answer for one season of a show holds for all of them.
        shows = {(link["kind"], link["key"]): link for link in links if cards.get(link["title_id"], {}).get("kind") == "tv"}
        result: dict[str, Spots] = {}
        rest: dict[str, Group] = {}
        unwanted = 0
        for ident, group in groups.items():
            link = exact.get((group.kind, group.key, group.season)) or shows.get((group.kind, group.key))
            if link and link["title_id"] is None:
                unwanted += 1
            elif link and link["title_id"] in cards:
                give(result, cards[link["title_id"]], group, link["shift"])
            elif not self._unclear(group, cards):
                rest[ident] = group
        if unwanted and unwanted == len(groups):
            return None
        for title_id, spots in self._videos.match(rest).items():
            result.setdefault(title_id, {}).update(spots)
        return {title_id: spots for title_id, spots in result.items() if spots}

    @staticmethod
    def _unclear(group: Group, cards: dict[str, dict[str, Any]]) -> bool:
        if group.kind != "film" or group.year:
            return False
        return sum(card["kind"] == "movie" and group.key in {title_key(name) for name in (card["name"], *card["names"])}
                   for card in cards.values()) > 1

    # Waiting for the user

    def waiting(self) -> list[dict[str, Any]]:
        """Every show season and film that belongs to no title yet, the latest first."""
        return self._db.rows(
            """SELECT kind, key, season, title, max(year) AS year, count(*) AS count, min(number) AS first,
                      max(number) AS last, max(at) AS at
               FROM player_waiting GROUP BY kind, key, season ORDER BY max(at) IS NULL, max(at) DESC, title""")

    def choose(self, seen: Seen, title_id: str | None, shift: int = 0) -> int:
        """The user says which title this is. None: it is not for the library. Returns how many episodes still wait."""
        rows = self._waiting(seen)
        if not rows:
            raise AppError("This was already answered")
        if isinstance(shift, bool) or not isinstance(shift, int) or not 0 <= shift <= 100_000:
            raise AppError("The first episode is a number from 1")
        if title_id is not None and self._library.card(title_id)["kind"] == "manga":
            raise AppError("This is not something to watch")
        link = dict(zip(("kind", "key", "season"), seen)) | {"title_id": title_id, "shift": shift}
        with self._db.transaction():
            self._db.insert("player_links", link, "INSERT OR REPLACE")
            return self._again(rows)

    # Adding what is not in the library yet

    def adopt(self, search: Callable[[str, list[str]], dict[str, Any]],
              add: Callable[[str, str, str, str | None], tuple[str, bool]], stop: Event) -> bool:
        """Shows and films that belong to no title yet: add them when exactly one title of that name is found.
        Everything unclear keeps waiting for the user. Returns whether something changed."""
        changed = False
        for group in self.waiting():
            seen: Seen = (group["kind"], group["key"], group["season"])
            if stop.is_set():
                break
            if seen in self._looked:
                continue
            self._looked.add(seen)
            try:
                found = _fitting(group, search(group["title"], _kinds(group))["results"])
                if not found:
                    continue
                # A film only knows planned and completed; what was played then counts as watched.
                status = "planned" if found["kind"] == "movie" else "current"
                title_id = found.get("title_id") or add(found["provider"], found["kind"], found["external_id"], status)[0]
                self.choose(seen, title_id)
            except AppError as problem:
                log.info("%s could not be added: %s", group["title"], problem)
                continue
            log.info("Added %s, played in TempestPlayer", group["title"])
            changed = True
        return changed

    def _waiting(self, seen: Seen | None = None) -> list[dict[str, Any]]:
        where = "WHERE kind = ? AND key = ? AND season = ?" if seen else ""
        return self._db.rows(f"SELECT * FROM player_waiting {where} ORDER BY kind, key, season, number", *(seen or ()))

    def _again(self, rows: list[dict[str, Any]]) -> int:
        left = 0
        for row in rows:
            if self._apply(row, keep=False) is None:
                left += 1
            else:
                self._db.run("DELETE FROM player_waiting WHERE kind = ? AND key = ? AND season = ? AND number = ?",
                             row["kind"], row["key"], row["season"], row["number"])
        return left

    def try_again(self) -> bool:
        """The library changed, so some of it can belong to a title now."""
        rows = self._waiting()
        return bool(rows) and self._again(rows) < len(rows)

    def ask_again(self) -> None:
        """Forget what the user did not want."""
        self._db.run("DELETE FROM player_links WHERE title_id IS NULL")

    # To TempestPlayer

    def changed_there(self) -> bool:
        return self._stamp() != self._told

    def _stamp(self) -> tuple[Any, ...]:
        try:
            found = self._library_file.stat()
            return found.st_mtime_ns, found.st_size
        except OSError:
            return ()

    def tell(self) -> None:
        """Say which of the videos of TempestPlayer count as watched."""
        stamp = self._stamp()
        if not stamp:
            self._told = stamp
            return
        try:
            paths = _load(self._library_file).get("videos")
        except OSError:
            return  # in use: next time
        except ValueError:
            paths = None
        paths = [path for path in paths if isinstance(path, str)] if isinstance(paths, list) else []
        content = json.dumps({"format": FORMAT, "videos": self._watched(paths)}, ensure_ascii=False, indent=1)
        target = self._folder / "watched.json"
        try:
            if not target.is_file() or target.read_text(encoding="utf-8") != content:
                staged = target.with_suffix(".tmp")
                staged.write_text(content, encoding="utf-8", newline="")
                os.replace(staged, target)
            self._told = stamp
        except OSError as problem:
            log.warning("TempestPlayer could not be told: %s", problem)

    def _watched(self, paths: list[str]) -> list[str]:
        self._read = {path: self._read.get(path) or describe(path, 0) for path in paths}
        groups: dict[str, Group] = {}
        files: dict[tuple[str, int], dict[str, set[int]]] = {}  # group and number -> paths and all their numbers
        for path, row in self._read.items():
            if row["kind"] == "other":
                continue
            group = grouped(row["kind"], row["title"], row["season"], row["year"])
            group = groups.setdefault(group.id, group)
            numbers = set(range(row["first"], min(row["last"], row["first"] + 50) + 1))
            for number in numbers:
                group.files[number] = (0, path)
                files.setdefault((group.id, number), {})[path] = numbers
        seen = self._library.watched_spots()
        cards = {card["id"]: card for card in self._library.cards()}
        done: dict[str, set[int]] = {}
        for title_id, spots in (self._match(groups) or {}).items():
            card = cards[title_id]
            for spot, (group, number) in spots.items():
                season, own = map(int, spot.split(":")) if ":" in spot else (1, int(spot))
                watched = (season, own) in seen.get(title_id, ()) if card["listed"] else season == 1 and 1 <= own <= card["progress"]
                if card["kind"] == "movie":
                    watched = card["progress"] > 0
                if watched:
                    for path in files[group.id, number]:
                        done.setdefault(path, set()).add(number)
        # A file with several episodes is watched when all of them are.
        return sorted(path for path, numbers in done.items()
                      if numbers >= set(range(self._read[path]["first"], min(self._read[path]["last"], self._read[path]["first"] + 50) + 1)))


def _kinds(group: dict[str, Any]) -> list[str]:
    """Where to look. A later season of an anime is a title of its own there, so only shows hold them."""
    if group["kind"] == "film":
        return ["movie"]
    return ["anime", "tv"] if group["season"] <= 1 else ["tv"]


def _fitting(group: dict[str, Any], results: dict[str, list[dict[str, Any]]]) -> dict[str, Any] | None:
    """The one search result that has exactly this name (and year, if the file says one), or None."""
    def same(result: dict[str, Any]) -> bool:
        names = {title_key(name) for name in (result["name"], *result.get("names", [])) if name}
        return group["key"] in names and (not group["year"] or result.get("year") == group["year"])

    fits = {kind: [result for result in found if same(result)] for kind, found in results.items()}
    if any(len(found) > 1 for found in fits.values()):
        return None
    single = [found[0] for found in fits.values() if found]
    if len(single) == 1:
        return single[0]
    anime = fits.get("anime", [])
    shows = fits.get("tv", [])
    # Lists of shows often have the anime too: the same year means the same thing, and the anime fits better.
    if len(single) == 2 and anime and shows and anime[0].get("year") and anime[0].get("year") == shows[0].get("year"):
        return anime[0]
    return None


def _load(file: Path) -> dict[str, Any]:
    if file.stat().st_size > LARGEST:
        raise ValueError("too large")
    content = json.loads(file.read_text(encoding="utf-8"))
    if not isinstance(content, dict) or content.get("format") != FORMAT:
        raise ValueError("unknown format")
    return content


def _moment(value: Any) -> str | None:
    """When it was. Nothing if nobody knows, and never in the future."""
    try:
        found = check_moment(value, "Time") if value else None
    except AppError:
        return None
    return min(found, now()) if found else None


def _understand(video: Any) -> dict[str, Any] | None:
    """A file says by its name what it is, a stream with words."""
    if not isinstance(video, dict):
        return None
    finished = int(video.get("finished") is True)
    if path := video.get("path"):
        row = describe(path, 0) if isinstance(path, str) else {"kind": "other"}
        if row["kind"] == "other":
            return None
        numbers = range(row["first"], min(row["last"], row["first"] + 50) + 1)
        return {**{key: row[key] for key in ("kind", "title", "key", "year", "season")}, "numbers": list(numbers), "finished": finished}
    title, season, number = video.get("title"), video.get("season"), video.get("number")
    film = video.get("kind") == "film"
    if not isinstance(title, str) or not title.strip() or len(title) > 500:
        return None
    if not film and (not _whole(number) or not 1 <= number < 100_000):
        return None
    title = " ".join(title.split())
    return {"kind": "film" if film else "episode", "title": title, "key": title_key(title), "year": None,
            "season": season if not film and _whole(season) and 0 <= season < 1000 else 1,
            "numbers": [1 if film else number], "finished": finished}


def _whole(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)
