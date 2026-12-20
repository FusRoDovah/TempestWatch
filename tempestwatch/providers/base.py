"""What the rest of the application expects from a metadata service."""

from __future__ import annotations

import html
import re
from dataclasses import dataclass
from typing import Any

from tempestwatch.core.models import Meta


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
