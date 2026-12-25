"""Numbers about the user's own activity. Estimates are marked as such."""

from __future__ import annotations

from collections import Counter
from datetime import date, timedelta
from typing import Any

from tempesttrack.core.models import KINDS
from tempesttrack.services.library import Library
from tempesttrack.storage.database import Database

# Minutes, used only where a title has no length of its own.
GUESS = {"anime": 24, "tv": 45, "movie": 110, "manga": 6}
UNITS = ("episode", "chapter", "movie")


class Stats:
    def __init__(self, db: Database, library: Library) -> None:
        self._db = db
        self._library = library

    def _daily(self, since: date) -> dict[str, Counter[str]]:
        """Episodes, chapters and movies per local day."""
        days: dict[str, Counter[str]] = {}
        for row in self._db.rows(
                """SELECT CASE WHEN length(h.at) = 10 THEN h.at ELSE date(h.at, 'localtime') END AS day, h.unit,
                          sum(h.last - h.first + 1) AS n
                   FROM history h JOIN entries e ON e.title_id = h.title_id
                   WHERE e.deleted_at IS NULL AND length(h.at) >= 10 GROUP BY day, h.unit HAVING day >= ?""",
                since.isoformat()):
            days.setdefault(row["day"], Counter())[row["unit"]] += row["n"]
        return days

    def activity(self, days: int) -> list[dict[str, Any]]:
        start = date.today() - timedelta(days=days - 1)
        found = self._daily(start)
        names = [(start + timedelta(days=n)).isoformat() for n in range(days)]
        return [{"day": day, **{unit: found.get(day, Counter())[unit] for unit in UNITS}} for day in names]

    def months(self) -> list[dict[str, Any]]:
        """The last twelve months."""
        this = date.today().replace(day=1)
        names = [this.strftime("%Y-%m")]
        while len(names) < 12:
            this = (this - timedelta(days=1)).replace(day=1)
            names.insert(0, this.strftime("%Y-%m"))
        total: dict[str, Counter[str]] = {name: Counter() for name in names}
        for day, counts in self._daily(this).items():
            if day[:7] in total:
                total[day[:7]].update(counts)
        return [{"month": name, **{unit: total[name][unit] for unit in UNITS}} for name in names]

    def overview(self) -> dict[str, Any]:
        cards = self._library.cards()
        kinds = {kind: {"titles": 0, "completed": 0, "units": 0, "volumes": 0, "repeats": 0, "minutes": 0, "guessed": 0}
                 for kind in KINDS}
        genres: dict[str, Counter[str]] = {kind: Counter() for kind in KINDS}
        ratings: Counter[int] = Counter()
        rated = []
        for card in cards:
            own = kinds[card["kind"]]
            own["titles"] += 1
            own["completed"] += card["status"] == "completed"
            own["repeats"] += card["repeats"]
            earlier = card["repeats"] + card["rewatching"]
            if card["kind"] == "movie":
                units = card["progress"] + card["repeats"]
            else:
                units = card["progress"] + earlier * (card["listed"] or card["units"] or card["progress"])
            own["units"] += units
            own["volumes"] += card["volumes"] + earlier * (card["total_volumes"] or 0)
            length = card["runtime"] if card["kind"] != "manga" else None
            own["minutes"] += units * (length or GUESS[card["kind"]])
            own["guessed"] += 0 if length else units
            if card["status"] != "planned":
                genres[card["kind"]].update(card["genres"])
            if card["rating"]:
                rated.append(card["rating"])
                ratings[max(1, min(10, int(card["rating"] / 10 + 0.5)))] += 1
        completed = sorted((c for c in cards if c["status"] == "completed" and c["completed"]),
                           key=lambda c: (c["completed"], c["updated_at"]), reverse=True)
        return {
            "kinds": kinds,
            "total": len(cards),
            "completed": sum(k["completed"] for k in kinds.values()),
            "mean": round(sum(rated) / len(rated) / 10, 1) if rated else None,
            "rated": len(rated),
            "ratings": [ratings[n] for n in range(1, 11)],
            "genres": {kind: counts.most_common(8) for kind, counts in genres.items()},
            "week": self.activity(7),
            "months": self.months(),
            "recent": [c["id"] for c in completed[:8]],
        }
