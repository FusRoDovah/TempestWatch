"""Deciding what changed where. Pure functions, so that every case can be tested."""

from __future__ import annotations

from typing import Any

FIELDS = ("status", "progress", "volumes", "rating", "repeats", "started", "completed")
State = dict[str, Any]


def merge(local: State, remote: State, base_local: State | None, base_remote: State | None,
          winner: str) -> tuple[State, State]:
    """Compare both sides with their state after the last sync.

    Returns the changes for the library and the changes for the service. `winner` ('local' or
    'remote') decides only fields that were changed on both sides. A service may store a value
    differently from what it was sent, so each side is compared with its own last state. That way
    such a difference is not mistaken for a change again and again.
    """
    to_local: State = {}
    to_remote: State = {}
    for field in FIELDS:
        if field not in local or field not in remote:
            continue
        here, there = local[field], remote[field]
        if here == there:
            continue
        if base_local is None or base_remote is None:  # first contact
            if not here and there:
                to_local[field] = there
            elif here and not there:
                to_remote[field] = here
            elif winner == "local":
                to_remote[field] = here
            else:
                to_local[field] = there
            continue
        changed_here = here != base_local.get(field)
        changed_there = there != base_remote.get(field)
        if changed_here and (not changed_there or winner == "local"):
            to_remote[field] = here
        elif changed_there:
            to_local[field] = there
    return to_local, to_remote
