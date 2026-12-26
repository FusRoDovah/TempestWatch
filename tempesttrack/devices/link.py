"""The connection between two devices in the same network: encrypted, and only for devices that know the same key.

TLS with a shared key (PSK) proves both sides to each other, so there are no certificates and no accounts. The first key
comes from the code that the user types once; it is stretched, works once and only for a few minutes.
"""

from __future__ import annotations

import hashlib
import json
import logging
import secrets
import socket
import ssl
import threading
import zlib
from collections.abc import Callable
from typing import Any

from tempesttrack.core.errors import AppError

log = logging.getLogger(__name__)
PORT = 48133  # for the connection, and by UDP for finding each other
VERSION = 1  # rises when devices with an older version cannot take part any more
CIPHERS = "ECDHE-PSK-CHACHA20-POLY1305"
PAIRING = "pair"
LETTERS = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"  # without those that look alike
CODE_LENGTH = 12
LARGEST = 200_000_000
WAIT = 60
QUESTION = b"TempestTrack?"


class NotReachable(AppError):
    pass


def new_code() -> str:
    return "".join(secrets.choice(LETTERS) for _ in range(CODE_LENGTH))


def key_of_code(code: str) -> bytes:
    clean = "".join(code.upper().split()).replace("-", "")
    if len(clean) != CODE_LENGTH or set(clean) - set(LETTERS):
        raise AppError(f"The code has {CODE_LENGTH} letters and digits. 0, 1, I and O are never part of it.")
    return hashlib.scrypt(clean.encode(), salt=b"TempestTrack pairing", n=2 ** 14, r=8, p=1, dklen=32)


def _context(protocol: int) -> ssl.SSLContext:
    context = ssl.SSLContext(protocol)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE  # the shared key proves who it is; other ciphers are not allowed
    context.minimum_version = context.maximum_version = ssl.TLSVersion.TLSv1_2
    context.set_ciphers(CIPHERS)
    return context


class Line:
    """One connection that sends and receives whole messages."""

    def __init__(self, connection: ssl.SSLSocket, name: str) -> None:
        self._connection = connection
        self.name = name  # who is there: PAIRING, or the id of a device

    def send(self, message: dict[str, Any]) -> None:
        data = zlib.compress(json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode())
        try:
            self._connection.sendall(len(data).to_bytes(4) + data)
        except OSError:
            raise NotReachable("The connection to the other device broke off") from None

    def receive(self) -> dict[str, Any]:
        size = int.from_bytes(self._read(4))
        if size > LARGEST:
            raise AppError("The other device sent too much")
        unpack = zlib.decompressobj()
        try:
            text = unpack.decompress(self._read(size), LARGEST)
            message = json.loads(text) if unpack.eof else None
        except (zlib.error, ValueError, RecursionError):
            message = None
        if not isinstance(message, dict):
            raise AppError("The other device sent something that cannot be read")
        if message.get("error"):
            raise AppError(str(message["error"])[:300])
        return message

    def _read(self, size: int) -> bytes:
        parts = bytearray()
        while len(parts) < size:
            try:
                part = self._connection.recv(min(size - len(parts), 1 << 20))
            except OSError:
                part = b""
            if not part:
                raise NotReachable("The connection to the other device broke off")
            parts += part
        return bytes(parts)

    def close(self) -> None:
        self._connection.close()


def connect(address: str, name: str, key: bytes, port: int = PORT) -> Line:
    context = _context(ssl.PROTOCOL_TLS_CLIENT)
    context.set_psk_client_callback(lambda hint: (name, key))
    try:
        plain = socket.create_connection((address, port), timeout=6)
    except (OSError, UnicodeError):
        raise NotReachable("The computer does not answer. TempestTrack has to be running there, in the same network.") from None
    try:
        plain.settimeout(WAIT)
        return Line(context.wrap_socket(plain), name)
    except OSError:
        plain.close()
        raise AppError("The computer did not accept the code. It works only once and for ten minutes."
                       if name == PAIRING else "The computer does not know this device any more. Please connect it again.") from None


