"""Optional panel consumer of the controller's network observations.

Only the polling thread reads the bounded JSON file (once per second). Frame,
view and badge calls take a short lock over cached state; none opens files,
scans the network, or owns history. Alerts belong to this panel session, so its
first observation is a baseline, never a replay of earlier arrivals.
"""

from __future__ import annotations

from copy import deepcopy
from datetime import tzinfo
import json
import math
import os
from pathlib import Path
import stat
import threading
import time
from typing import Callable

from . import render
from .alerts import Alerts
from .identity import IOS, IPHONE, UNKNOWN

SNAPSHOT_ENV = "RGB_MATRIX_NETWORK_WATCH_SNAPSHOT"
POLL_SECONDS = 1.0
STALE_SECONDS = 180.0
MAX_SNAPSHOT_BYTES = 256 * 1024
LATE_ALERT_SECONDS = 300.0


def _number(value: object) -> bool:
    return type(value) in (int, float) and math.isfinite(value)


def read_snapshot(path: Path, now: float) -> dict:
    """Read a regular, size-bounded file; reject stale or malformed publications."""

    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_SNAPSHOT_BYTES:
            raise ValueError("invalid snapshot file")
        raw = stream.read(MAX_SNAPSHOT_BYTES + 1)
    if len(raw) > MAX_SNAPSHOT_BYTES:
        raise ValueError("snapshot too large")
    envelope = json.loads(raw)
    if not isinstance(envelope, dict) or envelope.get("version") != 1:
        raise ValueError("unsupported snapshot")
    published = envelope.get("published_at")
    view = envelope.get("state")
    if not isinstance(view, dict):
        raise ValueError("invalid state")
    interval = view.get("scan_interval", 60)
    if not _number(interval) or not 1 <= interval <= 3600:
        raise ValueError("invalid interval")
    if (not _number(published) or not -5 <= now - published <= max(STALE_SECONDS, interval * 3)
            or view.get("stale") or view.get("enabled") is False or view.get("running") is False):
        raise ValueError("unavailable snapshot")
    for name in ("count", "scans"):
        if type(view.get(name)) is not int or view[name] < 0:
            raise ValueError("invalid counts")
    for name in ("devices", "events"):
        if not isinstance(view.get(name), list) or len(view[name]) > 512:
            raise ValueError("invalid records")
        if any(not isinstance(row, dict) for row in view[name]):
            raise ValueError("invalid record")
    for name in ("ssid", "network"):
        if view.get(name) is not None and not isinstance(view[name], str):
            raise ValueError("invalid network name")
    for device in view["devices"] + view["events"]:
        if not isinstance(device.get("mac"), str):
            raise ValueError("invalid device")
        for name in ("ip", "name", "type"):
            if device.get(name) is not None and not isinstance(device[name], str):
                raise ValueError("invalid device text")
        if device.get("away") is not None and not _number(device["away"]):
            raise ValueError("invalid absence")
    if view.get("arrivals_since") is not None and not _number(view["arrivals_since"]):
        raise ValueError("invalid arrival time")
    change = view.get("last_change")
    if change is not None:
        if (not isinstance(change, dict) or not _number(change.get("at"))
                or any(not isinstance(change.get(name), str) for name in ("type", "ip", "kind"))
                or (change.get("name") is not None and not isinstance(change["name"], str))):
            raise ValueError("invalid last change")
    for event in view["events"]:
        if (event.get("kind") not in ("joined", "left")
                or not isinstance(event.get("mac"), str) or not _number(event.get("at"))):
            raise ValueError("invalid event")
    return view


