"""TVmaze: TV shows with all episodes, without an account. https://www.tvmaze.com/api

The data is licensed under CC BY-SA 4.0, which asks for a link to TVmaze.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

from tempesttrack.core.models import Credits, Episode, Meta, Role, Voice, genre
from tempesttrack.providers.base import Provider, Section, plain_text, staff, whole, year_of
from tempesttrack.providers.http import Client

ROOT = "https://api.tvmaze.com"
_STATUS = {"Running": "ongoing", "Ended": "finished", "To Be Determined": "hiatus", "In Development": "upcoming"}


class TVmaze(Provider):
    id = "tvmaze"
    name = "TVmaze"
    kinds = ("tv",)
    website = "https://www.tvmaze.com"
    credit = "TV data from TVmaze, licensed under CC BY-SA 4.0"
    sections = (Section("today", "Airing Today"), Section("premieres", "New This Week"), Section("soon", "Coming Days"))
    genres = ("Action", "Adventure", "Anime", "Children", "Comedy", "Crime", "Drama", "Espionage", "Family", "Fantasy",
              "History", "Horror", "Legal", "Medical", "Music", "Mystery", "Romance", "Sci-Fi", "Sports", "Supernatural",
              "Thriller", "War", "Western")

    def __init__(self, country: Callable[[], str]) -> None:
        self._client = Client(self.name, 0.5)
        self._country = country

    def _get(self, path: str, **params: Any) -> Any:
        return self._client.json(f"{ROOT}/{path}", params=params)

    def search(self, kind: str, text: str) -> list[Meta]:
        return [self._meta(row["show"]) for row in self._get("search/shows", q=text)]

    def details(self, kind: str, external_id: str) -> Meta:
        row = self._get(f"shows/{int(external_id)}", **{"embed[]": ["episodes", "akas"]})
        meta = self._meta(row)
        more = row.get("_embedded", {})
        meta.names = sorted({aka["name"] for aka in more.get("akas", [])} - {meta.name})
        meta.episodes = [Episode(e["season"], e["number"], e.get("name") or "", e.get("airdate") or None, whole(e.get("runtime")))
                         for e in more.get("episodes", []) if e.get("number")]
        today = date.today().isoformat()
        following = next((e for e in more.get("episodes", []) if (e.get("airdate") or "") >= today and e.get("number")), None)
        if following:
            stamp = (following.get("airstamp") or "")[:19]
            meta.next_season, meta.next_unit = following["season"], following["number"]
            # Without a time of day the stamp is only a guess of noon.
            meta.next_at = f"{stamp}Z" if stamp and following.get("airtime") else following["airdate"]
        return meta

    def credits(self, kind: str, external_id: str) -> Credits:
        cast = self._get(f"shows/{int(external_id)}/cast")
        crew = self._get(f"shows/{int(external_id)}/crew")
        found = Credits()
        for row in cast[:40]:
            person, character = row.get("person") or {}, row.get("character") or {}
            actor = Voice(person.get("name") or "", "Voice" if row.get("voice") else "", _image(person))
            known = next((role for role in found.cast if role.name == character.get("name")), None)
            if known:  # one character, played by several people
                known.actors.append(actor)
            elif character.get("name") and actor.name:
                found.cast.append(Role(character["name"], len(found.cast) < 6, _image(character), [actor]))
        found.staff = staff([((row.get("person") or {}).get("name") or "", row.get("type") or "", _image(row.get("person") or {})) for row in crew])
        return found

    def discover(self, kind: str, section: str, genre: str | None = None, year: int | None = None) -> list[Meta]:
        days = {"today": [0], "premieres": [0, -1, -2, -3, -4, -5, -6], "soon": [1, 2, 3]}[section]
        shows: dict[int, dict[str, Any]] = {}
        for offset in days:
            day = (date.today() + timedelta(days=offset)).isoformat()
            rows = self._get("schedule/web", date=day, country=self._country()) + self._get("schedule/web", date=day, country="")
            rows += self._get("schedule", date=day, country=self._country())
            for row in rows:
                show = row.get("show") or row.get("_embedded", {}).get("show")
                if show and (section != "premieres" or row.get("number") == 1):
                    shows[show["id"]] = show
        found = [self._meta(show) for show in sorted(shows.values(), key=lambda s: -(s.get("weight") or 0))]
        return [meta for meta in found if meta.cover_url and (not genre or genre in meta.genres)
                and (not year or meta.year == year)][:24]

    def _meta(self, row: dict[str, Any]) -> Meta:
        image = row.get("image") or {}
        station = row.get("network") or row.get("webChannel") or {}
        kinds = [genre(name) for name in row.get("genres") or []]
        return Meta(
            kind="tv", provider=self.id, external_id=str(row["id"]), name=row["name"],
            description=plain_text(row.get("summary")), genres=sorted(set(kinds)), year=year_of(row.get("premiered")),
            start_date=row.get("premiered"), end_date=row.get("ended"), release_status=_STATUS.get(row.get("status") or ""),
            format=row.get("type"), country=(station.get("country") or {}).get("code"),
            runtime=whole(row.get("averageRuntime") or row.get("runtime")), studio=station.get("name"),
            site_score=whole(((row.get("rating") or {}).get("average") or 0) * 10),
            cover_url=(image.get("original") or image.get("medium") or "").replace("http://", "https://") or None, page_url=row.get("url"),
            ids={"imdb": row["externals"]["imdb"]} if (row.get("externals") or {}).get("imdb") else {})


def _image(row: dict[str, Any]) -> str | None:
    image = row.get("image") or {}
    return (image.get("medium") or image.get("original") or "").replace("http://", "https://") or None
