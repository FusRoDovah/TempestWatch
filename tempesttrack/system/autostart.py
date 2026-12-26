"""Starting with Windows, for the current user only. The user can also see and change this in the Task Manager."""

from __future__ import annotations

import sys

try:
    import winreg
except ImportError:  # the phone app
    winreg = None

from tempesttrack import APP_NAME, FORMER_NAME

KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
OPTION = "--background"


def possible() -> bool:
    """Only the finished program has a file that Windows can start."""
    return bool(getattr(sys, "frozen", False))


def command() -> str:
    return f'"{sys.executable}" {OPTION}'


def _stored(name: str = APP_NAME) -> str | None:
    if not winreg:
        return None
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY) as key:
            return str(winreg.QueryValueEx(key, name)[0])
    except FileNotFoundError:
        return None


def is_on() -> bool:
    return any(_stored(name) is not None for name in (APP_NAME, FORMER_NAME))


def switch(on: bool) -> None:
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, KEY) as key:
        if on:
            winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, command())
        for name in (FORMER_NAME,) if on else (APP_NAME, FORMER_NAME):
            if _stored(name) is not None:
                winreg.DeleteValue(key, name)


def repair() -> None:
    """After an update the program may be in another folder. The copy that was started last is the one to start.
    An entry with the former name is replaced."""
    if possible() and is_on() and (_stored() != command() or _stored(FORMER_NAME) is not None):
        switch(True)
