"""Where the application keeps its files."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from tempestwatch import APP_NAME


def data_dir() -> Path:
    override = os.environ.get("TEMPESTWATCH_HOME")
    if override:
        return Path(override)
    return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / APP_NAME


def resource(*parts: str) -> Path:
    """Path of a file shipped with the application."""
    base = Path(getattr(sys, "_MEIPASS", "")) / "tempestwatch" if getattr(sys, "frozen", False) \
        else Path(__file__).resolve().parent.parent
    return base.joinpath(*parts)
