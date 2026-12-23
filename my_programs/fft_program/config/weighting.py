"""Weighting and noise-floor control points for one FFT layer projection.

Kept free of NumPy and of the ``core`` package so ``config.settings`` can use it
without an import cycle. ``core.analysis_plan`` evaluates the curve.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import math
from typing import TypeAlias


# Frequency-weighting control points (web-control-refactor D-019-D-022). A point's
# position is 0-1 along the layer's log-frequency range; the weight between
# points is linear in position and flat beyond the first and last point.
MIN_WEIGHT_POINTS = 1
MAX_WEIGHT_POINTS = 16
WEIGHT_POSITION_MIN = 0.0
WEIGHT_POSITION_MAX = 1.0
WEIGHT_MIN = 0.0
WEIGHT_MAX = 100.0
WEIGHT_POINT_FIELDS = frozenset({"position", "weight"})
LEGACY_WEIGHT_POSITIONS = (0.0, 0.1, 0.3, 0.6, 1.0)
LEGACY_WEIGHT_EXPONENT = 1.5
LEGACY_WEIGHT_DECIMALS = 3
DEFAULT_LOW_FREQ_WEIGHT = 0.45
DEFAULT_HIGH_FREQ_WEIGHT = 10.0

# Noise-floor control points (fft-frequency-projection D-015): the same position
# rules as weight points, each with a dB offset from the layer's noise_floor_dbfs.
MIN_FLOOR_POINTS = 1
MAX_FLOOR_POINTS = 16
# The whole floor axis, so any curve inside -120..-20 dBFS fits (auto-noise-floor D-008).
FLOOR_OFFSET_DB_MIN = -100.0
FLOOR_OFFSET_DB_MAX = 100.0
FLOOR_POINT_FIELDS = frozenset({"position", "offset_db"})

# Canonical, hashable forms: ((position, value), ...) sorted by position.
WeightPoints: TypeAlias = tuple[tuple[float, float], ...]
FloorPoints: TypeAlias = tuple[tuple[float, float], ...]


class PointsError(ValueError):
    """One invalid point list; ``field`` names the offending value.

    ``field`` is relative to the layer settings, for example
    ``weight_points[2].weight``.
    """

    def __init__(self, message: str, *, field: str) -> None:
        super().__init__(message)
        self.field = field


class WeightPointsError(PointsError):
    """One invalid weighting-point list."""

    def __init__(self, message: str, *, field: str = "weight_points") -> None:
        super().__init__(message, field=field)


class FloorPointsError(PointsError):
    """One invalid noise-floor point list."""

    def __init__(self, message: str, *, field: str = "floor_points") -> None:
        super().__init__(message, field=field)


def _bounded_float(
    value: object,
    *,
    field: str,
    minimum: float,
    maximum: float,
    error: type[PointsError] = WeightPointsError,
) -> float:
    number = math.nan
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            number = float(value)
        except OverflowError:
            number = math.nan
    if not math.isfinite(number) or not minimum <= number <= maximum:
        raise error(
            f"{field} must be a number between {minimum:g} and {maximum:g}",
            field=field,
        )
    # + 0.0 folds -0.0 into 0.0 so the canonical form is exact.
    return number + 0.0


def _canonical_points(
    value: object,
    *,
    name: str,
    value_field: str,
    value_min: float,
    value_max: float,
    min_items: int,
    max_items: int,
    error: type[PointsError],
) -> tuple[tuple[float, float], ...]:
    """Validate ``[{"position": p, value_field: v}, ...]`` or ``((p, v), ...)``."""

    fields = frozenset({"position", value_field})
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        raise error(f"{name} must be a list of points", field=name)
    if not min_items <= len(value) <= max_items:
        raise error(
            f"{name} must contain between {min_items} and {max_items} points",
            field=name,
        )
    points: list[tuple[float, float, int]] = []
    for index, raw in enumerate(value):
        prefix = f"{name}[{index}]"
        if isinstance(raw, Mapping):
            present = set(raw)
            if present != fields:
                detail = []
                missing = sorted(fields - present)
                unknown = sorted(str(item) for item in present - fields)
                if missing:
                    detail.append(f"missing {missing!r}")
                if unknown:
                    detail.append(f"unknown {unknown!r}")
                raise error(
                    f"{prefix} fields are invalid: " + "; ".join(detail),
                    field=prefix,
                )
            raw_position, raw_value = raw["position"], raw[value_field]
        elif isinstance(raw, tuple) and len(raw) == 2:
            raw_position, raw_value = raw
        else:
            raise error(f"{prefix} must be an object", field=prefix)
        position = _bounded_float(
            raw_position,
            field=f"{prefix}.position",
            minimum=WEIGHT_POSITION_MIN,
            maximum=WEIGHT_POSITION_MAX,
            error=error,
        )
        number = _bounded_float(
            raw_value,
            field=f"{prefix}.{value_field}",
            minimum=value_min,
            maximum=value_max,
            error=error,
        )
        points.append((position, number, index))
    points.sort(key=lambda point: point[0])
    for previous, current in zip(points, points[1:]):
        if current[0] == previous[0]:
            raise error(
                f"{name}[{current[2]}].position duplicates "
                f"{name}[{previous[2]}].position",
                field=f"{name}[{current[2]}].position",
            )
    return tuple((position, number) for position, number, _index in points)


def canonical_weight_points(value: object) -> WeightPoints:
    """Validate weighting points and return them sorted by position.

    Accepts the public document form ``[{"position": p, "weight": w}, ...]`` or
    the canonical ``((p, w), ...)`` form. Raises :class:`WeightPointsError`.
    """

    return _canonical_points(
        value,
        name="weight_points",
        value_field="weight",
        value_min=WEIGHT_MIN,
        value_max=WEIGHT_MAX,
        min_items=MIN_WEIGHT_POINTS,
        max_items=MAX_WEIGHT_POINTS,
        error=WeightPointsError,
    )


def canonical_floor_points(value: object) -> FloorPoints:
    """Validate noise-floor points and return them sorted by position (D-015).

    Accepts ``[{"position": p, "offset_db": o}, ...]`` or ``((p, o), ...)``.
    Raises :class:`FloorPointsError`.
    """

    return _canonical_points(
        value,
        name="floor_points",
        value_field="offset_db",
        value_min=FLOOR_OFFSET_DB_MIN,
        value_max=FLOOR_OFFSET_DB_MAX,
        min_items=MIN_FLOOR_POINTS,
        max_items=MAX_FLOOR_POINTS,
        error=FloorPointsError,
    )


def floor_points_document(points: object) -> list[dict[str, float]]:
    """Return validated floor points in sorted public document form."""

    return [
        {"position": position, "offset_db": offset}
        for position, offset in canonical_floor_points(points)
    ]


def default_floor_points() -> list[dict[str, float]]:
    """The flat floor: no offset anywhere, today's single noise_floor_dbfs."""

    return floor_points_document(DEFAULT_FLOOR_POINTS)


