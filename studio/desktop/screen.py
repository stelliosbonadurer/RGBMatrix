"""Runs the program for the screen: sound in, pictures out to every open page."""

from __future__ import annotations

import json
import os
import secrets
import signal
import socket
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Mapping

from studio.engine.host import ROOT, StudioHost

SAMPLE_RATE = 44100  # the panel's USB microphone; pages resample to it
FRAMES_PER_SECOND = 60
PROGRAMS = ("fft", "cellular_automata", "sorts", "graph_traversal", "flight_tracker")
_SHIM = Path(__file__).resolve().parent / "shim"


class PageFeed:
    """The newest picture for one page. A slow page misses pictures, never delays them."""

    def __init__(self) -> None:
        self._ready = threading.Condition()
        self._picture: bytes | None = None
        self._texts: list[str] = []
        self.paused = False
        self._closed = False

    def picture(self, message: bytes) -> None:
        if not self.paused:
            with self._ready:
                self._picture = message
                self._ready.notify()

    def text(self, message: str) -> None:
        with self._ready:
            self._texts.append(message)
            self._ready.notify()

    def close(self) -> None:
        with self._ready:
            self._closed = True
            self._ready.notify()

    def next(self) -> list | None:
        """What to send now; waits for something. None after ``close``."""
        with self._ready:
            self._ready.wait_for(lambda: self._closed or self._texts or self._picture is not None)
            if self._closed:
                return None
            out: list = self._texts
            self._texts = []
            if self._picture is not None:
                out.append(self._picture)
                self._picture = None
            return out


class ScreenPort:
    """Where separate programs send their pictures (see ``shim/rgbmatrix``)."""

    def __init__(self, publish: Any) -> None:
        self._publish = publish
        self._listener = socket.create_server(("127.0.0.1", 0))
        self._token = ""
        threading.Thread(target=self._accept, name="screen-port", daemon=True).start()

    def environment(self) -> dict[str, str]:
        """For the program about to start; earlier ones can't send any more."""
        self._token = secrets.token_hex(16)
        return {"EVOLVI_SCREEN": f"127.0.0.1:{self._listener.getsockname()[1]}:{self._token}"}

    def _accept(self) -> None:
        while True:
            connection, _address = self._listener.accept()
            threading.Thread(target=self._read, args=(connection,), daemon=True).start()

    def _read(self, connection: socket.socket) -> None:
        with connection, connection.makefile("rb") as stream:
            token = stream.read(32).decode("ascii", "replace")
            if not secrets.compare_digest(token.encode(), self._token.encode()):
                return
            while True:
                head = stream.read(4)
                if len(head) < 4:
                    return
                width, height = struct.unpack("<HH", head)
                picture = stream.read(width * height * 4)
                if len(picture) < width * height * 4 or token != self._token:
                    return
                self._publish(width, height, picture)


