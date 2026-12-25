"""AniList: anime and manga. https://docs.anilist.co

Its terms do not allow the API in competing trackers. TempestTrack therefore contacts AniList only
after the user connected an account there, as a companion to that account.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from typing import Any

from tempesttrack.core.errors import AppError
from tempesttrack.core.models import Credits, Episode, Meta, Relation, Role, Voice, from_unix, genre
from tempesttrack.providers.base import Provider, Section, plain_text, staff, whole
from tempesttrack.providers.http import Client, ServiceError

URL = "https://graphql.anilist.co"
MEDIA = """id idMal type format status(version: 2) episodes chapters volumes duration countryOfOrigin averageScore siteUrl isAdult
  title { romaji english native } synonyms description(asHtml: false) genres
  startDate { year month day } endDate { year month day }
  coverImage { extraLarge large } bannerImage nextAiringEpisode { episode airingAt }
  studios(isMain: true) { nodes { name } }"""
RELATIONS = """relations { edges { relationType(version: 2)
  node { id type title { romaji english } coverImage { large } isAdult } } }"""
_STATUS = {"RELEASING": "ongoing", "FINISHED": "finished", "NOT_YET_RELEASED": "upcoming", "CANCELLED": "canceled",
           "HIATUS": "hiatus"}
_FORMAT = {"TV": "TV", "TV_SHORT": "TV", "OVA": "OVA", "ONA": "ONA", "MOVIE": "Movie", "SPECIAL": "Special",
           "MUSIC": "Music", "MANGA": "Manga", "NOVEL": "Novel", "ONE_SHOT": "Oneshot"}
_SORT = {"trending": "TRENDING_DESC", "popular": "POPULARITY_DESC", "top": "SCORE_DESC", "upcoming": "POPULARITY_DESC",
         "recent": "START_DATE_DESC"}


class AniListApi:
    """Requests with or without the access of a user. AniList allows 30 per minute at the moment."""

    def __init__(self) -> None:
        self._client = Client("AniList", 2.1)

    def ask(self, query: str, variables: dict[str, Any], token: str | None = None, patience: float = 8) -> dict[str, Any]:
        headers = {"Accept": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})}
        try:
            reply = self._client.json(URL, body={"query": query, "variables": variables}, headers=headers, patience=patience)
        except ServiceError as problem:
            if problem.status == 404:
                raise AppError("AniList does not know this title or user, or the list is private") from None
            if problem.status == 401 or "invalid token" in str(problem).lower():
                raise AppError("AniList does not accept the access any more. Please connect the account again.") from None
            raise
        if not isinstance(reply, dict) or reply.get("errors") or not reply.get("data"):
            problems = reply.get("errors") if isinstance(reply, dict) else None
            raise AppError(f"AniList: {problems[0].get('message', 'unknown problem') if problems else 'no answer'}")
        return reply["data"]


class AniList(Provider):
    id = "anilist"
    name = "AniList"
    kinds = ("anime", "manga")
    website = "https://anilist.co"
    credit = "Anime and manga data from AniList"
    sections = (Section("trending", "Trending Now"), Section("popular", "Most Popular"), Section("top", "Top Rated"),
                Section("upcoming", "Upcoming"), Section("recent", "Recently Released"))
    genres = ("Action", "Adventure", "Comedy", "Drama", "Ecchi", "Fantasy", "Horror", "Magical Girl", "Mecha", "Music",
              "Mystery", "Psychological", "Romance", "Sci-Fi", "Slice of Life", "Sports", "Supernatural", "Thriller")

    related_at_once = 50  # the most that AniList puts on one page

    def __init__(self, api: AniListApi, connected: Callable[[], bool]) -> None:
        self._api = api
        self._connected = connected

    def ready(self) -> bool:
        return self._connected()

    def _page(self, kind: str, arguments: str, declared: str, values: dict[str, Any]) -> list[Meta]:
        reply = self._api.ask(
            f"query ($type: MediaType{declared}) {{ Page(perPage: 24) {{ media(type: $type, isAdult: false{arguments}) {{ {MEDIA} }} }} }}",
            {"type": kind.upper(), **values})
        return [media_meta(row) for row in reply["Page"]["media"]]

    def search(self, kind: str, text: str) -> list[Meta]:
        return self._page(kind, ", search: $text, sort: SEARCH_MATCH", ", $text: String", {"text": text})

    def discover(self, kind: str, section: str, genre: str | None = None, year: int | None = None) -> list[Meta]:
        arguments, declared, values = f", sort: {_SORT[section]}", "", {}
        if section == "upcoming":
            arguments += ", status: NOT_YET_RELEASED"
        if section == "recent":
            arguments += ", status_in: [RELEASING, FINISHED]"
        if genre:
            arguments, declared, values = f"{arguments}, genre: $genre", f"{declared}, $genre: String", {**values, "genre": genre}
        if year:
            arguments += ", startDate_greater: $from, startDate_lesser: $to"
            declared += ", $from: FuzzyDateInt, $to: FuzzyDateInt"
            values |= {"from": year * 10000, "to": (year + 1) * 10000}
        return self._page(kind, arguments, declared, values)

    def details(self, kind: str, external_id: str) -> Meta:
        reply = self._api.ask(
            f"""query ($id: Int, $type: MediaType) {{ Media(id: $id, type: $type) {{ {MEDIA}
                {RELATIONS}
                airingSchedule(perPage: 50, notYetAired: true) {{ nodes {{ episode airingAt }} }} }} }}""",
            {"id": int(external_id), "type": kind.upper()})["Media"]
        meta = media_meta(reply)
        meta.relations = _relations(reply)
        if kind == "anime":
            meta.episodes = [Episode(1, row["episode"], "", (from_unix(row["airingAt"]) or "")[:10] or None, meta.runtime)
                             for row in (reply.get("airingSchedule") or {}).get("nodes") or []]
        return meta

    def related(self, kind: str, external_ids: list[str]) -> dict[str, list[Relation]]:
        reply = self._api.ask(
            f"""query ($ids: [Int], $type: MediaType) {{ Page(perPage: {self.related_at_once}) {{
                media(id_in: $ids, type: $type) {{ id {RELATIONS} }} }} }}""",
            {"ids": [int(one) for one in external_ids], "type": kind.upper()}, patience=90)
        return {str(row["id"]): _relations(row) for row in reply["Page"]["media"]}

    def credits(self, kind: str, external_id: str) -> Credits:
        reply = self._api.ask(
            """query ($id: Int) { Media(id: $id) {
                characters(sort: [ROLE, RELEVANCE, ID], perPage: 40) { edges { role node { name { full } image { large } }
                  voiceActorRoles(sort: [RELEVANCE]) { voiceActor { name { full } languageV2 image { large } } } } }
                staff(sort: [RELEVANCE, ID], perPage: 50) { edges { role node { name { full } image { large } } } } } }""",
            {"id": int(external_id)})["Media"]
        cast = [Role(edge["node"]["name"]["full"], edge["role"] == "MAIN", (edge["node"].get("image") or {}).get("large"),
                     [Voice(actor["name"]["full"], actor.get("languageV2") or "", (actor.get("image") or {}).get("large"))
                      for actor in (part.get("voiceActor") for part in edge.get("voiceActorRoles") or []) if actor])
                for edge in (reply.get("characters") or {}).get("edges") or [] if (edge.get("node") or {}).get("name")]
        people = [(edge["node"]["name"]["full"], edge.get("role") or "", (edge["node"].get("image") or {}).get("large"))
                  for edge in (reply.get("staff") or {}).get("edges") or [] if (edge.get("node") or {}).get("name")]
        return Credits(cast, staff(people))

    def similar(self, kind: str, external_id: str) -> list[Meta]:
        reply = self._api.ask(
            f"""query ($id: Int) {{ Media(id: $id) {{ recommendations(sort: RATING_DESC, perPage: 10) {{
                nodes {{ mediaRecommendation {{ {MEDIA} }} }} }} }} }}""", {"id": int(external_id)})
        found = [node["mediaRecommendation"] for node in reply["Media"]["recommendations"]["nodes"]]
        return [media_meta(row) for row in found if row and not row["isAdult"] and row["type"] == kind.upper()]


def _relations(row: dict[str, Any]) -> list[Relation]:
    return [Relation("anilist", str(node["id"]), node["type"].lower(), node["title"]["english"] or node["title"]["romaji"],
                     (edge["relationType"] or "OTHER").replace("_", " ").lower(), (node["coverImage"] or {}).get("large"))
            for edge in (row.get("relations") or {}).get("edges") or []
            if (node := edge["node"])["type"] in ("ANIME", "MANGA") and not node["isAdult"]]


def fuzzy(day: dict[str, Any] | None) -> str | None:
    """A date of which AniList may know only the year, or the year and month."""
    if not day or not day.get("year"):
        return None
    text = f"{day['year']:04}"
    if day.get("month"):
        text += f"-{day['month']:02}"
        if day.get("day"):
            text += f"-{day['day']:02}"
            try:
                date.fromisoformat(text)
            except ValueError:
                return text[:7]
    return text


def media_meta(row: dict[str, Any]) -> Meta:
    title = row["title"]
    name = title.get("english") or title.get("romaji") or title.get("native") or "?"
    following = row.get("nextAiringEpisode") or {}
    start = fuzzy(row.get("startDate"))
    country = row.get("countryOfOrigin")
    kind = row["type"].lower()
    form = _FORMAT.get(row.get("format") or "")
    if form == "Manga":
        form = {"KR": "Manhwa", "CN": "Manhua", "TW": "Manhua"}.get(country or "", form)
    cover = row.get("coverImage") or {}
    return Meta(
        kind=kind, provider="anilist", external_id=str(row["id"]), name=name,
        names=sorted({n for n in [title.get("romaji"), title.get("native"), *(row.get("synonyms") or [])] if n} - {name}),
        description=plain_text(row.get("description")), genres=sorted({genre(g) for g in row.get("genres") or []}),
        year=int(start[:4]) if start else None, start_date=start, end_date=fuzzy(row.get("endDate")),
        release_status=_STATUS.get(row.get("status") or ""), format=form, country=country,
        units=whole(row.get("episodes" if kind == "anime" else "chapters")), volumes=whole(row.get("volumes")),
        runtime=whole(row.get("duration")), site_score=whole(row.get("averageScore")),
        studio=", ".join(n["name"] for n in (row.get("studios") or {}).get("nodes") or []) or None,
        cover_url=cover.get("extraLarge") or cover.get("large"), banner_url=row.get("bannerImage"),
        next_season=None, next_unit=following.get("episode"), next_at=from_unix(following.get("airingAt")),
        page_url=row.get("siteUrl"), ids={"mal": str(row["idMal"])} if row.get("idMal") else {})
