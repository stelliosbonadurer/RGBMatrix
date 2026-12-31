"""Themes that take their colors from the cover of the song that is playing.

``core/album_palette.py`` works the colors out once per song, and ``themes/live.py`` fades
a new song's in over ``FADE_SECONDS``.

No NumPy here: the web service imports this package.
"""
from typing import Any, Tuple

from .color_stops import build_lut
from .live import LUT_SIZE, LiveTheme, Table

FADE_SECONDS = 1.0


class AlbumTheme(LiveTheme):
    """The cover's most used colors, dark to bright."""

    name = "album"
    description = "The playing song's cover: its most used colors. Asks Shazam for the song"
    category = "album"
    fade_seconds = FADE_SECONDS
    badge_stops = ((0.0, (84, 78, 118)), (0.5, (136, 128, 195)), (1.0, (196, 188, 255)))

    def _tables(self, colors: Any) -> Tuple[Table, ...]:
        return tuple(
            build_lut(stops, self.brightness_boost, LUT_SIZE)
            for stops in (colors.stops, *colors.overflow)
        )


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
