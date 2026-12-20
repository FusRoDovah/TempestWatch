import sqlite3

import pytest

from tempestwatch.core.errors import AppError
from tempestwatch.core.models import Meta, check_date, fold, today
from tempestwatch.storage.database import Database


def test_steps_start_and_complete_a_title(world):
    title, new = world.library.add(world.anime(units=3))
    assert new
    card = world.library.step(title, 1)
    assert (card["status"], card["progress"], card["started"]) == ("current", 1, today())
    card = world.library.update(title, {"progress": 3})
    assert (card["status"], card["completed"]) == ("completed", today())
    card = world.library.step(title, 1)
    assert card["progress"] == 3  # finished titles have no more episodes
    card = world.library.step(title, -1)
    assert (card["status"], card["completed"], card["progress"]) == ("current", None, 2)
    assert sum(day["episode"] for day in world.stats.activity(7)) == 2


def test_unknown_and_growing_totals(world):
    title, _ = world.library.add(world.anime(units=None, release_status="ongoing"))
    assert world.library.update(title, {"progress": 1100})["status"] == "current"
    other, _ = world.library.add(world.anime("Other", units=12, external_id="2", release_status="ongoing"))
    card = world.library.update(other, {"progress": 13})  # the service is behind
    assert (card["progress"], card["status"]) == (13, "current")


def test_completing_fills_progress_without_inventing_activity(world):
    title, _ = world.library.add(world.anime())
    card = world.library.update(title, {"status": "completed"})
    assert card["progress"] == 28
    assert sum(day["episode"] for day in world.stats.activity(7)) == 0
    assert world.stats.overview()["kinds"]["anime"]["units"] == 28


def test_rewatching_keeps_the_first_run(world):
    title, _ = world.library.add(world.anime(units=2), "completed")
    card = world.library.start_again(title)
    assert (card["progress"], card["status"], card["rewatching"], card["repeats"]) == (0, "current", True, 0)
    world.library.step(title, 1)
    assert world.stats.overview()["kinds"]["anime"]["units"] == 3
    card = world.library.step(title, 1)
    assert (card["status"], card["repeats"], card["rewatching"]) == ("completed", 1, False)
    assert world.stats.overview()["kinds"]["anime"]["units"] == 4


def test_show_episodes_and_seasons(world):
    title, _ = world.library.add(world.show(release_status="finished"))
    card = world.library.mark_episodes(title, 1, None, True)
    assert (card["progress"], card["next_episode"]["season"], card["next_episode"]["number"]) == (3, 2, 1)
    card = world.library.mark_episodes(title, 1, 2, False)
    assert (card["progress"], card["next_episode"]["number"]) == (2, 2)
    card = world.library.step(title, 1)  # fills the gap first
    assert card["next_episode"]["season"] == 2
    card = world.library.update(title, {"status": "completed"})
    assert (card["progress"], card["next_episode"]) == (5, None)
    with pytest.raises(AppError):
        world.library.mark_episodes(title, 9, 1, True)


def test_unaired_episodes_are_not_completed(world):
    title, _ = world.library.add(world.show(air_date="2999-01-01", release_status="ongoing"))
    assert world.library.update(title, {"status": "completed"})["progress"] == 0


def test_manual_show_turns_into_ticks_when_episodes_become_known(world):
    title, _ = world.library.add_manual("tv", {"name": "Severance"})
    world.library.update(title, {"progress": 4})
    world.library.merge_meta(title, world.show())
    card = world.library.card(title)
    assert (card["progress"], card["next_episode"]["season"], card["next_episode"]["number"]) == (4, 2, 2)


def test_refresh_keeps_watched_episodes_and_personal_data(world):
    title, _ = world.library.add(world.show())
    world.library.mark_episodes(title, 2, None, True)
    world.library.update(title, {"rating": 91, "notes": "great", "edits": {"name": "My name"}})
    world.library.save_meta(world.show(seasons=(3,)), title)
    card = world.library.details(title)
    assert (card["progress"], card["rating"], card["notes"], card["name"]) == (2, 91, "great", "My name")
    assert len(card["episodes"]) == 5


def test_correction_can_be_taken_back(world):
    title, _ = world.library.add(world.anime())
    assert world.library.update(title, {"edits": {"units": 30}})["units"] == 30
    assert world.library.details(title)["edited"] == ["units"]
    world.library.update(title, {"edits": {"units": 28}})
    assert world.library.details(title)["edited"] == []


