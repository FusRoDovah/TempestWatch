import threading

import pytest

from tempesttrack.core.errors import OfflineError
from tempesttrack.core.models import Meta, Relation
from tempesttrack.providers.anilist import AniList
from tempesttrack.providers.base import Provider
from tempesttrack.providers.http import ServiceError
from tempesttrack.providers.kitsu import Kitsu
from tempesttrack.providers.tmdb import TMDB
from tempesttrack.services.metadata import Metadata


class Service(Provider):
    id, name, kinds, related_at_once = "anilist", "AniList", ("anime", "manga"), 2

    def __init__(self):
        self.asked = []
        self.problem = None

    def related(self, kind, external_ids):
        self.asked.append((kind, external_ids))
        if self.problem:
            raise self.problem
        return {one: [Relation("anilist", "9" + one, kind, f"Sequel of {one}", "sequel")] for one in external_ids if one != "3"}


@pytest.fixture
def service():
    return Service()


@pytest.fixture
def metadata(world, service):
    return Metadata(world.db, world.settings, world.library, [Kitsu(), service])


def imported(world, external_id):
    """As from the list of an account: complete, but without related titles."""
    return world.library.add(Meta("anime", "anilist", external_id, f"Title {external_id}", release_status="finished"), "completed")[0]


def test_imported_titles_get_their_relations(world, service, metadata):
    titles = [imported(world, one) for one in ("1", "2", "3")]
    assert metadata.relate_due(threading.Event()) == 3
    assert sorted(one for _, ids in service.asked for one in ids) == ["1", "2", "3"]
    assert len(service.asked) == 2  # two at once
    assert [r["name"] for r in world.library.details(titles[0])["relations"]] == ["Sequel of 1"]
    assert world.library.details(titles[2])["relations"] == []
    assert metadata.relate_due(threading.Event()) == 0  # also not again for the title without any
    assert len(service.asked) == 2


def test_relations_are_asked_again_after_a_while(world, service, metadata):
    imported(world, "1")
    metadata.relate_due(threading.Event())
    world.db.run("UPDATE relations_checked SET at = '2020-01-01T00:00:00Z'")
    world.settings.set("refresh", "never")
    assert metadata.relate_due(threading.Event()) == 0
    world.settings.set("refresh", "daily")
    assert metadata.relate_due(threading.Event()) == 1


def test_known_relations_stay_if_the_service_has_none(world):
    title = imported(world, "1")
    world.library.save_relations(title, [Relation("anilist", "5", "anime", "Other", "prequel")])
    world.library.save_relations(title, [])
    assert len(world.library.details(title)["relations"]) == 1


def test_without_internet_it_is_tried_later(world, service, metadata):
    imported(world, "1")
    service.problem = OfflineError("no")
    assert metadata.relate_due(threading.Event()) == 0
    service.problem = None
    assert metadata.relate_due(threading.Event()) == 1


def test_anilist_answer():
    def node(ident, kind="ANIME", adult=False):
        return {"relationType": "SIDE_STORY", "node": {"id": ident, "type": kind, "title": {"romaji": "Name", "english": None},
                                                       "coverImage": None, "isAdult": adult}}

    class Api:
        def ask(self, query, variables, **more):
            assert variables == {"ids": [1, 2], "type": "ANIME"}
            return {"Page": {"media": [{"id": 1, "relations": {"edges": [node(5), node(6, adult=True), node(7, "MANGA")]}}]}}

    found = AniList(Api(), lambda: True).related("anime", ["1", "2"])
    assert [(r.external_id, r.kind, r.name, r.relation) for r in found["1"]] == [
        ("5", "anime", "Name", "side story"), ("7", "manga", "Name", "side story")]
    assert "2" not in found


def test_movies_of_a_series():
    movie = {"id": 1, "title": "Dune", "belongs_to_collection": {"id": 8}}
    parts = {"parts": [{"id": 1, "title": "Dune"}, {"id": 2, "title": "Dune: Part Two", "poster_path": "/a.jpg"}]}
    tmdb = TMDB(lambda: "key")
    tmdb._get = lambda path, **params: {"movie/1": movie, "movie/3": {"id": 3, "title": "Alone"}, "collection/8": parts}[path]
    assert [r.name for r in tmdb.details("movie", "1").relations] == ["Dune: Part Two"]
    assert [r.external_id for r in tmdb.related("movie", ["1"])["1"]] == ["2"]
    assert tmdb.related("movie", ["3"]) == {"3": []}

    def broken(path, **params):
        if path.startswith("collection"):
            raise ServiceError("TMDB", 500)
        return movie
    tmdb._get = broken
    assert tmdb.details("movie", "1").name == "Dune"  # the movie can still be added
