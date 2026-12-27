"""Distances from home, and the rounded point that requests carry (D-006).

Requests name a point rounded to ``GRID_DEGREES`` and a radius ``GRID_MARGIN_KM``
larger, so the exact home location never leaves the Pi. Half a grid cell is at most
0.05° in each direction, about 5.6 km north-south and no more east-west, so the
rounded point is within 7.9 km of home at any latitude.
"""

from __future__ import annotations

from dataclasses import dataclass
import math

from .home import check_coordinate

EARTH_RADIUS_KM = 6371.0088
KM_PER_NM = 1.852
GRID_DEGREES = 0.1
GRID_MARGIN_KM = 8.0
MAX_QUERY_NM = 250  # adsb.lol's largest /v2/point radius
COMPASS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")


@dataclass(frozen=True)
class Home:
    lat: float
    lon: float

    def __post_init__(self) -> None:
        check_coordinate("latitude", self.lat)
        check_coordinate("longitude", self.lon)


def distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance (haversine)."""

    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(a)))


def bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Initial bearing from the first point to the second, 0–360° clockwise from north."""

    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    x = math.sin(dl) * math.cos(p2)
    y = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return math.degrees(math.atan2(x, y)) % 360.0


def offset_km(distance: float, bearing: float) -> tuple[float, float]:
    """``(east, north)`` in km of a point ``distance`` km away on ``bearing`` (flat-earth, for plots)."""

    angle = math.radians(bearing)
    return distance * math.sin(angle), distance * math.cos(angle)


def compass(bearing: float) -> str:
    return COMPASS[int((bearing % 360.0) / 45.0 + 0.5) % len(COMPASS)]


def rounded(home: Home) -> tuple[float, float]:
    """Home snapped to the request grid."""

    def snap(value: float) -> float:
        return round(round(value / GRID_DEGREES) * GRID_DEGREES, 1)

    return snap(home.lat), snap(home.lon)


def query_radius_nm(radius_km: float) -> int:
    """Whole nautical miles that cover ``radius_km`` around home from the rounded point."""

    return min(MAX_QUERY_NM, math.ceil((radius_km + GRID_MARGIN_KM) / KM_PER_NM))
