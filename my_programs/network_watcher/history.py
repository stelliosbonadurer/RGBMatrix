"""Devices remembered between runs, so "away for 5 hours" survives a restart (D-009).

The service's state directory is closed to ``daemon``, the account this program runs
as once the panel is open. So ``open_history`` runs first, as root: it makes a
subdirectory owned by ``daemon`` and keeps a handle to it, and every later read and
write goes through that handle. Files are replaced whole, never edited in place.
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

    @property
    def available(self) -> bool:
        return self._fd is not None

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
        except (OSError, ValueError, KeyError, TypeError) as exc:
            # Set the unusable file aside rather than overwrite it.
            self._log(f"saved devices are unusable ({exc}); starting a new list")
            try:
                os.replace(FILENAME, f"{FILENAME}.unusable", src_dir_fd=self._fd, dst_dir_fd=self._fd)
            except OSError:
                pass
            return {}

    def save(self, devices: dict[str, dict]) -> bool:
        if self._fd is None:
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
            return True
        except OSError as exc:
            if not self._failed:  # say it once, not every save
                self._log(f"could not save devices: {exc}")
            self._failed = True
            return False


def open_history(log: Callable[[str], None] = print, state_dir: str | None = None) -> History:
    """Call before matrix init. Without a state directory the run just forgets."""

    parent = Path(state_dir or os.environ.get("RGBMATRIX_STATE_DIR") or DEFAULT_STATE_DIR)
    try:
        if not parent.is_dir():
            raise FileNotFoundError(f"no state directory {parent}")
        path = parent / DIRECTORY
        path.mkdir(mode=0o700, exist_ok=True)
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        if os.geteuid() == 0:
            user = pwd.getpwnam(DROP_USER)
            os.fchown(fd, user.pw_uid, user.pw_gid)
        return History(fd, log)
    except (OSError, KeyError) as exc:
        log(f"not remembering devices between runs: {exc}")
        return History(None, log)
