"""The phone's view of a managed run (flight-tracker D-015 to D-017).

:func:`phone_view` builds the run's state from the poller's frozen snapshot alone,
so the listener thread needs no lock beyond the one :meth:`Poller.snapshot`
already takes. It holds the flights passing the filters, nearest first, one row per
aircraft as the panel counts them (D-009), at most ``PHONE_ROWS``, each as the card's own text in the chosen units, with whether its
card takes turns and its east/north offset as a fraction of the radius. Aircraft
coordinates are never in it. For the street map it gives the request circle (the
rounded point and request radius that adsb.lol is already sent, D-006) and home's
offset from that circle's centre in km; the view needs control access to read.

The run answers only ``snapshot``: ``stats`` and commands are refused, so the
frame-rate sampler stops asking this run.
"""

from __future__ import annotations

import threading
from typing import Any, Callable

from matrix_controller.runtime_transport import RuntimeControlError

from . import display, geo, render
from .filters import Flight
from .poller import Snapshot

PROTOCOL_VERSION = 1
VISUALIZATION_ID = "flight_tracker"
PHONE_ROWS = 20
LISTENER_RETRY_SECONDS = 0.25


def _fraction(value: float) -> float:
    return round(value, 4)


def flight_row(flight: Flight, radius_km: float, units: str, turns: bool) -> dict[str, Any]:
    plane, route = flight.aircraft, flight.route
    east, north = geo.offset_km(flight.distance_km, flight.bearing_deg)
    if plane.on_ground:
        altitude = "GROUND"
    elif plane.altitude_ft is not None:
        altitude = render.altitude_text(plane.altitude_ft, units)
    else:
        altitude = None
    # As on the card: no rate beside GROUND or a missing altitude.
    shows_rate = altitude not in (None, "GROUND") and plane.vertical_rate_fpm is not None
    climb = render.climb_text(plane.vertical_rate_fpm, units) if shows_rate else ""
    return {
        "hex": plane.hex,
        "title": render.title(flight),
        "airline": route.airline if route else None,
        "route": render.route_text(flight),
        "aircraft": render.aircraft_text(flight),
        "altitude": altitude,
        "climb": climb or None,
        "speed": render.speed_text(plane.ground_speed_kt, units) if plane.ground_speed_kt is not None else None,
        "track": render.track_text(plane.heading_deg) if plane.heading_deg is not None else None,
        "heading": round(plane.heading_deg % 360, 1) if plane.heading_deg is not None else None,
        "distance": f"{render.distance_text(flight.distance_km, units)} {flight.direction}",
        "turns": turns,
        "x": _fraction(east / radius_km),
        "y": _fraction(north / radius_km),
    }


def phone_view(snapshot: Snapshot | None, now: float, *, home: geo.Home | None, radius_km: float,
               max_flights: int, units: str) -> dict[str, Any]:
    """The state the page draws; ``snapshot`` and ``home`` are None when no home is set."""

    view: dict[str, Any] = {
        "screen": "no_home",
        "units": units,
        "radius_km": radius_km,
        "rings": [render.distance_text(radius_km / 2, units), render.distance_text(radius_km, units)],
        "age": None,
        "last_error": None,
        "route_error": None,
        "count": 0,
        "flights": [],
        "circle": None,
        "home_km": None,
    }
    if snapshot is None or home is None:
        return view
    lat, lon = geo.rounded(home)
    east, north = geo.offset_km(geo.distance_km(lat, lon, home.lat, home.lon),
                                geo.bearing_deg(lat, lon, home.lat, home.lon))
    turns = {flight.aircraft.hex for flight in display.taking_turns(snapshot.flights, max_flights)}
    distinct = display.taking_turns(snapshot.flights, len(snapshot.flights) or 1)
    age = snapshot.age(now)
    view.update(
        screen=display.screen(snapshot, now),
        age=None if age is None else round(age, 1),
        last_error=snapshot.last_error,
        route_error=snapshot.route_error,
        count=len(distinct),
        flights=[flight_row(f, radius_km, units, f.aircraft.hex in turns) for f in distinct[:PHONE_ROWS]],
        circle={
            "lat": lat,
            "lon": lon,
            "radius_km": round(geo.query_radius_nm(radius_km) * geo.KM_PER_NM, 3),
        },
        home_km={"east": round(east, 3), "north": round(north, 3)},
    )
    return view


class LiveControl:
    def __init__(self, view: Callable[[], dict], *, run_id: str) -> None:
        self._view = view
        self.run_id = str(run_id)

    def snapshot(self) -> dict[str, Any]:
        return {
            "protocol_version": PROTOCOL_VERSION,
            "run_id": self.run_id,
            "visualization_id": VISUALIZATION_ID,
            "revision": 0,
            "connected": True,
            "state": self._view(),
        }

    def apply(self, operation: str, payload: Any) -> dict[str, Any]:
        if operation == "snapshot":
            return self.snapshot()
        raise RuntimeControlError("invalid_operation", "runtime operation is unsupported")


def start_listener(
    serve: Callable[..., None],
    handler: Callable[[str, Any], Any],
    stop_event: threading.Event,
    log: Callable[[str], None] = print,
) -> threading.Thread:
    """Serve the control connection on a daemon thread, reconnecting until stopped."""

    def run() -> None:
        while not stop_event.is_set():
            try:
                serve(handler, stop_event=stop_event)
            except Exception as exc:  # the phone channel must not stop the panel
                if not stop_event.is_set():
                    log(f"Runtime control disconnected: {exc}")
            stop_event.wait(LISTENER_RETRY_SECONDS)

    thread = threading.Thread(target=run, name="ft-runtime-control", daemon=True)
    thread.start()
    return thread
