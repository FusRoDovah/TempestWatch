"""What two devices recorded about the same title or list, made into one. Pure functions, so that every case can be tested.

A side is {"entry": row, "history": {id: row}} for a title, {"list": row, "items": {title: row}} for a list. `base` is what both
sides had after their last sync, or None if they never met. What only one side changed is taken from there. What both
changed is decided by the newer change, except for progress, which is taken from whoever got further.
"""

from __future__ import annotations

import json
from typing import Any
from uuid import NAMESPACE_OID, uuid5

Row = dict[str, Any]
PLAIN = ("status", "volumes", "rating", "notes", "favorite", "repeats", "rewatching", "round", "started", "completed")
# Belong together: starting again changes all of them.
RUN = ("status", "progress", "volumes", "rewatching", "repeats", "round")
_NONE = object()


def _choose(here: Any, there: Any, base: Any, there_is_newer: bool) -> Any:
    """`base` is _NONE without a last sync."""
    if here == there:
        return here
    if base is _NONE:
        if not here or not there:
            return here or there
    elif here == base:
        return there
    elif there == base:
        return here
    return there if there_is_newer else here


def merge_title(kind: str, here: Row, there: Row, base: Row | None) -> Row:
    a, b, old = here["entry"], there["entry"], base["entry"] if base else None
    newer = (b["updated_at"], _text(b)) > (a["updated_at"], _text(a))
    before = lambda key: old.get(key) if old else _NONE  # noqa: E731
    entry = {key: _choose(a[key], b[key], before(key), newer) for key in PLAIN}
    entry["progress"] = _progress(a["progress"], b["progress"], before("progress"), newer)
    if a["round"] != b["round"]:
        further = a if a["round"] > b["round"] else b
        entry |= {key: further[key] for key in RUN}
    entry["edits"] = _edits(a["edits"], b["edits"], old and old["edits"], newer)
    entry["added_at"] = min(a["added_at"], b["added_at"])
    entry["updated_at"] = max(a["updated_at"], b["updated_at"])
    entry["progressed_at"] = max(a["progressed_at"] or "", b["progressed_at"] or "") or None
    entry["deleted_at"] = _deleted(here, there, base)
    history = _history(here["history"], there["history"], base and base["history"], newer)
    return {"entry": entry, "history": _tidy(kind, entry, history, bool(here["history"] or there["history"]), base is None)}


def _text(row: Row) -> str:
    return json.dumps(row, sort_keys=True)


def _progress(here: int, there: int, base: Any, there_is_newer: bool) -> int:
    if base is not _NONE and here > base and there > base:
        return max(here, there)
    return _choose(here, there, base, there_is_newer)


def _edits(here: Row, there: Row, base: Row | None, there_is_newer: bool) -> Row:
    found = {}
    for key in sorted({*here, *there}):
        mine, other = here.get(key, _NONE), there.get(key, _NONE)
        if base is None:  # a correction that only one side has is no deletion on the other
            value = other if mine is _NONE else mine if other is _NONE else _choose(mine, other, _NONE, there_is_newer)
        else:
            value = _choose(mine, other, base.get(key, _NONE), there_is_newer) if key in base else (
                other if mine is _NONE else mine if other is _NONE or not there_is_newer else other)
        if value is not _NONE:
            found[key] = value
    return found


def _deleted(here: Row, there: Row, base: Row | None) -> str | None:
    a, b = here["entry"]["deleted_at"], there["entry"]["deleted_at"]
    if bool(a) == bool(b):
        return a and max(a, b)
    gone, kept = (here, there) if a else (there, here)
    if base and base["entry"]["deleted_at"]:
        return None  # it was brought back
    touched = base is None or kept != base
    return None if touched and kept["entry"]["updated_at"] > gone["entry"]["deleted_at"] else gone["entry"]["deleted_at"]


def _history(here: dict[str, Row], there: dict[str, Row], base: dict[str, Row] | None, there_is_newer: bool) -> dict[str, Row]:
    found = {}
    for key in {*here, *there}:
        if key in here and key in there:
            found[key] = _choose(here[key], there[key], (base or {}).get(key, _NONE), there_is_newer)
        elif not base or key not in base:  # otherwise the other side has deleted it since
            found[key] = here.get(key) or there[key]
    return found


def _order(row: Row) -> tuple[Any, ...]:
    """Rows with a time say more than rows without one."""
    return row["at"] is None, row["at"] or "", row["created_at"], row["id"]


def _tidy(kind: str, entry: Row, history: dict[str, Row], had: bool, first: bool) -> dict[str, Row]:
    """Both sides may have recorded the same episode. Afterwards history and progress fit together again."""
    rows = sorted(history.values(), key=_order)
    if kind == "movie":
        if first:  # the same viewing, entered on both devices
            days: dict[str, Row] = {}
            for row in rows:
                days.setdefault((row["at"] or "")[:10], row)
            rows = list(days.values())
        if had:
            latest = max((row["at"] or "" for row in rows), default="")
            entry |= {"progress": min(len(rows), 1), "repeats": max(0, len(rows) - 1), "completed": latest[:10] or None,
                      "status": "completed" if rows else "planned"}
        return {row["id"]: row for row in rows}
    result: dict[str, Row] = {}
    ticks: dict[tuple[int, int, int], Row] = {}
    taken: dict[int, set[int]] = {}
    for row in rows:
        if row["season"] is not None:
            ticks.setdefault((row["round"], row["season"], row["first"]), row)
            continue
        last = min(row["last"], entry["progress"]) if row["round"] == entry["round"] else row["last"]
        known = taken.setdefault(row["round"], set())
        free = [number for number in range(row["first"], last + 1) if number not in known]
        known.update(free)
        for at, (start, end) in enumerate(_runs(free)):
            ident = row["id"] if not at else str(uuid5(NAMESPACE_OID, f"{row['id']}:{start}"))
            result[ident] = {**row, "id": ident, "first": start, "last": end}
    if ticks or any(row["season"] is not None for row in rows):
        entry["progress"] = sum(1 for round_, season, _ in ticks if round_ == entry["round"] and season > 0)
    return result | {row["id"]: row for row in ticks.values()}


def _runs(numbers: list[int]) -> list[tuple[int, int]]:
    runs: list[tuple[int, int]] = []
    for number in numbers:
        if runs and runs[-1][1] == number - 1:
            runs[-1] = runs[-1][0], number
        else:
            runs.append((number, number))
    return runs


def merge_list(here: Row, there: Row, base: Row | None) -> Row:
    newer = (there["list"]["updated_at"], _text(there["list"])) > (here["list"]["updated_at"], _text(here["list"]))
    first, second = (there, here) if newer else (here, there)
    if here["items"] == there["items"]:
        return {"list": first["list"], "items": first["items"]}
    known = base["items"] if base else {}
    items = {}
    for side, other in ((first, second), (second, first)):
        for title, row in sorted(side["items"].items(), key=lambda item: item[1]["position"]):
            if title in items or (title in known and title not in other["items"]):
                continue
            items[title] = {**row, "position": len(items) + 1}
    return {"list": first["list"], "items": items}
