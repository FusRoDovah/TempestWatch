"""The sync between two devices: two real libraries and a real, encrypted connection on this computer."""

import json

import pytest

from tempesttrack.core.errors import AppError
from tempesttrack.core.models import Meta
from tempesttrack.devices import link, state
from tempesttrack.devices.merge import merge_title
from tempesttrack.devices.service import Devices
from tempesttrack.services.backup import Backup
from tempesttrack.system.secrets import Secrets

from .conftest import World

HOST = "127.0.0.1"


class Device(World):
    def __init__(self, folder, name):
        folder.mkdir()
        super().__init__(folder)
        self.news = 0
        self.devices = Devices(self.db, self.library, self.settings, Secrets(folder / "keys.dat"), name, self._news, 0, HOST)

    def _news(self):
        self.news += 1

    def card(self, name):
        return next((card for card in self.library.cards() if card["name"] == name), None)

    def spans(self, title_id):
        return sorted((r["first"], r["last"]) for r in self.db.rows("SELECT first, last FROM history WHERE title_id = ?", title_id))

    def clock(self, title_id, moment):
        self.db.run("UPDATE entries SET updated_at = ? WHERE title_id = ?", moment, title_id)


@pytest.fixture
def pair(tmp_path):
    pc, phone = Device(tmp_path / "pc", "Desk"), Device(tmp_path / "phone", "Phone")
    yield pc, phone
    for one in (pc, phone):
        one.devices.close()
        one.db.close()


def connect(pc, phone):
    code = pc.devices.open_pairing()["code"]
    assert phone.devices.pair(f"{HOST}:{pc.devices.port}", code.lower()) == "Desk"


def same(pc, phone):
    assert state.read(pc.db) == state.read(phone.db)
    assert not pc.db.verify() and not phone.db.verify()


def test_everything_arrives_on_both_sides(pair):
    pc, phone = pair
    show, _ = pc.library.add(pc.show(), "current")
    pc.library.mark_episodes(show, 1, 1, True)
    pc.library.update(show, {"notes": "secret", "rating": 90})
    movie, _ = phone.library.add(Meta("movie", "tmdb", "5", "Dune", year=2021), "completed")
    own = phone.lists.create("Best")["id"]
    phone.lists.put(own, movie, True)
    connect(pc, phone)
    result = phone.devices.sync()
    assert (result["here"], result["there"]) == (1, 2) and result["name"] == "Desk"  # the title; the title and the list
    same(pc, phone)
    assert phone.card("Severance")["progress"] == 1 and len(phone.library.details(show)["episodes"]) == 5
    assert pc.card("Dune")["status"] == "completed" and pc.lists.get(own)["titles"] == [movie]
    assert phone.devices.sync() | {"left": 0} == {"name": "Desk", "here": 0, "there": 0, "left": 0}
    assert pc.news == phone.news == 1


def test_the_same_titles_added_on_both_devices_become_one(pair):
    pc, phone = pair
    here, _ = pc.library.add(pc.anime(), "current")
    there, _ = phone.library.add(phone.anime(), "current")
    pc.library.update(here, {"progress": 3})
    phone.library.update(there, {"favorite": True, "rating": 80})
    first, second = pc.lists.create("Best")["id"], phone.lists.create("best")["id"]
    pc.lists.put(first, here, True)
    phone.lists.put(second, there, True)
    connect(pc, phone)
    phone.devices.sync()
    same(pc, phone)
    card = phone.card("Frieren")
    assert len(phone.library.cards()) == 1 and card["id"] == here
    assert (card["progress"], card["favorite"], card["rating"]) == (3, True, 80)
    assert [row["name"] for row in phone.lists.all()["own"]] == ["best"] and phone.lists.get(first)["titles"] == [here]


def test_changes_of_different_fields_are_both_kept(pair):
    pc, phone = pair
    title, _ = pc.library.add(pc.anime(), "current")
    connect(pc, phone)
    phone.devices.sync()
    pc.library.update(title, {"rating": 70, "edits": {"name": "Frieren!"}})
    phone.library.step(title, 1)
    phone.library.update(title, {"notes": "nice", "edits": {"studio": "Mine"}})
    phone.devices.sync()
    same(pc, phone)
    card = pc.library.details(title)
    assert (card["name"], card["studio"], card["rating"], card["progress"], card["notes"]) == ("Frieren!", "Mine", 70, 1, "nice")


