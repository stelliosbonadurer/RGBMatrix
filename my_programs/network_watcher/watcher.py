"""Scanning, remembering, and what to show, without the panel (D-001 to D-016).

``main.py`` runs a :class:`Watcher` as the whole program; ``background.py`` runs one
behind another program.
"""

from __future__ import annotations

from datetime import tzinfo
import threading
import time
from typing import Any, Callable

from . import render
from .alerts import Alerts
from .discovery import ScanResult
from .history import History
from .identity import UNKNOWN, Profile, identify
from .tracker import SELF, Event, Tracker

SAVE_SECONDS = 300.0  # between saves when nothing but "last seen" changed
LATE_ALERT_SECONDS = 300.0  # an iPhone recognized this long after it joined still alerts
MAX_SHOWN = 45  # devices in one snapshot (its frame holds 64 KiB)
MAX_AWAY_SHOWN = 15


def log(message: str) -> None:
    print(f"Network watcher: {message}", flush=True)


def describe(device: dict) -> str:
    name = device.get("name") or "unnamed"
    private = ", private MAC" if device.get("private") else ""
    return f"{device['ip']} {device['mac']} {name} ({device.get('type', UNKNOWN)}{private})"


def absence(away: float | None) -> str:
    return "never seen before" if away is None else f"away {render.ago(away)}"


