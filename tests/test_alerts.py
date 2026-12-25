from datetime import datetime, timedelta, timezone

import pytest

from tempesttrack.core.models import Episode, Meta
from tempesttrack.services.alerts import Alerts
from tempesttrack.system import autostart

ZONE = timezone(timedelta(hours=1))
NOON = datetime(2030, 5, 10, 12, 0, tzinfo=ZONE)


@pytest.fixture
def alerts(world):
    return Alerts(world.db, world.settings)


def follow(world, meta, status="current", added="2030-01-01T00:00:00Z", **changes):
    title, _ = world.library.add(meta)
    world.library.update(title, {"status": status, **changes})
    world.db.run("UPDATE entries SET added_at = ? WHERE title_id = ?", added, title)
    return title


def tell(alerts, moment):
    notice, spots = alerts.due(moment)
    alerts.told(spots)
    return notice and (notice.head, notice.text)


def airing(world, number, at, name="Show", external_id="1", **more):
    return world.anime(name, units=None, release_status="ongoing", external_id=external_id, next_unit=number, next_at=at, **more)


def test_tells_once_when_it_is_out(world, alerts):
    follow(world, airing(world, 8, "2030-05-10T15:00:00Z"), progress=7)
    assert tell(alerts, NOON) is None
    assert tell(alerts, NOON + timedelta(hours=3, minutes=59)) is None  # 16:00 here is 15:00 UTC
    assert tell(alerts, NOON + timedelta(hours=4)) == ("Show", "Episode 8 is out")
    assert tell(alerts, NOON + timedelta(hours=5)) is None


def test_not_missed_when_the_service_goes_on(world, alerts):
    title = follow(world, airing(world, 8, "2030-05-10T15:00:00Z"))
    assert tell(alerts, NOON) is None
    world.library.save_meta(airing(world, 9, "2030-05-17T15:00:00Z"), title)
    assert tell(alerts, NOON + timedelta(hours=8)) == ("Show", "Episode 8 is out")


def test_moved_releases(world, alerts):
    numbered = follow(world, airing(world, 8, "2030-05-10T15:00:00Z"))
    plain = follow(world, airing(world, None, "2030-05-10T15:00:00Z", "Plain", "2"))
    tell(alerts, NOON)
    world.library.save_meta(airing(world, 8, "2030-05-11T15:00:00Z"), numbered)
    world.library.save_meta(airing(world, None, "2030-05-11T15:00:00Z", "Plain", "2"), plain)
    tell(alerts, NOON + timedelta(hours=1))
    assert tell(alerts, NOON + timedelta(hours=6)) is None
    assert tell(alerts, NOON + timedelta(hours=29)) == ("2 new releases", "Plain · A new episode\nShow · Episode 8")


def test_shows_by_day(world, alerts):
    show = Meta("tv", "tvmaze", "1", "Show", episodes=[Episode(2, 1, "One", "2030-05-01"), Episode(2, 2, "Two", "2030-05-10"),
                                                       Episode(2, 3, "Three", "2030-05-17"), Episode(2, 4, "Four", "2030-05-17")])
    title = follow(world, show)
    assert tell(alerts, NOON.replace(hour=8)) is None
    assert tell(alerts, NOON) == ("Show", "S2 E2 · Two comes out today")
    world.library.mark_episodes(title, 2, 3, True)
    assert tell(alerts, NOON + timedelta(days=8)) == ("Show", "S2 E4 · Four is out")


def test_several_episodes_at_once(world, alerts):
    follow(world, Meta("tv", "tvmaze", "1", "Show", episodes=[Episode(1, n, "", "2030-05-10") for n in range(1, 9)]))
    assert tell(alerts, NOON) == ("Show", "8 new episodes of season 1")


def test_a_known_time_counts_more_than_the_day(world, alerts):
    episodes = [Episode(1, 5, "Five", "2030-05-10")]
    follow(world, Meta("tv", "tvmaze", "1", "Show", episodes=episodes, next_season=1, next_unit=5, next_at="2030-05-11T01:00:00Z"))
    assert tell(alerts, NOON) is None
    world.db.run("UPDATE titles SET next_at = NULL")
    assert tell(alerts, NOON + timedelta(hours=12)) is None
    assert tell(alerts, NOON + timedelta(hours=15)) == ("Show", "S1 E5 · Five is out")


def test_only_news_about_followed_titles(world, alerts):
    follow(world, airing(world, 8, "2030-05-10T09:00:00Z", "Seen", "1"), progress=8)
    follow(world, airing(world, 8, "2030-05-10T09:00:00Z", "Paused", "2"), status="paused")
    follow(world, airing(world, 8, "2030-05-07T09:00:00Z", "Old", "3"))
    follow(world, airing(world, 8, "2030-05-10T09:00:00Z", "Added later", "4"), added="2030-05-10T10:30:00Z")
    planned = follow(world, airing(world, 1, "2030-05-10T09:00:00Z", "Planned", "5"), status="planned")
    movie = follow(world, Meta("movie", "tmdb", "1", "Movie", start_date="2030-05-10"), status="planned")
    assert tell(alerts, NOON) is None
    world.settings.set("notify", "planned")
    notice, spots = alerts.due(NOON)
    assert {title for title, _ in spots} >= {planned, movie}
    assert notice.text == "Movie\nPlanned · Episode 1" and notice.page == "#/dashboard"
    world.settings.set("notify", "off")
    assert alerts.due(NOON) == (None, [])


def test_start_with_windows(monkeypatch, tmp_path):
    import winreg
    monkeypatch.setattr(autostart, "KEY", r"Software\TempestTrackTest")
    try:
        assert not autostart.is_on() and not autostart.possible()
        autostart.switch(True)
        assert autostart.is_on() and autostart._stored().endswith('" --background')
        monkeypatch.setattr(autostart.sys, "frozen", True, raising=False)
        monkeypatch.setattr(autostart.sys, "executable", str(tmp_path / "gone.exe"))
        autostart.switch(True)
        (tmp_path / "new.exe").write_bytes(b"")
        monkeypatch.setattr(autostart.sys, "executable", str(tmp_path / "new.exe"))
        autostart.repair()
        assert "new.exe" in autostart._stored()
        autostart.switch(False)
        autostart.switch(False)
        assert not autostart.is_on()
        autostart.repair()
        assert not autostart.is_on()  # stays off

        def former():
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, autostart.KEY) as key:
                winreg.SetValueEx(key, "TempestWatch", 0, winreg.REG_SZ, "old.exe")
        former()
        assert autostart.is_on()
        autostart.repair()
        assert "new.exe" in autostart._stored() and autostart._stored("TempestWatch") is None
        former()
        autostart.switch(False)
        assert not autostart.is_on()
    finally:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, r"Software\TempestTrackTest")
