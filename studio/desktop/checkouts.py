"""Which versions of the panel code the Lab can run: this folder, worktrees, and branches.

A branch's files are written once per commit to a cache folder with ``git archive``. No
checkout or branch of the repository is changed.
"""

from __future__ import annotations

import io
import re
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path

NEEDED = ("my_programs/fft_program", "matrix_controller", "matrix_network", "config")
_COMMIT = re.compile(r"[0-9a-f]{40}")


def _git(root: Path, *arguments: str) -> bytes:
    return subprocess.run(
        ["git", "-C", str(root), *arguments], check=True, capture_output=True, timeout=30
    ).stdout


class Checkouts:
    def __init__(self, root: Path, cache: Path) -> None:
        self._root = root
        self._cache = cache

    def list(self) -> list[dict]:
        """``{"id", "label"}`` for each; the working files are always first."""

        versions = [{"id": "here", "label": "This folder, with unsaved edits"}]
        try:
            head = _git(self._root, "rev-parse", "HEAD").decode().strip()
            versions[0]["label"] = f"This folder ({head[:7]} and any edits)"
            for block in _git(self._root, "worktree", "list", "--porcelain").decode().strip().split("\n\n"):
                path = Path(block.splitlines()[0].removeprefix("worktree "))
                if path.resolve() != self._root.resolve() and path.is_dir():
                    versions.append({"id": f"worktree:{path}", "label": f"Worktree {path.name}"})
            branches = _git(
                self._root, "for-each-ref", "--sort=-committerdate", "--count=40",
                "--format=%(objectname) %(refname:short)", "refs/heads",
            ).decode()
            for line in branches.splitlines():
                commit, name = line.split(" ", 1)
                versions.append({"id": commit, "label": f"Branch {name} ({commit[:7]})"})
            for line in _git(self._root, "log", "-n", "25", "--format=%H %cs %s").decode().splitlines():
                commit, date, subject = line.split(" ", 2)
                versions.append({"id": commit, "label": f"{commit[:7]} {date} {subject[:60]}"})
        except (OSError, subprocess.SubprocessError):
            pass  # no git, or a downloaded copy: only this folder
        return versions

    def folder(self, version: str) -> Path:
        """The files of one listed version, written out first if needed."""

        if version == "here":
            return self._root
        if version not in {each["id"] for each in self.list()}:
            raise ValueError("this version isn't in the list any more")
        if version.startswith("worktree:"):
            return Path(version.removeprefix("worktree:"))
        if not _COMMIT.fullmatch(version):
            raise ValueError("unknown version")
        target = self._cache / version
        if not target.is_dir():
            write_commit(self._root, version, target)
        return target


def write_commit(root: Path, commit: str, target: Path) -> None:
    """The panel code of one commit as plain files in ``target``."""

    present = _git(root, "ls-tree", "--name-only", commit, "--", *NEEDED).decode().split()
    archive = _git(root, "archive", "--format=tar", commit, "--", *present)
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = Path(tempfile.mkdtemp(prefix="partial-", dir=target.parent))
    try:
        with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
            for member in tar:
                if member.isfile() and not Path(member.name).is_absolute() and ".." not in Path(member.name).parts:
                    path = partial / member.name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(tar.extractfile(member).read())  # type: ignore[union-attr]
        partial.rename(target)
    finally:
        shutil.rmtree(partial, ignore_errors=True)
