"""Themes that take their colors from the cover of the song that is playing.

``core/album_palette.py`` works the colors out once per song; ``core/layer_plan.py``
hands a layer's theme the song finder's ``colors`` and calls ``update`` once a frame.
Until the first song they are ``ocean``. A new song fades in over ``FADE_SECONDS``, in
steps, so a frame between steps only compares a reference and a time.

No NumPy here: the web service imports this package.
"""
from typing import Any, Mapping, Optional, Tuple

from .base import BaseTheme
from .color_stops import build_lut
from .gradients import OceanTheme

RGB = Tuple[int, int, int]
Table = Tuple[RGB, ...]

LUT_SIZE = 64  # one per row or column of the panel
_LUT_LAST = LUT_SIZE - 1
OVERFLOW_LAYERS = 2
FADE_SECONDS = 1.0
FADE_STEP_SECONDS = 0.05


def _ocean_tables(brightness: float) -> Tuple[Table, ...]:
    ocean = OceanTheme(brightness_boost=brightness)
    return tuple(
        tuple(ocean.get_overflow_color(layer, index / _LUT_LAST) for index in range(LUT_SIZE))
        for layer in range(OVERFLOW_LAYERS + 1)
    )


def _tables(colors: Any, brightness: float) -> Tuple[Table, ...]:
    return tuple(
        build_lut(stops, brightness, LUT_SIZE) for stops in (colors.stops, *colors.overflow)
    )


def _mix(old: Tuple[Table, ...], new: Tuple[Table, ...], part: float) -> Tuple[Table, ...]:
    return tuple(
        tuple(
            (int(a + (d - a) * part), int(b + (e - b) * part), int(c + (f - c) * part))
            for (a, b, c), (d, e, f) in zip(old_table, new_table)
        )
        for old_table, new_table in zip(old, new)
    )


class AlbumTheme(BaseTheme):
    """The cover's most used colors, dark to bright."""

    name = "album"
    description = "The playing song's cover: its most used colors. Asks Shazam for the song"
    category = "album"
    gradient_axis = "height"
    by_column = False
    badge_stops = ((0.0, (84, 78, 118)), (0.5, (136, 128, 195)), (1.0, (196, 188, 255)))

    def __init__(self, brightness_boost: float = 1.0):
        super().__init__(brightness_boost=brightness_boost)
        self._colors: Optional[Any] = None
        self._shown = self._old = self._new = _ocean_tables(brightness_boost)
        self._fade_started: Optional[float] = None
        self._next_step = 0.0

    def update(self, colors: Optional[Mapping[str, Any]], now: float) -> None:
        """Follow ``colors`` (theme name to stops), or keep the last ones on None."""
        mine = None if colors is None else colors[self.name]
        if mine is not None and mine is not self._colors:
            first = self._colors is None
            self._colors = mine
            self._new = _tables(mine, self.brightness_boost)
            if first:  # also a changed layer in mid-song: no detour through ocean
                self._shown = self._new
                return
            self._old, self._fade_started, self._next_step = self._shown, now, now
        started = self._fade_started
        if started is None or now < self._next_step:
            return
        part = (now - started) / FADE_SECONDS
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


class AlbumVividTheme(AlbumTheme):
    """The cover's most colorful colors, however little of it they take."""

    name = "album_vivid"
    description = "The playing song's cover: its most colorful colors. Asks Shazam for the song"
    badge_stops = ((0.0, (36, 57, 255)), (0.5, (255, 78, 110)), (1.0, (255, 190, 90)))


class AlbumContrastTheme(AlbumTheme):
    """The two colors of the cover that differ most."""

    name = "album_contrast"
    description = "The playing song's cover: its two most different colors. Asks Shazam for the song"
    badge_stops = ((0.0, (131, 146, 180)), (0.3, (131, 146, 180)),
                   (0.7, (250, 208, 88)), (1.0, (250, 208, 88)))


class AlbumSkylineTheme(AlbumTheme):
    """The cover's main colors from left to right."""

    name = "album_skyline"
    description = "The playing song's cover: its main colors from left to right. Asks Shazam for the song"
    gradient_axis = "column"
    by_column = True
    badge_stops = ((0.0, (60, 90, 255)), (0.35, (235, 70, 80)),
                   (0.7, (225, 170, 110)), (1.0, (250, 215, 120)))


ALBUM_THEMES = (AlbumTheme, AlbumVividTheme, AlbumContrastTheme, AlbumSkylineTheme)

__all__ = [
    "ALBUM_THEMES", "AlbumContrastTheme", "AlbumSkylineTheme", "AlbumTheme", "AlbumVividTheme",
]
