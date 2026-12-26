"""Runs TempestTrack inside the Android app: what app.py is on the PC. Host is the Java side (Host.java)."""

from __future__ import annotations

import logging
import os
import threading
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path

from com.fusrodovah.tempesttrack import Host
from java import jarray, jbyte

PORT = 48134  # always the same if it is free
TYPES = {".json": "application/json", ".csv": "text/csv", ".gz": "application/gzip"}
log = logging.getLogger("tempesttrack")
_api = None


class Device:
    """The phone, as api.py uses it."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.cipher = (self._seal, self._open)
        self._targets: dict[Path, str] = {}  # finished files on their way to where the user wants them

    @staticmethod
    def _seal(data: bytes) -> bytes:
        return Device._crypt(Host.seal, data)

    @staticmethod
    def _open(data: bytes) -> bytes:
        return Device._crypt(Host.unseal, data)

    @staticmethod
    def _crypt(work, data: bytes) -> bytes:
        from java.lang import Exception as JavaException
        try:
            return bytes(work(jarray(jbyte)(data)))
        except JavaException as problem:
            raise OSError("The phone could not process the stored keys") from problem

    def save_file(self, name: str) -> str | None:
        target = Host.chooseTarget(name, TYPES[Path(name).suffix])
        if not target:
            return None
        file = Path(os.environ["TEMPESTWATCH_HOME"]) / "exchange" / name
        file.parent.mkdir(parents=True, exist_ok=True)
        self._targets[file] = str(target)
        return str(file)

    def deliver(self, file: Path) -> str:
        from java.lang import Exception as JavaException
        from tempesttrack.core.errors import AppError
        try:
            Host.deliver(str(file), self._targets.pop(file))
        except JavaException as problem:
            raise AppError(f"The file could not be written: {problem}") from None
        finally:
            file.unlink(missing_ok=True)
        return file.name

    def screen(self, background: str) -> None:
        Host.screen(background)


def _notify(title: str, text: str, page: str | None) -> bool:
    return bool(Host.notify(title, text, page))


def _keep_awake() -> None:
    """The phone stops apps in the background; the login has to go on while the browser is in front."""
    now = None
    while True:
        time.sleep(1.5)
        try:
            wanted = "Waiting for the AniList login" if _api.status()["login"]["waiting"] else None
            if wanted != now:
                Host.keepAlive(wanted)
                now = wanted
        except Exception:
            log.exception("Looking for background work failed")
            time.sleep(30)


def start(files: str, name: str) -> str:
    """Open the library and start the server. Returns the address of the page."""
    global _api
    home = Path(files) / "data"
    home.mkdir(parents=True, exist_ok=True)
    os.environ["TEMPESTWATCH_HOME"] = str(home)
    os.environ["TEMPEST_DIR"] = str(Path(files) / "tempest")
    handler = RotatingFileHandler(home / "tempesttrack.log", maxBytes=1_000_000, backupCount=1, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.getLogger().addHandler(handler)
    log.setLevel(logging.INFO)

    from tempesttrack import __version__
    from tempesttrack.api import Api
    from tempesttrack.core import paths
    from tempesttrack.server import Server

    device = Device(name)
    _api = Api(home, save_file=device.save_file, open_url=Host.openUrl, notify=_notify, device=device,
               on_theme=lambda: Host.tell("window.tempestThemeChanged && window.tempestThemeChanged()"))
    if not _api._settings.note("phone"):  # a first start: covers that fit a small screen
        _api._settings.set("card_size", "small")
        _api._settings.set_note("phone", True)
    make = lambda port: Server(_api, paths.resource("ui"), home / "covers", port)  # noqa: E731
    try:
        server = make(PORT)
    except OSError:
        server = make(0)
    server.start()
    _api._start()
    threading.Thread(target=_keep_awake, daemon=True, name="awake").start()
    log.info("Started %s", __version__)
    return server.url


def visit() -> None:
    """Android woke the program for a moment."""
    try:
        _api._visit()
    except Exception:
        log.exception("The work in the background failed")