class Screen:
    """The host, its render loop, and the pages that watch it."""

    def __init__(self, state_dir: Path) -> None:
        self._settings_file = state_dir / "screen.json"
        columns, rows = 64, 64
        try:
            saved = json.loads(self._settings_file.read_text())
            columns, rows = int(saved["columns"]), int(saved["rows"])
        except (OSError, ValueError, KeyError, TypeError):
            pass
        self._port = ScreenPort(self._publish)
        options = dict(
            state_dir=str(state_dir), sample_rate=SAMPLE_RATE, programs=PROGRAMS,
            spawn=self._spawn, signal_process=self._signal,
        )
        try:
            self.host = StudioHost(columns=columns, rows=rows, **options)
        except ValueError:  # a saved size that isn't allowed any more
            self.host = StudioHost(**options)
        self._feeds: set[PageFeed] = set()
        self._feeds_lock = threading.Lock()
        self._last_sound = 0.0
        self._pictures = 0
        self._render_seconds = 0.0
        self._stopping = threading.Event()
        for target in (self._render, self._sample):
            threading.Thread(target=target, name=target.__name__, daemon=True).start()

    # -- pages -------------------------------------------------------------------
    def add_page(self) -> PageFeed:
        feed = PageFeed()
        with self._feeds_lock:
            self._feeds.add(feed)
        return feed

    def remove_page(self, feed: PageFeed) -> None:
        feed.close()
        with self._feeds_lock:
            self._feeds.discard(feed)

    @property
    def pages(self) -> int:
        with self._feeds_lock:
            return len(self._feeds)

    def _publish(self, width: int, height: int, rgba: bytes) -> None:
        self._pictures += 1
        message = struct.pack("<HH", width, height) + rgba
        with self._feeds_lock:
            for feed in self._feeds:
                feed.picture(message)

    # -- sound and size ------------------------------------------------------------
    def sound(self, samples: bytes) -> None:
        if len(samples) % 4 == 0:
            self._last_sound = time.monotonic()
            self.host.feed(samples)

    def resize(self, columns: Any, rows: Any) -> None:
        self.host.resize(columns, rows)
        self._settings_file.write_text(json.dumps(dict(zip(("columns", "rows"), self.host.size))))

    # -- threads -------------------------------------------------------------------
    def _render(self) -> None:
        period = 1.0 / FRAMES_PER_SECOND
        due = report_at = quiet_since = time.monotonic()
        while not self._stopping.is_set():
            now = time.monotonic()
            # Without a source the panel's microphone would still hear a quiet room.
            if now - self._last_sound > 0.25:
                quiet = min(now - quiet_since, 0.1)
                self.host.feed_silence(int(quiet * SAMPLE_RATE))
            quiet_since = now
            started = time.perf_counter()
            if self.host.tick():
                picture = self.host.picture()
                self._render_seconds += time.perf_counter() - started
                if picture is not None:
                    self._publish(*picture)
            if now - report_at >= 1.0:
                self._report(now - report_at)
                report_at = now
            due = max(due + period, time.monotonic() - period)
            self._stopping.wait(max(0.0, due - time.monotonic()))

    def _report(self, seconds: float) -> None:
        pictures, self._pictures = self._pictures, 0
        spent, self._render_seconds = self._render_seconds, 0.0
        status = self.host.supervisor.status()
        text = json.dumps({
            "type": "stats",
            "running": status["state"] == "running",
            "program": status.get("visualization_id"),
            "error": status.get("last_error"),
            "columns": self.host.size[0],
            "rows": self.host.size[1],
            "fps": round(pictures / seconds, 1),
            "render_ms": round(1000 * spent / pictures, 2) if pictures and spent else None,
        })
        with self._feeds_lock:
            for feed in self._feeds:
                feed.text(text)

    def _sample(self) -> None:
        while not self._stopping.wait(self.host.sample_interval_seconds):
            self.host.sample()

    # -- separate programs -----------------------------------------------------------
    def _spawn(self, argv: list, environment: Mapping[str, str], size: tuple) -> subprocess.Popen:
        paths = [str(_SHIM), str(ROOT), environment.get("PYTHONPATH", "")]
        return subprocess.Popen(
            [sys.executable, *argv[1:]],
            stdin=subprocess.DEVNULL,
            start_new_session=os.name != "nt",
            env={
                **environment,
                **self._port.environment(),
                "PYTHONPATH": os.pathsep.join(filter(None, paths)),
                "EVOLVI_SCREEN_SIZE": f"{size[0]}x{size[1]}",
                "EVOLVI_SCREEN_HZ": str(FRAMES_PER_SECOND),
            },
        )

    @staticmethod
    def _signal(child: subprocess.Popen, signum: int) -> None:
        if os.name == "nt":
            child.terminate()
        else:
            os.killpg(child.pid, signal.Signals(signum))

    def close(self) -> None:
        self._stopping.set()
        self.host.supervisor.stop()
