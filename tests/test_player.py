"""What TempestPlayer and TempestTrack tell each other through files."""

import json

import pytest

from tempesttrack.core.errors import AppError
from tempesttrack.core.models import Meta
from tempesttrack.services.player import Player, _fitting
from tempesttrack.services.video_names import title_key
from tempesttrack.services.videos import Videos


@pytest.fixture
def player(world, tmp_path):
    videos = Videos(world.db, world.library, tmp_path / "videos.json")
    return Player(world.db, world.library, videos, tmp_path / "TempestPlayer")


def note(tmp_path, *videos, at="2026-12-20T10:00:00Z", name="1"):
    folder = tmp_path / "TempestPlayer" / "notes"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.json").write_text(json.dumps({"format": 1, "at": at, "videos": list(videos)}), encoding="utf-8")


def card(world, title_id):
    return world.library.card(title_id)


def test_a_file_and_a_stream_count_as_watched(world, player, tmp_path):
    frieren, _ = world.library.add(world.anime())
    show, _ = world.library.add(world.show())
    note(tmp_path, {"path": "D:/Anime/[Group] Frieren - 03 [1080p].mkv", "finished": True},
         {"title": "Severance", "season": 2, "number": 1, "finished": True})
    assert player.take_notes()
    assert card(world, frieren)["progress"] == 3
    assert card(world, frieren)["status"] == "current"
    assert card(world, show)["progress"] == 1
    assert not list((tmp_path / "TempestPlayer" / "notes").iterdir())
    # The history has the time of the note.
    assert world.library.details(frieren)["history"][0]["at"] == "2026-12-20T10:00:00Z"
    assert card(world, frieren)["started"] == "2026-12-20"


def test_progress_only_grows(world, player, tmp_path):
    frieren, _ = world.library.add(world.anime())
    world.library.update(frieren, {"progress": 10})
    note(tmp_path, {"title": "Frieren", "number": 4})
    assert not player.take_notes()
    assert card(world, frieren)["progress"] == 10
    assert not player.waiting()


def test_a_movie_seen_again_counts_only_when_played(world, player, tmp_path):
    film, _ = world.library.add(Meta("movie", "tmdb", "1", "Metropolis", year=1927))
    note(tmp_path, {"path": "D:/Films/Metropolis (1927).mkv", "finished": False}, at="2026-12-01T10:00:00Z")
    player.take_notes()
    assert card(world, film)["status"] == "completed"
    note(tmp_path, {"path": "D:/Films/Metropolis (1927).mkv", "finished": False}, at="2026-12-02T10:00:00Z")
    player.take_notes()
    assert card(world, film)["repeats"] == 0
    note(tmp_path, {"path": "D:/Films/Metropolis (1927).mkv", "finished": True}, at="2026-12-01T12:00:00Z")
    player.take_notes()
    assert card(world, film)["repeats"] == 0  # too soon after the first
    note(tmp_path, {"path": "D:/Films/Metropolis (1927).mkv", "finished": True}, at="2026-12-03T10:00:00Z")
    player.take_notes()
    assert card(world, film)["repeats"] == 1


def test_what_belongs_to_no_title_waits_for_the_user(world, player, tmp_path):
    note(tmp_path, {"title": "Unknown Show", "number": 1}, {"title": "Unknown Show", "number": 2},
         {"title": "Some Drama", "season": 1, "number": 5})
    assert player.take_notes()
    waiting = player.waiting()
    assert [(row["title"], row["count"], row["first"], row["last"]) for row in waiting] == \
        [("Some Drama", 1, 5, 5), ("Unknown Show", 2, 1, 2)]
    # The user chooses a title; what waited is counted, and later episodes go there by themselves.
    show, _ = world.library.add(world.anime("Something Else", external_id="2"))
    unknown = next(row for row in waiting if row["title"] == "Unknown Show")
    assert player.choose((unknown["kind"], unknown["key"], unknown["season"]), show) == 0
    assert card(world, show)["progress"] == 2
    note(tmp_path, {"title": "Unknown Show", "number": 3}, name="2")
    player.take_notes()
    assert card(world, show)["progress"] == 3
    # Or says it is not for the library.
    drama = next(row for row in player.waiting())
    player.choose((drama["kind"], drama["key"], drama["season"]), None)
    assert not player.waiting()
    note(tmp_path, {"title": "Some Drama", "season": 1, "number": 6}, name="3")
    player.take_notes()
    assert not player.waiting()
    assert player.state()["ignored"] == 1
    player.ask_again()
    note(tmp_path, {"title": "Some Drama", "season": 1, "number": 7}, name="4")
    player.take_notes()
    assert len(player.waiting()) == 1
    with pytest.raises(AppError):
        player.choose(("episode", "nothing", 1), None)