def test_whoever_got_further_wins_and_nothing_is_counted_twice(pair):
    pc, phone = pair
    title, _ = pc.library.add(pc.anime(), "current")
    pc.library.update(title, {"progress": 5})
    connect(pc, phone)
    phone.devices.sync()
    phone.library.step(title, 1)
    phone.library.step(title, 1)
    pc.library.step(title, 1)
    phone.clock(title, "2020-01-01T00:00:00Z")  # even if the phone's change is the older one
    phone.devices.sync()
    same(pc, phone)
    assert pc.card("Frieren")["progress"] == 7
    assert pc.spans(title) == [(1, 5), (6, 6), (7, 7)]
    phone.library.step(title, -1)  # going back is a change as well
    phone.devices.sync()
    same(pc, phone)
    assert pc.card("Frieren")["progress"] == 6 and pc.spans(title) == [(1, 5), (6, 6)]


def test_ticks_of_shows(pair):
    pc, phone = pair
    title, _ = pc.library.add(pc.show(), "current")
    for number in (1, 2):
        pc.library.mark_episodes(title, 1, number, True)
    connect(pc, phone)
    phone.devices.sync()
    pc.library.mark_episodes(title, 1, 2, False)
    pc.library.mark_episodes(title, 1, 3, True)
    phone.library.mark_episodes(title, 1, 3, True)
    phone.library.mark_episodes(title, 2, 1, True)
    phone.devices.sync()
    same(pc, phone)
    assert pc.library.watched_spots()[title] == {(1, 1), (1, 3), (2, 1)} and pc.card("Severance")["progress"] == 3
    assert pc.db.value("SELECT count(*) FROM history") == 3


def test_viewings_of_movies(pair):
    pc, phone = pair
    movie = Meta("movie", "tmdb", "5", "Dune", year=2021)
    here, _ = pc.library.add(movie, "completed")
    phone.library.add(movie, "completed")
    connect(pc, phone)
    phone.devices.sync()
    assert pc.card("Dune")["repeats"] == 0  # the same viewing, entered twice
    pc.library.add_viewing(here, "2024-01-01")
    phone.library.add_viewing(here, "2024-02-01")
    phone.devices.sync()
    same(pc, phone)
    assert pc.card("Dune")["repeats"] == 2
    for entry in phone.library.details(here)["history"]:
        phone.library.remove_viewing(entry["id"])
    phone.devices.sync()
    same(pc, phone)
    assert pc.card("Dune")["status"] == "planned"


def test_starting_again_is_one_change(pair):
    pc, phone = pair
    title, _ = pc.library.add(pc.anime(units=3), "completed")
    connect(pc, phone)
    phone.devices.sync()
    phone.library.start_again(title)
    phone.library.step(title, 1)
    pc.library.update(title, {"rating": 60})
    phone.devices.sync()
    same(pc, phone)
    card = pc.card("Frieren")
    assert (card["status"], card["progress"], card["round"], card["rewatching"], card["rating"]) == ("current", 1, 1, True, 60)


def test_removing_and_bringing_back(pair):
    pc, phone = pair
    title, _ = pc.library.add(pc.anime(), "current")
    connect(pc, phone)
    phone.devices.sync()
    phone.library.remove(title)
    phone.devices.sync()
    assert not pc.library.cards()
    pc.library.restore(title)
    phone.devices.sync()
    assert phone.card("Frieren")
    # Removed here, but watched there afterwards: it stays.
    pc.library.remove(title)
    pc.db.run("UPDATE entries SET deleted_at = '2020-01-01T00:00:00Z'")
    phone.library.step(title, 1)
    phone.devices.sync()
    same(pc, phone)
    assert pc.card("Frieren")["progress"] == 1


def test_an_empty_library_never_deletes_the_other_one(pair):
    pc, phone = pair
    title, _ = pc.library.add(pc.anime(), "current")
    pc.library.step(title, 1)
    connect(pc, phone)
    phone.devices.sync()
    old = Backup(phone.db, phone.library)
    tables = old.read(old.export_json())
    tables["history"] = []
    old.restore(tables, True)
    phone.devices.library_replaced()
    phone.devices.sync()
    assert pc.spans(title) == phone.spans(title) == [(1, 1)]  # missing in the backup, not deleted by the user
    phone.library.remove(title)
    phone.library.purge_removed()
    phone.devices.sync()
    same(pc, phone)
    assert pc.card("Frieren")


