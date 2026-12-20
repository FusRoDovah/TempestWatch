"""Starting with Windows, for the current user only. The user can also see and change this in the Task Manager."""

from __future__ import annotations

import sys
import winreg

from tempestwatch import APP_NAME

KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
OPTION = "--background"


def possible() -> bool:
    """Only the finished program has a file that Windows can start."""
    return bool(getattr(sys, "frozen", False))


def command() -> str:
    return f'"{sys.executable}" {OPTION}'


def _stored() -> str | None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY) as key:
            return str(winreg.QueryValueEx(key, APP_NAME)[0])
    except FileNotFoundError:
        return None


def is_on() -> bool:
    return _stored() is not None


def switch(on: bool) -> None:
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, KEY) as key:
        if on:
            winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, command())
        elif is_on():
            winreg.DeleteValue(key, APP_NAME)


def repair() -> None:
    """After an update the program may be in another folder. The copy that was started last is the one to start."""
    if possible() and _stored() not in (None, command()):
        switch(True)
