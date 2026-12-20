"""Tempest themes: the shared look of all Tempest apps, from the tempest-themes package.

TempestWatch never needs TempestHome for this. The themes come with the program, the shared folder
(%APPDATA%\\Tempest) is created by whichever Tempest app starts first, and if that folder is broken
the bundled themes are used. Watch only changes its own entry in the shared settings.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from tempestwatch.core.errors import AppError

log = logging.getLogger(__name__)
APP_ID = "tempestwatch"


class Themes:
    def __init__(self, root: Any = None) -> None:
        from tempest_themes import ThemeStore

        self.store = ThemeStore(APP_ID, root)
        self._watcher: Any = None
        try:
            self.store.ensure()
        except OSError:
            log.warning("The shared theme folder could not be prepared; the built-in themes are used", exc_info=True)

    def current(self) -> dict[str, Any]:
        """The theme Watch shows now, with its background art."""
        r = self.store.resolve()
        return {"theme": r.theme.data, "motif": r.motif_svg, "source": r.source, "reason": r.reason}

    def overview(self) -> dict[str, Any]:
        """The themes to choose from and Watch's own choice (None: it follows the global theme)."""
        config = self.store.read_config()
        entry = config["apps"].get(APP_ID, {})
        themes = [{"id": t.id, "name": t.data["name"]} for t in self.store.list_themes()]
        themes.sort(key=lambda t: (t["id"] != "default", t["name"].lower()))
        by_id = {t["id"]: t["name"] for t in themes}
        own = entry.get("theme") if entry.get("override") or config["mode"] == "individual" else None
        return {"themes": themes, "own": own, "mode": config["mode"],
                "global": config["global"], "globalName": by_id.get(config["global"], config["global"])}

    def choose(self, theme: str | None) -> dict[str, Any]:
        """Give Watch its own theme, or None to follow the global theme again."""
        if theme is not None and theme not in {t.id for t in self.store.list_themes()}:
            raise AppError("This theme is not installed")
        try:
            self.store.set_app_theme(theme, override=theme is not None)
        except OSError as problem:
            raise AppError("The shared theme settings could not be saved") from problem
        return self.overview()

    def watch(self, changed: Callable[[], None]) -> None:
        """Call changed when any Tempest app changed the shared theme settings."""
        from tempest_themes import ConfigWatcher

        self._watcher = ConfigWatcher(self.store, lambda _resolved: changed())
        self._watcher.start()

    def close(self) -> None:
        if self._watcher:
            self._watcher.stop()
