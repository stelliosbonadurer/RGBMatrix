#!/usr/bin/env python3
"""Flight Tracker: the flights near home, one card at a time (flight-tracker M2).

    python3 my_programs/flight_tracker/main.py --lat <lat> --lon <lon> --radius-km 15

A poll thread keeps the latest snapshot (poller.py); each frame the display picks
the screen from it (display.py) and the panel draws it. SIGTERM or Ctrl-C stops the
poll thread and clears the panel. The location flags live here until M3 decides
where the location is stored (D-008); the rest come from the controller's
definitions.
"""

from __future__ import annotations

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
from flight_tracker.display import Display
from flight_tracker.filters import Filters
from flight_tracker.geo import Home
from flight_tracker.panel import draw, load_fonts
from flight_tracker.poller import Poller, log

FRAME_SECONDS = 0.1  # the card's time bar is the only thing that moves between polls


def _request_exit(_signum, _frame) -> None:
    # The supervisor can signal twice; a second one must not cut the cleanup short.
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    raise KeyboardInterrupt


def main() -> int:
    app = NativeMatrixApp()
    app.parser.add_argument("--lat", type=float, required=True, help="Home latitude in degrees.")
    app.parser.add_argument("--lon", type=float, required=True, help="Home longitude in degrees.")
    for parameter in application_parameters("flight_tracker"):
        parameter.add_to_argparse(app.parser)
    args = app.process_args()
    try:
        home = Home(args.lat, args.lon)
        filters = Filters(
            radius_km=args.radius_km,
            min_altitude_ft=args.min_altitude_ft or None,
            max_altitude_ft=None if args.max_altitude_ft >= FLIGHT_TRACKER_NO_CEILING_FT else args.max_altitude_ft,
            hide_ground=not args.show_ground,
            hide_unknown_routes=args.hide_unknown_routes,
        )
    except ValueError as exc:
        app.parser.error(str(exc))

    import rgbmatrix.graphics as graphics

    fonts = load_fonts(graphics)  # before matrix init gives up root
    if not app.initialize_matrix():
        return 1
    poller = Poller(home, filters)
    display = Display(
        max_flights=args.max_flights,
        display_seconds=args.display_seconds,
        radius_km=args.radius_km,
        zone=None if args.time_zone == "system" else ZoneInfo(args.time_zone),
    )
    log(
        f"within {args.radius_km:g} km, {args.max_flights} flights at most, "
        f"{args.display_seconds} s each"
    )

    stop = threading.Event()
    poll_thread = threading.Thread(target=poller.run, args=(stop,), name="ft-poll", daemon=True)
    previous = {s: signal.getsignal(s) for s in (signal.SIGTERM, signal.SIGINT)}
    try:
        signal.signal(signal.SIGTERM, _request_exit)  # inside try: an early SIGTERM still clears
        poll_thread.start()
        while True:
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
        app.clear()
        app.swap_canvas()
        for signum, handler in previous.items():
            signal.signal(signum, handler)
    log("stopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
