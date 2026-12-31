"""Checks that several kinds of settings share: a layer's, and the display's colors."""

from __future__ import annotations

from collections.abc import Mapping
import math


class LayerSettingsError(ValueError):
    """One invalid setting; ``field`` is None for whole-object errors."""

    def __init__(self, message: str, *, field: str | None = None) -> None:
        super().__init__(message)
        self.field = field


def number_setting(
    settings: Mapping[str, object],
    name: str,
    minimum: float,
    maximum: float,
    *,
    integer: bool = False,
) -> int | float:
    value = settings[name]
    valid_type = isinstance(value, int) if integer else isinstance(value, (int, float))
    number = math.nan
    if valid_type and not isinstance(value, bool):
        try:
            number = float(value)  # type: ignore[arg-type]
        except OverflowError:
            # A JSON integer too large for a float is out of range, not a
            # handler failure.
            number = math.nan
    if not math.isfinite(number) or not minimum <= number <= maximum:
        kind = "an integer" if integer else "a number"
        raise LayerSettingsError(
            f"{name} must be {kind} between {minimum:g} and {maximum:g}",
            field=name,
        )
    return int(value) if integer else number  # type: ignore[call-overload]


def exact_fields(value: Mapping[str, object], names: frozenset[str], what: str = "settings") -> None:
    """Refuse a settings object with a field missing or one too many."""
    missing, extra = names - set(value), set(value) - names
    if missing or extra:
        detail = []
        if missing:
            detail.append(f"missing {sorted(missing)!r}")
        if extra:
            detail.append(f"unknown {sorted(map(str, extra))!r}")
        raise LayerSettingsError(f"{what} fields are invalid: " + "; ".join(detail))


__all__ = ["LayerSettingsError", "exact_fields", "number_setting"]
