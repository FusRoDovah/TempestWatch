"""The words of the application: kinds, statuses, and checks for values that come from outside."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timezone
from typing import Any

from tempestwatch.core.errors import AppError

KINDS = ("anime", "manga", "tv", "movie")
STATUSES = ("current", "completed", "paused", "dropped", "planned")
MOVIE_STATUSES = ("completed", "planned")
RELEASE_STATUSES = ("ongoing", "finished", "upcoming", "canceled", "hiatus")
UNIT = {"anime": "episode", "tv": "episode", "manga": "chapter", "movie": "movie"}
# What is read is one kind ("manga", as AniList and MyAnimeList count it), shown in categories.
CATEGORIES = ("manga", "manhwa", "manhua", "webtoon", "lightnovel")


def category_of(kind: str, format_: str | None, country: str | None, chosen: str | None = None) -> str | None:
    """The reading category: the user's choice, else what the format and the country of origin say."""
    if kind != "manga":
        return None
    if chosen in CATEGORIES:
        return chosen
    if (format_ or "").upper() == "NOVEL":
        return "lightnovel"
    return {"KR": "manhwa", "CN": "manhua", "TW": "manhua", "HK": "manhua"}.get((country or "").upper(), "manga")


def check_category(value: Any) -> str | None:
    if value in (None, ""):
        return None
    if value not in CATEGORIES:
        raise AppError(f"Unknown category: {value}")
    return value


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def today() -> str:
    return date.today().isoformat()


def from_unix(seconds: int | None) -> str | None:
    return datetime.fromtimestamp(seconds, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if seconds else None


def check_kind(kind: Any) -> str:
    if kind not in KINDS:
        raise AppError(f"Unknown category: {kind}")
    return kind


def check_status(kind: str, status: Any) -> str:
    if status not in (MOVIE_STATUSES if kind == "movie" else STATUSES):
        raise AppError(f"Unknown status: {status}")
    return status


def check_count(value: Any, name: str, low: int = 0, high: int = 100_000) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise AppError(f"{name} must be a whole number from {low} to {high}")
    return value


def check_optional_count(value: Any, name: str, low: int = 0, high: int = 100_000) -> int | None:
    return None if value is None else check_count(value, name, low, high)


def check_text(value: Any, name: str, limit: int, required: bool = False) -> str:
    if not isinstance(value, str):
        raise AppError(f"{name} must be a text")
    value = value.strip()
    if required and not value:
        raise AppError(f"{name} is missing")
    if len(value) > limit:
        raise AppError(f"{name} is too long: at most {limit} characters")
    return value


def check_date(value: Any, name: str) -> str | None:
    """A date, or only its year or month, because that is all people often remember."""
    if value in (None, ""):
        return None
    if isinstance(value, str) and re.fullmatch(r"\d{4}(-\d\d(-\d\d)?)?", value):
        try:
            date.fromisoformat(value + "-01-01"[len(value) - 4:] if len(value) < 10 else value)
            return value
        except ValueError:
            pass
    raise AppError(f"{name} is not a valid date")


def check_moment(value: Any, name: str) -> str | None:
    """A date, or a point in time in UTC."""
    if isinstance(value, str) and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", value):
        try:
            datetime.fromisoformat(value)
            return value
        except ValueError:
            pass
    return check_date(value, name)


def fold(name: str) -> str:
    """A title without case, accents and punctuation, to compare titles of different services."""
    plain = "".join(c for c in unicodedata.normalize("NFKD", name.casefold()) if not unicodedata.combining(c))
    plain = re.sub(r"['’`]", "", plain).replace("&", " and ")
    return " ".join(re.sub(r"[\W_]+", " ", plain).split())


_GENRES = {"science fiction": "Sci-Fi", "sci fi": "Sci-Fi", "mahou shoujo": "Magical Girl"}


def genre(name: str) -> str:
    """One spelling for genres that services write differently."""
    return _GENRES.get(fold(name), name.strip())


@dataclass
class Episode:
    season: int
    number: int
    name: str = ""
    air_date: str | None = None
    runtime: int | None = None


@dataclass
class Relation:
    provider: str
    external_id: str
    kind: str
    name: str
    relation: str
    cover_url: str | None = None


@dataclass
class Meta:
    """What a service knows about a title. Nothing in here belongs to the user."""

    kind: str
    provider: str
    external_id: str
    name: str
    names: list[str] = field(default_factory=list)
    description: str = ""
    genres: list[str] = field(default_factory=list)
    year: int | None = None
    start_date: str | None = None
    end_date: str | None = None
    release_status: str | None = None
    format: str | None = None
    country: str | None = None
    units: int | None = None  # episodes or chapters, if known
    volumes: int | None = None
    runtime: int | None = None  # minutes of a movie or of one episode
    studio: str | None = None
    site_score: int | None = None  # 0 to 100
    cover_url: str | None = None
    banner_url: str | None = None
    next_season: int | None = None
    next_unit: int | None = None
    next_at: str | None = None
    page_url: str | None = None
    ids: dict[str, str] = field(default_factory=dict)
    episodes: list[Episode] = field(default_factory=list)
    relations: list[Relation] = field(default_factory=list)

    def all_ids(self) -> dict[str, str]:
        return {**self.ids, self.provider: self.external_id}

    def plain(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def load(cls, data: dict[str, Any]) -> "Meta":
        data = dict(data)
        data["episodes"] = [Episode(**e) for e in data.get("episodes", [])]
        data["relations"] = [Relation(**r) for r in data.get("relations", [])]
        return cls(**data)


@dataclass
class Voice:
    """Who plays or speaks a character."""

    name: str
    language: str = ""  # empty for actors in front of the camera
    image: str | None = None


@dataclass
class Role:
    """A character and the people who play or speak it."""

    name: str
    main: bool = False
    image: str | None = None
    actors: list[Voice] = field(default_factory=list)


@dataclass
class Person:
    """Someone who made a title: what they did, already joined if it was several jobs."""

    name: str
    job: str
    image: str | None = None


@dataclass
class Credits:
    cast: list[Role] = field(default_factory=list)
    staff: list[Person] = field(default_factory=list)

    def plain(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def load(cls, data: dict[str, Any]) -> "Credits":
        return cls([Role(**{**role, "actors": [Voice(**voice) for voice in role["actors"]]}) for role in data["cast"]],
                   [Person(**person) for person in data["staff"]])
