#!/usr/bin/env python3
"""Optional panel view of the persistent network service.

The controller supplies RGB_MATRIX_NETWORK_WATCH_SNAPSHOT. Standalone runs
without it show service unavailable; they never start another scanner.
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
from matrix_controller.runtime_transport import RuntimeControlClient, RuntimeControlError
from network_watcher.alerts import Alerts
from network_watcher.live import LiveControl, start_listener
from network_watcher.panel import draw, load_fonts
from network_watcher.snapshot import SnapshotWatch, SNAPSHOT_ENV
from network_watcher.watcher import log

FRAME_SECONDS = 0.05


def _request_exit(_signum, _frame) -> None:
    # The supervisor can signal twice; a second one must not cut the cleanup short.
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    raise KeyboardInterrupt


def _mark_iphone(_mac: str, _marked: bool) -> bool:
    raise RuntimeControlError(
        "invalid_operation", "Mark devices on the Network activity page", path="mark_iphone"
    )


def main() -> int:
    app = NativeMatrixApp()
    for parameter in application_parameters("network_watcher"):
        parameter.add_to_argparse(app.parser)
    args = app.process_args()

    fonts = load_fonts()
    import rgbmatrix.graphics as graphics

    if not app.initialize_matrix():
        return 1
    watcher = SnapshotWatch(
        Alerts(args.pulse_seconds, args.alert_hold_seconds),
        iphones_only=args.alert_for == "iphones",
        zone=None if args.time_zone == "system" else ZoneInfo(args.time_zone),
    )
    log(f"displaying the controller's observations; alert for {args.alert_for}")
    if not os.environ.get(SNAPSHOT_ENV):
        log(f"{SNAPSHOT_ENV} is unset; network service unavailable (no local scans)")

    stop = threading.Event()
    runtime_client = RuntimeControlClient.from_environment()
    listener = None
    previous_sigterm = signal.getsignal(signal.SIGTERM)
    signal.signal(signal.SIGTERM, _request_exit)
    try:
        watcher.start()
        if runtime_client is not None:
            live = LiveControl(
                watcher.view,
                watcher.test_alert,
                _mark_iphone,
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
        watcher.stop()
        signal.signal(signal.SIGTERM, previous_sigterm)
    log("stopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
