"""Everything that needs the services: search, Discover, adding titles and keeping them up to date."""

from __future__ import annotations

import json
import logging
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from collections.abc import Iterator
from typing import Any

from tempesttrack.core.errors import AppError, OfflineError, RateLimited
from tempesttrack.core.models import KINDS, Credits, Meta, check_kind, check_text, today
from tempesttrack.providers.base import Provider
from tempesttrack.providers.kitsu import Kitsu
from tempesttrack.services.library import Library
from tempesttrack.services.settings import Settings
from tempesttrack.storage.database import Database

log = logging.getLogger(__name__)
HOUR = 3600
KEEP = 30 * 24 * HOUR
TMDB_DAYS = 150  # TMDB allows keeping its data for six months
RELATED_DAYS = 30  # a finished title can still get a sequel


def ago(days: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")


class Metadata:
    def __init__(self, db: Database, settings: Settings, library: Library, providers: list[Provider]) -> None:
        self._db = db
        self._settings = settings
        self._library = library
        self.providers = {provider.id: provider for provider in providers}

    # Choosing a service

    def provider(self, kind: str) -> Provider:
        chosen = self._settings.get("anime_provider") if kind in ("anime", "manga") else None
        if chosen and self.providers[chosen].ready():
            return self.providers[chosen]
        return next(p for p in self.providers.values() if kind in p.kinds)

    def _online(self) -> None:
        if not self._settings.get("online"):
            raise AppError("Connections to metadata services are switched off in the settings")

    def _named(self, name: str, kind: str) -> Provider:
        provider = self.providers.get(name)
        if not provider or kind not in provider.kinds:
            raise AppError("Unknown service")
        if not provider.ready():
            raise AppError(f"{provider.name} is not connected")
        return provider

    # A short memory for answers, also used without internet

    def _remembered(self, key: str, age: float, load: Any) -> tuple[list[Meta], float]:
        row = self._db.row("SELECT body, at FROM cache WHERE key = ?", key)
        if not row or time.time() - row["at"] > age:
            try:
                found = load()
            except (OfflineError, RateLimited):
                if not row:
                    raise
            else:
                at = time.time()
                body = json.dumps([meta.plain() for meta in found], ensure_ascii=False)
                self._db.run("INSERT OR REPLACE INTO cache VALUES (?, ?, ?)", key, body, at)
                return found, at
        return [Meta.load(item) for item in json.loads(row["body"])], row["at"]

    def clean_cache(self, everything: bool = False) -> None:
        self._db.run("DELETE FROM cache WHERE at < ?", time.time() + 1 if everything else time.time() - KEEP)

    def cache_size(self) -> int:
        return self._db.value("SELECT coalesce(sum(length(body)), 0) FROM cache")

    def _found(self, metas: list[Meta]) -> list[dict[str, Any]]:
        """What the page needs of search results, with a mark for titles of the library."""
        result = []
        for meta in metas:
            title_id = self._library.find(meta)
            if title_id and self._db.value("SELECT deleted_at FROM entries WHERE title_id = ?", title_id):
                title_id = None
            row = meta.plain()
            del row["episodes"], row["relations"], row["ids"]
            result.append({**row, "title_id": title_id})
        return result

    # Search and Discover

    def search(self, text: str, kinds: list[str]) -> dict[str, Any]:
        self._online()
        text = check_text(text, "Search", 200, required=True)
        kinds = [check_kind(kind) for kind in kinds]
        problems: dict[str, str] = {}

        def one(kind: str) -> list[Meta]:
            provider = self.provider(kind)
            try:
                return self._remembered(f"search:{provider.id}:{kind}:{text.casefold()}", HOUR,
                                        lambda: provider.search(kind, text))[0]
            except AppError as problem:
                problems[kind] = str(problem)
                return []

        with ThreadPoolExecutor(4) as pool:
            found = dict(zip(kinds, pool.map(one, kinds)))
        return {"results": {kind: self._found(metas) for kind, metas in found.items()}, "problems": problems}

    def shelves(self, kind: str) -> dict[str, Any]:
        provider = self.provider(check_kind(kind))
        return {"provider": provider.name, "credit": provider.credit, "website": provider.website, "ready": provider.ready(),
                "sections": [{"id": s.id, "name": s.name} for s in provider.sections], "genres": list(provider.genres)}

    def discover(self, kind: str, section: str, genre: str | None = None, year: int | None = None) -> dict[str, Any]:
        self._online()
        provider = self.provider(check_kind(kind))
        if section not in {s.id for s in provider.sections}:
            raise AppError("Unknown section")
        key = f"discover:{provider.id}:{kind}:{section}:{genre or ''}:{year or ''}:{self._settings.get('country') if kind == 'tv' else ''}"
        metas, at = self._remembered(key, 6 * HOUR, lambda: provider.discover(kind, section, genre, year))
        return {"results": self._found(metas), "at": at}

    def preview(self, provider: str, kind: str, external_id: str) -> dict[str, Any]:
        """The details of a title that is not in the library."""
        self._online()
        meta = self._details(provider, kind, external_id)
        return self._found([meta])[0] | {"episode_count": len(meta.episodes),
                                         "relations": [vars(relation) for relation in meta.relations]}

    def _details(self, provider: str, kind: str, external_id: str) -> Meta:
        if not str(external_id).isdigit():
            raise AppError("Unknown title")
        service = self._named(provider, check_kind(kind))
        return self._remembered(f"details:{provider}:{kind}:{external_id}", HOUR,
                                lambda: [service.details(kind, external_id)])[0][0]

    def recommendations(self) -> list[dict[str, Any]]:
        """Based on the genres and ratings of the user. Titles of the library are left out."""
        self._online()
        cards = self._library.cards()
        found: list[dict[str, Any]] = []
        for kind in self._settings.get("kinds"):
            liked = [c for c in cards if c["kind"] == kind and (c["favorite"] or (c["rating"] or 0) >= 75
                     or c["status"] in ("current", "completed") and not c["rating"])]
            provider = self.provider(kind)
            if not liked or not provider.ready() or kind == "tv":
                continue  # TVmaze knows no popular shows of the past
            counts = Counter(genre for card in liked for genre in card["genres"] if genre in provider.genres)
            for genre, _ in counts.most_common(2):
                try:
                    rows = self.discover(kind, "top" if kind == "movie" else "popular", genre)["results"]
                except AppError as problem:
                    log.info("No recommendations: %s", problem)
                    break
                found += [{**row, "because": genre} for row in rows if not row["title_id"]][:6]
        seen: set[tuple[str, str]] = set()
        unique = [row for row in found if (spot := (row["kind"], row["external_id"])) not in seen and not seen.add(spot)]
        return sorted(unique, key=lambda row: -(row["site_score"] or 0))[:12]

    # The library

    def add(self, provider: str, kind: str, external_id: str, status: str | None = None) -> tuple[str, bool]:
        self._online()
        return self._library.add(self._details(provider, kind, external_id), status)

    def connect(self, title_id: str, provider: str, kind: str, external_id: str) -> None:
        self._online()
        self._library.merge_meta(title_id, self._details(provider, kind, external_id))

    def _source(self, title_id: str) -> tuple[Provider, str, str] | None:
        """The service to ask about a title: the one it came from, or another that knows it."""
        return next(self._sources(title_id), None)

    def _sources(self, title_id: str) -> Iterator[tuple[Provider, str, str]]:
        title = self._db.row("SELECT kind, source FROM titles WHERE id = ?", title_id)
        ids = {row["provider"]: row["external_id"] for row in self._db.rows(
            "SELECT provider, external_id FROM external_ids WHERE title_id = ?", title_id)}
        order = dict.fromkeys([title["source"], self.provider(title["kind"]).id, *self.providers])
        for name in order:
            provider = self.providers.get(name)
            if provider and name in ids and title["kind"] in provider.kinds and provider.ready():
                yield provider, title["kind"], ids[name]

    def credits(self, title_id: str | None = None, provider: str | None = None, kind: str | None = None,
                external_id: str | None = None) -> dict[str, Any] | None:
        """Cast and staff of a title of the library, or of one from a service. None if no service knows them.

        Services do not know the people of every title, so the next one that knows the title is asked then."""
        if not title_id:
            if not str(external_id).isdigit():
                raise AppError("Unknown title")
            return self._credits(self._named(provider or "", check_kind(kind)), check_kind(kind), str(external_id))
        for service, kind, external_id in self._sources(title_id):
            found = self._credits(service, kind, external_id)
            if found and (found["cast"] or found["staff"]):
                return found
        return None

    def _credits(self, service: Provider, kind: str, external_id: str) -> dict[str, Any] | None:
        key = f"credits:{service.id}:{kind}:{external_id}"
        row = self._db.row("SELECT body, at FROM cache WHERE key = ?", key)
        # People change seldom. The cache is kept for 30 days, so they are asked again after a week.
        if (not row or time.time() - row["at"] > 7 * 24 * HOUR) and self._settings.get("online"):
            try:
                found = service.credits(kind, external_id)
            except (OfflineError, RateLimited):
                if not row:
                    raise
            else:
                self._db.run("INSERT OR REPLACE INTO cache VALUES (?, ?, ?)", key, json.dumps(found.plain(), ensure_ascii=False), time.time())
                return {**found.plain(), "service": service.name}
        if not row:
            return None
        return {**Credits.load(json.loads(row["body"])).plain(), "service": service.name}

    def refresh(self, title_id: str) -> None:
        self._online()
        source = self._source(title_id)
        meta = source[0].details(source[1], source[2]) if source else self._by_mapping(title_id)
        if not meta:
            raise AppError("No service knows this title. Use “Find metadata” to connect it.")
        self._library.save_meta(meta, title_id)

    def _by_mapping(self, title_id: str) -> Meta | None:
        """Titles from a list of MyAnimeList have only its id. Kitsu knows what it stands for."""
        kitsu = self.providers.get("kitsu")
        row = self._db.row("SELECT kind, external_id FROM external_ids WHERE title_id = ? AND provider = 'mal'", title_id)
        return kitsu.find_mapped(row["kind"], "myanimelist", row["external_id"]) if row and isinstance(kitsu, Kitsu) else None

    def refresh_due(self, stop: threading.Event) -> int:
        """Fill in imported titles, and update the ones that can still change."""
        every = {"daily": 1, "weekly": 7, "never": None}[self._settings.get("refresh")]
        if not self._settings.get("online"):
            return 0

        due = self._db.rows(
            """SELECT t.id FROM titles t JOIN entries e ON e.title_id = t.id
               WHERE e.deleted_at IS NULL AND t.source <> 'manual' AND (
                   t.fetched_at IS NULL OR (t.source = 'tmdb' AND t.fetched_at < ?)
                   OR (? AND t.fetched_at < ? AND e.status IN ('current', 'planned')
                       AND (t.release_status IS NULL OR t.release_status NOT IN ('finished', 'canceled')
                            OR t.next_at < ?)))
               ORDER BY t.fetched_at IS NOT NULL, e.status <> 'current', t.fetched_at""",
            ago(TMDB_DAYS), int(every is not None), ago(every or 1), today())
        done = 0
        for row in due:
            if stop.is_set():
                break
            try:
                self.refresh(row["id"])
                done += 1
            except (OfflineError, RateLimited):
                break  # later
            except AppError as problem:
                log.info("No update for %s: %s", row["id"], problem)
                # Asked, without result: not again before the next turn.
                self._db.run("UPDATE titles SET fetched_at = ? WHERE id = ?", ago(0), row["id"])
            except Exception:
                log.exception("Update of %s failed", row["id"])
                self._db.run("UPDATE titles SET fetched_at = ? WHERE id = ?", ago(0), row["id"])
        return done

    def relate_due(self, stop: threading.Event) -> int:
        """Fill in related titles. Lists of an account come without them, and finished titles are not refreshed."""
        if not self._settings.get("online"):
            return 0
        due = self._db.rows(
            """SELECT t.id FROM titles t JOIN entries e ON e.title_id = t.id LEFT JOIN relations_checked c ON c.title_id = t.id
               WHERE e.deleted_at IS NULL AND t.source <> 'manual' AND t.fetched_at IS NOT NULL
                   AND (c.at IS NULL OR (? AND c.at < ?))
               ORDER BY c.at IS NOT NULL, e.status <> 'current', c.at""",
            int(self._settings.get("refresh") != "never"), ago(RELATED_DAYS))
        groups: dict[tuple[str, str], list[tuple[str, str]]] = {}
        for row in due:
            source = self._source(row["id"])
            if source and source[0].related_at_once:
                groups.setdefault((source[0].id, source[1]), []).append((row["id"], source[2]))
        done = 0
        for (name, kind), titles in groups.items():
            provider = self.providers[name]
            for start in range(0, len(titles), provider.related_at_once):
                if stop.is_set():
                    return done
                part = titles[start:start + provider.related_at_once]
                try:
                    found = provider.related(kind, [external_id for _, external_id in part])
                except (OfflineError, RateLimited):
                    break  # later
                except AppError as problem:
                    log.info("No related titles from %s: %s", provider.name, problem)
                    continue
                for title_id, external_id in part:
                    if self._db.value("SELECT 1 FROM titles WHERE id = ?", title_id):  # not deleted meanwhile
                        self._library.save_relations(title_id, found.get(external_id, []))
                        done += 1
        return done

    def waiting(self) -> int:
        return self._db.value("SELECT count(*) FROM titles t JOIN entries e ON e.title_id = t.id "
                              "WHERE e.deleted_at IS NULL AND t.fetched_at IS NULL AND t.source <> 'manual'")

    def overview(self) -> list[dict[str, Any]]:
        return [{"id": p.id, "name": p.name, "kinds": [k for k in KINDS if k in p.kinds], "website": p.website, "credit": p.credit,
                 "ready": p.ready(), "key_name": p.key_name,
                 "titles": self._db.value("SELECT count(DISTINCT i.title_id) FROM external_ids i JOIN entries e USING (title_id) "
                                          "WHERE i.provider = ? AND e.deleted_at IS NULL", p.id)}
                for p in self.providers.values()]
