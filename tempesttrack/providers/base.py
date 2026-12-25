"""What the rest of the application expects from a metadata service."""

from __future__ import annotations

import html
import re
from dataclasses import dataclass
from typing import Any

from tempesttrack.core.models import Credits, Meta, Person, Relation


@dataclass(frozen=True)
class Section:
    """One shelf of the Discover page."""

    id: str
    name: str


class Provider:
    """A service that knows titles. Subclasses translate its answers into Meta and nothing else."""

    id: str
    name: str
    kinds: tuple[str, ...]
    website: str
    credit: str  # how the service wants to be named
    key_name: str | None = None  # set if the user has to bring an own key
    sections: tuple[Section, ...] = ()
    genres: tuple[str, ...] = ()  # genres that discover() can filter by
    related_at_once: int = 0  # how many titles one call of related() may ask for, 0 without related()

    def ready(self) -> bool:
        return True

    def search(self, kind: str, text: str) -> list[Meta]:
        raise NotImplementedError

    def details(self, kind: str, external_id: str) -> Meta:
        """Everything the service knows, with episodes and related titles."""
        raise NotImplementedError

    def discover(self, kind: str, section: str, genre: str | None = None, year: int | None = None) -> list[Meta]:
        raise NotImplementedError

    def similar(self, kind: str, external_id: str) -> list[Meta]:
        """Recommendations that belong to a title, if the service has any."""
        return []

    def related(self, kind: str, external_ids: list[str]) -> dict[str, list[Relation]]:
        """Only the related titles, by the id of the title. Fills in titles that came without details()."""
        raise NotImplementedError

    def credits(self, kind: str, external_id: str) -> Credits:
        """Characters, actors and voice actors, and the people who made the title."""
        return Credits()


# The jobs that say most about a title come first, the others keep the order of the service.
FIRST_JOBS = ("original creator", "creator", "original story", "story & art", "story", "author", "art", "novel", "director",
              "series composition", "screenplay", "writer", "script", "characters", "character design", "music",
              "original music composer", "executive producer", "producer", "director of photography", "editor")


def staff(pairs: list[tuple[str, str, str | None]], most: int = 40) -> list[Person]:
    """People from (name, job, picture), with all jobs of one person in one entry."""
    people: dict[str, Person] = {}
    for name, job, image in pairs:
        name, job = (name or "").strip(), (job or "").strip()
        if not name or not job:
            continue
        if name in people:
            known = people[name]
            if job.casefold() not in known.job.casefold().split(", "):
                known.job = f"{known.job}, {job}"
            known.image = known.image or image
        else:
            people[name] = Person(name, job, image)

    def rank(person: Person) -> int:
        jobs = [job.split(" (")[0].strip().casefold() for job in person.job.split(", ")]
        return min((FIRST_JOBS.index(job) for job in jobs if job in FIRST_JOBS), default=len(FIRST_JOBS))
    return sorted(people.values(), key=rank)[:most]


def plain_text(text: str | None) -> str:
    """Descriptions without HTML."""
    text = re.sub(r"(?i)<br\s*/?>|</p>", "\n", text or "")
    text = html.unescape(re.sub(r"<[^>]+>", "", text))
    return re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t]+\n", "\n", text)).strip()


def year_of(day: str | None) -> int | None:
    return int(day[:4]) if day and re.match(r"\d{4}", day) else None


def whole(value: Any) -> int | None:
    """A positive whole number, or None."""
    try:
        number = round(float(value))
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None
