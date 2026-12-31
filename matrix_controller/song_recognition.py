"""The saved "Song recognition" switch (ADR-0011): may Evolvi Music ask Shazam for songs?

Off until someone turns it on. The switch is only the permission: with it on, lookups
still run only while a visible layer uses the song. Every launch gets it in
``SONG_RECOGNITION_ENVIRONMENT``; a running Evolvi Music gets it over its control channel.
A file that can't be read counts as off, and the next change replaces it.
"""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any, Mapping

from .boot_code import DEFAULT_STATE_DIRECTORY
from .runtime_transport import RuntimeNotReady
from .state_files import write_bytes_atomically

DEFAULT_SONG_RECOGNITION_FILE = DEFAULT_STATE_DIRECTORY / "song-recognition.json"
FFT = "fft"


class SongRecognitionStore:
    def __init__(self, path: str | os.PathLike[str] = DEFAULT_SONG_RECOGNITION_FILE) -> None:
        self.path = Path(path)
        self._lock = threading.Lock()

    def enabled(self) -> bool:
        try:
            document = json.loads(self.path.read_bytes())
        except (OSError, ValueError):
            return False
        return isinstance(document, dict) and document.get("enabled") is True

    def set(self, enabled: bool) -> None:
        """Save the switch, or raise ``OSError`` and leave it as it was."""

        with self._lock:
            write_bytes_atomically(
                self.path, json.dumps({"version": 1, "enabled": enabled}).encode() + b"\n"
            )


def parse_change(payload: Mapping[str, Any]) -> bool:
    if set(payload) != {"enabled"} or not isinstance(payload["enabled"], bool):
        raise ValueError("request must contain enabled (true or false) only")
    return payload["enabled"]


def song_recognition_status(store: SongRecognitionStore, supervisor: Any) -> dict[str, Any]:
    """``{enabled, state}``, after giving a running Evolvi Music the saved switch.

    The switch goes along on every read too, so a run that was starting when it changed
    catches up. ``state`` is the finder's own (``core/song_finder.py``), or
    ``not_running``, ``starting``, or ``unknown``.
    """

    enabled = store.enabled()
    status = supervisor.status()
    if status.get("visualization_id") != FFT or status.get("state") != "running":
        return {"enabled": enabled, "state": "not_running"}
    try:
        reply = supervisor.runtime_song_recognition(enabled, run_id=status.get("run_id"))
        state = reply["state"]
    except RuntimeNotReady:
        state = "starting"
    except (OSError, RuntimeError, KeyError, TypeError):
        state = "unknown"
    return {"enabled": enabled, "state": state if isinstance(state, str) else "unknown"}
