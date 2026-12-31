"""The base of themes whose colors change while they show: a cover's, or the notes'.

Something in ``core`` makes the colors and ``core/layer_plan.py`` passes them to
``update`` once a frame, by theme name. A theme turns its own into one 64-entry table per
overflow layer and swaps the tables whole, fading in steps, so a frame between steps only
compares a reference and a time. Until the first colors it is ``ocean``.

No NumPy here: the web service imports this package.
"""
from typing import Any, Callable, Dict, Mapping, Optional, Tuple, Union

from .base import BaseTheme
from .gradients import OceanTheme

RGB = Tuple[int, int, int]
Table = Tuple[RGB, ...]

LUT_SIZE = 64  # one per row or column of the panel
_LUT_LAST = LUT_SIZE - 1
OVERFLOW_LAYERS = 2
FADE_STEP_SECONDS = 0.05


class PerLayer(Dict[int, Any]):
    """One thing for the bars (0) and for each overflow layer, made when first asked for."""

    __slots__ = ("_make",)

    def __init__(self, make: Callable[[int], Any]) -> None:
        super().__init__()
        self._make = make

    def __missing__(self, layer: int) -> Any:
        made = self[layer] = self._make(layer)
        return made


def _ocean_tables(brightness: float) -> Tuple[Table, ...]:
    ocean = OceanTheme(brightness_boost=brightness)
    return tuple(
        tuple(ocean.get_overflow_color(layer, index / _LUT_LAST) for index in range(LUT_SIZE))
        for layer in range(OVERFLOW_LAYERS + 1)
    )


def _mix(old: Tuple[Table, ...], new: Tuple[Table, ...], part: float) -> Tuple[Table, ...]:
    return tuple(
        tuple(
            (int(a + (d - a) * part), int(b + (e - b) * part), int(c + (f - c) * part))
            for (a, b, c), (d, e, f) in zip(old_table, new_table)
        )
        for old_table, new_table in zip(old, new)
    )


class LiveTheme(BaseTheme):
    """Tables that follow new colors. A subclass says how they look and how they fade."""

    gradient_axis = "height"
    by_column = False
    fade_seconds = 0.0  # 0 shows new colors at once

    def __init__(self, brightness_boost: float = 1.0):
        super().__init__(brightness_boost=brightness_boost)
        self._colors: Optional[Any] = None
        self._shown: Union[Tuple[Table, ...], PerLayer]
        self._shown = self._old = self._new = _ocean_tables(brightness_boost)
        self._fade_started: Optional[float] = None
        self._next_step = 0.0

    def _tables(self, colors: Any) -> Tuple[Table, ...]:
        """One table for the bars and one for each overflow layer, brightness applied."""
        raise NotImplementedError

    def update(self, colors: Optional[Mapping[str, Any]], now: float) -> None:
        """Follow ``colors`` (by theme name), or keep the last ones on None."""
        mine = None if colors is None else colors[self.name]
        if mine is not None and mine is not self._colors:
            first = self._colors is None
            self._colors = mine
            self._new = self._tables(mine)
            if first or not self.fade_seconds:  # a changed layer takes no detour through ocean
                self._shown = self._new
                return
            self._old, self._fade_started, self._next_step = self._shown, now, now
        started = self._fade_started
        if started is None or now < self._next_step:
            return
        part = (now - started) / self.fade_seconds
        if part >= 1.0:
            self._shown, self._fade_started = self._new, None
            return
        self._next_step = now + FADE_STEP_SECONDS
        self._shown = _mix(self._old, self._new, part)

    def get_color(self, height_ratio: float, column_ratio: float = 0.0) -> RGB:
        return self._at(0, column_ratio if self.by_column else height_ratio)

    def get_overflow_color(
        self,
        layer: int,
        height_ratio: float,
        column_ratio: float = 0.0,
        frame: int = 0,
        bar_ratio: float = 0.0,
    ) -> RGB:
        return self._at(
            min(max(layer, 0), OVERFLOW_LAYERS),
            column_ratio if self.by_column else height_ratio,
        )

    def _at(self, layer: int, ratio: float) -> RGB:
        # ``not ratio > 0`` also catches NaN.
        if not ratio > 0.0:
            return self._shown[layer][0]
        return self._shown[layer][_LUT_LAST if ratio >= 1.0 else int(ratio * _LUT_LAST)]


__all__ = ["FADE_STEP_SECONDS", "LUT_SIZE", "LiveTheme", "OVERFLOW_LAYERS", "PerLayer"]