def test_movie_viewings(world):
    title, _ = world.library.add_manual("movie", {"name": "Dune", "year": 2021, "runtime": 155})
    card = world.library.update(title, {"status": "completed"})
    assert (card["status"], card["repeats"]) == ("completed", 0)
    card = world.library.add_viewing(title, "2022-03-04")
    assert (card["repeats"], card["completed"]) == (1, today())
    history = world.library.details(title)["history"]
    for entry in history:
        card = world.library.remove_viewing(entry["id"])
    assert card["status"] == "planned"
    with pytest.raises(AppError):
        world.library.update(title, {"status": "paused"})


def test_duplicates(world):
    title, _ = world.library.add(world.anime(ids={"anilist": "154587"}))
    assert world.library.add(Meta("anime", "anilist", "154587", "Sousou no Frieren")) == (title, False)
    assert world.library.add(Meta("anime", "other", "7", "FRIEREN!", year=2023)) == (title, False)
    # The same service, the same name: a second title. Another year or category as well.
    assert world.library.add(world.anime(external_id="2"))[1]
    assert world.library.add(Meta("anime", "other", "8", "Frieren", year=2026))[1]
    assert world.library.add(Meta("manga", "kitsu", "1", "Frieren", year=2023))[1]


def test_removed_titles_come_back_with_their_data(world):
    title, _ = world.library.add(world.anime())
    world.library.update(title, {"progress": 5, "rating": 80})
    world.library.remove(title)
    assert world.library.cards() == [] and len(world.library.removed()) == 1
    assert world.library.add(world.anime()) == (title, True)
    assert world.library.card(title)["progress"] == 5


def test_bad_values_change_nothing(world):
    title, _ = world.library.add(world.anime())
    for bad in ({"rating": 101}, {"progress": -1}, {"progress": "3"}, {"started": "2024-02-31"}, {"status": "x"}, {"id": "y"}):
        with pytest.raises(AppError):
            world.library.update(title, {"notes": "lost", **bad})
    assert world.library.details(title)["notes"] == ""


def test_lists(world):
    one, _ = world.library.add(world.anime("One"))
    two, _ = world.library.add(world.anime("Two", external_id="2"))
    made = world.lists.create("Cosy", "For rainy days")
    for title in (one, two, one):
        world.lists.put(made["id"], title, True)
    world.lists.reorder(made["id"], [two, one])
    assert world.lists.get(made["id"])["titles"] == [two, one]
    with pytest.raises(AppError):
        world.lists.reorder(made["id"], [two])
    world.library.remove(two)
    assert world.lists.all()["own"][0]["count"] == 1
    assert {entry["id"]: entry["count"] for entry in world.lists.all()["fixed"]}["watchlist"] == 1
    world.lists.delete(made["id"])
    assert world.lists.all()["own"] == []


def test_migration_keeps_data_and_rejects_newer_files(world, tmp_path):
    world.library.add(world.anime())
    world.db.close()
    again = Database(tmp_path / "library.db")
    assert again.value("SELECT count(*) FROM entries") == 1 and again.verify() == []
    again.run("PRAGMA user_version = 999")
    again.close()
    with pytest.raises(AppError):
        Database(tmp_path / "library.db")
    world.db = again = Database(tmp_path / "other.db")
    assert isinstance(again._connection, sqlite3.Connection)


def test_failed_transaction_leaves_nothing(world):
    with pytest.raises(ZeroDivisionError):
        with world.db.transaction():
            world.library.add(world.anime())
            1 / 0
    assert world.library.cards() == []


def test_words():
    assert fold("Frieren: Beyond Journey’s End") == fold("FRIEREN beyond journeys end")
    assert check_date("2024", "x") == "2024" and check_date("2024-05", "x") == "2024-05" and check_date("", "x") is None


def test_catching_up_is_not_activity_of_today(world):
    title_id, _ = world.library.add(world.anime(units=None, release_status="ongoing"))
    card = world.library.update(title_id, {"progress": 1100})
    assert card["progress"] == 1100 and card["status"] == "current" and card["started"] is None
    world.library.step(title_id, 1)
    assert [(row["first"], row["last"], bool(row["at"])) for row in world.library.details(title_id)["history"]] == [
        (1101, 1101, True), (1, 1100, False)]
