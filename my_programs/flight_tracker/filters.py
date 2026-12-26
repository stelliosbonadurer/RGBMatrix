"""Which aircraft count as flights near home, nearest first.

``candidates`` applies everything that needs only positions; ``flights`` adds
routes and the unknown-route filter. A flight still waiting for its lookup counts as
unknown. ``lookup_order`` picks route lookups from the rounded circle that the
position request already names, not from the exact radius around home, so their
timing can't place home more precisely than the request does (D-007).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Iterable

from . import geo
from .adsb import Aircraft
from .routes import Route

MAX_RADIUS_KM = 450.0  # under 250 nm (463 km) less the rounding margin, so the request covers it


@dataclass(frozen=True)
class Filters:
    radius_km: float = 15.0
    min_altitude_ft: int | None = None
    max_altitude_ft: int | None = None
    hide_ground: bool = True
    hide_unknown_routes: bool = False

    def __post_init__(self) -> None:
        if not 0 < self.radius_km <= MAX_RADIUS_KM:
            raise ValueError(f"radius must be above 0 and at most {MAX_RADIUS_KM:g} km")
        low, high = self.min_altitude_ft, self.max_altitude_ft
        if low is not None and high is not None and low > high:
            raise ValueError("minimum altitude is above the maximum")


@dataclass(frozen=True)
class Candidate:
    aircraft: Aircraft
    distance_km: float
    bearing_deg: float


@dataclass(frozen=True)
class Flight:
    aircraft: Aircraft
    route: Route | None
    distance_km: float
    bearing_deg: float

    @property
    def direction(self) -> str:
        """Compass point of the aircraft as seen from home."""

        return geo.compass(self.bearing_deg)


def candidates(home: geo.Home, aircraft: Iterable[Aircraft], filters: Filters) -> list[Candidate]:
    found = []
    for plane in aircraft:
        if plane.on_ground and filters.hide_ground:
            continue
        if not _in_band(plane, filters):
            continue
        distance = geo.distance_km(home.lat, home.lon, plane.lat, plane.lon)
        if distance > filters.radius_km:
            continue
        found.append(Candidate(plane, distance, geo.bearing_deg(home.lat, home.lon, plane.lat, plane.lon)))
    found.sort(key=lambda c: (c.distance_km, c.aircraft.hex))
    return found


def lookup_order(home: geo.Home, aircraft: Iterable[Aircraft], filters: Filters) -> list[str]:
    """Callsigns worth a route lookup, nearest to the rounded point first (D-007).

    Uses only what the position request already reveals: the rounded point, the
    request radius, and the location-free ground and altitude filters.
    """

    lat, lon = geo.rounded(home)
    reach_km = geo.query_radius_nm(filters.radius_km) * geo.KM_PER_NM
    ranked = []
    for plane in aircraft:
        if plane.callsign is None or (plane.on_ground and filters.hide_ground) or not _in_band(plane, filters):
            continue
        distance = geo.distance_km(lat, lon, plane.lat, plane.lon)
        if distance <= reach_km:
            ranked.append((distance, plane.hex, plane.callsign))
    ranked.sort()
    return list(dict.fromkeys(callsign for _d, _h, callsign in ranked))


def flights(
    nearby: Iterable[Candidate],
    route_for: Callable[[str], tuple[bool, Route | None]],
    filters: Filters,
) -> tuple[Flight, ...]:
    shown = []
    for candidate in nearby:
        callsign = candidate.aircraft.callsign
        route = route_for(callsign)[1] if callsign else None
        if route is None and filters.hide_unknown_routes:
            continue
        shown.append(Flight(candidate.aircraft, route, candidate.distance_km, candidate.bearing_deg))
    return tuple(shown)


def _in_band(plane: Aircraft, filters: Filters) -> bool:
    low, high = filters.min_altitude_ft, filters.max_altitude_ft
    if low is None and high is None:
        return True
    altitude = 0 if plane.on_ground else plane.altitude_ft
    if altitude is None:
        return False  # a band is set and this aircraft can't be shown to be in it
    return (low is None or altitude >= low) and (high is None or altitude <= high)
