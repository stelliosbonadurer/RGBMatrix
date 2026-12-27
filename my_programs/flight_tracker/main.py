#!/usr/bin/env python3
"""Flight Tracker: the flights near home, one card at a time (flight-tracker M2, M3).

    python3 my_programs/flight_tracker/main.py --lat <lat> --lon <lon> --radius-km 15

A poll thread keeps the latest snapshot (poller.py); each frame the display picks
the screen from it (display.py) and the panel draws it. SIGTERM or Ctrl-C stops the
poll thread and clears the panel.

Home comes from ``--lat`` and ``--lon`` on a direct run, else from the saved Home
file (home.py, D-013), which a managed launch receives in
``RGB_MATRIX_PROGRAM_CONFIG`` and never in its argv. With no home the panel says to
set one and nothing is fetched. A managed run also answers the phone's snapshot
(live.py). The other flags come from the controller's definitions.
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
from matrix_controller.definitions import FLIGHT_TRACKER_NO_CEILING_FT, application_parameters
from matrix_controller.runtime_transport import PROGRAM_CONFIG_ENVIRONMENT, RuntimeControlClient
from flight_tracker import render
from flight_tracker.display import Display
from flight_tracker.filters import Filters
from flight_tracker.geo import Home
from flight_tracker.home import read_home
from flight_tracker.live import LiveControl, phone_view, start_listener
from flight_tracker.panel import draw, load_fonts
from flight_tracker.poller import Poller, log

FRAME_SECONDS = 0.1  # the card's time bar is the only thing that moves between polls


def _request_exit(_signum, _frame) -> None:
    # The supervisor can signal twice; a second one must not cut the cleanup short.
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    raise KeyboardInterrupt


def main() -> int:
    app = NativeMatrixApp()
    app.parser.add_argument("--lat", type=float, help="Home latitude in degrees (instead of the saved home).")
    app.parser.add_argument("--lon", type=float, help="Home longitude in degrees (instead of the saved home).")
    for parameter in application_parameters("flight_tracker"):
        parameter.add_to_argparse(app.parser)
    args = app.process_args()
    if (args.lat is None) != (args.lon is None):
        app.parser.error("give both --lat and --lon, or neither")
    try:
        if args.lat is not None:
            home = Home(args.lat, args.lon)
        else:
            saved = read_home(os.environ.get(PROGRAM_CONFIG_ENVIRONMENT))
            home = Home(*saved) if saved is not None else None
        filters = Filters(
            radius_km=args.radius_km,
            min_altitude_ft=args.min_altitude_ft or None,
            max_altitude_ft=None if args.max_altitude_ft >= FLIGHT_TRACKER_NO_CEILING_FT else args.max_altitude_ft,
            hide_ground=not args.show_ground,
            hide_unknown_routes=args.hide_unknown_routes,
        )
    except (OSError, ValueError) as exc:  # a bad saved home, too (json's errors are ValueErrors)
        app.parser.error(str(exc))

    import rgbmatrix.graphics as graphics

    fonts = load_fonts(graphics)  # before matrix init gives up root
    if not app.initialize_matrix():
        return 1
    poller = Poller(home, filters) if home is not None else None
    display = Display(
        max_flights=args.max_flights,
        display_seconds=args.display_seconds,
        radius_km=args.radius_km,
        zone=None if args.time_zone == "system" else ZoneInfo(args.time_zone),
        units=args.units,
    )
    if poller is None:
        log("no home location is set; set it on the phone")
    else:
        log(
            f"within {args.radius_km:g} km, {args.max_flights} flights at most, "
            f"{args.display_seconds} s each"
        )

    def view() -> dict:
        return phone_view(
            poller.snapshot() if poller is not None else None,
            time.monotonic(),
            home=home,
            radius_km=args.radius_km,
            max_flights=args.max_flights,
            units=args.units,
        )

    stop = threading.Event()
    runtime_client = RuntimeControlClient.from_environment()
    listener = None
    previous = {s: signal.getsignal(s) for s in (signal.SIGTERM, signal.SIGINT)}
    try:
        signal.signal(signal.SIGTERM, _request_exit)  # inside try: an early SIGTERM still clears
        if poller is not None:
            threading.Thread(target=poller.run, args=(stop,), name="ft-poll", daemon=True).start()
        if runtime_client is not None:
            live = LiveControl(view, run_id=os.environ.get("RGB_MATRIX_RUN_ID", "local"))
            listener = start_listener(runtime_client.serve, live.apply, stop, log)
        while True:
            if poller is None:
                ops = render.no_home(app.width)
            else:
                ops = display.frame(poller.snapshot(), time.monotonic(), time.time(), app.width)
            draw(app.canvas, ops, fonts, graphics)
            app.swap_canvas()
            time.sleep(FRAME_SECONDS)
    except KeyboardInterrupt:
        pass
    finally:
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        stop.set()  # a poll in flight ends with its socket timeout; the thread is a daemon
        if listener is not None:
            listener.join(timeout=1.0)
        app.clear()
        app.swap_canvas()
        for signum, handler in previous.items():
            signal.signal(signum, handler)
    log("stopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