class SnapshotWatch:
    def __init__(self, alerts: Alerts, *, path: Path | str | None = None,
                 iphones_only: bool = False, zone: tzinfo | None = None,
                 wall: Callable[[], float] = time.time,
                 clock: Callable[[], float] = time.monotonic,
                 on_scan: Callable[[], None] | None = None) -> None:
        configured = path if path is not None else os.environ.get(SNAPSHOT_ENV)
        self.path = Path(configured) if configured else None
        self.alerts = alerts
        self.iphones_only = iphones_only
        self.zone = zone
        self._wall = wall
        self._clock = clock
        self._on_scan = on_scan
        self._lock = threading.Lock()
        self._state: dict | None = None
        self._seen: set[tuple] | None = None
        self._pending: dict[str, dict] = {}
        self._scan_key: tuple | None = None
        self._error = "Network service unavailable"
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="nw-snapshot", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join(timeout=2.0)

    def _run(self) -> None:
        while not self._stop.is_set():
            self.poll_once()
            self._stop.wait(POLL_SECONDS)

    def poll_once(self) -> None:
        """Polling-thread boundary, also usable with local snapshot fixtures."""

        try:
            if self.path is None:
                raise ValueError("no controller snapshot configured")
            state = read_snapshot(self.path, self._wall())
        except (OSError, ValueError, TypeError, OverflowError, RecursionError):
            with self._lock:
                self._state = None
                self._seen = None
                self._pending.clear()
                self._scan_key = None
                self.alerts = Alerts(self.alerts.pulse_seconds, self.alerts.hold_seconds,
                                     clock=self._clock)
            return
        with self._lock:
            events = state["events"]
            keys = {(e["kind"], e["mac"], e["at"]) for e in events}
            since = state.get("arrivals_since")
            if self._seen is None and since is not None:
                # The controller opened this display for these arrivals.
                self._seen = {key for key in keys if key[2] < since}
            if self._seen is not None:
                for event in events:
                    key = (event["kind"], event["mac"], event["at"])
                    if key in self._seen:
                        continue
                    if event["kind"] == "joined":
                        self._pending[event["mac"]] = event
                    else:
                        self._pending.pop(event["mac"], None)
            self._seen = keys
            devices = {d["mac"]: d for d in state["devices"]}
            for mac, event in list(self._pending.items()):
                # A busy network's capped device list can omit an arrival;
                # its event still carries enough detail for a truthful card.
                device = devices.get(mac) or {
                    **event, "iphone": event.get("type") in (IOS, IPHONE),
                }
                age = self._wall() - event["at"]
                if age > LATE_ALERT_SECONDS:
                    del self._pending[mac]
                elif device.get("iphone") or not self.iphones_only:
                    self.alerts.push({**device, "away": event.get("away")}, event["at"])
                    del self._pending[mac]
                elif device.get("type", UNKNOWN) != UNKNOWN:
                    del self._pending[mac]
            self._state = state
            scan_key = (state["scans"], state.get("last_scan_at"))
            changed = state["scans"] > 0 and scan_key != self._scan_key
            self._scan_key = scan_key
        if changed and self._on_scan is not None:
            self._on_scan()

    def view(self) -> dict:
        with self._lock:
            state = deepcopy(self._state) if self._state is not None else {
                "count": 0, "scans": 0, "devices": [], "events": [], "away": [],
                "away_count": 0, "error": self._error, "scanning": False,
            }
            state["available"] = self._state is not None
            state["iphones_only"] = self.iphones_only
            state["now"] = self._wall()
            phase = self.alerts.phase()
            state["alert"] = phase.alert.device.get("ip") if phase else None
            state["alerts_waiting"] = self.alerts.waiting
            return state

    def count(self) -> int | None:
        with self._lock:
            return self._state["count"] if self._state and self._state["scans"] else None

    def test_alert(self) -> None:
        with self._lock:
            devices = self._state.get("devices", []) if self._state else []
            own = next((d for d in devices if d.get("kind") == "self"), {})
            self.alerts.push({**own, "test": True}, self._wall())

    def alerting(self) -> bool:
        with self._lock:
            return self.alerts.phase() is not None

    def frame(self, width: int = 64, height: int = 64) -> list[render.Op]:
        with self._lock:
            phase = self.alerts.phase()
            if phase is not None:
                device = dict(phase.alert.device)
                if self._state is not None:
                    current = next((d for d in self._state["devices"]
                                    if d.get("mac") == device.get("mac")), None)
                    if current:
                        device.update(current)
                return render.card(
                    device, self._state["count"] if self._state else 0,
                    phase.remaining if phase.name == "card" else self.alerts.hold_seconds,
                    self.alerts.hold_seconds, phase.elapsed if phase.name == "pulse" else None, width,
                )
            state = self._state
        if state is None:
            return [render.centered("NETWORK", render.SMALL, 12, render.CYAN, width),
                    render.centered("SERVICE", render.SMALL, 29, render.WHITE, width),
                    render.centered("UNAVAILABLE", render.SMALL, 39, render.ORANGE, width)]
        return render.home(state, self._wall(), width, height, self.zone)
