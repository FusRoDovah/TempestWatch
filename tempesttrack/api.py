"""Everything the user interface can ask for. Each public method is one call, see server.py."""

from __future__ import annotations

import base64
import binascii
import logging
import os
import re
import socket
import threading
import webbrowser
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from tempesttrack import __version__
from tempesttrack.core.errors import AppError
from tempesttrack.core.models import check_kind, now, today
from tempesttrack.providers.anilist import AniList, AniListApi
from tempesttrack.providers.kitsu import Kitsu
from tempesttrack.providers.tmdb import TMDB
from tempesttrack.devices.service import Devices
from tempesttrack.providers.tvmaze import TVmaze
from tempesttrack.services import mal_xml
from tempesttrack.services.alerts import Alerts
from tempesttrack.services.backup import Backup
from tempesttrack.services.covers import Covers
from tempesttrack.services.library import Library
from tempesttrack.services.lists import Lists
from tempesttrack.services.metadata import Metadata
from tempesttrack.services.player import Player
from tempesttrack.services.reading import Reading
from tempesttrack.services.settings import Settings
from tempesttrack.services.shared import Shared
from tempesttrack.services.stats import Stats
from tempesttrack.services.themes import Themes
from tempesttrack.services.videos import Videos
from tempesttrack.storage.database import Database
from tempesttrack.sync.account import AniListAccount
from tempesttrack.sync.engine import Plan, SyncEngine
from tempesttrack.sync.login import CLIENT_ID, Login
from tempesttrack.system import autostart
from tempesttrack.system.secrets import Secrets

log = logging.getLogger(__name__)
TELL_EVERY = 30  # seconds between two looks for new releases
LISTEN_EVERY = 3  # seconds between two looks for notes of TempestPlayer
SHARE_EVERY = 60  # seconds between two updates of what TempestHome may show
LOOK_EVERY = 600  # seconds between two looks into the video folders
WAKE_EVERY = 1800  # seconds between two rounds of background work
AUTO_SYNC_DELAY = 20
AUTO_SYNC_EVERY = 1800
DEVICE_SYNC_DELAY = 8
DEVICE_SYNC_EVERY = 300


