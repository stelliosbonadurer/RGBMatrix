"""A layer's rotation: a list of themes shown one after another, with a fade between them.

``Rotation`` is the driver: it only counts, by a clock, by the playing song, or by the
music's big moments. The layers that share the display's colors have one between them
(``core/shared_colors.py``). ``RotatingTheme`` stands in for the layer's theme and draws what the rotation says. Between changes it hands every call to the
theme that shows, so a frame costs one comparison of times more than that theme alone.

No NumPy here: the web service imports this package.
"""
from typing import Any, Callable, Optional, Sequence, Tuple

from .base import BaseTheme

RGB = Tuple[int, int, int]

BY_TIME, BY_SONG, BY_TIME_OR_SONG = "time", "song", "time_or_song"
BY_MOMENT, BY_TIME_OR_MOMENT = "moment", "time_or_moment"  # a big one (core/color_motion.py)
ROTATION_CHANGES = (BY_TIME, BY_SONG, BY_TIME_OR_SONG, BY_MOMENT, BY_TIME_OR_MOMENT)
WITH_TIME = (BY_TIME, BY_TIME_OR_SONG, BY_TIME_OR_MOMENT)
WITH_SONG, WITH_MOMENT = (BY_SONG, BY_TIME_OR_SONG), (BY_MOMENT, BY_TIME_OR_MOMENT)


class Rotation:
    """Which of ``names`` shows now. The render thread calls it."""

    __slots__ = ("_by_moment", "_by_song", "_by_time", "_cover", "_moments", "_seconds", "_since", "index",
                 "names", "shared")

    def __init__(
        self, names: Sequence[str], change: str, seconds: float, *, shared: bool = False
    ) -> None:
        self.names = tuple(names)
        self.index = 0
        self.shared = shared  # by every layer that has a part of the display's colors
        self._by_time = change in WITH_TIME
        self._by_song = change in WITH_SONG
        self._by_moment = change in WITH_MOMENT
        self._moments: Optional[int] = None  # how many there had been
        self._seconds = seconds
        self._since: Optional[float] = None  # when the shown one began
        self._cover: Any = None  # the last song found; it outlives silence

    def adopt(self, previous: "Rotation") -> None:
        """Go on from the previous plan's place, unless its first theme was changed:
        someone who picks a theme wants to see it."""
        if previous.shared != self.shared:
            return
        self._cover, self._moments = previous._cover, previous._moments
        shown = previous.names[previous.index]
        if previous.names[0] == self.names[0] and shown in self.names:
            self.index, self._since = self.names.index(shown), previous._since

    def update(self, now: float, cover: Any = None, moments: int = 0) -> int:
        """The index to show. ``cover`` is the playing song's, or None without one; ``moments``
        how many big moments there have been."""
        if self._since is None:
            self._since = now
        change = self._by_time and now - self._since >= self._seconds
        if cover is not None and cover is not self._cover:
            last, self._cover = self._cover, cover
            # Shazam may give one song several keys, so its names decide.
            if self._by_song and last is not None:
                change |= (cover.title, cover.artist) != (last.title, last.artist)
        if self._by_moment and self._moments is not None:
            change |= moments != self._moments
        self._moments = moments
        if change:
            self.index = (self.index + 1) % len(self.names)
            self._since = now
        return self.index


