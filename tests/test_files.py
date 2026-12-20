import gzip
import json

import pytest

from tempestwatch.core.errors import AppError
from tempestwatch.core.models import Meta
from tempestwatch.services import mal_xml
from tempestwatch.services.backup import Backup
from tempestwatch.storage.database import Database
from tests.conftest import World

XML = b"""<?xml version="1.0" encoding="UTF-8" ?><myanimelist><myinfo><user_export_type>1</user_export_type></myinfo>
<anime><series_animedb_id>52991</series_animedb_id><series_title><![CDATA[Sousou no Frieren]]></series_title>
<series_episodes>28</series_episodes><my_watched_episodes>22</my_watched_episodes><my_start_date>2023-10-00</my_start_date>
<my_finish_date>0000-00-00</my_finish_date><my_score>9</my_score><my_status>Watching</my_status>
<my_times_watched>0</my_times_watched><my_comments><![CDATA[nice]]></my_comments></anime></myanimelist>"""


def test_mal_roundtrip(world, tmp_path):
    rows = mal_xml.parse(gzip.compress(XML))
    assert mal_xml.preview(world.library, rows)["new"] == 1
    assert mal_xml.load(world.db, world.library, rows, False) == 1
    card = world.library.cards()[0]
    assert (card["progress"], card["rating"], card["status"], card["started"], card["completed"], card["has_notes"]) \
        == (22, 90, "current", "2023-10", None, True)
    assert mal_xml.load(world.db, world.library, rows, False) == 0  # a second time changes nothing
    world.library.add_manual("anime", {"name": "Mine"})
    data, written, missing = mal_xml.export(world.db, world.library, "anime")
    assert (written, missing) == (1, 1)
    meta, fields, _ = mal_xml.parse(data)[0]
    assert (meta.external_id, fields["progress"], fields["rating"], fields["started"]) == ("52991", 22, 90, "2023-10")


@pytest.mark.parametrize("data", [b"", b"<a/>", b"<myanimelist/>", b"\x1f\x8bxx", b"<!DOCTYPE x [<!ENTITY a 'b'>]><myanimelist/>"])
def test_bad_lists(data):
    with pytest.raises(AppError):
        mal_xml.parse(data)


def filled(world):
    title, _ = world.library.add(world.anime(genres=["Fantasy"], ids={"anilist": "5"}))
    world.library.update(title, {"progress": 4, "rating": 88, "notes": "=1+1", "edits": {"name": "Mine"}})
    show, _ = world.library.add(world.show())
    world.library.mark_episodes(show, 1, None, True)
    made = world.lists.create("Best")
    world.lists.put(made["id"], title, True)
    world.settings.set("theme", "light")
    return title, show


def test_backup_replaces_completely(world, tmp_path):
    title, show = filled(world)
    data = Backup(world.db, world.library).export_json()
    (tmp_path / "other").mkdir()
    other = World(tmp_path / "other")
    other.library.add(world.anime("Gone", external_id="99"))
    backup = Backup(other.db, other.library)
    tables = backup.read(data)
    assert backup.preview(tables)["new"] == 2
    assert backup.restore(tables, True) == 2
    assert {card["id"] for card in other.library.cards()} == {title, show}
    assert other.library.details(title)["notes"] == "=1+1"
    assert other.library.card(show)["progress"] == 3
    assert other.settings.get("theme") == "light" and other.lists.all()["own"][0]["count"] == 1
    assert list(other.db.copies_dir.glob("*before-restore.db"))
    other.db.close()


def test_backup_adds_only_what_is_missing(world, tmp_path):
    filled(world)
    data = Backup(world.db, world.library).export_json()
    (tmp_path / "other").mkdir()
    other = World(tmp_path / "other")
    mine, _ = other.library.add(Meta("anime", "anilist", "5", "Frieren"))
    other.library.update(mine, {"progress": 20})
    backup = Backup(other.db, other.library)
    assert backup.restore(backup.read(data), False) == 1
    assert other.library.card(mine)["progress"] == 20 and len(other.library.cards()) == 2
    assert other.lists.get(other.lists.all()["own"][0]["id"])["titles"] == [mine]
    assert other.db.verify() == []
    other.db.close()


def test_damaged_backups_change_nothing(world):
    filled(world)
    backup = Backup(world.db, world.library)
    good = json.loads(backup.export_json())

    def broken(change):
        copy = json.loads(json.dumps(good))
        change(copy)
        return json.dumps(copy).encode()
    for data in (b"", b"[]", b"{}", broken(lambda b: b.update(format=99)),
                 broken(lambda b: b["tables"]["entries"][0].update(status="x")),
                 broken(lambda b: b["tables"]["titles"][0].update({"x; DROP TABLE titles": 1})),
                 broken(lambda b: b["tables"]["titles"][0].update(cover_file="../../x.png"))):
        with pytest.raises(AppError):
            backup.read(data)
    tables = backup.read(broken(lambda b: b["tables"]["history"][0].update(title_id="nobody")))
    with pytest.raises(Exception):
        backup.restore(tables, True)
    assert len(world.library.cards()) == 2


def test_csv_is_safe_for_spreadsheets(world):
    filled(world)
    text = Backup(world.db, world.library).export_csv().decode("utf-8-sig")
    assert "'=1+1" in text and "8.8" in text and "Best" in text


def test_snapshots_are_complete(world):
    filled(world)
    copy = Database(world.db.snapshot("test"))
    assert copy.value("SELECT count(*) FROM entries") == 2
    copy.close()
