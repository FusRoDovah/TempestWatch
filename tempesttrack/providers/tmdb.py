"""TMDB: movies. Every user brings a free key of their own. https://developer.themoviedb.org

TMDB asks for the notice below and does not allow keeping its data for more than six months, so
movies are refreshed before that, see services/metadata.py.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from tempesttrack.core.errors import AppError
from tempesttrack.core.models import Credits, Meta, Relation, Role, Voice, genre
from tempesttrack.providers.base import Provider, Section, staff, whole, year_of
from tempesttrack.providers.http import Client, ServiceError

ROOT = "https://api.themoviedb.org/3"
IMAGES = "https://image.tmdb.org/t/p"
_STATUS = {"Released": "finished", "Canceled": "canceled", "Rumored": "upcoming", "Planned": "upcoming",
           "In Production": "upcoming", "Post Production": "upcoming"}
_GENRES = {28: "Action", 12: "Adventure", 16: "Animation", 35: "Comedy", 80: "Crime", 99: "Documentary", 18: "Drama",
           10751: "Family", 14: "Fantasy", 36: "History", 27: "Horror", 10402: "Music", 9648: "Mystery", 10749: "Romance",
           878: "Sci-Fi", 10770: "TV Movie", 53: "Thriller", 10752: "War", 37: "Western"}

JOBS = {"Director", "Screenplay", "Writer", "Story", "Novel", "Author", "Characters", "Original Music Composer", "Producer",
        "Executive Producer", "Director of Photography", "Editor", "Casting", "Production Design"}


class TMDB(Provider):
    id = "tmdb"
    name = "TMDB"
    kinds = ("movie",)
    website = "https://www.themoviedb.org"
    credit = "This product uses the TMDB API but is not endorsed or certified by TMDB."
    key_name = "API key or API Read Access Token"
    sections = (Section("trending", "Trending Now"), Section("popular", "Most Popular"), Section("top", "Top Rated"),
                Section("upcoming", "Upcoming"), Section("recent", "Now Playing"))
    genres = tuple(sorted(_GENRES.values()))
    related_at_once = 1

    def __init__(self, key: Callable[[], str | None]) -> None:
        self._client = Client(self.name, 0.05)
        self._key = key

    def ready(self) -> bool:
        return bool(self._key())

    def _get(self, path: str, key: str | None = None, **params: Any) -> Any:
        key = key or self._key()
        if not key:
            raise AppError("Movies need a free TMDB key. Add it on the Providers page.")
        # The long token belongs into a header, the short key into the address.
        long = len(key) > 60
        try:
            return self._client.json(f"{ROOT}/{path}", params=params if long else {**params, "api_key": key},
                                     headers={"Authorization": f"Bearer {key}"} if long else None)
        except ServiceError as problem:
            if problem.status == 401:
                raise AppError("TMDB does not accept this key") from None
            raise

    def check(self, key: str) -> None:
        """Raise an error if TMDB does not accept the key."""
        self._get("configuration", key)

    def search(self, kind: str, text: str) -> list[Meta]:
        return self._many(self._get("search/movie", query=text, include_adult="false"))

    def discover(self, kind: str, section: str, genre: str | None = None, year: int | None = None) -> list[Meta]:
        if genre or year:
            params: dict[str, Any] = {"include_adult": "false", "sort_by": "popularity.desc"}
            if section == "top":
                params |= {"sort_by": "vote_average.desc", "vote_count.gte": 300}
            if genre:
                params["with_genres"] = next((ident for ident, name in _GENRES.items() if name == genre), 0)
            if year:
                params["primary_release_year"] = year
            return self._many(self._get("discover/movie", **params))
        path = {"trending": "trending/movie/week", "popular": "movie/popular", "top": "movie/top_rated",
                "upcoming": "movie/upcoming", "recent": "movie/now_playing"}[section]
        return self._many(self._get(path))

    def similar(self, kind: str, external_id: str) -> list[Meta]:
        return self._many(self._get(f"movie/{int(external_id)}/recommendations"))

    def details(self, kind: str, external_id: str) -> Meta:
        row = self._get(f"movie/{int(external_id)}", append_to_response="alternative_titles")
        meta = self._meta(row)
        meta.genres = sorted({genre(g["name"]) for g in row.get("genres") or []})
        others = (row.get("alternative_titles") or {}).get("titles") or []
        meta.names = sorted({*meta.names, *(o["title"] for o in others if o["iso_3166_1"] in ("US", "GB", "JP", "DE", "FR"))} - {meta.name})
        meta.runtime = whole(row.get("runtime"))
        meta.release_status = _STATUS.get(row.get("status") or "")
        meta.studio = ", ".join(c["name"] for c in (row.get("production_companies") or [])[:2]) or None
        meta.country = next(iter(row.get("origin_country") or []), None)
        if row.get("imdb_id"):
            meta.ids["imdb"] = row["imdb_id"]
        try:
            meta.relations = self._collection(row)
        except ServiceError:
            pass  # the movie itself is known; related() asks again
        return meta

    def related(self, kind: str, external_ids: list[str]) -> dict[str, list[Relation]]:
        return {one: self._collection(self._get(f"movie/{int(one)}")) for one in external_ids}

    def _collection(self, movie: dict[str, Any]) -> list[Relation]:
        """The other movies of the series. TMDB does not say which one is a sequel of which."""
        if not movie.get("belongs_to_collection"):
            return []
        parts = self._get(f"collection/{int(movie['belongs_to_collection']['id'])}").get("parts") or []
        return [Relation(self.id, str(row["id"]), "movie", row["title"], "same series",
                         f"{IMAGES}/w500{row['poster_path']}" if row.get("poster_path") else None)
                for row in parts if row["id"] != movie["id"] and not row.get("adult")]

    def credits(self, kind: str, external_id: str) -> Credits:
        row = self._get(f"movie/{int(external_id)}/credits")
        picture = lambda path: f"{IMAGES}/w185{path}" if path else None  # noqa: E731
        cast = sorted(row.get("cast") or [], key=lambda one: one.get("order", 999))[:40]
        return Credits(
            [Role(one.get("character") or "", at < 6, None, [Voice(one["name"], "", picture(one.get("profile_path")))])
             for at, one in enumerate(cast) if one.get("name")],
            staff([(one.get("name") or "", one.get("job") or "", picture(one.get("profile_path"))) for one in row.get("crew") or []
                   if one.get("job") in JOBS]))

    def _many(self, reply: dict[str, Any]) -> list[Meta]:
        return [self._meta(row) for row in reply.get("results", []) if not row.get("adult")]

    def _meta(self, row: dict[str, Any]) -> Meta:
        return Meta(
            kind="movie", provider=self.id, external_id=str(row["id"]), name=row["title"],
            names=[row["original_title"]] if row.get("original_title") not in (None, row["title"]) else [],
            description=row.get("overview") or "", genres=sorted({_GENRES[i] for i in row.get("genre_ids") or [] if i in _GENRES}),
            year=year_of(row.get("release_date")), start_date=row.get("release_date") or None, format="Movie",
            site_score=whole((row.get("vote_average") or 0) * 10),
            cover_url=f"{IMAGES}/w500{row['poster_path']}" if row.get("poster_path") else None,
            banner_url=f"{IMAGES}/w1280{row['backdrop_path']}" if row.get("backdrop_path") else None,
            page_url=f"{self.website}/movie/{row['id']}")
