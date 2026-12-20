import pytest

from tempestwatch.core.errors import AppError, OfflineError
from tempestwatch.core.models import Credits, Meta, Person, Role, Voice
from tempestwatch.providers.base import Provider, staff
from tempestwatch.providers.kitsu import Kitsu
from tempestwatch.providers.tmdb import TMDB
from tempestwatch.providers.tvmaze import TVmaze
from tempestwatch.services.metadata import Metadata


def test_staff_joins_jobs_and_puts_the_main_ones_first():
    people = staff([("Ann", "Producer", None), ("Bo", "Script (ep 2)", None), ("Ann", "Director", "a.jpg"),
                    ("Ann", "director", None), ("Cy", "Original Creator", None), ("", "Music", None), ("Di", "In-Between", None)])
    assert [(p.name, p.job) for p in people] == [("Cy", "Original Creator"), ("Ann", "Producer, Director"),
                                                 ("Bo", "Script (ep 2)"), ("Di", "In-Between")]
    assert people[1].image == "a.jpg"


def test_kitsu_characters_with_their_voices():
    kitsu = Kitsu()
    person = lambda ident, name: {"type": "people", "id": ident, "attributes": {"name": name, "image": None}}  # noqa: E731
    replies = {
        "anime/5/characters": {"data": [{"type": "mediaCharacters", "id": "1", "attributes": {"role": "main"}, "relationships": {
            "character": {"data": {"type": "characters", "id": "9"}},
            "voices": {"data": [{"type": "characterVoices", "id": "3"}, {"type": "characterVoices", "id": "4"}]}}}],
            "included": [{"type": "characters", "id": "9", "attributes": {"name": "Spike", "canonicalName": "Spike Spiegel",
                                                                           "image": {"large": "s.jpg"}}},
                         {"type": "characterVoices", "id": "3", "attributes": {"locale": "ja_jp"},
                          "relationships": {"person": {"data": {"type": "people", "id": "7"}}}},
                         {"type": "characterVoices", "id": "4", "attributes": {"locale": "en"},
                          "relationships": {"person": {"data": {"type": "people", "id": "8"}}}},
                         person("7", "Kouichi Yamadera"), person("8", "Steven Blum")], "links": {}},
        "anime/5/staff": {"data": [{"type": "mediaStaff", "id": "2", "attributes": {"role": "Director, Script"},
                                    "relationships": {"person": {"data": {"type": "people", "id": "7"}}}}],
                          "included": [person("7", "Shinichiro Watanabe")], "links": {}}}
    kitsu._get = lambda path, **params: replies[path]
    found = kitsu.credits("anime", "5")
    assert found.cast == [Role("Spike Spiegel", True, "s.jpg", [Voice("Kouichi Yamadera", "Japanese"), Voice("Steven Blum", "English")])]
    assert found.staff == [Person("Shinichiro Watanabe", "Director, Script")]


def test_tvmaze_cast_and_crew():
    tvmaze = TVmaze(lambda: "US")
    actor = lambda name, image=None: {"name": name, "image": {"medium": image} if image else None}  # noqa: E731
    replies = {"shows/1/cast": [{"person": actor("Mike", "http://x/m.jpg"), "character": actor("Barbie"), "voice": False},
                                {"person": actor("Twin One"), "character": actor("Kid"), "voice": False},
                                {"person": actor("Twin Two"), "character": actor("Kid"), "voice": False},
                                {"person": actor("Robo"), "character": actor("Robot"), "voice": True}],
               "shows/1/crew": [{"type": "Executive Producer", "person": actor("Stephen")}, {"type": "Creator", "person": actor("Stephen")}]}
    tvmaze._get = lambda path, **params: replies[path]
    found = tvmaze.credits("tv", "1")
    assert found.cast[0].actors == [Voice("Mike", "", "https://x/m.jpg")]
    assert [a.name for a in found.cast[1].actors] == ["Twin One", "Twin Two"]
    assert found.cast[2].actors[0].language == "Voice"
    assert found.staff == [Person("Stephen", "Executive Producer, Creator")]


def test_tmdb_credits():
    tmdb = TMDB(lambda: "key")
    tmdb._get = lambda path, **params: {
        "cast": [{"name": "Second", "character": "B", "order": 1}, {"name": "First", "character": "A", "order": 0, "profile_path": "/f.jpg"}],
        "crew": [{"name": "Grip", "job": "Key Grip"}, {"name": "Dee", "job": "Director"}, {"name": "Dee", "job": "Writer"}]}
    found = tmdb.credits("movie", "3")
    assert [(r.name, r.actors[0].name) for r in found.cast] == [("A", "First"), ("B", "Second")]
    assert found.cast[0].actors[0].image.endswith("/w185/f.jpg")
    assert found.staff == [Person("Dee", "Director, Writer")]


class Service(Provider):
    id, name, kinds = "kitsu", "Kitsu", ("anime",)

    def __init__(self):
        self.asked = 0
        self.offline = False

    def credits(self, kind, external_id):
        self.asked += 1
        if self.offline:
            raise OfflineError("offline")
        return Credits([Role("Frieren", True)], [Person("Kanehito Yamada", "Original Creator")])


def test_credits_are_remembered(world, monkeypatch):
    service = Service()
    metadata = Metadata(world.db, world.settings, world.library, [service])
    title, _ = world.library.add(Meta("anime", "kitsu", "5", "Frieren"))
    manual, _ = world.library.add_manual("anime", {"name": "Own"})
    found = metadata.credits(title)
    assert found["cast"][0]["name"] == "Frieren" and found["service"] == "Kitsu"
    assert metadata.credits(title) == found and service.asked == 1
    # Old answers are asked again, and kept if there is no internet.
    world.db.run("UPDATE cache SET at = at - 8 * 24 * 3600")
    service.offline = True
    assert metadata.credits(title) == found and service.asked == 2
    world.settings.set("online", False)
    world.db.run("DELETE FROM cache")
    assert metadata.credits(title) is None and service.asked == 2
    assert metadata.credits(manual) is None
    with pytest.raises(AppError):
        metadata.credits(provider="kitsu", kind="anime", external_id="x")


class Empty(Service):
    def credits(self, kind, external_id):
        self.asked += 1
        return Credits()


class Other(Service):
    id, name = "anilist", "AniList"


def test_credits_from_the_next_service_that_knows_the_title(world):
    empty, other = Empty(), Other()
    metadata = Metadata(world.db, world.settings, world.library, [empty, other])
    title, _ = world.library.add(Meta("anime", "kitsu", "5", "Frieren", ids={"anilist": "9"}))
    assert metadata.credits(title)["service"] == "AniList"
    assert metadata.credits(title)["service"] == "AniList" and empty.asked == 1 and other.asked == 1
