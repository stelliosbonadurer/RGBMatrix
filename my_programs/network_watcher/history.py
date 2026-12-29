"""Devices remembered between runs, so "away for 5 hours" survives a restart (D-009).

The controller opens history with ``controller_owned=True`` and keeps ownership.
The legacy direct-program mode can still prepare a directory for ``daemon`` before
matrix privilege drop. Reads and writes use the held directory handle; files are
replaced whole, never edited in place.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import pwd
from typing import Callable

DEFAULT_STATE_DIR = "/var/lib/rgb-matrix-controller"
DIRECTORY = "network-watcher"
FILENAME = "devices.json"
VERSION = 1
MAX_BYTES = 1024 * 1024
DROP_USER = "daemon"


class History:
    def __init__(self, directory_fd: int | None, log: Callable[[str], None] = print) -> None:
        self._fd = directory_fd
        self._log = log
        self._failed = False
        self.error: str | None = None
        self._writable = True

    @property
    def available(self) -> bool:
        return self._fd is not None and self._writable and self.error is None

    def close(self) -> None:
        if self._fd is not None:
            os.close(self._fd)
            self._fd = None

    def load(self) -> dict[str, dict]:
        if self._fd is None:
            return {}
        try:
            fd = os.open(FILENAME, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=self._fd)
            with os.fdopen(fd, "rb") as file:
                document = json.loads(file.read(MAX_BYTES))
            devices = document["devices"]
            if document["version"] != VERSION or not isinstance(devices, dict):
                raise ValueError("unknown format")
            return {mac: d for mac, d in devices.items() if isinstance(d, dict)}
        except FileNotFoundError:
            return {}
        except OSError as exc:
            # An unreadable old history must never be replaced by an empty one.
            self.error = f"could not read saved devices: {exc}"
            self._writable = False
            self._log(self.error)
            return {}
        except (ValueError, KeyError, TypeError) as exc:
            # Set the unusable file aside rather than overwrite it.
            self._log(f"saved devices are unusable ({exc}); starting a new list")
            try:
                os.replace(FILENAME, f"{FILENAME}.unusable", src_dir_fd=self._fd, dst_dir_fd=self._fd)
            except OSError as rename_error:
                self.error = f"could not preserve unusable saved devices: {rename_error}"
                self._writable = False
            return {}

    def save(self, devices: dict[str, dict]) -> bool:
        if self._fd is None or not self._writable:
            return False
        temporary = f".{FILENAME}.tmp"
        try:
            flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW
            fd = os.open(temporary, flags, 0o600, dir_fd=self._fd)
            with os.fdopen(fd, "wb") as file:
                file.write(json.dumps({"version": VERSION, "devices": devices}).encode())
                file.flush()
                os.fsync(file.fileno())
            os.replace(temporary, FILENAME, src_dir_fd=self._fd, dst_dir_fd=self._fd)
            self._failed = False
            self.error = None
            return True
        except OSError as exc:
            if not self._failed:  # say it once, not every save
                self._log(f"could not save devices: {exc}")
            self._failed = True
            self.error = f"could not save devices: {exc}"
            return False


def open_history(log: Callable[[str], None] = print, state_dir: str | None = None,
                 *, controller_owned: bool = False) -> History:
    """Open saved devices without changing ownership in controller mode."""

    parent = Path(state_dir or os.environ.get("RGBMATRIX_STATE_DIR") or DEFAULT_STATE_DIR)
    fd = None
    try:
        if not parent.is_dir():
            raise FileNotFoundError(f"no state directory {parent}")
        path = parent / DIRECTORY
        path.mkdir(mode=0o700, exist_ok=True)
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        if os.geteuid() == 0 and not controller_owned:
            user = pwd.getpwnam(DROP_USER)
            os.fchown(fd, user.pw_uid, user.pw_gid)
        return History(fd, log)
    except (OSError, KeyError) as exc:
        if fd is not None:
            os.close(fd)
        log(f"not remembering devices between runs: {exc}")
        history = History(None, log)
        history.error = f"not remembering devices between runs: {exc}"
        return history
