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
from pathlib import Path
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
from network_watcher.alerts import Alerts
from network_watcher.discovery import Scanner
from network_watcher.live import LiveControl, start_listener
from network_watcher.history import open_history
from network_watcher.panel import draw, load_fonts
from network_watcher.tracker import Tracker
from network_watcher.watcher import Watcher, log

FRAME_SECONDS = 0.05


def _request_exit(_signum, _frame) -> None:
    # The supervisor can signal twice; a second one must not cut the cleanup short.
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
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
