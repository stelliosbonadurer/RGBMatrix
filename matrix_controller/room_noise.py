"""The room's noise, saved on the Pi so that new layers can start with it (ADR-0030).

Evolvi Music measures it, and the page turns it into a layer's floor. It is kept for each
audio source by itself, as a microphone hears a room and Bluetooth doesn't. The store only
bounds what it is given. A file that can't be read as this version counts as none, and the
next calibration replaces it: measuring again is all that is lost.
"""

from __future__ import annotations

import json
import math
import os
import threading
import time
from pathlib import Path
from typing import Any, Callable, Mapping

from .boot_code import DEFAULT_STATE_DIRECTORY
from .definitions import AUDIO_SOURCES
from .state_files import write_bytes_atomically

ROOM_NOISE_FILE_VERSION = 1
DEFAULT_ROOM_NOISE_FILE = DEFAULT_STATE_DIRECTORY / "fft-room-noise.json"
MAX_BANDS = 128
LEVELS_DB = (-200.0, 20.0)  # in 1 Hz, full scale 0


class RoomNoiseStore:
    def __init__(
        self,
        path: str | os.PathLike[str] = DEFAULT_ROOM_NOISE_FILE,
        *,
        sources: tuple[str, ...] = AUDIO_SOURCES,
        clock: Callable[[], float] = time.time,
    ):
        self.path = Path(path)
        self._sources = sources
        self._clock = clock
        self._lock = threading.Lock()

    def snapshot(self) -> dict[str, Any]:
        """``{"rooms": {source: {"bands": [[hz, level], ...], "measured_at": seconds}}}``."""

        with self._lock:
            return {"rooms": self._read_locked()}

    def save(self, payload: Any) -> dict[str, Any]:
        """Replace one source's room, or forget it without ``bands``.

        Raises ``ValueError`` for a bad request and ``OSError`` when it can't be written.
        """

        if not isinstance(payload, Mapping) or set(payload) != {"source", "bands"}:
            raise ValueError("request must contain source and bands only")
        source = payload["source"]
        if not isinstance(source, str) or source not in self._sources:
            raise ValueError("source must be one of " + ", ".join(self._sources))
        bands = _bands(payload["bands"]) if payload["bands"] else None
        with self._lock:
            rooms = self._read_locked()
            rooms.pop(source, None)
            if bands:
                rooms[source] = {"bands": bands, "measured_at": int(self._clock())}
            encoded = json.dumps({"version": ROOM_NOISE_FILE_VERSION, "rooms": rooms}, separators=(",", ":"))
            write_bytes_atomically(self.path, encoded.encode("utf-8") + b"\n")
            return {"rooms": rooms}

    def _read_locked(self) -> dict[str, Any]:
        try:
            document = json.loads(self.path.read_bytes().decode("utf-8"))
            if document["version"] != ROOM_NOISE_FILE_VERSION:
                return {}
            return {
                source: {"bands": _bands(room["bands"]), "measured_at": int(room["measured_at"])}
                for source, room in document["rooms"].items() if source in self._sources
            }
        except (OSError, ValueError, OverflowError, KeyError, TypeError, AttributeError, RecursionError):
            return {}


def _bands(value: Any) -> list[list[float]]:
    """Checked ``[hz, level]`` pairs, from low to high."""

    if not isinstance(value, list) or len(value) > MAX_BANDS:
        raise ValueError(f"bands must be a list of at most {MAX_BANDS}")
    bands: list[list[float]] = []
    for pair in value:
        if not isinstance(pair, list) or len(pair) != 2 or any(
            type(number) not in (int, float) or not math.isfinite(number) for number in pair
        ):
            raise ValueError("each band must be a frequency and a level")
        hz, level = pair
        if not (bands[-1][0] if bands else 0) < hz <= 100_000:
            raise ValueError("the bands' frequencies must go up")
        if not LEVELS_DB[0] <= level <= LEVELS_DB[1]:
            raise ValueError(f"levels must be from {LEVELS_DB[0]:g} to {LEVELS_DB[1]:g} dB")
        bands.append([hz, level])
    return bands
