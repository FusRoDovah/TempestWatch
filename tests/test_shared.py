import json
from datetime import date, timedelta

from tempesttrack.core.models import Episode, Meta
from tempesttrack.services.shared import Shared


def day(offset):
    return (date.today() + timedelta(days=offset)).isoformat()


def test_releases_and_items(world, tmp_path):
    episodes = [Episode(1, 1, "Pilot", day(-30)), Episode(1, 2, "Second", day(3)), Episode(1, 3, "", day(200))]
    world.library.add(Meta("tv", "tvmaze", "1", "Show A", episodes=episodes), "current")
    world.library.add(Meta("tv", "tvmaze", "2", "Dropped Show", episodes=[Episode(1, 1, "X", day(2))]), "dropped")
    world.library.add(Meta("anime", "kitsu", "3", "Anime B", units=12, next_season=1, next_unit=5, next_at=f"{day(5)}T15:00:00Z"), "planned")
    shared = Shared(world.db, world.settings, tmp_path / "tempest")

    assert shared.write() is True
    data = json.loads(shared.file.read_text(encoding="utf-8"))
    assert data["activityFile"] == 1 and data["app"] == "tempestwatch"
    assert data["releases"] == [
        {"kind": "episode", "title": "Show A", "subtitle": "S1 E2 · Second", "at": day(3)},
        {"kind": "episode", "title": "Anime B", "subtitle": "Episode 5", "at": f"{day(5)}T15:00:00Z"},
    ]
    assert [i["title"] for i in data["items"]] == ["Show A"]
    assert shared.write() is False  # nothing changed, nothing written


def test_switching_off_removes_the_file(world, tmp_path):
    shared = Shared(world.db, world.settings, tmp_path / "tempest")
    shared.write()
    assert shared.file.exists()
    world.settings.set("home_share", False)
    assert shared.write() is True
    assert not shared.file.exists()
    assert shared.write() is False
