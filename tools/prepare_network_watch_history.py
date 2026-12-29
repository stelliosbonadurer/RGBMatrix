"""Transfer only Network Watcher's known history entries to the service user.

Invoked by systemd before the controller starts. Contents are never rewritten;
unknown entries are untouched and symlinks/non-regular history files are refused.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import pwd
import stat

HISTORY_FILES = ("devices.json", "devices.json.unusable", ".devices.json.tmp")


def prepare(state_dir: Path, uid: int, gid: int) -> None:
    parent = os.open(state_dir, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    descriptors: list[int] = []
    try:
        try:
            os.mkdir("network-watcher", 0o700, dir_fd=parent)
        except FileExistsError:
            pass
        directory = os.open("network-watcher", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                            dir_fd=parent)
        descriptors.append(directory)
        for name in HISTORY_FILES:
            try:
                fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                             dir_fd=directory)
            except FileNotFoundError:
                continue
            descriptors.append(fd)
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise ValueError(f"refusing non-regular or multiply-linked history entry: {name}")
        # Validate every known entry before changing any ownership.
        for index, fd in enumerate(descriptors):
            os.fchown(fd, uid, gid)
            os.fchmod(fd, 0o700 if index == 0 else 0o600)
    finally:
        for fd in reversed(descriptors):
            os.close(fd)
        os.close(parent)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("user", help="Controller service account")
    parser.add_argument("--state-dir", type=Path, default=Path("/var/lib/rgb-matrix-controller"))
    args = parser.parse_args()
    user = pwd.getpwnam(args.user)
    prepare(args.state_dir, user.pw_uid, user.pw_gid)


if __name__ == "__main__":
    main()