class Api:
    def __init__(self, folder: Path, save_file: Callable[[str], str | None] | None = None,
                 open_url: Callable[[str], Any] = webbrowser.open,
                 choose: Callable[[str], str | None] | None = None,
                 notify: Callable[[str, str, str | None], bool] | None = None,
                 on_setting: Callable[[], None] = lambda: None,
                 on_theme: Callable[[], None] | None = None, themes_root: Path | None = None, device: Any = None) -> None:
        """device: the phone the program runs on (android/app/src/main/python/tempest_android.py), None on a PC."""
        self._folder = folder
        self._device = device
        self._db = Database(folder / "library.db")
        self._settings = Settings(self._db)
        self._secrets = Secrets(folder / "keys.dat", device and device.cipher)
        self._library = Library(self._db, self._settings)
        self._lists = Lists(self._db)
        self._stats = Stats(self._db, self._library)
        self._backup = Backup(self._db, self._library)
        self._videos = Videos(self._db, self._library, folder / "videos.json")
        self._player = Player(self._db, self._library, self._videos, folder / "TempestPlayer")
        self._reading = Reading(self._db, self._library, folder / "TempestRead")
        self._choose = choose
        self._alerts = Alerts(self._db, self._settings)
        self._notify = notify
        self._on_setting = on_setting
        self._on_theme = on_theme
        self._themes = Themes(themes_root)
        self._shared = Shared(self._db, self._settings, self._themes.store.root)
        self._covers = Covers(self._db, self._library, folder / "covers")
        api = AniListApi()
        self._account = AniListAccount(api, self._secrets)
        self._metadata = Metadata(self._db, self._settings, self._library, [
            Kitsu(), AniList(api, lambda: self._account.user() is not None),
            TVmaze(lambda: self._settings.get("country")), TMDB(lambda: self._secrets.get("tmdb.key"))])
        self._sync = SyncEngine(self._db, self._library, self._settings)
        self._login = Login(self._account.connect)
        self._save_file = save_file or self._save_to_exports
        self._open_url = open_url
        self._plan: Plan | None = None
        self._import: tuple[str, Any] | None = None
        self._job: dict[str, Any] = {"name": None, "done": 0, "total": 0, "result": None, "error": None, "number": 0}
        self._job_lock = threading.Lock()
        self._stop = threading.Event()
        self._cancel = threading.Event()
        self._wake = threading.Event()
        self._look = threading.Event()
        self._sync_timer: threading.Timer | None = None
        self._edited = threading.Event()  # the library changed, which TempestPlayer should know
        self._version = 0  # grows when background work changed the library
        self._library.on_change(self._library_changed)
        self._devices = Devices(self._db, self._library, self._settings, self._secrets,
                                device.name if device else socket.gethostname(), self._other_device_changed)
        self._device_soon = threading.Event()
        self._device_hurry = threading.Event()
        self._round = threading.Lock()

    # Background work

    def _start(self) -> None:
        self._covers.check()
        self._covers.clean()
        self._db.daily_snapshot()
        self._metadata.clean_cache()
        threading.Thread(target=self._background, daemon=True, name="background").start()
        if self._notify:
            threading.Thread(target=self._tell_releases, daemon=True, name="alerts").start()
        if self._on_theme:
            self._themes.watch(self._on_theme)
        if self._device:  # a phone has no folders with videos and no other Tempest apps to talk to
            threading.Thread(target=self._sync_with_computer, daemon=True, name="computer").start()
        else:
            threading.Thread(target=self._look_for_videos, daemon=True, name="videos").start()
            threading.Thread(target=self._share, daemon=True, name="share").start()
            threading.Thread(target=self._listen_to_player, daemon=True, name="player").start()
            self._devices.listen()
        if self._settings.get("sync_auto"):
            self._schedule_sync(5)

    def _tell_releases(self) -> None:
        while not self._stop.wait(TELL_EVERY):
            try:
                self._tell_now()
            except Exception:
                if self._stop.is_set():
                    return  # the library was closed in the middle of it
                log.exception("Looking for releases failed")

    def _tell_now(self) -> None:
        notice, spots = self._alerts.due()
        if not notice or self._notify(notice.head, notice.text, notice.page):
            self._alerts.told(spots)

    def _sync_with_computer(self) -> None:
        """On the phone: at the start, after changes, and now and then. A computer that is off is nothing special."""
        while not self._stop.is_set():
            self._device_soon.clear()
            self._device_hurry.clear()
            self._sync_quietly()
            if self._device_soon.wait(DEVICE_SYNC_EVERY):
                self._device_hurry.wait(DEVICE_SYNC_DELAY)  # several changes in a row are one sync

    def _sync_quietly(self) -> None:
        try:
            if self._devices.known():
                self._devices.sync()
        except AppError as problem:
            log.info("Sync with the computer: %s", problem)
        except Exception:
            if not self._stop.is_set():
                log.exception("The sync with the computer failed")

    def _other_device_changed(self) -> None:
        self._version += 1
        self._wake.set()  # covers of new titles
        if self._device and self._settings.get("sync_auto"):
            self._schedule_sync(AUTO_SYNC_DELAY)

    def _visit(self) -> None:
        """One round of everything, for the times Android wakes the app without showing it."""
        self._sync_quietly()
        if self._settings.get("online"):
            self._look_online()
        if self._notify:
            self._tell_now()

    def _look_online(self) -> bool:
        """Covers, new data and related titles. Returns whether it is worth looking again at once."""
        with self._round:
            changed = self._covers.load_missing(self._stop) if self._settings.get("online") else 0
            self._version += bool(changed)
            changed = self._metadata.refresh_due(self._stop) + self._metadata.relate_due(self._stop)
            self._version += bool(changed)
            return bool(changed)

    def _share(self) -> None:
        while not self._stop.is_set():
            try:
                self._shared.write()
            except Exception:
                if self._stop.is_set():
                    return  # the library was closed in the middle of it
                log.exception("Sharing with TempestHome failed")
            self._stop.wait(SHARE_EVERY)

    def _look_for_videos(self) -> None:
        while not self._stop.is_set():
            self._look.clear()
            try:
                self._version += self._videos.scan(self._stop)
            except Exception:
                if self._stop.is_set():
                    return  # the library was closed in the middle of it
                log.exception("Looking for videos failed")
            self._look.wait(LOOK_EVERY)

    def _listen_to_player(self) -> None:
        version = -1
        while not self._stop.is_set():
            try:
                if self._settings.get("player_sync"):
                    changed = self._player.take_notes()
                    if self._settings.get("player_add") and self._settings.get("online"):
                        changed |= self._player.adopt(self._metadata.search, self._metadata.add, self._stop)
                    edited = self._edited.is_set() or version != self._version
                    self._edited.clear()
                    version = self._version
                    if edited:
                        changed |= self._player.try_again()
                    self._version += changed
                    if edited or changed or self._player.changed_there():
                        self._player.tell()
            except Exception:
                if self._stop.is_set():
                    return  # the library was closed in the middle of it
                log.exception("The sync with TempestPlayer failed")
            try:
                if self._settings.get("read_sync"):
                    self._reading.take_notes()
            except Exception:
                if self._stop.is_set():
                    return
                log.exception("Reading the notes of TempestRead failed")
            self._stop.wait(LISTEN_EVERY)

    def _background(self) -> None:
        while not self._stop.is_set():
            try:
                if self._look_online():
                    continue  # new pictures may be known now
            except Exception:
                if self._stop.is_set():
                    return  # the library was closed in the middle of it
                log.exception("Background work failed")
            self._wake.wait(WAKE_EVERY)
            self._wake.clear()

    def _library_changed(self) -> None:
        self._edited.set()
        self._wake.set()
        self._device_soon.set()
        if self._settings.get("sync_auto"):
            self._schedule_sync(AUTO_SYNC_DELAY)

    def _schedule_sync(self, delay: float) -> None:
        if self._sync_timer:
            self._sync_timer.cancel()
        self._sync_timer = threading.Timer(delay, self._auto_sync)
        self._sync_timer.daemon = True
        self._sync_timer.start()

    def _auto_sync(self) -> None:
        """Only after the first sync, which the user has seen and confirmed."""
        if self._stop.is_set() or not self._settings.get("sync_auto"):
            return
        if self._account.user() and self._settings.note("sync.anilist") and self._settings.get("online"):
            try:
                result = self._sync.apply(self._sync.plan(self._account), lambda done, total: None, self._stop)
                self._version += bool(result["done"])
            except AppError as problem:
                log.info("Automatic sync: %s", problem)
            except Exception:
                log.exception("Automatic sync failed")
        self._schedule_sync(AUTO_SYNC_EVERY)

    def _close(self) -> None:
        self._stop.set()
        self._cancel.set()
        self._wake.set()
        self._look.set()
        self._device_hurry.set()
        self._device_soon.set()
        self._devices.close()
        self._login.cancel()
        if self._sync_timer:
            self._sync_timer.cancel()
        self._themes.close()
        self._db.close()

    def _run_job(self, name: str, work: Callable[[], Any]) -> dict[str, Any]:
        """Long work in the background. The page asks for its state with status()."""
        with self._job_lock:
            if self._job["name"]:
                raise AppError("Something else is still running. Please wait a moment.")
            self._job = {"name": name, "done": 0, "total": 0, "result": None, "error": None, "number": self._job["number"] + 1}
            self._cancel.clear()
        job = self._job

        def run() -> None:
            try:
                job["result"] = work()
            except AppError as problem:
                job["error"] = str(problem)
            except Exception:
                log.exception("%s failed", name)
                job["error"] = "Something went wrong. The log file in the data folder has the details."
            finally:
                self._version += 1
                job["name"] = None
                self._wake.set()

        threading.Thread(target=run, daemon=True, name=name).start()
        return {"number": job["number"]}

    def _report(self, done: int, total: int) -> None:
        self._job["done"], self._job["total"] = done, total

    # Application

    def boot(self) -> dict[str, Any]:
        log.info("Interface loaded")
        return {"version": __version__, "platform": "android" if self._device else "windows", "settings": self._settings.all(), "counts": self._library.counts(),
                "providers": self._metadata.overview(), "account": self._account.user()}

    def status(self) -> dict[str, Any]:
        return {"job": dict(self._job), "library": self._version, "login": self._login.state(), "waiting": self._metadata.waiting()}

    def cancel_job(self) -> None:
        self._cancel.set()

    def set_setting(self, key: str, value: Any) -> dict[str, Any]:
        result = self._settings.set(key, value)
        if key == "sync_auto" and value:
            self._schedule_sync(1)
        if key == "home_share":
            try:
                self._shared.write()  # switching off removes the shared file at once
            except OSError:
                log.warning("The file for TempestHome could not be updated", exc_info=True)
        self._wake.set()
        self._on_setting()
        return result

    # Tempest themes, shared with every Tempest app ----------------------------------------------
    def theme_current(self) -> dict[str, Any]:
        return self._themes.current()

    def tempest_themes(self) -> dict[str, Any]:
        return self._themes.overview()

    def set_tempest_theme(self, theme: str | None) -> dict[str, Any]:
        """Track's own theme, or None to follow the global Tempest theme."""
        return self._themes.choose(theme)

    def open_link(self, url: str) -> None:
        parts = urlsplit(url)
        if parts.scheme != "https" or not parts.hostname:
            raise AppError("This address cannot be opened")
        self._open_url(url)

    # Library

    def library(self, kind: str | None = None) -> list[dict[str, Any]]:
        return self._library.cards(kind)

    def counts(self) -> dict[str, int]:
        return self._library.counts()

    def title(self, title_id: str) -> dict[str, Any]:
        return self._library.details(title_id)

    def add(self, provider: str, kind: str, external_id: str, status: str | None = None) -> dict[str, Any]:
        title_id, new = self._metadata.add(provider, kind, external_id, status)
        return {"id": title_id, "new": new, "card": self._library.card(title_id)}

    def add_manual(self, kind: str, fields: dict[str, Any], status: str | None = None) -> dict[str, Any]:
        title_id, new = self._library.add_manual(kind, fields, status)
        return {"id": title_id, "new": new, "card": self._library.card(title_id)}

    def update(self, title_id: str, changes: dict[str, Any]) -> dict[str, Any]:
        return self._library.update(title_id, changes)

    def step(self, title_id: str, amount: int) -> dict[str, Any]:
        return self._library.step(title_id, amount)

    def mark_episodes(self, title_id: str, season: int, number: int | None, watched: bool) -> dict[str, Any]:
        return self._library.mark_episodes(title_id, season, number, watched)

    def start_again(self, title_id: str) -> dict[str, Any]:
        return self._library.start_again(title_id)

    def add_viewing(self, title_id: str, at: str | None = None) -> dict[str, Any]:
        return self._library.add_viewing(title_id, at)

    def remove_viewing(self, history_id: str) -> dict[str, Any]:
        return self._library.remove_viewing(history_id)

    def remove(self, title_id: str) -> None:
        self._library.remove(title_id)

    def restore_title(self, title_id: str) -> dict[str, Any]:
        return self._library.restore(title_id)

    def removed(self) -> list[dict[str, Any]]:
        return self._library.removed()

    def purge_removed(self) -> int:
        self._db.snapshot("before-cleaning")
        return self._library.purge_removed()

    def refresh(self, title_id: str) -> dict[str, Any]:
        self._metadata.refresh(title_id)
        self._wake.set()
        return self._library.details(title_id)

    def connect_title(self, title_id: str, provider: str, kind: str, external_id: str) -> dict[str, Any]:
        self._metadata.connect(title_id, provider, kind, external_id)
        return self._library.details(title_id)

    def set_cover(self, title_id: str, data: str | None) -> dict[str, Any]:
        """Use an own picture, or the one of the service again."""
        if data is None:
            self._library.set_cover(title_id, None)
        else:
            self._covers.set_own(title_id, _decode(data))
        return self._library.details(title_id)

    # Search and Discover

    def search(self, text: str, kinds: list[str]) -> dict[str, Any]:
        return self._metadata.search(text, kinds)

    def shelves(self, kind: str) -> dict[str, Any]:
        return self._metadata.shelves(kind)

    def discover(self, kind: str, section: str, genre: str | None = None, year: int | None = None) -> dict[str, Any]:
        return self._metadata.discover(kind, section, genre, year)

    def credits(self, title_id: str | None = None, provider: str | None = None, kind: str | None = None,
                external_id: str | None = None) -> dict[str, Any] | None:
        return self._metadata.credits(title_id, provider, kind, external_id)

    def preview(self, provider: str, kind: str, external_id: str) -> dict[str, Any]:
        return self._metadata.preview(provider, kind, external_id)

    def recommendations(self) -> list[dict[str, Any]]:
        return self._metadata.recommendations()

    # Lists

    def lists(self) -> dict[str, Any]:
        return self._lists.all()

    def list(self, list_id: str) -> dict[str, Any]:
        return self._lists.get(list_id)

    def create_list(self, name: str, description: str = "") -> dict[str, Any]:
        return self._lists.create(name, description)

    def update_list(self, list_id: str, changes: dict[str, Any]) -> dict[str, Any]:
        return self._lists.update(list_id, changes)

    def delete_list(self, list_id: str) -> None:
        self._lists.delete(list_id)

    def restore_list(self, list_id: str) -> None:
        self._lists.restore(list_id)

    def put_in_list(self, list_id: str, title_id: str, inside: bool) -> None:
        self._lists.put(list_id, title_id, inside)

    def reorder_list(self, list_id: str, title_ids: list[str]) -> None:
        self._lists.reorder(list_id, title_ids)

    # Dashboard and statistics

    def upcoming(self) -> list[dict[str, Any]]:
        """Releases of the next four weeks for titles the user follows."""
        until = (date.today() + timedelta(days=28)).isoformat()
        found = self._db.rows(
            """SELECT t.id, x.season, x.number, x.name AS episode, x.air_date AS at FROM episodes x
               JOIN titles t ON t.id = x.title_id JOIN entries e ON e.title_id = t.id
               WHERE t.kind = 'tv' AND e.deleted_at IS NULL AND e.status IN ('current', 'planned')
               AND x.air_date BETWEEN ? AND ?
               UNION ALL
               SELECT t.id, t.next_season, t.next_unit, '', t.next_at FROM titles t JOIN entries e ON e.title_id = t.id
               WHERE t.kind IN ('anime', 'manga') AND e.deleted_at IS NULL AND e.status IN ('current', 'planned')
               AND t.next_at BETWEEN ? AND ?
               UNION ALL
               SELECT t.id, NULL, NULL, '', t.start_date FROM titles t JOIN entries e ON e.title_id = t.id
               WHERE e.deleted_at IS NULL AND e.status = 'planned' AND t.next_at IS NULL
               AND t.kind <> 'tv' AND length(t.start_date) = 10 AND t.start_date BETWEEN ? AND ?
               ORDER BY 5 LIMIT 30""", today(), until, now(), until + "T99", today(), until)
        return found

    def statistics(self) -> dict[str, Any]:
        return self._stats.overview()

    def activity(self, days: int) -> Any:
        return self._stats.activity(max(1, min(400, int(days))))

    # Services

    def providers(self) -> list[dict[str, Any]]:
        return self._metadata.overview()

    def set_key(self, provider: str, key: str) -> list[dict[str, Any]]:
        """Store a key after the service has accepted it. An empty key deletes it."""
        service = self._metadata.providers.get(provider)
        if not isinstance(service, TMDB):
            raise AppError("This service needs no key")
        key = "".join(key.split())
        if key:
            if not key.isascii():
                raise AppError("This is not a key")
            service.check(key)
        self._secrets.set(f"{provider}.key", key or None)
        self._metadata.clean_cache(everything=True)
        self._wake.set()
        return self._metadata.overview()

    def clear_cache(self) -> None:
        self._metadata.clean_cache(everything=True)

    # Account and synchronisation

    def account(self) -> dict[str, Any]:
        return {"user": self._account.user(), "client_id": self._own_client(),
                "redirect": self._login.address, "last": self._settings.note("sync.anilist"),
                "linked": self._db.value("SELECT count(*) FROM sync_links WHERE service = 'anilist'")}

    def _own_client(self) -> str:
        """The client ID that the user entered, or nothing for the one of TempestTrack."""
        own = self._settings.note("anilist.client") or ""
        return "" if own == CLIENT_ID else own

    def start_login(self, client_id: str = "") -> None:
        """Open AniList in the browser. Without a client ID, the one of TempestTrack is used."""
        client_id = client_id.strip()
        if client_id and (not client_id.isascii() or not client_id.isdigit() or len(client_id) > 12):
            raise AppError("The client ID is a number")
        self._settings.set_note("anilist.client", client_id)
        client_id = client_id or CLIENT_ID
        self._login.start()
        self._open_url(f"https://anilist.co/api/v2/oauth/authorize?client_id={client_id}&response_type=token")

    def finish_login(self, token: str) -> str:
        """For the case that the browser could not hand over the token by itself."""
        user = self._account.connect(token)
        self._login.cancel()
        return user

    def disconnect(self) -> None:
        self._account.disconnect()
        self._sync.forget("anilist")
        self._settings.set("sync_auto", False)
        self._settings.set("anime_provider", "kitsu")

    def plan_sync(self, user: str | None = None) -> dict[str, Any]:
        """Look what a sync would do. With `user`, look at the public list of somebody instead."""
        if user is not None:
            user = user.strip().lstrip("@")
            if not user or len(user) > 40:
                raise AppError("Enter a user name of AniList")

        def work() -> dict[str, Any]:
            self._plan = self._sync.plan(self._account, user)
            return self._plan.summary()
        return self._run_job("plan", work)

    def apply_sync(self, plan_id: str) -> dict[str, Any]:
        plan = self._plan
        if not plan or plan.id != plan_id:
            raise AppError("This preview is outdated. Please look again.")
        self._plan = None
        return self._run_job("sync", lambda: self._sync.apply(plan, self._report, self._cancel))

    # The user's other devices

    def devices(self) -> dict[str, Any]:
        return self._devices.state()

    def open_pairing(self) -> dict[str, Any]:
        """On the computer: show a code for the phone."""
        return self._devices.open_pairing()

    def close_pairing(self) -> None:
        self._devices.close_pairing()

    def forget_device(self, device_id: str) -> dict[str, Any]:
        self._devices.forget(device_id)
        if not self._device:
            self._devices.listen()
        return self._devices.state()

    def find_computers(self) -> list[dict[str, Any]]:
        return self._devices.find()

    def pair(self, address: str, code: str) -> str:
        return self._devices.pair(address, code)

    def sync_devices(self) -> dict[str, Any]:
        return self._run_job("devices", self._devices.sync)

    def sync_devices_soon(self) -> None:
        """The app came to the front or goes away."""
        self._device_hurry.set()
        self._device_soon.set()

    # The phone

    def device_screen(self, background: str) -> None:
        """The bars of the system get the colour of the theme."""
        if self._device and re.fullmatch("#[0-9A-Fa-f]{6}", background):
            self._device.screen(background)

    # Notifications and running in the background

    def background(self) -> dict[str, Any]:
        return {"autostart": autostart.is_on(), "possible": autostart.possible(), "window": self._notify is not None}

    def set_autostart(self, on: bool) -> dict[str, Any]:
        if not autostart.possible():
            raise AppError("Only the finished program can start with Windows, not the source code")
        try:
            autostart.switch(bool(on))
        except OSError:
            raise AppError("Windows did not allow this change") from None
        return self.background()

    def test_notice(self) -> None:
        if not self._notify or not self._notify("TempestTrack", "This is how a new episode looks", None):
            raise AppError("Allow notifications for TempestTrack in the settings of the phone" if self._device
                           else "This works only in the window of TempestTrack")

    # Video files on this computer

    def videos(self) -> dict[str, Any]:
        return self._videos.state()

    def playable(self) -> dict[str, list[str]]:
        return self._videos.playable()

    def title_videos(self, title_id: str) -> dict[str, Any]:
        return self._videos.details(title_id)

    def add_video_folder(self) -> dict[str, Any]:
        if folder := self._ask_for("folder"):
            self._videos.add_folder(folder)
            self._look.set()
        return self._videos.state()

    def remove_video_folder(self, path: str) -> dict[str, Any]:
        self._videos.remove_folder(path)
        self._version += 1
        return self._videos.state()

    def choose_player(self) -> dict[str, Any]:
        if program := self._ask_for("program"):
            self._videos.set_player(program)
        return self._videos.state()

    def windows_player(self) -> dict[str, Any]:
        self._videos.set_player(None)
        return self._videos.state()

    def look_for_videos(self) -> None:
        self._look.set()

    def link_videos(self, title_id: str, files: str | None, shift: int = 0) -> None:
        self._videos.link(title_id, files, shift)

    def unlink_videos(self, title_id: str) -> None:
        self._videos.unlink(title_id)

    def play(self, title_id: str, spot: str) -> str:
        return self._videos.play(title_id, spot)

    # TempestPlayer

    def player(self) -> dict[str, Any]:
        return self._player.state()

    def reading(self) -> dict[str, Any]:
        """The sync with TempestRead."""
        return self._reading.state()

    def player_waiting(self) -> list[dict[str, Any]]:
        return self._player.waiting() if self._settings.get("player_sync") else []

    def player_choose(self, kind: str, key: str, season: int, title_id: str | None, shift: int = 0) -> int:
        """What was watched is this title. Returns how many of its episodes the title does not have."""
        left = self._player.choose((kind, key, season), title_id, shift)
        self._edited.set()
        return left

    def player_ask_again(self) -> None:
        self._player.ask_again()

    def _ask_for(self, what: str) -> str | None:
        """Paths come only from a window of Windows, never from the page."""
        if not self._choose:
            raise AppError("This works only in the window of TempestTrack")
        return self._choose(what)

    # Import, export, backup

    def read_import(self, name: str, data: str) -> dict[str, Any]:
        """Check a file and say what it would change. Nothing is changed yet."""
        raw = _decode(data)
        if raw[:2] == b"\x1f\x8b" or raw.lstrip(b"\xef\xbb\xbf \r\n\t")[:1] == b"<":
            rows = mal_xml.parse(raw)
            self._import = ("mal", rows)
            return {"type": "mal", "name": name, **mal_xml.preview(self._library, rows)}
        tables = self._backup.read(raw)
        self._import = ("backup", tables)
        return {"type": "backup", "name": name, **self._backup.preview(tables)}

    def apply_import(self, mode: str) -> int:
        """`mode`: add only new titles, overwrite known ones as well, or replace the library by a backup."""
        if not self._import or mode not in ("add", "overwrite", "replace"):
            raise AppError("Choose a file first")
        kind, content = self._import
        if kind == "mal":
            if mode == "replace":
                raise AppError("Only a backup can replace the library")
            count = mal_xml.load(self._db, self._library, content, mode == "overwrite")
        else:
            count = self._backup.restore(content, mode == "replace")
            if mode == "replace":
                self._devices.library_replaced()
            self._covers.check()
        self._import = None
        self._version += 1
        self._wake.set()
        return count

    def export(self, form: str) -> dict[str, Any] | None:
        """Save a file where the user wants it. Returns None if the user cancelled."""
        day = date.today().isoformat()
        missing = 0
        if form == "json":
            name, data = f"TempestTrack-{day}.json", self._backup.export_json()
        elif form == "csv":
            name, data = f"TempestTrack-{day}.csv", self._backup.export_csv()
        elif form in ("mal-anime", "mal-manga"):
            kind = check_kind(form[4:])
            data, count, missing = mal_xml.export(self._db, self._library, kind)
            if not count:
                raise AppError("None of these titles has an id of MyAnimeList yet")
            name = f"{kind}list-{day}.xml.gz"
        else:
            raise AppError("Unknown format")
        target = self._save_file(name)
        if not target:
            return None
        try:
            staged = Path(f"{target}.part")
            staged.write_bytes(data)
            os.replace(staged, target)
        except OSError as problem:
            raise AppError(f"The file could not be saved: {problem.strerror}") from None
        return {"path": self._device.deliver(Path(target)) if self._device else target, "missing": missing}

    def _save_to_exports(self, name: str) -> str:
        folder = self._folder / "exports"
        folder.mkdir(exist_ok=True)
        return str(folder / name)

    def storage(self) -> dict[str, Any]:
        def size(folder: Path) -> int:
            return sum(file.stat().st_size for file in folder.glob("*") if file.is_file())
        copies = sorted(self._db.copies_dir.glob("library-*.db"), reverse=True)
        return {"file": str(self._db.file), "database": sum(file.stat().st_size for file in self._folder.glob("library.db*")), "covers": size(self._covers.folder),
                "cache": self._metadata.cache_size(), "copies": [{"name": c.name, "size": c.stat().st_size} for c in copies],
                "removed": len(self._library.removed())}

    def verify(self) -> list[str]:
        return self._db.verify()

    def open_folder(self) -> None:
        os.startfile(self._folder)


def _decode(data: str) -> bytes:
    try:
        return base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError, TypeError):
        raise AppError("The file could not be read") from None
