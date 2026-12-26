#!/usr/bin/env python3
"""One poll, printed as a table: a look at live data with no panel (flight-tracker M1).

    python3 my_programs/flight_tracker/probe.py --lat <lat> --lon <lon> --radius-km 15

Run it against a public place (an airport) rather than home when sharing output.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
import time

PROGRAMS_ROOT = Path(__file__).resolve().parents[1]
if str(PROGRAMS_ROOT) not in sys.path:
    sys.path.insert(0, str(PROGRAMS_ROOT))

from flight_tracker import routes
from flight_tracker.filters import Filters, Flight
from flight_tracker.geo import Home
from flight_tracker.poller import Poller

COLUMNS = ("km", "dir", "flight", "airline", "route", "type", "reg", "alt ft", "kt", "hdg", "ft/min")


def row(flight: Flight) -> tuple[str, ...]:
    plane, route = flight.aircraft, flight.route

    def code(airport: routes.Airport | None) -> str:
        return (airport.iata or airport.icao or "?") if airport else "?"

    return (
        f"{flight.distance_km:.1f}",
        flight.direction,
        (route.flight_number if route else None) or plane.callsign or "-",
        (route.airline if route else None) or "-",
        f"{code(route.origin)}-{code(route.destination)}" if route else "-",
        plane.type_code or "-",
        plane.registration or "-",
        "ground" if plane.on_ground else _whole(plane.altitude_ft),
        _whole(plane.ground_speed_kt),
        _whole(plane.heading_deg),
        _whole(plane.vertical_rate_fpm),
    )


def _whole(value: float | None) -> str:
    return "-" if value is None else f"{value:.0f}"


def table(rows: list[tuple[str, ...]]) -> str:
    widths = [max(len(r[i]) for r in [COLUMNS, *rows]) for i in range(len(COLUMNS))]
    return "\n".join("  ".join(cell.ljust(w) for cell, w in zip(r, widths)).rstrip() for r in [COLUMNS, *rows])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--lat", type=float, required=True)
    parser.add_argument("--lon", type=float, required=True)
    parser.add_argument("--radius-km", type=float, default=15.0)
    parser.add_argument("--min-altitude-ft", type=int)
    parser.add_argument("--max-altitude-ft", type=int)
    parser.add_argument("--show-ground", action="store_true")
    parser.add_argument("--hide-unknown-routes", action="store_true")
    parser.add_argument("--lookups", type=int, default=routes.LOOKUPS_PER_POLL, help="route lookups (default 4)")
    args = parser.parse_args(argv)
    try:
        home = Home(args.lat, args.lon)
        filters = Filters(
            radius_km=args.radius_km,
            min_altitude_ft=args.min_altitude_ft,
            max_altitude_ft=args.max_altitude_ft,
            hide_ground=not args.show_ground,
            hide_unknown_routes=args.hide_unknown_routes,
        )
    except ValueError as exc:
        parser.error(str(exc))
    poller = Poller(home, filters, lookups_per_poll=args.lookups)
    started = time.monotonic()
    poller.poll_once()
    snapshot = poller.snapshot()
    print(table([row(f) for f in snapshot.flights]))
    count = len(snapshot.flights)
    print(f"{count} flight{'' if count == 1 else 's'} in {time.monotonic() - started:.1f} s")
    for label, error in (("positions", snapshot.last_error), ("routes", snapshot.route_error)):
        if error:
            print(f"{label} error: {error}")
    return 1 if snapshot.last_error else 0


if __name__ == "__main__":
    raise SystemExit(main())