def test_what_changes_during_the_sync_is_not_lost(pair, monkeypatch):
    pc, phone = pair
    title, _ = pc.library.add(pc.anime(), "current")
    connect(pc, phone)
    phone.devices.sync()
    pc.library.update(title, {"rating": 90})
    merge = pc.devices._merge

    def slow(*values):
        phone.library.step(title, 1)  # the phone has sent its state already
        return merge(*values)
    monkeypatch.setattr(pc.devices, "_merge", slow)
    phone.devices.sync()
    monkeypatch.undo()
    assert phone.card("Frieren")["progress"] == 1
    phone.devices.sync()
    same(pc, phone)
    assert (pc.card("Frieren")["progress"], pc.card("Frieren")["rating"]) == (1, 90)


def test_a_sync_that_breaks_off_can_be_repeated(pair, monkeypatch):
    pc, phone = pair
    title, _ = pc.library.add(pc.anime(), "current")
    connect(pc, phone)
    phone.devices.sync()
    phone.library.step(title, 1)
    pc.library.update(title, {"rating": 90})

    def broken(*values):
        raise link.NotReachable("gone")
    monkeypatch.setattr(phone.devices, "_adopt", broken)
    with pytest.raises(AppError):
        phone.devices.sync()
    monkeypatch.undo()
    phone.devices.sync()
    same(pc, phone)
    assert (phone.card("Frieren")["progress"], phone.card("Frieren")["rating"]) == (1, 90)


def test_own_covers_stay_on_their_device(pair):
    pc, phone = pair
    title, _ = pc.library.add(pc.anime(), "current")
    pc.library.set_cover(title, "mine.png")
    connect(pc, phone)
    phone.devices.sync()
    phone.library.step(title, 1)
    phone.devices.sync()
    assert pc.card("Frieren")["cover"] == "covers/mine.png" and phone.card("Frieren")["cover"] is None


def test_items_of_lists(pair):
    pc, phone = pair
    titles = [pc.library.add(pc.anime(name, external_id=str(n)), "planned")[0] for n, name in enumerate("ABC", 1)]
    own = pc.lists.create("Best")["id"]
    for title in titles[:2]:
        pc.lists.put(own, title, True)
    connect(pc, phone)
    phone.devices.sync()
    pc.lists.put(own, titles[0], False)
    phone.lists.put(own, titles[2], True)
    phone.devices.sync()
    same(pc, phone)
    assert pc.lists.get(own)["titles"] == [titles[1], titles[2]]
    phone.lists.delete(own)
    pc.db.run("UPDATE lists SET updated_at = '2020-01-01T00:00:00Z'")
    phone.devices.sync()
    assert not pc.lists.all()["own"]


def test_newer_data_of_a_title_goes_along(pair):
    pc, phone = pair
    title, _ = pc.library.add(pc.show(seasons=(3,)), "current")
    connect(pc, phone)
    phone.devices.sync()
    phone.library.save_meta(phone.show(seasons=(3, 2)), title)
    phone.db.run("UPDATE titles SET fetched_at = '2999-01-01T00:00:00Z'")
    phone.devices.sync()
    assert len(pc.library.details(title)["episodes"]) == 5


# The connection

def test_only_with_the_code(pair):
    pc, phone = pair
    code = pc.devices.open_pairing()["code"]
    address = f"{HOST}:{pc.devices.port}"
    wrong = ("A" if code[0] != "A" else "B") + code[1:]
    for bad in (wrong, "short", "0" * 12):
        with pytest.raises(AppError):
            phone.devices.pair(address, bad)
    phone.devices.pair(address, f"{code[:4]}-{code[4:8]} {code[8:]}")
    with pytest.raises(AppError):  # once
        phone.devices.pair(address, code)
    assert [one["name"] for one in pc.devices.known()] == ["Phone"]


def test_a_forgotten_device_gets_nothing(pair):
    pc, phone = pair
    connect(pc, phone)
    pc.devices.forget(pc.devices.known()[0]["id"])
    with pytest.raises(AppError, match="does not know"):
        phone.devices.sync()
    pc.devices.listen()
    assert pc.devices.port is None  # nobody left to wait for