def test_a_title_added_later_takes_what_waited(world, player, tmp_path):
    note(tmp_path, {"title": "Frieren", "number": 2})
    player.take_notes()
    assert player.waiting()
    frieren, _ = world.library.add(world.anime())
    assert player.try_again()
    assert card(world, frieren)["progress"] == 2
    assert not player.waiting()


def test_a_film_with_one_episode_on_a_website(world, player, tmp_path):
    film, _ = world.library.add(world.anime("Suzume", units=1, external_id="3", format="Movie"))
    note(tmp_path, {"title": "Suzume", "number": 1, "finished": True})
    player.take_notes()
    assert card(world, film)["progress"] == 1


def test_films_of_the_same_name_are_not_guessed(world, player, tmp_path):
    world.library.add(Meta("movie", "tmdb", "1", "Dune", year=1984))
    world.library.add(Meta("movie", "tmdb", "2", "Dune", year=2021))
    note(tmp_path, {"title": "Dune", "kind": "film"})
    player.take_notes()
    assert player.waiting()[0]["title"] == "Dune"


def test_damaged_notes_are_dropped(world, player, tmp_path):
    folder = tmp_path / "TempestPlayer" / "notes"
    folder.mkdir(parents=True)
    (folder / "bad.json").write_text("{", encoding="utf-8")
    (folder / "old.json").write_text(json.dumps({"format": 99}), encoding="utf-8")
    note(tmp_path, {"title": 5, "number": 1}, {"title": "X", "number": True}, {"path": 3}, "nonsense", name="odd")
    assert not player.take_notes()
    assert not list(folder.iterdir())


def test_the_player_is_told_what_is_watched(world, player, tmp_path):
    folder = tmp_path / "TempestPlayer"
    tell = folder / "watched.json"
    player.tell()
    assert not tell.exists()  # TempestPlayer has not switched the sync on
    frieren, _ = world.library.add(world.anime())
    show, _ = world.library.add(world.show())
    film, _ = world.library.add(Meta("movie", "tmdb", "1", "Metropolis", year=1927))
    world.library.update(frieren, {"progress": 2})
    world.library.mark_episodes(show, 1, 2, True)
    files = ["D:/A/Frieren - 01.mkv", "D:/A/Frieren - 02.mkv", "D:/A/Frieren - 03.mkv", "D:/TV/Severance S01E01.mkv",
             "D:/TV/Severance S01E02.mkv", "D:/F/Metropolis (1927).mkv", "D:/Other/holiday.mp4"]
    folder.mkdir()
    (folder / "library.json").write_text(json.dumps({"format": 1, "videos": files}), encoding="utf-8")
    assert player.changed_there()
    player.tell()
    assert not player.changed_there()
    told = json.loads(tell.read_text(encoding="utf-8"))
    assert told == {"format": 1, "videos": sorted(["D:/A/Frieren - 01.mkv", "D:/A/Frieren - 02.mkv", "D:/TV/Severance S01E02.mkv"])}
    world.library.add_viewing(film)
    player.tell()
    assert "D:/F/Metropolis (1927).mkv" in json.loads(tell.read_text(encoding="utf-8"))["videos"]
    (folder / "library.json").unlink()
    assert player.changed_there()
    assert not player.state()["connected"]


def test_the_window_listens_and_answers(tmp_path, monkeypatch):
    import threading
    import time

    from tempesttrack import api as module
    monkeypatch.setattr(module, "LISTEN_EVERY", 0.05)
    api = module.Api(tmp_path, open_url=lambda url: None)
    try:
        threading.Thread(target=api._listen_to_player, daemon=True).start()
        note(tmp_path, {"title": "Nobody Knows", "number": 1})
        deadline = time.time() + 5
        while not api.player_waiting() and time.time() < deadline:
            time.sleep(0.05)
        row = api.player_waiting()[0]
        title = api.add_manual("anime", {"name": "Something", "units": 12})["id"]
        assert api.player_choose(row["kind"], row["key"], row["season"], title) == 0
        assert api.library()[0]["progress"] == 1
        api.set_setting("player_sync", False)
        note(tmp_path, {"title": "Nobody Else", "number": 1}, name="2")
        time.sleep(0.3)
        assert (tmp_path / "TempestPlayer" / "notes" / "2.json").exists()  # kept for later
        assert api.player() == {"connected": False, "ignored": 0}
    finally:
        api._close()


# Adding what is not in the library yet

def found(kind, external_id, name, year=None, names=(), title_id=None):
    return {"provider": "test", "kind": kind, "external_id": external_id, "name": name, "names": list(names),
            "year": year, "title_id": title_id}


