#!/usr/bin/env python3
"""Network Watcher: count the devices on the local network, flash on a join.

A scan thread sweeps the subnet every ``scan_interval`` seconds (discovery.py),
the tracker turns scans into joins and departures, and the render loop draws the
count, or a strobe and an info card for each join (D-001 to D-007). Joins and
departures are printed for the service log. A managed run also answers the
phone's snapshot and Test alert (live.py).
"""

from __future__ import annotations

import os
import signal
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable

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
from network_watcher.names import resolve_names
from network_watcher.tracker import SELF, Event, Tracker

FRAME_SECONDS = 0.05


def log(message: str) -> None:
    print(f"Network watcher: {message}", flush=True)


def describe(device: dict) -> str:
    name = device.get("name") or "unnamed"
    private = ", private MAC" if device.get("private") else ""
    return f"{device['ip']} {device['mac']} {name} ({device.get('kind', 'device')}{private})"


class Watcher:
    """Owns the tracker and the alerts; every method takes the lock."""

    def __init__(
        self,
        tracker: Tracker,
        alerts: Alerts,
        scanner: Any,
        *,
        interval: float,
        names: Callable[[list[str]], dict[str, str]] = resolve_names,
        clock: Callable[[], float] = time.monotonic,
        wall: Callable[[], float] = time.time,
        out: Callable[[str], None] = log,
    ) -> None:
        self.tracker = tracker
        self.alerts = alerts
        self.scanner = scanner
        self.interval = float(interval)
        self._names = names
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
            for event in events:
                if event.kind == "joined":
                    self.alerts.push(self.tracker.devices[event.mac].as_dict(), event.at)
            lookup = [d.ip for d in self.tracker.needs_names()]
        names = self._names(lookup) if lookup else {}
        with self.lock:
            self.tracker.apply_names(lookup, names)
            devices = {d.mac: d.as_dict() for d in self.tracker.devices.values()}
            count = self.tracker.count
            ready = was_warming and not self.tracker.warming_up
            listing = [d.as_dict() for d in self.tracker.sorted_devices()]
        if result.error:
            self._log(f"scan failed: {result.error}")
        if ready:
            self._log(f"{count} devices on {result.network} ({result.interface.name}); watching for new ones")
            for device in listing:
                self._log(f"  {describe(device)}")
        for event in events:
            device = devices.get(event.mac) or event.as_dict()
            if event.kind == "joined":
                self._log(f"NEW DEVICE {describe(device)}; now {event.count} devices")
            else:
                name = event.name or "unnamed"
                self._log(f"device left {event.ip} {event.mac} {name}; now {event.count} devices")
        return events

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
        with self.lock:
            tracker = self.tracker
            phase = self.alerts.phase()
            return {
                "interface": tracker.interface,
                "network": tracker.network,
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
                "alert": phase.alert.device.get("ip") if phase else None,
                "alerts_waiting": self.alerts.waiting,
                "now": round(self._wall(), 1),
            }

    def frame(self, width: int = 64, height: int = 64) -> list[render.Op]:
        now = self._wall()
        with self.lock:
            phase = self.alerts.phase()
            if phase is not None:
                if phase.name == "strobe":
                    return render.strobe(phase.elapsed, width)
                device = dict(phase.alert.device)
                current = self.tracker.devices.get(device.get("mac", ""))
                if current is not None:  # a name found after the join
                    device.update(current.as_dict())
                return render.card(
                    device,
                    self.tracker.count,
                    phase.alert.joined_at,
                    phase.remaining,
                    self.alerts.hold_seconds,
                    now,
                    width,
                )
        view = self.view()
        return render.home(view, now, width, height)


def load_fonts() -> dict[str, Any]:
    """Load before matrix init: the driver then drops to an account that can't read home."""

    import rgbmatrix.graphics as graphics

    candidates = (
        PROJECT_ROOT / "rpi-rgb-led-matrix" / "fonts",
        Path.home() / "rpi-rgb-led-matrix" / "fonts",
    )
    directory = next((c for c in candidates if (c / "4x6.bdf").is_file()), candidates[0])
    fonts = {}
    for key, filename in ((render.SMALL, "4x6.bdf"), (render.BIG, "10x20.bdf")):
        font = graphics.Font()
        font.LoadFont(str(directory / filename))
        fonts[key] = font
    return fonts


def draw(canvas: Any, ops: list[render.Op], fonts: dict[str, Any], graphics: Any) -> None:
    canvas.Clear()
    for op in ops:
        if isinstance(op, render.Fill):
            canvas.Fill(*op.color)
        elif isinstance(op, render.Rect):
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
    import rgbmatrix.graphics as graphics

    if not app.initialize_matrix():
        return 1
    tracker = Tracker(forget_seconds=args.forget_minutes * 60.0)
    alerts = Alerts(args.blink_seconds, args.alert_hold_seconds)
    watcher = Watcher(tracker, alerts, Scanner(), interval=args.scan_interval)
    log(
        f"scanning every {args.scan_interval} s, blink {args.blink_seconds} s, "
        f"card {args.alert_hold_seconds} s, forget after {args.forget_minutes} min"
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
                watcher.view, watcher.test_alert, run_id=os.environ.get("RGB_MATRIX_RUN_ID", "local")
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
        signal.signal(signal.SIGTERM, previous_sigterm)
    log("stopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