class Watcher:
    """Owns the tracker and the alerts; every method takes the lock."""

    def __init__(
        self,
        tracker: Tracker,
        alerts: Alerts,
        scanner: Any,
        *,
        interval: float,
        identify: Callable[[list[str]], dict[str, Profile]] = identify,
        history: History | None = None,
        iphones_only: bool = False,
        zone: tzinfo | None = None,
        clock: Callable[[], float] = time.monotonic,
        wall: Callable[[], float] = time.time,
        on_scan: Callable[[], None] | None = None,
        out: Callable[[str], None] = log,
    ) -> None:
        self.tracker = tracker
        self.alerts = alerts
        self.scanner = scanner
        self.interval = float(interval)
        self._identify = identify
        self._history = history or History(None)
        self._save_lock = threading.Lock()
        self._saved_at = clock()
        self.iphones_only = iphones_only
        self.zone = zone
        self._undecided: dict[str, Event] = {}  # joins that may yet prove to be iPhones
        self._clock = clock
        self._wall = wall
        self._log = out
        self._on_scan = on_scan
        self.lock = threading.Lock()
        self.scanning = False

    def scan_once(self) -> list[Event]:
        with self.lock:
            self.scanning = True
            was_warming = self.tracker.warming_up
        try:
            result: ScanResult = self.scanner.scan()
        finally:
            with self.lock:
                self.scanning = False
        with self.lock:
            events = self.tracker.observe(result)
            lookup = [d.ip for d in self.tracker.needs_identity()]
        # About two seconds, before the alert so it can say "iPhone".
        profiles = self._identify(lookup) if lookup else {}
        with self.lock:
            self.tracker.apply_identity(lookup, profiles)
            self._raise_alerts(events)
            known = {**self.tracker.past, **self.tracker.devices}
            devices = {e.mac: known[e.mac].as_dict() for e in events}
            count = self.tracker.count
            ready = was_warming and not self.tracker.warming_up
            listing = [d.as_dict() for d in self.tracker.sorted_devices()]
        if result.error:
            self._log(f"scan problem: {result.error}")
        if ready:
            self._log(f"{count} devices on {result.network} ({result.interface.name}); watching for new ones")
            for device in listing:
                self._log(f"  {describe(device)}")
        for event in events:
            what = f"ARRIVED {absence(event.away)}:" if event.kind == "joined" else "left:"
            self._log(f"{what} {describe(devices[event.mac])}; now {event.count} devices")
        if events or ready or self._clock() - self._saved_at >= SAVE_SECONDS:
            self.save()
        if self._on_scan is not None:
            self._on_scan()
        return events

    def _raise_alerts(self, events: list[Event]) -> None:
        """Queue this scan's alerts, and any for a device only now recognized."""

        for event in events:
            if event.kind == "joined":
                self._undecided[event.mac] = event
            elif event.kind == "left":
                self._undecided.pop(event.mac, None)
        for mac, event in list(self._undecided.items()):
            device = self.tracker.devices.get(mac)
            if device is None:
                del self._undecided[mac]
            elif device.is_iphone or not self.iphones_only:
                self.alerts.push({**device.as_dict(), "away": event.away}, event.at)
                del self._undecided[mac]
            elif device.identity[0] != UNKNOWN or self._wall() - event.at > LATE_ALERT_SECONDS:
                del self._undecided[mac]

    def save(self) -> None:
        with self._save_lock:
            with self.lock:
                saved = self.tracker.saved()
            self._history.save(saved)
            self._saved_at = self._clock()

    def mark_iphone(self, mac: str, marked: bool) -> bool:
        with self.lock:
            found = self.tracker.mark_iphone(mac, marked)
        if found:
            self.save()
        return found

    def run(self, stop: threading.Event) -> None:
        while not stop.is_set():
            started = self._clock()
            try:
                self.scan_once()
            except Exception as exc:  # one bad scan must not end the watch
                self._log(f"scan error: {exc}")
            stop.wait(max(1.0, self.interval - (self._clock() - started)))

    def test_alert(self) -> None:
        with self.lock:
            own = next((d for d in self.tracker.devices.values() if d.kind == SELF), None)
            device = own.as_dict() if own else {"ip": "0.0.0.0", "mac": "", "kind": SELF}
            device["test"] = True
            self.alerts.push(device, self._wall())
        self._log("test alert")

    def alerting(self) -> bool:
        with self.lock:
            return self.alerts.phase() is not None

    def view(self) -> dict:
        """The phone's snapshot: :meth:`summary` plus the details only the page shows."""

        view = self.summary()
        with self.lock:
            away = self.tracker.away_devices()
        # iPhones first, so a cap on a crowded network never hides one.
        view["devices"] = sorted(view["devices"], key=lambda d: not d["iphone"])[:MAX_SHOWN]
        view["away"] = [d.as_dict() for d in sorted(away, key=lambda d: not d.is_iphone)[:MAX_AWAY_SHOWN]]
        view["away_count"] = len(away)
        view["remembers"] = self._history.available
        view["iphones_only"] = self.iphones_only
        return view

    def summary(self) -> dict:
        with self.lock:
            tracker = self.tracker
            phase = self.alerts.phase()
            return {
                "interface": tracker.interface,
                "network": tracker.network,
                "ssid": tracker.ssid,
                "self_ip": tracker.self_ip,
                "probed": tracker.probed,
                "count": tracker.count,
                "scans": tracker.scans,
                "warming_up": tracker.warming_up,
                "scanning": self.scanning,
                "error": tracker.error,
                "last_scan_at": tracker.last_scan_at,
                "last_scan_seconds": (
                    round(tracker.last_scan_seconds, 1) if tracker.last_scan_seconds is not None else None
                ),
                "scan_interval": self.interval,
                "forget_seconds": tracker.forget_seconds,
                "devices": [d.as_dict() for d in tracker.sorted_devices()],
                "events": [e.as_dict() for e in tracker.events],
                "last_change": tracker.last_change(),
                "alert": phase.alert.device.get("ip") if phase else None,
                "alerts_waiting": self.alerts.waiting,
                "now": round(self._wall(), 1),
            }

    def frame(self, width: int = 64, height: int = 64) -> list[render.Op]:
        now = self._wall()
        with self.lock:
            phase = self.alerts.phase()
            if phase is not None:
                device = dict(phase.alert.device)
                current = self.tracker.devices.get(device.get("mac", ""))
                if current is not None:  # a name found after the join
                    device.update(current.as_dict())
                return render.card(
                    device,
                    self.tracker.count,
                    # The time bar starts once the border has settled.
                    phase.remaining if phase.name == "card" else self.alerts.hold_seconds,
                    self.alerts.hold_seconds,
                    phase.elapsed if phase.name == "pulse" else None,
                    width,
                )
        view = self.summary()
        return render.home(view, now, width, height, self.zone)
