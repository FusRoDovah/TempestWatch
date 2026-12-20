"""Builds the parts of TempestWatch, connects them and opens the window."""

from __future__ import annotations

import ctypes
import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from typing import Any

from tempestwatch import APP_NAME, __version__
from tempestwatch.core import paths
from tempestwatch.core.errors import AppError
from tempestwatch.system import autostart, single_instance
from tempestwatch.system.tray import Tray

log = logging.getLogger("tempestwatch")


def _setup_logging() -> None:
    folder = paths.data_dir()
    folder.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(folder / "tempestwatch.log", maxBytes=1_000_000, backupCount=2, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.basicConfig(level=logging.WARNING, handlers=[handler])
    log.setLevel(logging.INFO)


def _message(text: str) -> None:
    ctypes.windll.user32.MessageBoxW(None, text, APP_NAME, 0x10)


def main() -> None:
    hidden = autostart.OPTION in sys.argv[1:]
    if not single_instance.acquire():
        if not hidden:
            single_instance.bring_to_front()
        return
    _setup_logging()
    # Windowed programs have no console, but some libraries print anyway.
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, open("NUL", "w", encoding="utf-8"))
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_NAME)

    import webview

    from tempestwatch.api import Api
    from tempestwatch.server import Server

    window: Any = None

    def save_file(name: str) -> str | None:
        chosen = window.create_file_dialog(webview.FileDialog.SAVE, save_filename=name)
        return (chosen if isinstance(chosen, str) else chosen[0]) if chosen else None

    def choose(what: str) -> str | None:
        if what == "folder":
            chosen = window.create_file_dialog(webview.FileDialog.FOLDER)
        else:
            chosen = window.create_file_dialog(webview.FileDialog.OPEN, file_types=("Programs (*.exe)",))
        return chosen[0] if chosen else None

    tray = Tray(lambda: api._settings.get("background"), lambda page: window.load_url(server.url + page))
    try:
        api = Api(paths.data_dir(), save_file, choose=choose, notify=tray.notify, on_setting=tray.update,
                  on_theme=lambda: window and window.evaluate_js("window.tempestThemeChanged && window.tempestThemeChanged()"))
    except AppError as problem:
        _message(str(problem))
        return
    except Exception:
        log.exception("The library could not be opened")
        _message(f"The library could not be opened. Safety copies are in\n{paths.data_dir() / 'backups'}")
        return
    server = Server(api, paths.resource("ui"), paths.data_dir() / "covers")
    server.start()
    api._start()
    window = webview.create_window(APP_NAME, server.url, width=1440, height=960, min_size=(940, 640),
                                   background_color="#080F11", text_select=True, hidden=hidden)
    window.events.shown += lambda: tray.attach(window.native)
    single_instance.on_call(tray.show)
    if not os.environ.get("TEMPESTWATCH_HOME"):  # a copy with other data is only a test
        try:
            autostart.repair()
        except OSError:
            log.warning("The start with Windows could not be corrected")
    log.info("Started %s", __version__)
    webview.start(icon=str(paths.resource("ui", "icon.ico")), private_mode=True)
    server.close()
    api._close()
    log.info("Closed")
    single_instance.release()
