"""Serves TempestTrack for a normal browser, to work on the interface.

    .venv\\Scripts\\python tools\\dev.py <data folder> [port] [--phone]

--phone: like the Android app, to be looked at in a small window.
"""

import sys
import time
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tempesttrack.api import Api  # noqa: E402
from tempesttrack.core import paths  # noqa: E402
from tempesttrack.server import Server  # noqa: E402

phone = "--phone" in sys.argv
if phone:
    sys.argv.remove("--phone")
same = lambda data: data  # noqa: E731
device = SimpleNamespace(name="Test phone", cipher=(same, same), screen=print, deliver=str) if phone else None
folder = Path(sys.argv[1]).resolve()
folder.mkdir(parents=True, exist_ok=True)
api = Api(folder, open_url=print, device=device)
server = Server(api, paths.resource("ui"), folder / "covers", int(sys.argv[2]) if len(sys.argv) > 2 else 0, key="dev")
server.start()
api._start()
print(server.url, flush=True)
try:
    while True:
        time.sleep(1)
except KeyboardInterrupt:
    server.close()
    api._close()