class RotatingTheme(BaseTheme):
    """The theme of ``themes`` that its rotation picks, or the fade between two.

    Two themes whose colors run the same way blend. Any others would have to be drawn
    pixel by pixel while both show, so the old one dims to dark and the new one rises.
    """

    def __init__(self, themes: Sequence[BaseTheme], rotation: Rotation, fade_seconds: float):
        super().__init__(brightness_boost=themes[0].brightness_boost)
        self.name = themes[0].name
        self.themes = tuple(themes)
        self.rotation = rotation
        self._fade_seconds = fade_seconds
        self._from: Optional[BaseTheme] = None  # set while a fade runs
        self._to = self.themes[0]
        self._started = 0.0
        self._blends = False
        self._falling = False  # in the first half of a dip, which shows the old theme
        self._new = True  # not shown yet: a shared rotation may be anywhere by now
        self._part = 0.0  # of the blend; or the brightness of the dip
        self._show(self._to)

    def _show(self, theme: BaseTheme) -> None:
        """Hand this object's own calls to ``theme``, without a step between."""
        self._from = None
        self.gradient_axis = theme.gradient_axis
        self.get_color = theme.get_color  # type: ignore[method-assign]
        self.get_overflow_color = theme.get_overflow_color  # type: ignore[method-assign]
        self.get_peak_color = theme.get_peak_color  # type: ignore[method-assign]

    def _fade(self, old: BaseTheme, started: float) -> None:
        self._from, self._started = old, started
        axis = old.gradient_axis
        self._blends = axis is not None and axis == self._to.gradient_axis
        mixer = self._blend if self._blends else self._dip
        self.get_color = mixer(old.get_color, self._to.get_color)  # type: ignore[method-assign]
        self.get_overflow_color = mixer(  # type: ignore[method-assign]
            old.get_overflow_color, self._to.get_overflow_color)
        self.get_peak_color = self._fading_peak  # type: ignore[method-assign]

    def adopt(self, previous: "RotatingTheme") -> None:
        """Keep the place, and a fade under way, over an edit."""
        if previous.rotation.shared != self.rotation.shared:
            return
        self.rotation.adopt(previous.rotation)
        self._to = self.themes[self.rotation.index]
        self._new = previous._new
        self._show(self._to)
        names = self.rotation.names
        old = None if previous._from is None else previous._name_of(previous._from)
        if previous._name_of(previous._to) == names[self.rotation.index] and old in names:
            self._fade(self.themes[names.index(old)], previous._started)

    def _name_of(self, theme: BaseTheme) -> str:
        return self.rotation.names[self.themes.index(theme)]

    def shows(self, theme: BaseTheme) -> bool:
        return theme is self._to or theme is self._from

    def update(self, now: float, cover: Any = None, moments: int = 0) -> None:
        """Once a frame. A change that comes during a fade waits for its end."""
        if self._new:
            self._new = False
            self._to = self.themes[self.rotation.update(now, cover, moments)]
            self._show(self._to)
            return
        if self._from is None:
            theme = self.themes[self.rotation.update(now, cover, moments)]
            if theme is self._to:
                return
            old, self._to = self._to, theme
            if not self._fade_seconds:
                self._show(theme)
                return
            self._fade(old, now)
        part = (now - self._started) / self._fade_seconds if self._fade_seconds else 1.0
        if part >= 1.0:
            self._show(self._to)
        elif self._blends:
            self._part = part
        else:
            self._part = abs(1.0 - 2.0 * part)
            self._falling = part < 0.5
            lit = self._from if self._falling else self._to
            self.gradient_axis = lit.gradient_axis  # type: ignore[union-attr]

    def _blend(self, old: Callable[..., RGB], new: Callable[..., RGB]) -> Callable[..., RGB]:
        def color(*where: float) -> RGB:
            part = self._part
            a, b, c = old(*where)
            d, e, f = new(*where)
            return (int(a + (d - a) * part), int(b + (e - b) * part), int(c + (f - c) * part))
        return color

    def _dip(self, old: Callable[..., RGB], new: Callable[..., RGB]) -> Callable[..., RGB]:
        def color(*where: float) -> RGB:
            level = self._part
            r, g, b = (old if self._falling else new)(*where)
            return (int(r * level), int(g * level), int(b * level))
        return color

    def _fading_peak(self, mode: str, bar_color: RGB, column_ratio: float = 0.0) -> RGB:
        if mode == "contrast" and not self._blends:
            # Against a dark bar it would flash white at the bottom of the dip.
            white = min(255, int(255 * self.brightness_boost)) * self._part
            r, g, b = bar_color
            return (max(0, int(white - r)), max(0, int(white - g)), max(0, int(white - b)))
        return BaseTheme.get_peak_color(self, mode, bar_color, column_ratio)

    def get_color(self, height_ratio: float, column_ratio: float = 0.0) -> RGB:
        # Never reached: every instance has its own. The base class asks for one.
        return self._to.get_color(height_ratio, column_ratio)


__all__ = [
    "BY_MOMENT", "BY_SONG", "BY_TIME", "BY_TIME_OR_MOMENT", "BY_TIME_OR_SONG", "ROTATION_CHANGES",
    "RotatingTheme", "Rotation", "WITH_MOMENT", "WITH_SONG", "WITH_TIME",
]
