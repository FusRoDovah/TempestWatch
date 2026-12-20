"""Starts the built program with an empty data folder and checks that its window loads the interface.

    .venv\\Scripts\\python tools\\check_build.py
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

PROGRAM = Path(__file__).resolve().parents[1] / "dist" / "TempestWatch" / "TempestWatch.exe"


def main() -> None:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        process = subprocess.Popen([str(PROGRAM)], env={**os.environ, "TEMPESTWATCH_HOME": folder})
        log = Path(folder, "tempestwatch.log")
        try:
            for _ in range(90):
                text = log.read_text(encoding="utf-8") if log.exists() else ""
                if "Interface loaded" in text:
                    print("The window opened and loaded the interface")
                    return
                if process.poll() is not None:
                    break
                time.sleep(1)
            sys.exit(f"The program did not start properly:\n{text}")
        finally:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True, check=False)
            process.wait(10)
            time.sleep(1)


if __name__ == "__main__":
    main()
