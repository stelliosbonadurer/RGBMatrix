"""The home location saved on the Pi (flight-tracker D-013, D-018).

The phone saves ``{"latitude": ..., "longitude": ...}`` as Flight Tracker's
``home`` program file; each managed launch receives it in
``RGB_MATRIX_PROGRAM_CONFIG``, and a run without the variable reads the tracked
default, which holds no location. Both values ``null`` means no home is set.

The controller imports this module alone to check a save, so it uses the standard
library only and imports no other flight module (``test_import_boundaries``).
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

FIELDS = ("latitude", "longitude")
LIMITS = {"latitude": 90.0, "longitude": 180.0}
DEFAULT_PATH = Path(__file__).resolve().parent / "config" / "home.json"


def check_coordinate(name: str, value: Any) -> float:
    """``value`` as degrees, or ``ValueError`` naming ``name``."""

    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{name} must be a number")
    limit = LIMITS[name]
    if not -limit <= value <= limit:
        raise ValueError(f"{name} must be between -{limit:g} and {limit:g}")
    return float(value)


def parse_home(document: Any) -> tuple[float, float] | None:
    """``(latitude, longitude)``, or None when no home is set."""

    if not isinstance(document, dict) or set(document) != set(FIELDS):
        raise ValueError("home must hold latitude and longitude only")
    latitude, longitude = document["latitude"], document["longitude"]
    if latitude is None and longitude is None:
        return None
    if latitude is None or longitude is None:
        raise ValueError("set both latitude and longitude, or neither")
    return check_coordinate("latitude", latitude), check_coordinate("longitude", longitude)


def read_home(override: str | None, default_path: Path = DEFAULT_PATH) -> tuple[float, float] | None:
    """The launch's saved home (``override``, the variable's text), else the tracked file's."""

    text = override if override is not None else default_path.read_text(encoding="utf-8")
    return parse_home(json.loads(text))