def weight_points_document(points: object) -> list[dict[str, float]]:
    """Return validated points in sorted public document form."""

    return [
        {"position": position, "weight": weight}
        for position, weight in canonical_weight_points(points)
    ]


def legacy_weight_points(
    low_freq_weight: float = DEFAULT_LOW_FREQ_WEIGHT,
    high_freq_weight: float = DEFAULT_HIGH_FREQ_WEIGHT,
) -> list[dict[str, float]]:
    """Approximate the retired ``low``/``high`` pair with points (D-022).

    Samples ``low + (high - low) * position ** 1.5`` at
    :data:`LEGACY_WEIGHT_POSITIONS`, rounded to 3 decimals.
    """

    low = _bounded_float(
        low_freq_weight, field="low_freq_weight", minimum=WEIGHT_MIN, maximum=WEIGHT_MAX
    )
    high = _bounded_float(
        high_freq_weight, field="high_freq_weight", minimum=WEIGHT_MIN, maximum=WEIGHT_MAX
    )
    return [
        {
            "position": position,
            "weight": round(
                low + (high - low) * position ** LEGACY_WEIGHT_EXPONENT,
                LEGACY_WEIGHT_DECIMALS,
            ),
        }
        for position in LEGACY_WEIGHT_POSITIONS
    ]


DEFAULT_WEIGHT_POINTS: WeightPoints = canonical_weight_points(legacy_weight_points())
DEFAULT_FLOOR_POINTS: FloorPoints = ((0.0, 0.0),)
