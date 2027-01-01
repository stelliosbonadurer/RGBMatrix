"""Gives the themes a layer shows what they follow: the song, the notes, and the display's
Mood Colors.

Most themes never change, and a layer of only those has nothing to feed. Of the others, each
layer's :class:`ThemeFeed` updates what it shows once a frame, before it draws. One
:class:`ThemeFeeds` serves a whole plan, so all its layers read the notes only once.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Any

from core.color_motion import ColorMotion
from core.note_colors import NoteColors, note_colors_for
from core.shared_colors import SharedColors
from core.song_finder import finder_for
from themes import get_theme
from themes.album import ALBUM_THEMES, AlbumTheme
from themes.notes import LIVE_NOTE_THEMES, NotesTheme
from themes.parts import PART_NAMES, PartTheme
from themes.rotation import WITH_MOMENT, WITH_SONG, RotatingTheme

_ALBUM_THEME_NAMES = frozenset(theme.name for theme in ALBUM_THEMES)
_NOTE_THEME_NAMES = frozenset(theme.name for theme in LIVE_NOTE_THEMES)


class ThemeFeed:
    """One layer's themes that change, and what they follow. The render thread calls it.

    ``themes`` has one entry for each use the layer has for a theme, always in the same
    order, and None for a use it doesn't make now.
    """

    __slots__ = ("album_themes", "motion", "note_colors", "note_themes", "parts", "rotations",
                 "shared_colors", "song_finder")

    def __init__(
        self,
        themes: Sequence[Any | None],
        *,
        song_finder: Any | None = None,
        note_colors: NoteColors | None = None,
        shared_colors: SharedColors | None = None,
        motion: ColorMotion | None = None,
    ) -> None:
        self.rotations = tuple(
            theme if isinstance(theme, RotatingTheme) else None for theme in themes
        )
        used = tuple(
            (one, rotation)
            for theme, rotation in zip(themes, self.rotations)
            if theme is not None
            for one in (theme.themes if rotation is not None else (theme,))
        )
        # The display's colors, when a theme here is one of its parts, and those parts.
        self.shared_colors = shared_colors
        self.parts = tuple(item for item in used if isinstance(item[0], PartTheme))
        # Themes that follow the playing song, and what finds it: both empty without one.
        self.album_themes = tuple(theme for theme, _rotation in used if isinstance(theme, AlbumTheme))
        self.song_finder = song_finder
        # The same for the notes; a hidden layer has the themes but not their colors.
        self.note_themes = tuple(theme for theme, _rotation in used if isinstance(theme, NotesTheme))
        self.note_colors = note_colors
        # What finds the big moments, when a rotation here goes by them.
        self.motion = motion

    def update(self, now: float) -> None:
        finder = self.song_finder
        if finder is not None:
            finder.want()
            for theme in self.album_themes:
                theme.update(finder.colors, now)
        colors = None
        if self.note_colors is not None:
            colors = self.note_colors.update(now)
            for theme in self.note_themes:
                theme.update(colors, now)
        cover = None if finder is None else finder.cover
        moments = 0
        if self.motion is not None:
            self.motion.update(now)
            moments = self.motion.moments
        for rotation in self.rotations:
            if rotation is not None:
                rotation.update(now, cover, moments)
        if self.shared_colors is not None:
            covers = None if finder is None else finder.colors
            self.shared_colors.update(covers, colors, now)
            for part, rotation in self.parts:
                if rotation is None or rotation.shows(part):
                    part.source.look(now)
                    part.follow()

    def adopt(self, previous: "ThemeFeed") -> None:
        """Keep the notes' colors and each rotation's place over an edit."""
        if self.note_colors is not None and previous.note_colors is not None:
            self.note_colors.adopt(previous.note_colors)
        for rotation, old in zip(self.rotations, previous.rotations):
            if rotation is not None and old is not None:
                rotation.adopt(old)


class ThemeFeeds:
    """Makes one plan's themes and their feeds."""

    def __init__(self, registry: Any, audio: Any, shared_colors: SharedColors) -> None:
        self._registry = registry
        self._audio = audio
        self._shared = shared_colors
        self._note_colors: NoteColors | None = None  # one for all of the plan's layers

    def theme(self, name: str, brightness: float) -> Any:
        """One theme by name; Color 1 to 4 are parts of the display's colors."""
        if name in PART_NAMES:
            return self._shared.theme(name, brightness)
        return get_theme(name, brightness_boost=brightness)

    def feed(
        self,
        definition: Any,
        themes: Sequence[Any | None],
        names: Iterable[str],
        change: str | None = None,
    ) -> ThemeFeed:
        """The feed of the layer that shows ``themes``, called ``names``.

        ``change`` is when its own rotation moves on, if it has one. Raises ValueError when
        what a theme follows can't be read on this launch.
        """
        shared, motion, registry = self._shared, self._shared.motion, self._registry
        shown = set(names)
        needs_song = change in WITH_SONG
        needs_moments = change in WITH_MOMENT
        takes_part = bool(shown & set(PART_NAMES))
        if takes_part:
            shown.update(shared.names)
            needs_song = needs_song or shared.by_song
            needs_moments = needs_moments or shared.by_moment
        # A hidden layer isn't prepared, so it doesn't make the notes be read.
        follows_notes = definition.visible and bool(shown & _NOTE_THEME_NAMES)
        moves = definition.visible and takes_part and motion.wanted
        if (follows_notes or moves and motion.by_notes) and self._note_colors is None:
            self._note_colors = note_colors_for(registry, definition.analyzer, self._audio)
        if moves and motion.by_notes:
            motion.notes = self._note_colors
        if moves or definition.visible and needs_moments:
            motion.listen(registry, definition.analyzer, moments=needs_moments)
        return ThemeFeed(
            themes,
            # The capture's owner, whatever projection this layer reads.
            song_finder=finder_for(registry.resolve(definition.analyzer))
            if needs_song or shown & _ALBUM_THEME_NAMES
            else None,
            note_colors=self._note_colors if follows_notes else None,
            shared_colors=shared if takes_part else None,
            motion=motion if needs_moments else None,
        )


__all__ = ["ThemeFeed", "ThemeFeeds"]
