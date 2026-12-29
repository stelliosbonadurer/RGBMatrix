"""One hardware-free network observer for the lifetime of the controller.

The panel is only a consumer. Publication, history, identification, and waits all
run outside the panel frame path. A stopped service instance cannot be restarted.
"""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
import secrets
import threading
import time
from typing import Any, Callable

from .state_files import write_bytes_atomically
from my_programs.network_watcher.alerts import Alerts
from my_programs.network_watcher.discovery import Scanner
from my_programs.network_watcher.history import History, open_history
from my_programs.network_watcher.identity import identify as identify_devices
from my_programs.network_watcher.tracker import Tracker
from my_programs.network_watcher.watcher import Watcher

STOP_TIMEOUT = 2.0
SETTINGS_FILE = "network-watch-settings.json"


class _Cancelled(Exception):
    pass


class NetworkWatchService:
    def __init__(
        self, state_dir: Path, runtime_dir: Path, *, interval: float = 60,
        forget_minutes: float = 10, enabled: bool = True, scanner: Any = None,
        identify: Callable = identify_devices, history: History | None = None,
        clock: Callable[[], float] = time.monotonic,
        wall: Callable[[], float] = time.time,
        out: Callable[[str], None] = print,
    ) -> None:
        if not math.isfinite(interval) or interval < 1:
            raise ValueError("network watch interval must be at least one second")
        if not math.isfinite(forget_minutes) or forget_minutes <= 0:
            raise ValueError("network watch forget time must be positive")
        self.enabled = bool(enabled)
        self._clock, self._wall = clock, wall
        self._stop = threading.Event()
        self._lock = threading.RLock()
        self._publish_lock = threading.RLock()
        self._thread: threading.Thread | None = None
        self._closed = False
        self._running = False
        self._scanning = False
        self._error: str | None = None
        self._publication_error: str | None = None
        self._last_success: float | None = None
        # Called on the scan thread with an arrival's wall time while alerts are on.
        self.on_arrival: Callable[[float], None] | None = None
        self._arrivals_since: float | None = None
        self._settings_path = Path(state_dir) / SETTINGS_FILE
        self._alert_on_join = self._load_alert_on_join(out)
        self._history = history if history is not None else open_history(
            out, str(state_dir), controller_owned=True,
        )
        tracker = Tracker(forget_seconds=forget_minutes * 60, clock=wall)
        tracker.restore(self._history.load())
        self._watcher = Watcher(
            tracker, Alerts(0, 0, clock=clock), scanner if scanner is not None else Scanner(sleep=self._sleep),
            interval=interval, identify=self._identify(identify), history=self._history,
            clock=clock, wall=wall, out=out,
        )
        self.snapshot_path = Path(runtime_dir) / f"network-watch-{secrets.token_hex(24)}.json"

    def _load_alert_on_join(self, out: Callable[[str], None]) -> bool:
        try:
            return json.loads(self._settings_path.read_bytes())["alert_on_join"] is True
        except FileNotFoundError:
            return False
        except (OSError, ValueError, KeyError, TypeError) as exc:
            out(f"network watch settings are unusable ({exc}); join alerts are off")
            return False

    def set_alert_on_join(self, enabled: bool) -> None:
        """Save, then apply; ``OSError`` leaves the setting as it was."""

        with self._publish_lock:
            write_bytes_atomically(self._settings_path, json.dumps({"alert_on_join": enabled}).encode())
            with self._lock:
                self._alert_on_join = enabled

    def show_arrivals_since(self, at: float | None) -> None:
        """Tell a display that starts now to show arrivals from ``at`` on, not just later ones."""

        with self._publish_lock:
            with self._lock:
                if self._closed:
                    return
                self._arrivals_since = at
            self._publish()

    def _sleep(self, seconds: float) -> None:
        if self._stop.wait(seconds):
            raise _Cancelled()

    def _identify(self, identify: Callable) -> Callable:
        def run(ips: list[str]) -> dict:
            if self._stop.is_set():
                raise _Cancelled()
            return identify(ips)
        return run

    def start(self) -> None:
        with self._publish_lock:
            with self._lock:
                if self._closed or self._thread is not None:
                    return
                self._running = self.enabled
            self._publish()
            if self.enabled:
                with self._lock:
                    if self._closed:
                        return
                    self._thread = threading.Thread(target=self._run, name="network-watch", daemon=True)
                    self._thread.start()

    def stop(self) -> None:
        with self._lock:
            self._closed = True
            self._stop.set()
            thread = self._thread
        if thread is not None:
            thread.join(STOP_TIMEOUT)
        else:
            self._finish()

    def snapshot(self) -> dict:
        state = self._watcher.view()
        with self._lock:
            stale = self._last_success is None or self._clock() - self._last_success > max(180, self._watcher.interval * 3)
            state.update(
                enabled=self.enabled, running=self._running,
                scanning=self._scanning,
                stale=stale or not self._running,
                error=self._error or state["error"],
                persistence_error=self._history.error,
                publication_error=self._publication_error,
                alert_on_join=self._alert_on_join,
                arrivals_since=self._arrivals_since,
            )
        return state

    def mark_iphone(self, mac: str, marked: bool) -> bool:
        with self._publish_lock:
            with self._lock:
                if self._closed:
                    return False
            found = self._watcher.mark_iphone(mac, marked)
            if found:
                self._publish()
            return found

    def _publish(self) -> None:
        with self._publish_lock:
            temporary = self.snapshot_path.with_suffix(".tmp")
            try:
                self.snapshot_path.parent.mkdir(mode=0o711, parents=True, exist_ok=True)
                os.chmod(self.snapshot_path.parent, 0o711)
                document = {"version": 1, "published_at": self._wall(), "state": self.snapshot()}
                fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o644)
                with os.fdopen(fd, "w") as file:
                    os.fchmod(file.fileno(), 0o644)
                    json.dump(document, file)
                os.replace(temporary, self.snapshot_path)
                self._publication_error = None
            except OSError as exc:
                self._publication_error = f"could not publish network watch: {exc}"
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    pass

    def _run(self) -> None:
        try:
            while not self._stop.is_set():
                started = self._clock()
                with self._lock:
                    self._scanning = True
                self._publish()
                joined: list[float] = []
                try:
                    joined = [e.at for e in self._watcher.scan_once() if e.kind == "joined"]
                    with self._lock:
                        self._error = None
                        if not self._watcher.tracker.error:
                            self._last_success = self._clock()
                except _Cancelled:
                    break
                except Exception as exc:
                    with self._lock:
                        self._error = f"scan failed: {exc}"
                finally:
                    with self._lock:
                        self._scanning = False
                self._publish()
                if joined and self._alert_on_join and self.on_arrival is not None:
                    self.on_arrival(min(joined))
                self._stop.wait(max(1.0, self._watcher.interval - (self._clock() - started)))
        finally:
            self._finish()

    def _finish(self) -> None:
        # Only the worker closes history after its final write. A bounded stop()
        # may return while an injected scanner is blocked, but cannot close its fd.
        with self._publish_lock:
            self._watcher.save()
            self._history.close()
            with self._lock:
                self._running = False
                self._scanning = False
            try:
                self.snapshot_path.unlink(missing_ok=True)
            except OSError:
                pass
