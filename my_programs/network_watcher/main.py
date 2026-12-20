#!/usr/bin/env python3
"""Network Watcher: count the devices on the local network, show arrivals.

A scan thread sweeps the subnet every ``scan_interval`` seconds (discovery.py),
the tracker turns scans into joins and departures, and the render loop draws the
count, or an info card for each arrival (D-001 to D-007). Joins and
departures are printed for the service log. A managed run also answers the
phone's snapshot and Test alert (live.py).
"""

from __future__ import annotations

import os
import signal
import sys
import threading
import time
from datetime import tzinfo
from pathlib import Path
from typing import Any, Callable
from zoneinfo import ZoneInfo

PROJECT_ROOT = Path(__file__).resolve().parents[2]
PROGRAMS_ROOT = PROJECT_ROOT / "my_programs"
for import_root in (PROJECT_ROOT, PROGRAMS_ROOT):
    value = str(import_root)
    if value not in sys.path:
        sys.path.insert(0, value)

from dsa_visualizations.native_matrix import NativeMatrixApp
from matrix_controller.definitions import application_parameters
from matrix_controller.runtime_transport import RuntimeControlClient
from network_watcher import render
from network_watcher.alerts import Alerts
from network_watcher.discovery import Scanner, ScanResult
from network_watcher.live import LiveControl, start_listener
from network_watcher.history import History, open_history
from network_watcher.identity import UNKNOWN, Profile, identify
from network_watcher.tracker import SELF, Event, Tracker

FRAME_SECONDS = 0.05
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


def load_fonts() -> dict[str, Any]:
    """Load before matrix init: the driver then drops to an account that can't read home."""

    import rgbmatrix.graphics as graphics

    candidates = (
        PROJECT_ROOT / "rpi-rgb-led-matrix" / "fonts",
        Path.home() / "rpi-rgb-led-matrix" / "fonts",
    )
    directory = next((c for c in candidates if (c / "4x6.bdf").is_file()), candidates[0])
    fonts = {}
    for key, filename in ((render.SMALL, "4x6.bdf"), (render.MEDIUM, "5x8.bdf"), (render.BIG, "10x20.bdf")):
        font = graphics.Font()
        font.LoadFont(str(directory / filename))
        fonts[key] = font
    return fonts


def draw(canvas: Any, ops: list[render.Op], fonts: dict[str, Any], graphics: Any) -> None:
    canvas.Clear()
    for op in ops:
        if isinstance(op, render.Rect):
            for y in range(op.y0, op.y1 + 1):
                for x in range(op.x0, op.x1 + 1):
                    canvas.SetPixel(x, y, *op.color)
        else:
            graphics.DrawText(canvas, fonts[op.font], op.x, op.baseline, graphics.Color(*op.color), op.text)


def _request_exit(_signum, _frame) -> None:
    raise KeyboardInterrupt


def main() -> int:
    app = NativeMatrixApp()
    for parameter in application_parameters("network_watcher"):
        parameter.add_to_argparse(app.parser)
    args = app.process_args()

    fonts = load_fonts()
    history = open_history(log)  # before matrix init gives up root
    import rgbmatrix.graphics as graphics

    if not app.initialize_matrix():
        return 1
    tracker = Tracker(
        forget_seconds=args.forget_minutes * 60.0,
    )
    remembered = tracker.restore(history.load())
    alerts = Alerts(args.pulse_seconds, args.alert_hold_seconds)
    watcher = Watcher(
        tracker,
        alerts,
        Scanner(),
        interval=args.scan_interval,
        history=history,
        iphones_only=args.alert_for == "iphones",
        zone=None if args.time_zone == "system" else ZoneInfo(args.time_zone),
    )
    log(
        f"scanning every {args.scan_interval} s, pulse {args.pulse_seconds} s, "
        f"card {args.alert_hold_seconds} s, forget after {args.forget_minutes} min, "
        f"alert for {args.alert_for}; "
        f"{remembered} devices remembered"
    )

    stop = threading.Event()
    scan_thread = threading.Thread(target=watcher.run, args=(stop,), name="nw-scan", daemon=True)
    runtime_client = RuntimeControlClient.from_environment()
    listener = None
    previous_sigterm = signal.getsignal(signal.SIGTERM)
    signal.signal(signal.SIGTERM, _request_exit)
    try:
        scan_thread.start()
        if runtime_client is not None:
            live = LiveControl(
                watcher.view,
                watcher.test_alert,
                watcher.mark_iphone,
                run_id=os.environ.get("RGB_MATRIX_RUN_ID", "local"),
            )
            listener = start_listener(runtime_client.serve, live.apply, stop)
        while True:
            draw(app.canvas, watcher.frame(app.width, app.height), fonts, graphics)
            app.swap_canvas()
            time.sleep(FRAME_SECONDS)
    except KeyboardInterrupt:
        pass
    finally:
        # The supervisor can signal twice; a second one must not cut this short.
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        stop.set()
        if listener is not None:
            listener.join(timeout=1.0)
        app.clear()
        app.swap_canvas()
        watcher.save()
        signal.signal(signal.SIGTERM, previous_sigterm)
    log("stopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