def test_nothing_is_open_without_devices(pair):
    pc, _ = pair
    pc.devices.listen()
    assert pc.devices.port is None
    pc.devices.open_pairing()
    assert pc.devices.port
    pc.devices.close_pairing()
    assert pc.devices.port is None


def test_devices_find_each_other(pair):
    pc, phone = pair
    connect(pc, phone)
    found = link.find(pc.devices.port, 0.5, (HOST,))
    assert [(one["name"], one["address"], one["port"]) for one in found] == [("Desk", HOST, pc.devices.port)]


def test_damaged_data_changes_nothing(pair, monkeypatch):
    pc, phone = pair
    title, _ = pc.library.add(pc.anime(), "current")
    connect(pc, phone)
    phone.devices.sync()
    before = state.read(pc.db)
    read = state.read

    def damaged(change):
        def reading(db):
            found = read(db)
            if db is phone.db:
                change(found["titles"][title])
            return found
        return reading
    for change in (lambda one: one["entry"].update(status="evil"), lambda one: one["entry"].update(extra=1),
                   lambda one: one["entry"].update(progress="7"), lambda one: one.pop("history"),
                   lambda one: one["history"].update(x={"id": "x"})):
        monkeypatch.setattr(state, "read", damaged(change))
        with pytest.raises(AppError):
            phone.devices.sync()
    monkeypatch.undo()
    assert state.read(pc.db) == before


def test_keys_are_not_in_a_backup(pair):
    pc, phone = pair
    connect(pc, phone)
    text = Backup(pc.db, pc.library).export_json().decode()
    assert "devices" not in json.loads(text)["tables"] and pc.devices._note("id") not in text


def test_long_ranges_that_overlap():
    entry = {"status": "current", "progress": 12, "volumes": 0, "rating": None, "notes": "", "favorite": 0, "repeats": 0, "rewatching": 0,
             "round": 0, "started": None, "completed": None, "edits": {}, "added_at": "1", "updated_at": "1", "progressed_at": None, "deleted_at": None}

    def row(ident, first, last, at):
        return {"id": ident, "unit": "episode", "season": None, "first": first, "last": last, "round": 0, "at": at, "created_at": "1"}
    here = {"entry": entry, "history": {"a": row("a", 1, 12, None)}}
    there = {"entry": {**entry, "progress": 8}, "history": {"b": row("b", 5, 6, "2024-01-01T00:00:00Z"), "c": row("c", 7, 8, "2024-01-02T00:00:00Z")}}
    merged = merge_title("anime", here, there, None)
    spans = sorted((one["first"], one["last"], one["at"] is not None) for one in merged["history"].values())
    if merged["entry"]["progress"] == 12:
        assert spans == [(1, 4, False), (5, 6, True), (7, 8, True), (9, 12, False)]
    else:
        assert spans == [(1, 4, False), (5, 6, True), (7, 8, True)]
    assert merge_title("anime", merged, merged, merged) == merged


def test_the_app_on_a_phone(tmp_path):
    from types import SimpleNamespace

    from tempesttrack.api import Api

    colors, saved = [], []

    def deliver(file):
        saved.append(file.read_bytes())
        return "backup.json"

    device = SimpleNamespace(name="Phone", cipher=(lambda data: data[::-1],) * 2, screen=colors.append, deliver=deliver)
    phone = Api(tmp_path / "phone", open_url=lambda url: None, device=device)
    pc = Api(tmp_path / "pc", open_url=lambda url: None)
    try:
        assert phone.boot()["platform"] == "android" and pc.boot()["platform"] == "windows"
        assert phone.devices()["name"] == "Phone"
        for color in ("#080F11", "red", "#080F11; x"):
            phone.device_screen(color)
            pc.device_screen(color)
        assert colors == ["#080F11"]
        assert phone.export("json") == {"path": "backup.json", "missing": 0} and json.loads(saved[0])["app"] == "TempestTrack"
        phone._secrets.set("some", "secret")
        assert b"secret" not in (tmp_path / "phone" / "keys.dat").read_bytes()
        assert phone._secrets.get("some") == "secret"
        phone._settings.set("online", False)
        phone._visit()  # without a computer it does nothing special
        with pytest.raises(AppError, match="settings of the phone"):
            phone.test_notice()
    finally:
        phone._close()
        pc._close()
