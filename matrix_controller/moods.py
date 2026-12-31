"""Moods saved on the Pi (ADR-0019): the display's shared colors and how the music moves
them, without layers. A mood is a name and the complete ``colors`` of a structure document.

One small versioned file holds them all, and a change replaces the whole list at the
revision the page read. The store doesn't know FFT: ``validate_colors`` only bounds a
mood, and the running FFT checks its values when one is loaded. A file that can't be read
as this version is reported and never rewritten.
"""

from __future__ import annotations

import json
import os
import threading
import unicodedata
from http import HTTPStatus
from pathlib import Path
from typing import Any, Callable, Mapping

from .boot_code import DEFAULT_STATE_DIRECTORY
from .state_files import write_bytes_atomically

MOOD_FILE_VERSION = 1
MAX_MOODS = 32
MAX_MOOD_NAME_LENGTH = 64
MAX_MOOD_BYTES = 2048  # so that the whole list fits in one request
DEFAULT_MOOD_FILE = DEFAULT_STATE_DIRECTORY / "fft-moods.json"
_FILE_FIELDS = {"version", "revision", "moods"}


class MoodError(Exception):
    """A failure with a stable HTTP status and ``code``."""

    def __init__(self, code: str, message: str, status: HTTPStatus, current_revision: int | None = None):
        super().__init__(message)
        self.code, self.status, self.current_revision = code, status, current_revision

    def as_body(self) -> dict[str, Any]:
        body: dict[str, Any] = {"error": str(self), "code": self.code}
        if self.current_revision is not None:
            body["current_revision"] = self.current_revision
        return body


def _invalid(message: str) -> MoodError:
    return MoodError("invalid_mood", message, HTTPStatus.BAD_REQUEST)


def _unavailable(message: str) -> MoodError:
    return MoodError("mood_store_unavailable", message, HTTPStatus.SERVICE_UNAVAILABLE)


def _reject_constant(name: str) -> Any:
    raise ValueError(f"{name} is not valid JSON")


class MoodStore:
    def __init__(
        self,
        path: str | os.PathLike[str] = DEFAULT_MOOD_FILE,
        *,
        validate_colors: Callable[[Any], Mapping[str, Any]],
    ):
        self.path = Path(path)
        self._validate_colors = validate_colors
        self._lock = threading.Lock()

    def snapshot(self) -> dict[str, Any]:
        """``{revision, moods}``; revision 0 and none before the first save."""

        with self._lock:
            return self._read_locked()

    def replace(self, payload: Any) -> dict[str, Any]:
        """Save the whole list at ``expected_revision``."""

        with self._lock:
            current = self._read_locked()["revision"]
            if not isinstance(payload, Mapping) or set(payload) != {"expected_revision", "moods"}:
                raise _invalid("request must contain expected_revision and moods only")
            expected = payload["expected_revision"]
            if type(expected) is not int or expected < 0:
                raise _invalid("expected_revision must be a non-negative integer")
            if expected != current:
                raise MoodError("revision_conflict", "the moods changed since they were loaded",
                                HTTPStatus.CONFLICT, current)
            saved = {"revision": current + 1, "moods": self._checked(payload["moods"])}
            encoded = json.dumps({"version": MOOD_FILE_VERSION, **saved}, separators=(",", ":"), allow_nan=False)
            try:
                write_bytes_atomically(self.path, encoded.encode("utf-8") + b"\n")
            except OSError as exc:
                raise _unavailable("the moods file can't be written") from exc
            return saved

    def _checked(self, moods: Any) -> list[dict[str, Any]]:
        if not isinstance(moods, list) or len(moods) > MAX_MOODS:
            raise _invalid(f"moods must be a list of at most {MAX_MOODS}")
        checked: list[dict[str, Any]] = []
        names: set[str] = set()
        for mood in moods:
            if not isinstance(mood, Mapping) or set(mood) != {"name", "colors"}:
                raise _invalid("each mood must have name and colors only")
            name = mood["name"]
            if (
                type(name) is not str or not name or name != name.strip()
                or len(name) > MAX_MOOD_NAME_LENGTH
                or any(unicodedata.category(character) in ("Cc", "Cs") for character in name)
            ):
                raise _invalid(f"a mood's name must be 1 to {MAX_MOOD_NAME_LENGTH} characters, "
                               "without spaces round it or control characters")
            if name.casefold() in names:
                raise _invalid("each mood needs a name of its own")
            names.add(name.casefold())
            try:
                colors = dict(self._validate_colors(mood["colors"]))
                size = len(json.dumps(colors, separators=(",", ":"), allow_nan=False))
            except ValueError as exc:  # ValidationError is a ValueError
                raise _invalid(str(exc)) from exc
            if size > MAX_MOOD_BYTES:
                raise _invalid(f"a mood's colors must be at most {MAX_MOOD_BYTES} bytes")
            checked.append({"name": name, "colors": colors})
        return checked

    def _read_locked(self) -> dict[str, Any]:
        try:
            raw = self.path.read_bytes()
        except FileNotFoundError:
            return {"revision": 0, "moods": []}
        except OSError as exc:
            raise _unavailable("the moods file can't be read") from exc
        try:
            document = json.loads(raw.decode("utf-8"), parse_constant=_reject_constant)
        except (ValueError, RecursionError) as exc:  # bad UTF-8 is a ValueError
            raise _unavailable("the moods file is not valid JSON") from exc
        if not isinstance(document, dict) or set(document) != _FILE_FIELDS:
            raise _unavailable("the moods file has an unknown layout")
        if type(document["version"]) is not int or document["version"] != MOOD_FILE_VERSION:
            raise _unavailable("the moods file has an unsupported version")
        revision = document["revision"]
        if type(revision) is not int or revision < 1:
            raise _unavailable("the moods file has an invalid revision")
        try:
            return {"revision": revision, "moods": self._checked(document["moods"])}
        except MoodError as exc:
            raise _unavailable(f"the moods file has an invalid mood: {exc}") from exc
