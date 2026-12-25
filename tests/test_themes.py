import json

import pytest

from tempesttrack.api import Api
from tempesttrack.core import paths
from tempesttrack.core.errors import AppError
from tempesttrack.server import Server
from tempest_themes import ThemeStore

from tests.test_server import ask


@pytest.fixture
def api(tmp_path):
    api = Api(tmp_path / "data", open_url=lambda url: None)
    yield api
    api._close()


def test_uses_the_isolated_shared_folder(api, shared_themes):
    assert api._themes.store.root == shared_themes
    assert (shared_themes / "theme-config.json").is_file()
    assert (shared_themes / "themes" / "retrowave" / "theme.json").is_file()


def test_follows_the_global_theme_until_watch_gets_its_own(api, shared_themes):
    assert api.theme_current()["theme"]["id"] == "default"
    ThemeStore("tempesthome", shared_themes).set_global("skyrim")  # TempestHome or any other app
    assert api.theme_current()["theme"]["id"] == "skyrim"
    state = api.set_tempest_theme("ultrakill")
    assert state["own"] == "ultrakill" and state["globalName"]
    assert api.theme_current()["theme"]["id"] == "ultrakill"
    assert api.set_tempest_theme(None)["own"] is None
    assert api.theme_current()["theme"]["id"] == "skyrim"


def test_only_installed_themes_can_be_chosen(api):
    with pytest.raises(AppError):
        api.set_tempest_theme("../../evil")
    ids = [one["id"] for one in api.tempest_themes()["themes"]]
    assert ids[0] == "default" and len(ids) == 12


def test_works_when_the_shared_folder_is_broken(tmp_path, shared_themes):
    (shared_themes / "theme-config.json").write_text("{ not json", encoding="utf-8")
    api = Api(tmp_path / "data", open_url=lambda url: None)
    try:
        assert api.theme_current()["theme"]["id"] == "default"
    finally:
        api._close()


def test_tempest_is_a_theme_setting(api):
    assert api.set_setting("theme", "tempest")["theme"] == "tempest"


def test_server_gives_theme_files_but_nothing_else(api, tmp_path):
    server = Server(api, paths.resource("ui"), tmp_path / "covers")
    server.start()
    try:
        base = server.url.rsplit("/", 1)[0]
        assert ask(f"{base}/tt/web/tempest-theme.js")[0] == 200
        assert ask(f"{base}/tt/web/fonts.css")[0] == 200
        assert ask(f"{base}/tt/motifs/animations.css")[0] == 200
        status, data = ask(f"{base}/tt/fonts/inter/Inter%5Bopsz,wght%5D.ttf")
        assert status == 200 and len(data) > 10000
        assert ask(f"{base}/tt/themes/default/theme.json")[0] == 404
        assert ask(f"{base}/tt/schema/apps.json")[0] == 404
        assert ask(f"{base}/tt/web/../../python/tempest_themes/store.py")[0] == 404
        assert ask(f"{base}/tt/web/%2E%2E/x.js")[0] == 404
    finally:
        server.close()