class Listener:
    """Waits for the other devices. `key(name)` returns the key of a device, `answer(line)` talks to it."""

    def __init__(self, key: Callable[[str], bytes | None], answer: Callable[[Line], None], about: Callable[[], dict[str, Any]],
                 port: int = PORT, host: str = "") -> None:
        self._key = key
        self._answer = answer
        self._about = about
        self._closed = False
        try:
            self._server = socket.create_server((host, port), backlog=5)
        except OSError:
            raise AppError(f"Port {port} is used by another program, so other devices cannot connect") from None
        self.port = self._server.getsockname()[1]
        self._finder: socket.socket | None = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            self._finder.bind((host, self.port))
            threading.Thread(target=self._be_found, daemon=True, name="found").start()
        except OSError:  # then the address has to be typed
            self._finder.close()
            self._finder = None
        self._busy = threading.BoundedSemaphore(8)  # strangers in the network cannot pile up connections
        threading.Thread(target=self._wait, daemon=True, name="devices").start()

    def _wait(self) -> None:
        while not self._closed:
            try:
                plain, _ = self._server.accept()
            except OSError:
                if self._closed:
                    return
                continue
            if not self._busy.acquire(blocking=False):
                plain.close()
                continue
            threading.Thread(target=self._serve, args=(plain,), daemon=True, name="device").start()

    def _serve(self, plain: socket.socket) -> None:
        names: list[str] = []

        def key(name: str | None) -> bytes:
            names.append(name or "")
            return self._key(name or "") or secrets.token_bytes(32)  # a stranger fails like a wrong key
        line = None
        try:
            plain.settimeout(10)
            context = _context(ssl.PROTOCOL_TLS_SERVER)
            context.set_psk_server_callback(key)
            connection = context.wrap_socket(plain, server_side=True)
            connection.settimeout(WAIT)
            line = Line(connection, names[-1])
            self._answer(line)
        except AppError as problem:
            log.info("A device: %s", problem)
            self._tell(line, str(problem))
        except OSError:
            log.info("A connection was refused or broke off")
        except Exception:
            log.exception("Talking to a device failed")
            self._tell(line, "Something went wrong on the computer. Its log file has the details.")
        finally:
            (line or plain).close()
            self._busy.release()

    @staticmethod
    def _tell(line: Line | None, problem: str) -> None:
        if line:
            try:
                line.send({"error": problem})
            except AppError:
                pass

    def _be_found(self) -> None:
        finder = self._finder
        while not self._closed and finder:
            try:
                question, where = finder.recvfrom(64)
                if question == QUESTION:
                    finder.sendto(json.dumps({**self._about(), "port": self.port}).encode(), where)
            except OSError:
                if self._closed:
                    return

    def close(self) -> None:
        self._closed = True
        self._server.close()
        if self._finder:
            self._finder.close()


def find(port: int = PORT, wait: float = 1.5, where: tuple[str, ...] = ("255.255.255.255",)) -> list[dict[str, Any]]:
    """The computers in this network where TempestTrack waits for devices. Only a hint: the key decides later."""
    found: dict[str, dict[str, Any]] = {}
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as asker:
        asker.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        asker.settimeout(wait)
        try:
            for address in where:
                asker.sendto(QUESTION, (address, port))
            while True:
                data, (address, _) = asker.recvfrom(1000)
                about = json.loads(data)
                if isinstance(about, dict) and isinstance(about.get("id"), str) and isinstance(about.get("port"), int):
                    found[about["id"]] = {"id": about["id"], "name": str(about.get("name"))[:60], "address": address, "port": about["port"]}
        except (OSError, ValueError):
            pass
    return list(found.values())


def addresses() -> list[str]:
    """Where this computer can be reached in its networks, the usual one first."""
    found = []
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("192.0.2.1", 9))  # sends nothing, only asks for the way
            found.append(probe.getsockname()[0])
        except OSError:
            pass
    try:
        found += socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        pass
    return [one for one in dict.fromkeys(found) if not one.startswith(("127.", "169.254.", "0."))][:3]
