"""Reading and writing the part of the library that devices share: what the user recorded, and the data of the titles.

Settings, accounts, own cover pictures and video files belong to one device and are never part of it.
"""

from __future__ import annotations

import json
from typing import Any

from tempesttrack.core.errors import AppError
from tempesttrack.core.models import KINDS, check_status
from tempesttrack.storage.database import Database

Row = dict[str, Any]
State = dict[str, dict[str, Row]]
DETAILS = ("title_names", "title_genres", "external_ids", "episodes", "relations", "relations_checked")
REPLACED = ("title_genres", "episodes", "relations")  # the others are only added to
TITLE_LINKS = ("title_names", "title_genres", "external_ids", "episodes", "relations", "relations_checked", "entries", "history",
               "list_items", "sync_links", "video_links", "alerts", "player_links", "read_links")


def read(db: Database) -> State:
    """Everything the user recorded: {"titles": {id: {entry, history}}, "lists": {id: {list, items}}}."""
    titles: dict[str, Row] = {}
    for row in db.rows("SELECT * FROM entries"):
        ident = row.pop("title_id")
        row["edits"] = json.loads(row["edits"])
        row["edits"].pop("cover_file", None)
        titles[ident] = {"entry": row, "history": {}}
    for row in db.rows("SELECT * FROM history"):
        if row["title_id"] in titles:
            titles[row.pop("title_id")]["history"][row["id"]] = row
    lists = {row["id"]: {"list": row, "items": {}} for row in db.rows("SELECT * FROM lists")}
    for row in db.rows("SELECT * FROM list_items"):
        lists[row.pop("list_id")]["items"][row.pop("title_id")] = row
    return {"titles": titles, "lists": lists}


def write_title(db: Database, ident: str, side: Row, old: Row | None) -> None:
    entry = dict(side["entry"])
    cover = old and db.value("SELECT json_extract(edits, '$.cover_file') FROM entries WHERE title_id = ?", ident)
    entry["edits"] = json.dumps({**entry["edits"], **({"cover_file": cover} if cover else {})}, ensure_ascii=False)
    if old:
        db.update("entries", "title_id", ident, entry)
    else:
        db.insert("entries", {"title_id": ident, **entry})
    before = old["history"] if old else {}
    for key in before.keys() - side["history"].keys():
        db.run("DELETE FROM history WHERE id = ?", key)
    for key, row in side["history"].items():
        if before.get(key) != row:
            db.insert("history", {**row, "title_id": ident}, "INSERT OR REPLACE")


def write_list(db: Database, ident: str, side: Row, old: Row | None) -> None:
    row = dict(side["list"])
    if row["cover_title_id"] and not db.value("SELECT 1 FROM titles WHERE id = ?", row["cover_title_id"]):
        row["cover_title_id"] = None
    if old:
        db.update("lists", "id", ident, row)
    else:
        db.insert("lists", row)
    if old and old["items"] == side["items"]:
        return
    db.run("DELETE FROM list_items WHERE list_id = ?", ident)
    for title, item in side["items"].items():
        db.run("INSERT INTO list_items (list_id, title_id, position, added_at) SELECT ?, id, ?, ? FROM titles WHERE id = ?",
               ident, item["position"], item["added_at"], title)


# Data of the titles

def index(db: Database) -> dict[str, Row]:
    """What is needed to find the same title on another device, and to see whose data is newer."""
    found = {row.pop("id"): {**row, "ids": {}} for row in db.rows("SELECT id, kind, name, year, format, source, fetched_at FROM titles "
                                                                 "WHERE id IN (SELECT title_id FROM entries)")}
    for row in db.rows("SELECT title_id, provider, external_id FROM external_ids"):
        if row["title_id"] in found:
            found[row["title_id"]]["ids"][row["provider"]] = row["external_id"]
    return found


def read_data(db: Database, ident: str) -> Row:
    title = db.row("SELECT * FROM titles WHERE id = ?", ident)
    if not title:
        raise AppError("The library has changed in the meantime. Please sync again.")
    del title["cover_file"]
    return {"title": title, **{table: [{key: value for key, value in row.items() if key != "title_id"}
                                      for row in db.rows(f"SELECT * FROM {table} WHERE title_id = ?", ident)] for table in DETAILS}}


