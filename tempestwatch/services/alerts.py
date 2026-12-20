"""Finds out which releases the user should hear about.

Services only say what comes next. As soon as it is out, they go on to the one after it. So the plan is written down
here, and a release is not missed if the computer was off or the data was updated in between.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from tempestwatch.services.settings import Settings
from tempestwatch.storage.database import Database

LATE = timedelta(days=2)  # older releases are no news any more
MORNING = 9  # when to tell about a release of which only the day is known
KEEP = timedelta(days=90)
FOLLOWED = {"off": (), "watching": ("current",), "planned": ("current", "planned")}
UNITS = {"anime": "episode", "tv": "episode", "manga": "chapter", "movie": ""}


@dataclass
class Notice:
    head: str
    text: str
    page: str  # what a click opens


class Alerts:
    def __init__(self, db: Database, settings: Settings) -> None:
        self._db = db
        self._settings = settings

    def due(self, moment: datetime | None = None) -> tuple[Notice | None, list[tuple[str, str]]]:
        """What to tell now, and what to mark with told() once the user was told."""
        moment = moment or datetime.now().astimezone()
        statuses = FOLLOWED[self._settings.get("notify")]
        if not statuses:
            return None, []
        with self._db.transaction():
            self._plan(statuses, moment)
            rows = self._db.rows(
                f"""SELECT a.title_id, a.spot, a.at, t.name, t.kind, e.edits ->> '$.name' AS own_name, e.progress, e.round,
                           (SELECT x.name FROM episodes x WHERE x.title_id = t.id AND x.season || ':' || x.number = a.spot) AS episode,
                           EXISTS (SELECT 1 FROM history h WHERE h.title_id = t.id AND h.round = e.round
                                   AND h.season || ':' || h.first = a.spot) AS seen
                    FROM alerts a JOIN titles t ON t.id = a.title_id JOIN entries e ON e.title_id = t.id
                    WHERE a.told_at IS NULL AND e.deleted_at IS NULL AND e.status IN ({", ".join("?" * len(statuses))})
                    ORDER BY a.at, t.name""", *statuses)
        out = [row for row in rows if _is_out(row["at"], moment)]
        news = [row for row in out if _time(row["at"], moment) >= moment - LATE and not row["seen"]
                and not (row["kind"] in ("anime", "manga") and row["spot"].isdigit() and int(row["spot"]) <= row["progress"])]
        return _notice(news, moment), [(row["title_id"], row["spot"]) for row in out]

    def told(self, spots: list[tuple[str, str]]) -> None:
        stamp = _utc(datetime.now(timezone.utc))
        with self._db.transaction():
            for title_id, spot in spots:
                self._db.run("UPDATE alerts SET told_at = ? WHERE title_id = ? AND spot = ?", stamp, title_id, spot)

    def _plan(self, statuses: tuple[str, ...], moment: datetime) -> None:
        marks = ", ".join("?" * len(statuses))
        early, today = (moment - LATE).date().isoformat(), moment.date().isoformat()
        now = _utc(moment)
        plan: dict[tuple[str, str], tuple[str, str]] = {}  # title and spot -> time, and when the title was added
        # Shows have a list of episodes. Often several come out on the same day.
        for row in self._db.rows(
                f"""SELECT x.title_id, x.season, x.number, x.air_date, e.added_at FROM episodes x
                    JOIN titles t ON t.id = x.title_id JOIN entries e ON e.title_id = t.id
                    WHERE t.kind = 'tv' AND x.season > 0 AND x.air_date BETWEEN ? AND ? AND e.deleted_at IS NULL AND e.status IN ({marks})""",
                early, today, *statuses):
            plan[row["title_id"], f"{row['season']}:{row['number']}"] = row["air_date"], row["added_at"]
        for row in self._db.rows(
                f"""SELECT t.id, t.kind, t.next_season, t.next_unit, t.next_at, e.added_at FROM titles t JOIN entries e ON e.title_id = t.id
                    WHERE t.next_at >= ? AND t.kind <> 'movie' AND e.deleted_at IS NULL AND e.status IN ({marks})""", early, *statuses):
            number = row["next_unit"]
            spot = f"{row['next_season']}:{number}" if row["kind"] == "tv" else str(number) if number else f"at {row['next_at']}"
            if spot.startswith("at "):  # without a number, a new time may be the old release that was moved
                self._db.run("DELETE FROM alerts WHERE title_id = ? AND told_at IS NULL AND spot LIKE 'at %' AND spot <> ? AND at > ?",
                             row["id"], spot, now)
            plan[row["id"], spot] = row["next_at"], row["added_at"]
        # The first day of planned titles.
        if "planned" in statuses:
            for row in self._db.rows(
                    """SELECT t.id, t.start_date, e.added_at FROM titles t JOIN entries e ON e.title_id = t.id
                       WHERE e.status = 'planned' AND e.deleted_at IS NULL AND t.kind <> 'tv' AND t.next_at IS NULL
                       AND length(t.start_date) = 10 AND t.start_date BETWEEN ? AND ?""", early, today):
                plan[row["id"], "start"] = row["start_date"], row["added_at"]
        for (title_id, spot), (at, added) in plan.items():
            if at[:len(added)] < added[:len(at)]:
                continue  # it was out already when the user added the title
            self._db.run("INSERT INTO alerts (title_id, spot, at) VALUES (?, ?, ?) ON CONFLICT DO UPDATE SET at = excluded.at "
                         "WHERE told_at IS NULL AND (length(excluded.at) > 10 OR length(at) = 10)", title_id, spot, at)
        self._db.run("DELETE FROM alerts WHERE at < ?", _utc(moment - KEEP))


def _utc(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _time(at: str, moment: datetime) -> datetime:
    if len(at) == 10:
        return datetime.fromisoformat(at).replace(hour=MORNING, tzinfo=moment.tzinfo)
    return datetime.fromisoformat(at)


def _is_out(at: str, moment: datetime) -> bool:
    return _time(at, moment) <= moment


def _notice(rows: list[dict[str, Any]], moment: datetime) -> Notice | None:
    if not rows:
        return None

    def what(row: dict[str, Any]) -> str:
        spot, unit = row["spot"], UNITS[row["kind"]]
        if spot == "start":
            return ""
        if spot.startswith("at "):
            return f"A new {unit}"
        if ":" in spot:
            season, number = spot.split(":")
            return f"S{season} E{number}" + (f" · {row['episode']}" if row["episode"] else "")
        return f"{unit.capitalize()} {spot}"

    def name(row: dict[str, Any]) -> str:
        return row["own_name"] or row["name"]

    titles = {row["title_id"] for row in rows}
    if len(rows) == 1:
        row = rows[0]
        today = len(row["at"]) == 10 and row["at"] == moment.date().isoformat()
        text = f"{what(row)} {'comes out today' if today else 'is out'}".strip()
        return Notice(name(row), text[0].upper() + text[1:], f"#/title/{row['title_id']}")
    if len(titles) == 1:
        season = rows[0]["spot"].split(":")[0]
        return Notice(name(rows[0]), f"{len(rows)} new {UNITS[rows[0]['kind']] or 'release'}s" + (f" of season {season}" if rows[0]["kind"] == "tv" else ""),
                      f"#/title/{rows[0]['title_id']}")
    lines = list(dict.fromkeys(" · ".join(filter(None, (name(row), what(row).split(" · ")[0]))) for row in rows))
    return Notice(f"{len(lines)} new releases", "\n".join(lines[:4] + ([f"and {len(lines) - 4} more"] if len(lines) > 4 else [])), "#/dashboard")
