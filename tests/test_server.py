import base64
import json
import urllib.error
import urllib.request

import pytest

from tempesttrack.api import Api
from tempesttrack.core import paths
from tempesttrack.core.errors import AppError
from tempesttrack.server import Server
from tempesttrack.sync.login import CLIENT_ID, Login
from tempesttrack.system.secrets import Secrets

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 20


@pytest.fixture
def api(tmp_path):
    api = Api(tmp_path, open_url=lambda url: None)
    yield api
    api._close()


@pytest.fixture
def server(api, tmp_path):
    server = Server(api, paths.resource("ui"), tmp_path / "covers")
    server.start()
    yield server
    server.close()


def ask(url, body=None, **headers):
    data = None if body is None else json.dumps(body).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data, headers)) as reply:
            return reply.status, reply.read()
    except urllib.error.HTTPError as problem:
        return problem.code, problem.read()


def test_calls(server):
    root = server.url.rsplit("/", 1)[0]
    status, body = ask(f"{root}/api/add_manual", {"kind": "movie", "fields": {"name": "Dune"}})
    title = json.loads(body)["data"]["id"]
    assert json.loads(ask(f"{root}/api/library", {})[1])["data"][0]["id"] == title
    for name, values in (("_close", {}), ("nothing", {}), ("library", {"x": 1}), ("library", []), ("title", {"title_id": "x"})):
        assert json.loads(ask(f"{root}/api/{name}", values)[1])["ok"] is False
    assert json.loads(ask(f"{root}/api/set_cover", {"title_id": title, "data": base64.b64encode(PNG).decode()})[1])["ok"]
    cover = json.loads(ask(f"{root}/api/library", {})[1])["data"][0]["cover"]
    assert ask(f"{root}/{cover}") == (200, PNG)
    assert not json.loads(ask(f"{root}/api/set_cover", {"title_id": title, "data": base64.b64encode(b"<svg>").decode()})[1])["ok"]


def test_strangers_are_refused(server):
    root = server.url.rsplit("/", 1)[0]
    base = f"http://127.0.0.1:{server.port}"
    assert ask(f"{base}/index.html")[0] == 404
    assert ask(f"{base}/{'x' * len(server.key)}/api/library", {})[0] == 404
    assert ask(f"{root}/api/library", {}, Host="evil.example")[0] == 404
    for path in ("../server.py", "..%2fserver.py", "covers/../library.db", "covers/..\\library.db", "C:/Windows/win.ini", "covers/", ""):
        assert ask(f"{root}/{path}")[0] == 404


def test_secrets_are_encrypted(tmp_path):
    secrets = Secrets(tmp_path / "keys.dat")
    secrets.set("a", "very secret")
    assert b"very secret" not in (tmp_path / "keys.dat").read_bytes()
    assert Secrets(tmp_path / "keys.dat").get("a") == "very secret"
    secrets.set("a", None)
    assert Secrets(tmp_path / "keys.dat").get("a") is None


def test_login_accepts_only_its_own_page():
    got = []
    login = Login(lambda token: got.append(token) or "me", port=48129)
    login.start()
    try:
        assert b"access_token" in ask("http://localhost:48129/anilist")[1]
        assert ask("http://localhost:48129/token", "evil")[0] == 403
        request = urllib.request.Request("http://localhost:48129/token", b"a.b.c", {"X-TempestTrack": "1"})
        assert b"Connected as me" in urllib.request.urlopen(request).read()
        assert got == ["a.b.c"] and login.state()["user"] == "me"
    finally:
        login.cancel()


def test_outdated_previews_and_wrong_files(api):
    with pytest.raises(AppError):
        api.apply_sync("x")
    with pytest.raises(AppError):
        api.apply_import("add")
    with pytest.raises(AppError):
        api.read_import("x", base64.b64encode(b"hello").decode())
    with pytest.raises(AppError):
        api.open_link("file:///c:/windows")
    assert api.upcoming() == [] and api.storage()["copies"] == []


def test_login_uses_the_built_in_client_unless_the_user_has_one(tmp_path, monkeypatch):
    opened = []
    api = Api(tmp_path, open_url=opened.append)
    monkeypatch.setattr(api._login, "start", lambda: None)
    api.start_login()
    assert f"client_id={CLIENT_ID}&" in opened[-1] and api.account()["client_id"] == ""
    api.start_login(" 12345 ")
    assert "client_id=12345&" in opened[-1] and api.account()["client_id"] == "12345"
    api.start_login("")
    assert f"client_id={CLIENT_ID}&" in opened[-1] and api.account()["client_id"] == ""
    api.start_login(CLIENT_ID)  # entered by hand in version 1.0.0
    assert api.account()["client_id"] == ""
    for wrong in ("abc", "1&x=2", "²"):
        with pytest.raises(AppError):
            api.start_login(wrong)
    api._close()