class Online:
    """Stands in for the search and the adding of the metadata services."""

    def __init__(self, world, results):
        self.world, self.results, self.searched, self.added = world, results, [], []

    def search(self, text, kinds):
        self.searched.append((text, kinds))
        return {"results": {kind: self.results.get(kind, []) for kind in kinds}, "problems": {}}

    def add(self, provider, kind, external_id, status=None):
        self.added.append((kind, external_id, status))
        if kind == "tv":
            return self.world.library.add(self.world.show(name="Dear X", seasons=(12,)), status)
        if kind == "movie":
            return self.world.library.add(Meta("movie", "tmdb", external_id, "Metropolis", year=1927), status)
        return self.world.library.add(self.world.anime(name="Dear X", units=12, external_id=external_id), status)


def test_a_show_that_is_not_in_the_library_is_added(world, player, tmp_path):
    import threading
    note(tmp_path, {"path": "D:/Shows/Dear X/Dear.X.S01E01.mkv", "finished": True},
         {"path": "D:/Shows/Dear X/Dear.X.S01E02.mkv", "finished": True})
    player.take_notes()
    assert player.waiting()
    online = Online(world, {"tv": [found("tv", "1", "Dear X", 2025), found("tv", "2", "Dear Mom", 2025)]})
    assert player.adopt(online.search, online.add, threading.Event())
    assert online.added == [("tv", "1", "current")]
    assert not player.waiting()
    dear = next(one for one in world.library.cards() if one["name"] == "Dear X")
    assert dear["progress"] == 2 and dear["status"] == "current"
    # Looked up once: a second round asks nobody.
    assert not player.adopt(online.search, online.add, threading.Event())
    assert len(online.searched) == 1


def test_unclear_titles_keep_waiting(world, player, tmp_path):
    import threading
    note(tmp_path, {"path": "D:/Shows/Dear X/Dear.X.S01E01.mkv", "finished": True})
    player.take_notes()
    two = Online(world, {"tv": [found("tv", "1", "Dear X", 2025), found("tv", "2", "Dear X", 1999)]})
    assert not player.adopt(two.search, two.add, threading.Event())
    assert two.added == [] and player.waiting()


def test_nothing_of_another_name_is_added(world, player, tmp_path):
    import threading
    note(tmp_path, {"path": "D:/Shows/Dear X/Dear.X.S01E01.mkv", "finished": True})
    player.take_notes()
    other = Online(world, {"tv": [found("tv", "1", "Dear X: The Return", 2025)]})
    assert not player.adopt(other.search, other.add, threading.Event())
    assert other.added == [] and player.waiting()


def test_the_anime_wins_over_the_same_show_in_a_list_of_shows(world, player, tmp_path):
    import threading
    note(tmp_path, {"path": "D:/Anime/Dear X - 03.mkv", "finished": True})
    player.take_notes()
    both = Online(world, {"anime": [found("anime", "7", "Dear X", 2025)], "tv": [found("tv", "1", "Dear X", 2025)]})
    assert player.adopt(both.search, both.add, threading.Event())
    assert both.added == [("anime", "7", "current")]
    differ = Online(world, {"anime": [found("anime", "7", "Dear X", 2010)], "tv": [found("tv", "1", "Dear X", 2025)]})
    # Different years: two different things, so the user chooses.
    group = {"kind": "episode", "key": "dearx", "season": 1, "year": None}
    assert _fitting(group, differ.search("Dear X", ["anime", "tv"])["results"]) is None


def test_later_anime_seasons_are_only_looked_for_among_shows(world, player, tmp_path):
    import threading
    note(tmp_path, {"title": "Dear X", "season": 2, "number": 1, "finished": True})
    player.take_notes()
    online = Online(world, {})
    player.adopt(online.search, online.add, threading.Event())
    assert online.searched == [("Dear X", ["tv"])]


def test_a_film_is_looked_for_among_films(world, player, tmp_path):
    import threading
    note(tmp_path, {"path": "D:/Films/Metropolis (1927).mkv", "finished": True})
    player.take_notes()
    online = Online(world, {"movie": [found("movie", "9", "Metropolis", 1927), found("movie", "8", "Metropolis", 2001)]})
    assert player.adopt(online.search, online.add, threading.Event())
    assert online.searched == [("Metropolis", ["movie"])] and online.added == [("movie", "9", "planned")]
    film = next(one for one in world.library.cards() if one["name"] == "Metropolis")
    assert film["status"] == "completed"


def test_a_title_already_in_the_library_is_used(world, player, tmp_path):
    import threading
    show, _ = world.library.add(world.show(name="Dear X", seasons=(12,)))
    world.db.run("INSERT INTO player_waiting (kind, title, key, year, season, number, finished, at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                 "episode", "Dear X!", title_key("Dear X!"), None, 1, 5, 1, None)
    online = Online(world, {"tv": [found("tv", "1", "Dear X!", 2025, title_id=show)]})
    assert player.adopt(online.search, online.add, threading.Event())
    # Linked to the title that was there, nothing new added; one episode (number 5) counts.
    assert online.added == [] and card(world, show)["progress"] == 1 and card(world, show)["status"] == "current"
    assert not player.waiting()