def write_data(db: Database, ident: str, data: Row) -> None:
    title = {**data["title"], "id": ident}
    old = db.row("SELECT cover_url FROM titles WHERE id = ?", ident)
    if old:
        if old["cover_url"] != title["cover_url"]:
            title["cover_file"] = None  # loaded again by the cover service
        del title["created_at"], title["kind"]
        db.update("titles", "id", ident, title)
        for table in REPLACED:
            db.run(f"DELETE FROM {table} WHERE title_id = ?", ident)
    else:
        db.insert("titles", title)
    for table in DETAILS:
        for row in data[table]:
            db.insert(table, {**row, "title_id": ident}, "INSERT OR REPLACE" if table == "relations_checked" else "INSERT OR IGNORE")


def rename_title(db: Database, old: str, new: str) -> None:
    """Both devices call a title the same from now on. Inside a transaction."""
    db.run("PRAGMA defer_foreign_keys = ON")
    db.run("DELETE FROM titles WHERE id = ? AND id NOT IN (SELECT title_id FROM entries)", new)
    db.run("UPDATE titles SET id = ? WHERE id = ?", new, old)
    for table in TITLE_LINKS:
        db.run(f"UPDATE {table} SET title_id = ? WHERE title_id = ?", new, old)
    db.run("UPDATE lists SET cover_title_id = ? WHERE cover_title_id = ?", new, old)


def rename_list(db: Database, old: str, new: str) -> None:
    db.run("PRAGMA defer_foreign_keys = ON")
    db.run("UPDATE lists SET id = ? WHERE id = ?", new, old)
    db.run("UPDATE list_items SET list_id = ? WHERE list_id = ?", new, old)


# Checks. The other device is paired, but its program may be another version or its file damaged.

def _row(row: Any, columns: set[str], exact: bool = True) -> bool:
    return isinstance(row, dict) and (set(row) == columns if exact else set(row) <= columns)


def check_state(db: Database, state: Any) -> State:
    entry = set(db.columns("entries")) - {"title_id"}
    history = set(db.columns("history")) - {"title_id"}
    list_ = set(db.columns("lists"))
    item = set(db.columns("list_items")) - {"list_id", "title_id"}
    try:
        good = all(isinstance(key, str) and _row(side["entry"], entry) and isinstance(side["entry"]["edits"], dict)
                   and all(_row(row, history) and row["id"] == at and _numbers(row, "first", "last", "round")
                           and 0 <= row["first"] <= row["last"] <= 100_000 for at, row in side["history"].items())
                   and _numbers(side["entry"], "progress", "round", "repeats", "volumes")
                   for key, side in state["titles"].items()) \
            and all(_row(side["list"], list_) and side["list"]["id"] == key and all(_row(row, item) for row in side["items"].values())
                    for key, side in state["lists"].items())
    except (KeyError, TypeError, AttributeError):
        good = False
    if not good:
        raise AppError("The data of the other device does not fit. Please update TempestTrack on both devices.")
    return state


def _numbers(row: Row, *keys: str) -> bool:
    return all(isinstance(row[key], int) and not isinstance(row[key], bool) for key in keys)


def check_data(db: Database, data: Any) -> dict[str, Row]:
    title = set(db.columns("titles")) - {"cover_file"}
    details = {table: set(db.columns(table)) - {"title_id"} for table in DETAILS}
    try:
        good = all(_row(one["title"], title) and one["title"]["kind"] in KINDS
                   and all(_row(row, columns) for table, columns in details.items() for row in one[table]) for one in data.values())
    except (KeyError, TypeError, AttributeError):
        good = False
    if not good:
        raise AppError("The data of the other device does not fit. Please update TempestTrack on both devices.")
    return data


def check_kind_of(state: State, kinds: dict[str, str]) -> None:
    for ident, side in state["titles"].items():
        check_status(kinds.get(ident, ""), side["entry"]["status"])
