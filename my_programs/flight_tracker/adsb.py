"""Aircraft positions from adsb.lol's ``/v2/point`` (D-001).

Answers use readsb's aircraft format. A record that can't be used is skipped, never
the whole answer; only an answer without an ``ac`` list is an error. adsb.lol's own
``dst`` and ``dir`` are measured from the rounded point and are ignored (D-006).
"""

from __future__ import annotations

from dataclasses import dataclass
import math
import re
from typing import Any

from . import geo
from .fetch import FetchError

BASE_URL = "https://api.adsb.lol/v2/point"
MAX_POSITION_AGE_SECONDS = 60.0
CALLSIGN = re.compile(r"[A-Z0-9]{1,8}")  # also what may go into a lookup URL
TEXT_LIMIT = 10


@dataclass(frozen=True)
class Aircraft:
    hex: str
    callsign: str | None
    registration: str | None
    type_code: str | None
    altitude_ft: int | None  # barometric; None on the ground or when unknown
    on_ground: bool
    ground_speed_kt: float | None
    heading_deg: float | None
    vertical_rate_fpm: int | None
    lat: float
    lon: float
    category: str | None


def point_url(home: geo.Home, radius_km: float) -> str:
    lat, lon = geo.rounded(home)
    return f"{BASE_URL}/{lat:.1f}/{lon:.1f}/{geo.query_radius_nm(radius_km)}"


def parse_point(document: Any) -> list[Aircraft]:
    records = document.get("ac") if isinstance(document, dict) else None
    if not isinstance(records, list):
        raise FetchError("positions answer has no aircraft list")
    aircraft = []
    for record in records:
        parsed = _aircraft(record) if isinstance(record, dict) else None
        if parsed is not None:
            aircraft.append(parsed)
    return aircraft


def _aircraft(record: dict) -> Aircraft | None:
    hex_code = _text(record.get("hex"))
    lat, lon = _number(record.get("lat")), _number(record.get("lon"))
    if hex_code is None or lat is None or lon is None or abs(lat) > 90 or abs(lon) > 180:
        return None
    age = _number(record.get("seen_pos"))  # not ``seen``: that counts any message, not positions
    if age is None or age > MAX_POSITION_AGE_SECONDS:
        return None
    altitude = record.get("alt_baro")
    on_ground = altitude == "ground"
    altitude_ft = None if on_ground else _number(altitude)
    if altitude_ft is None and not on_ground:
        altitude_ft = _number(record.get("alt_geom"))
    heading = _first_number(record, "track", "true_heading")
    rate = _first_number(record, "baro_rate", "geom_rate")
    callsign = (_text(record.get("flight")) or "").upper()
    return Aircraft(
        hex=hex_code.lower(),
        callsign=callsign if CALLSIGN.fullmatch(callsign) else None,
        registration=_text(record.get("r")),
        type_code=_text(record.get("t")),
        altitude_ft=None if altitude_ft is None else round(altitude_ft),
        on_ground=on_ground,
        ground_speed_kt=_number(record.get("gs")),
        heading_deg=None if heading is None else heading % 360.0,
        vertical_rate_fpm=None if rate is None else round(rate),
        lat=lat,
        lon=lon,
        category=_text(record.get("category")),
    )


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        value = float(value)
    except OverflowError:  # a JSON integer too large for a float
        return None
    return value if math.isfinite(value) else None


def _first_number(record: dict, *keys: str) -> float | None:
    for key in keys:
        value = _number(record.get(key))
        if value is not None:
            return value
    return None


def _text(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    value = value.strip()
    if not value or not value.isprintable():
        return None
    return value[:TEXT_LIMIT]
