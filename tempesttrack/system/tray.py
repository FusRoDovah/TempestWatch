"""The icon next to the clock: notifications, and running without a window.

The window belongs to Windows Forms, so everything here runs on its thread.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from tempesttrack import APP_NAME
from tempesttrack.core.paths import resource

log = logging.getLogger(__name__)
HEAD, TEXT = 63, 255  # what Windows accepts


class Tray:
    def __init__(self, keep_running: Callable[[], bool], open_page: Callable[[str], None]) -> None:
        self._keep_running = keep_running
        self._open_page = open_page
        self._form: Any = None
        self._icon: Any = None
        self._page: str | None = None
        self._quitting = False

    def attach(self, form: Any) -> None:
        """Take over the window, once it exists."""
        self._form = form
        self._run(self._set_up)

    def _run(self, work: Callable[[], None]) -> None:
        if self._form is None or self._form.IsDisposed:
            return
        from System import Action  # provided by pythonnet

        def safe() -> None:
            try:
                work()
            except Exception:
                log.exception("The icon next to the clock failed")
        self._form.BeginInvoke(Action(safe))

    def _set_up(self) -> None:
        from System.Drawing import Icon
        from System.Windows.Forms import ContextMenuStrip, NotifyIcon
        self._icon = NotifyIcon()
        self._icon.Icon = Icon(str(resource("ui", "icon.ico")))
        self._icon.Text = APP_NAME
        menu = ContextMenuStrip()
        menu.Items.Add("Open").Click += lambda *_: self._show()
        menu.Items.Add("Quit").Click += lambda *_: self._quit()
        self._icon.ContextMenuStrip = menu
        self._icon.MouseClick += self._clicked
        self._icon.BalloonTipClicked += lambda *_: self._show(self._page)
        self._icon.BalloonTipClosed += lambda *_: self._update()
        self._form.FormClosing += self._closing
        self._form.VisibleChanged += lambda *_: self._update()
        self._update()

    def _update(self) -> None:
        """The icon is there as long as it is the only way back to the window."""
        if self._icon is not None:
            self._icon.Visible = self._keep_running() or not self._form.Visible

    def update(self) -> None:
        self._run(self._update)

    def _clicked(self, _: Any, event: Any) -> None:
        from System.Windows.Forms import MouseButtons
        if event.Button == MouseButtons.Left:
            self._show()

    def _closing(self, _: Any, event: Any) -> None:
        from System.Windows.Forms import CloseReason
        # Only the user closing the window is meant. Windows must always be able to shut down.
        if event.CloseReason == CloseReason.UserClosing and self._keep_running() and not self._quitting:
            event.Cancel = True
            self._form.Hide()
        elif not event.Cancel and self._icon is not None:
            self._icon.Dispose()
            self._icon = None

    def show(self) -> None:
        self._run(self._show)

    def _show(self, page: str | None = None) -> None:
        from System.Windows.Forms import FormWindowState
        self._form.Show()
        if self._form.WindowState == FormWindowState.Minimized:
            self._form.WindowState = FormWindowState.Normal
        self._form.Activate()
        self._update()
        if page:
            self._open_page(page)

    def _quit(self) -> None:
        self._quitting = True
        self._form.Close()

    def notify(self, head: str, text: str, page: str | None = None) -> bool:
        """Show a notification of Windows. A click opens `page`."""
        if self._icon is None:
            return False

        def work() -> None:
            from System.Windows.Forms import ToolTipIcon
            self._page = page
            self._icon.Visible = True
            self._icon.ShowBalloonTip(10000, _short(head, HEAD), _short(text, TEXT), getattr(ToolTipIcon, "None"))
        self._run(work)
        return True


def _short(text: str, length: int) -> str:
    return text if len(text) <= length else text[:length - 1].rstrip() + "…"
