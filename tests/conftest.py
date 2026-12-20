import pytest

from tempestwatch.core.models import Episode, Meta
from tempestwatch.services.library import Library
from tempestwatch.services.lists import Lists
from tempestwatch.services.settings import Settings
from tempestwatch.services.stats import Stats
from tempestwatch.storage.database import Database


class World:
    def __init__(self, folder):
        self.folder = folder
        self.db = Database(folder / "library.db")
        self.settings = Settings(self.db)
        self.library = Library(self.db, self.settings)
        self.lists = Lists(self.db)
        self.stats = Stats(self.db, self.library)

    def anime(self, name="Frieren", units=28, external_id="1", **more):
        more = {"release_status": "finished", "year": 2023, **more}
        return Meta("anime", "kitsu", external_id, name, units=units, **more)

    def show(self, name="Severance", seasons=(3, 2), air_date="2022-01-01", **more):
        episodes = [Episode(s, n, f"S{s}E{n}", air_date) for s, count in enumerate(seasons, 1) for n in range(1, count + 1)]
        return Meta("tv", "tvmaze", "44933", name, year=2022, episodes=episodes, **more)


@pytest.fixture(autouse=True)
def shared_themes(tmp_path_factory, monkeypatch):
    """Tests never touch the real shared Tempest theme folder (%APPDATA%\\Tempest)."""
    folder = tmp_path_factory.mktemp("tempest")
    monkeypatch.setenv("TEMPEST_DIR", str(folder))
    return folder


@pytest.fixture
def world(tmp_path):
    world = World(tmp_path)
    yield world
    world.db.close()
