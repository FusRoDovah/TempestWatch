"""The former name, TempestWatch, stays where existing libraries and other programs depend on it."""

import json

from tempesttrack.core import paths
from tempesttrack.services.backup import Backup


def test_library_stays_where_it_was(monkeypatch, tmp_path):
    monkeypatch.delenv("TEMPESTWATCH_HOME", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert paths.data_dir() == tmp_path / "TempestWatch"


def test_backup_with_the_former_name(world):
    backup = Backup(world.db, world.library)
    content = json.loads(backup.export_json())
    assert content["app"] == "TempestTrack"
    content["app"] = "TempestWatch"
    assert backup.read(json.dumps(content).encode())["titles"] == []
