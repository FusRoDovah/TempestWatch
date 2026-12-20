import threading

import pytest

from tempestwatch.core.errors import AppError
from tempestwatch.core.models import Meta
from tempestwatch.sync.account import Account, AniListAccount, RemoteEntry
from tempestwatch.sync.engine import SyncEngine
from tempestwatch.sync.merge import merge

BASE = {"status": "current", "progress": 5, "rating": None, "repeats": 0, "started": None, "completed": None}


class FakeAccount(Account):
    id = "anilist"
    name = "AniList"
    kinds = ("anime",)

    def __init__(self):
        self.entries = {}
        self.pushed = []
        self.fail = set()

    def put(self, ident, name, updated="2020-01-01T00:00:00Z", **state):
        self.entries[ident] = RemoteEntry(Meta("anime", "anilist", ident, name, units=12, year=2020), {**BASE, **state}, updated)

    def pull(self, kind, user=None):
        return [RemoteEntry(e.meta, dict(e.state), e.updated) for e in self.entries.values()]

    state_of = AniListAccount.state_of

    def find(self, kind, mal_id):
        return {"77": "7"}.get(mal_id)

    def push(self, kind, remote_id, changes, again=False):
        if remote_id in self.fail:
            raise AppError("no")
        self.pushed.append((remote_id, dict(changes)))
        if remote_id not in self.entries:
            self.put(remote_id, "new", status="planned", progress=0)
        state = self.entries[remote_id].state
        state.update(changes)
        state["progress"] = min(state["progress"], 12)  # services correct values
        return dict(state)


@pytest.fixture
def sync(world):
    world.account = FakeAccount()
    world.engine = SyncEngine(world.db, world.library, world.settings)

    def run(user=None):
        plan = world.engine.plan(world.account, user)
        counts = plan.summary()["counts"]
        return counts, world.engine.apply(plan, lambda done, total: None, threading.Event())
    world.run = run
    return world


def test_merge():
    here, there = {**BASE, "progress": 7}, {**BASE, "rating": 80}
    assert merge(here, there, BASE, BASE, "local") == ({"rating": 80}, {"progress": 7})
    both = {**BASE, "progress": 9}
    assert merge(here, both, BASE, BASE, "local") == ({}, {"progress": 7})
    assert merge(here, both, BASE, BASE, "remote") == ({"progress": 9}, {})
    # First contact: empty fields are filled, whoever wins.
    assert merge({**BASE, "progress": 0, "started": "2020"}, BASE, None, None, "local") == ({"progress": 5}, {"started": "2020"})
    # A value that the service stored differently is no change.
    assert merge({**BASE, "progress": 13}, {**BASE, "progress": 12}, {**BASE, "progress": 13}, {**BASE, "progress": 12}, "local") == ({}, {})


def test_first_sync_imports_and_second_is_quiet(sync):
    sync.account.put("1", "One", rating=85, started="2020-01")
    counts, _ = sync.run()
    assert counts["add_local"] == 1
    card = sync.library.cards()[0]
    assert (card["progress"], card["rating"], card["started"], card["status"]) == (5, 85, "2020-01", "current")
    assert sum(day["episode"] for day in sync.stats.activity(7)) == 0
    counts, _ = sync.run()
    assert counts["same"] == 1 and sync.account.pushed == []


def test_both_directions(sync):
    sync.account.put("1", "One")
    sync.run()
    title = sync.library.cards()[0]["id"]
    sync.library.step(title, 1)
    sync.account.entries["1"].state["rating"] = 70
    sync.run()
    assert sync.account.pushed == [("1", {"progress": 6, "started": sync.library.card(title)["started"]})]
    assert sync.library.card(title)["rating"] == 70
    assert sync.run()[0]["same"] == 1


def test_newest_wins(sync):
    sync.account.put("1", "One")
    sync.run()
    title = sync.library.cards()[0]["id"]
    sync.library.update(title, {"rating": 50})
    sync.account.entries["1"].state["rating"] = 90
    sync.account.entries["1"].updated = "2999-01-01T00:00:00Z"
    sync.run()
    assert sync.library.card(title)["rating"] == 90
    sync.account.entries["1"].updated = "2000-01-01T00:00:00Z"
    sync.account.entries["1"].state["rating"] = 10
    sync.library.update(title, {"rating": 55})
    sync.run()
    assert sync.account.entries["1"].state["rating"] == 55


def test_local_titles_are_sent(sync):
    sync.library.add(Meta("anime", "kitsu", "9", "Seven", ids={"mal": "77"}), "current")
    sync.library.add(Meta("anime", "kitsu", "10", "Eight", ids={"anilist": "8"}))
    sync.library.add_manual("anime", {"name": "Home video"})
    counts, result = sync.run()
    assert (counts["add_remote"], counts["skipped"], result["problems"]) == (2, 1, [])
    assert {ident for ident, _ in sync.account.pushed} == {"7", "8"}
    assert sync.run()[0]["same"] == 2


def test_nothing_is_deleted_or_brought_back(sync):
    sync.account.put("1", "One")
    sync.account.put("2", "Two")
    sync.run()
    cards = {card["name"]: card["id"] for card in sync.library.cards()}
    sync.library.remove(cards["One"])
    del sync.account.entries["2"]
    counts, _ = sync.run()
    assert counts["skipped"] == 2 and sync.account.pushed == []
    assert [card["name"] for card in sync.library.cards()] == ["Two"]


def test_failed_push_is_tried_again(sync):
    sync.account.put("1", "One")
    sync.run()
    title = sync.library.cards()[0]["id"]
    sync.library.update(title, {"progress": 8})
    sync.account.fail = {"1"}
    assert sync.run()[1]["problems"] == ["One: no"]
    sync.account.fail = set()
    sync.run()
    assert sync.account.entries["1"].state["progress"] == 8


def test_corrected_values_do_not_loop(sync):
    sync.account.put("1", "One")
    sync.run()
    title = sync.library.cards()[0]["id"]
    sync.library.update(title, {"progress": 13})
    sync.run()
    assert sync.library.card(title)["progress"] == 13 and sync.run()[0]["same"] == 1


def test_public_list_is_only_read(sync):
    sync.account.put("1", "One")
    title, _ = sync.library.add(Meta("anime", "anilist", "1", "One"))
    sync.library.update(title, {"progress": 2})
    sync.library.add(Meta("anime", "anilist", "5", "Five"))
    counts, _ = sync.run("somebody")
    assert counts["add_remote"] == counts["change_remote"] == 0
    assert sync.account.pushed == [] and sync.library.card(title)["progress"] == 5
    assert sync.db.value("SELECT count(*) FROM sync_links") == 0


def test_changes_after_the_preview_survive(sync):
    sync.account.put("1", "One")
    sync.run()
    title = sync.library.cards()[0]["id"]
    sync.account.entries["1"].state["progress"] = 9
    plan = sync.engine.plan(sync.account)
    sync.library.update(title, {"progress": 11})
    sync.engine.apply(plan, lambda done, total: None, threading.Event())
    assert sync.library.card(title)["progress"] == 11
    sync.run()
    assert sync.account.entries["1"].state["progress"] == 11
