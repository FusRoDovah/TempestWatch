"""Kitsu: anime and manga, without an account. https://hummingbird-me.github.io/api-docs/

Kitsu also knows the ids of AniList and MyAnimeList, which is how imported lists find their titles.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

from tempestwatch.core.errors import AppError
from tempestwatch.core.models import Credits, Episode, Meta, Relation, Role, Voice, genre
from tempestwatch.providers.base import Provider, Section, plain_text, staff, whole, year_of
from tempestwatch.providers.http import Client

ROOT = "https://kitsu.app/api/edge"
_STATUS = {"current": "ongoing", "finished": "finished", "tba": "upcoming", "unreleased": "upcoming", "upcoming": "upcoming"}
_SITES = {"anilist/anime": "anilist", "anilist/manga": "anilist", "myanimelist/anime": "mal", "myanimelist/manga": "mal"}
# Kitsu has hundreds of categories ("Elf", "High Fantasy"). Only these are genres.
GENRES = {name: name.lower().replace(" ", "-") for name in (
    "Action", "Adventure", "Comedy", "Cooking", "Cyberpunk", "Drama", "Ecchi", "Fantasy", "Historical", "Horror",
    "Isekai", "Josei", "Magical Girl", "Martial Arts", "Mecha", "Military", "Music", "Mystery", "Post Apocalypse",
    "Psychological", "Romance", "School Life", "Science Fiction", "Seinen", "Shoujo", "Shounen", "Slice of Life",
    "Space", "Sports", "Supernatural", "Thriller", "Vampire")}
MOST_EPISODES = 100  # names beyond that would take too many requests
PAGES = {"characters": 2, "staff": 4}  # of 20 each, main characters and the most important jobs come first
LANGUAGES = {"ja": "Japanese", "en": "English", "de": "German", "fr": "French", "es": "Spanish", "it": "Italian", "ko": "Korean",
             "pt": "Portuguese", "hu": "Hungarian", "zh": "Chinese", "he": "Hebrew", "pl": "Polish", "ru": "Russian"}


class Kitsu(Provider):
    id = "kitsu"
    name = "Kitsu"
    kinds = ("anime", "manga")
    website = "https://kitsu.app"
    credit = "Anime and manga data from Kitsu"
    sections = (Section("trending", "Popular Right Now"), Section("popular", "Most Popular"), Section("top", "Top Rated"),
                Section("upcoming", "Upcoming"), Section("recent", "Recently Released"))
    genres = tuple(sorted(genre(name) for name in GENRES))

    def __init__(self) -> None:
        self._client = Client(self.name, 0.25)

    def _get(self, path: str, **params: Any) -> dict[str, Any]:
        return self._client.json(f"{ROOT}/{path}", params=params, headers={"Accept": "application/vnd.api+json"})

    def search(self, kind: str, text: str) -> list[Meta]:
        return self._many(kind, self._get(kind, **{"filter[text]": text, "page[limit]": 20,
                                                   "include": "categories,mappings"}))

    def discover(self, kind: str, section: str, genre: str | None = None, year: int | None = None) -> list[Meta]:
        params: dict[str, Any] = {"page[limit]": 20, "include": "categories,mappings", "sort": "popularityRank"}
        if section == "trending":
            # Kitsu's own trending list hardly changes, so this is the season, or what is being published.
            if kind == "anime" and not year:
                month = date.today().month
                params["filter[seasonYear]"] = date.today().year
                params["filter[season]"] = ("winter", "spring", "summer", "fall")[(month - 1) // 3]
            else:
                params["filter[status]"] = "current"
        elif section == "top":
            params["sort"] = "ratingRank"
        elif section == "upcoming":
            params["filter[status]"] = "upcoming"
        elif section == "recent":
            params |= {"filter[status]": "current", "sort": "-startDate"}
        if genre:
            slug = next((slug for name, slug in GENRES.items() if _same_genre(name, genre)), None)
            if not slug:
                return []
            params["filter[categories]"] = slug
        if year:
            params["filter[seasonYear]" if kind == "anime" else "filter[year]"] = year
        return self._many(kind, self._get(kind, **params))

    def details(self, kind: str, external_id: str) -> Meta:
        include = "categories,mappings,mediaRelationships.destination"
        reply = self._get(f"{kind}/{int(external_id)}", include=include)
        meta = self._one(kind, reply["data"], _index(reply))
        if kind == "anime":
            meta.episodes = self._episodes(external_id)
        return meta

    def credits(self, kind: str, external_id: str) -> Credits:
        found = Credits()
        for reply in self._pages(f"{kind}/{int(external_id)}/characters", include="character,voices.person", sort="role"):
            index = _index(reply)
            for row in reply["data"]:
                character = next(iter(_related(row, index, "character")), None)
                if not character:
                    continue
                voices = []
                for voice in _related(row, index, "voices"):
                    person = next(iter(_related(voice, index, "person")), None)
                    if person:
                        locale = (voice["attributes"].get("locale") or "")[:2]
                        voices.append(Voice(person["attributes"]["name"], LANGUAGES.get(locale, locale.upper()),
                                            _face(person["attributes"].get("image"))))
                found.cast.append(Role(character["attributes"].get("canonicalName") or character["attributes"]["name"],
                                       row["attributes"].get("role") == "main", _face(character["attributes"].get("image")), voices))
        pairs = []
        for reply in self._pages(f"{kind}/{int(external_id)}/staff", include="person"):
            index = _index(reply)
            for row in reply["data"]:
                person = next(iter(_related(row, index, "person")), None)
                if person:
                    pairs.append((person["attributes"]["name"], row["attributes"].get("role") or "", _face(person["attributes"].get("image"))))
        found.staff = staff(pairs)
        return found

    def _pages(self, path: str, **params: Any) -> list[dict[str, Any]]:
        replies = []
        for page in range(PAGES[path.rsplit("/", 1)[1]]):
            reply = self._get(path, **params, **{"page[limit]": 20, "page[offset]": page * 20})
            replies.append(reply)
            if "next" not in reply.get("links", {}):
                break
        return replies

    def find_mapped(self, kind: str, site: str, external_id: str) -> Meta | None:
        """The title that another site lists under this id."""
        found = self._get("mappings", **{"filter[externalSite]": f"{site}/{kind}", "filter[externalId]": external_id,
                                         "include": "item"})
        for item in found.get("included", []):
            if item["type"] == kind:
                return self.details(kind, item["id"])
        return None

    def _episodes(self, external_id: str) -> list[Episode]:
        episodes: list[Episode] = []
        while len(episodes) < MOST_EPISODES:
            reply = self._get("episodes", **{"filter[mediaType]": "Anime", "filter[media_id]": external_id,
                                             "page[limit]": 20, "page[offset]": len(episodes), "sort": "number"})
            rows = [row["attributes"] for row in reply["data"]]
            episodes += [Episode(1, row["number"], row.get("canonicalTitle") or "", row.get("airdate"), whole(row.get("length")))
                         for row in rows if whole(row.get("number"))]
            if len(rows) < 20 or "next" not in reply.get("links", {}):
                break
        return episodes

    def _many(self, kind: str, reply: dict[str, Any]) -> list[Meta]:
        if not isinstance(reply.get("data"), list):
            raise AppError("Kitsu sent an answer that cannot be read")
        index = _index(reply)
        return [self._one(kind, row, index) for row in reply["data"] if not row["attributes"].get("nsfw")]

    def _one(self, kind: str, row: dict[str, Any], index: dict[tuple[str, str], dict[str, Any]]) -> Meta:
        data = row["attributes"]
        names = {key: value for key, value in (data.get("titles") or {}).items() if value}
        name = (names.get("en") or names.get("en_us") or data["canonicalTitle"]).strip()
        meta = Meta(
            kind=kind, provider=self.id, external_id=row["id"], name=name,
            names=sorted({*(names[key] for key in names if key[:2] in ("en", "ja", "ko", "zh")), data["canonicalTitle"],
                          *(n for n in data.get("abbreviatedTitles") or [] if n)} - {name}),
            description=plain_text(data.get("synopsis") or data.get("description")),
            year=year_of(data.get("startDate")), start_date=data.get("startDate"), end_date=data.get("endDate"),
            release_status=_STATUS.get(data.get("status") or ""), format=_format(data.get("subtype")),
            country={"manhwa": "KR", "manhua": "CN"}.get(data.get("subtype") or "", "JP"),
            units=whole(data.get("episodeCount" if kind == "anime" else "chapterCount")),
            volumes=whole(data.get("volumeCount")), runtime=whole(data.get("episodeLength")),
            studio=data.get("serialization") or None, site_score=whole(data.get("averageRating")),
            cover_url=_picture(data.get("posterImage")), banner_url=_picture(data.get("coverImage")),
            page_url=f"{self.website}/{kind}/{data.get('slug') or row['id']}",
            next_at=_moment(data.get("nextRelease")))
        for part in _related(row, index, "categories"):
            found = next((genre(name) for name in GENRES if _same_genre(name, part["attributes"].get("title") or "")), None)
            if found:
                meta.genres.append(found)
        for part in _related(row, index, "mappings"):
            site = _SITES.get(part["attributes"].get("externalSite") or "")
            value = str(part["attributes"].get("externalId") or "")
            if site and value.isdigit():
                meta.ids.setdefault(site, value)  # the first is the main one, later ones are specials
        for part in _related(row, index, "mediaRelationships"):
            other = next(iter(_related(part, index, "destination")), None)
            if other and other["type"] in self.kinds and not other["attributes"].get("nsfw"):
                found = self._one(other["type"], other, {})
                meta.relations.append(Relation(self.id, other["id"], other["type"], found.name,
                                               (part["attributes"].get("role") or "related").replace("_", " "), found.cover_url))
        meta.genres = sorted(set(meta.genres))
        return meta


def _same_genre(one: str, other: str) -> bool:
    return genre(one).lower() == genre(other).lower()


def _index(reply: dict[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
    return {(row["type"], row["id"]): row for row in reply.get("included", [])}


def _related(row: dict[str, Any], index: dict[tuple[str, str], dict[str, Any]], name: str) -> list[dict[str, Any]]:
    links = row.get("relationships", {}).get(name, {}).get("data") or []
    links = links if isinstance(links, list) else [links]
    return [index[(link["type"], link["id"])] for link in links if (link["type"], link["id"]) in index]


def _picture(image: dict[str, Any] | None) -> str | None:
    return (image or {}).get("large") or (image or {}).get("original") or (image or {}).get("medium")


def _face(image: dict[str, Any] | None) -> str | None:
    """Kitsu's smaller pictures of people and characters are washed out to white, its originals are fine and small."""
    return (image or {}).get("original") or _picture(image)


def _format(subtype: str | None) -> str | None:
    return subtype if not subtype or subtype.isupper() else subtype.capitalize()


def _moment(value: str | None) -> str | None:
    """Kitsu writes 2026-01-03T15:00:00.000Z or an offset."""
    if not value:
        return None
    try:
        return datetime.fromisoformat(value).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return None
