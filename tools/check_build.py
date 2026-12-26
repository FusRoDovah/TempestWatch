"""Starts the built program with a new data folder, checks that its window loads the interface, and syncs with it like a phone.

    .venv\\Scripts\\python tools\\check_build.py
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROGRAM = [str(ROOT / "dist" / "TempestTrack" / "TempestTrack.exe")]
HOST = "127.0.0.1"
sys.path.insert(0, str(ROOT))


def device(folder: Path, name: str):
    from tempesttrack.devices.service import Devices
    from tempesttrack.services.library import Library
    from tempesttrack.services.settings import Settings
    from tempesttrack.storage.database import Database
    from tempesttrack.system.secrets import Secrets

    folder.mkdir(exist_ok=True)
    db = Database(folder / "library.db")
    settings = Settings(db)
    return db, Devices(db, Library(db, settings), settings, Secrets(folder / "keys.dat"), name, host=HOST)


def main() -> None:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as place:
        folder = Path(place, "computer")
        computer_db, computer = device(folder, "Computer")
        phone_db, phone = device(Path(place, "phone"), "Phone")
        phone.pair(HOST, computer.open_pairing()["code"])
        computer.close()
        computer_db.close()
        process = subprocess.Popen(PROGRAM, env={**os.environ, "TEMPESTWATCH_HOME": str(folder)})
        log = folder / "tempesttrack.log"
        try:
            for _ in range(90):
                text = log.read_text(encoding="utf-8") if log.exists() else ""
                if "Interface loaded" in text:
                    print("The window opened and loaded the interface")
                    phone.sync()
                    print("A phone can sync with it")
                    return
                if process.poll() is not None:
                    break
                time.sleep(1)
            sys.exit(f"The program did not start properly:\n{text}")
        finally:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True, check=False)
            process.wait(10)
            phone_db.close()
            time.sleep(1)


if __name__ == "__main__":
    main()
