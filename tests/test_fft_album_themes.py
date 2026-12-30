"""Album themes: the colors picked from a cover, the live fade, and who asks for songs."""

from __future__ import annotations

import colorsys
from pathlib import Path
import sys
import unittest

try:
    import numpy as np
except ModuleNotFoundError as exc:
    raise unittest.SkipTest("album theme tests require NumPy") from exc

ROOT = Path(__file__).resolve().parent.parent
FFT_ROOT = ROOT / "my_programs" / "fft_program"
if str(FFT_ROOT) not in sys.path:
    sys.path.insert(0, str(FFT_ROOT))

# First: it imports the FFT core with a stand-in for sounddevice.
from tests.test_fft_music_automata import RecordingCanvas, _Runtime  # noqa: E402
from core.album_palette import album_themes, chroma, to_lab, to_rgb  # noqa: E402
from core.song_finder import FOUND, Cover, SongFinder  # noqa: E402
from themes import get_theme  # noqa: E402
from themes.album import ALBUM_THEMES, FADE_SECONDS  # noqa: E402

NAMES = tuple(theme.name for theme in ALBUM_THEMES)
RED, BLUE, GREEN = (210, 30, 30), (30, 50, 200), (30, 170, 60)


def cover(*parts: tuple[tuple[int, int, int], float]) -> bytes:
    """Horizontal bands: (color, share of the cover)."""
    pixels = np.zeros((64, 64, 3), np.uint8)
    row = 0.0
    for color, share in parts:
        pixels[round(row):round(row + share * 64)] = color
        row += share * 64
    return pixels.tobytes()


def hue(color) -> float:
    return colorsys.rgb_to_hsv(*(channel / 255 for channel in color))[0]


def near(color, other) -> bool:
    apart = abs(hue(color) - hue(other))
    return min(apart, 1 - apart) < 0.08


class PaletteTests(unittest.TestCase):
    def test_oklab_round_trips_and_stays_displayable(self) -> None:
        for color in (RED, BLUE, GREEN, (0, 0, 0), (255, 255, 255), (12, 200, 7)):
            self.assertEqual(to_rgb(to_lab(np.array(color))), color)
        self.assertTrue(all(0 <= part <= 255 for part in to_rgb(np.array((0.6, 0.5, -0.4)))))

    def test_album_follows_the_main_color(self) -> None:
        colors = album_themes(cover((BLUE, 0.7), (RED, 0.25), (GREEN, 0.05)))["album"]
        hues = [color for _position, color in colors.stops]
        self.assertGreaterEqual(sum(near(color, BLUE) for color in hues), 3)
        self.assertFalse(any(near(color, GREEN) for color in hues))  # too small a part

    def test_vivid_finds_a_small_bright_color(self) -> None:
        colors = album_themes(cover(((120, 118, 116), 0.95), (RED, 0.05)))["album_vivid"]
        self.assertTrue(all(near(color, RED) for _position, color in colors.stops))

    def test_contrast_ends_on_two_different_colors(self) -> None:
        stops = album_themes(cover((BLUE, 0.5), ((40, 60, 170), 0.3), (RED, 0.2)))[
            "album_contrast"].stops
        ends = {("red" if near(color, RED) else "blue" if near(color, BLUE) else color)
                for color in (stops[0][1], stops[-1][1])}
        self.assertEqual(ends, {"red", "blue"})

    def test_skyline_goes_through_the_main_colors(self) -> None:
        stops = album_themes(cover((BLUE, 0.4), (RED, 0.3), (GREEN, 0.3)))["album_skyline"].stops
        for color in (BLUE, RED, GREEN):
            self.assertTrue(any(near(stop, color) for _position, stop in stops), color)
        theme = get_theme("album_skyline")
        theme.update(album_themes(cover((BLUE, 0.5), (RED, 0.5))), 0.0)
        self.assertEqual(theme.get_color(0.1, 0.3), theme.get_color(0.9, 0.3))
        self.assertNotEqual(theme.get_color(0.5, 0.0), theme.get_color(0.5, 1.0))
        self.assertEqual(theme.gradient_axis, "column")

    def test_a_cover_without_color_gives_grays(self) -> None:
        for parts in ([((0, 2, 9), 0.9), ((200, 200, 200), 0.1)],
                      [((0, 0, 0), 1.0)], [((255, 255, 255), 1.0)],
                      [((20, 20, 24), 0.5), ((90, 90, 90), 0.5)]):
            for name, colors in album_themes(cover(*parts)).items():
                with self.subTest(parts=parts, name=name):
                    for _position, color in colors.stops:
                        self.assertLess(chroma(to_lab(np.array(color))), 0.04)

    def test_any_cover_gives_usable_stops(self) -> None:
        random = np.random.default_rng(1)
        covers = [random.integers(0, 256, (64, 64, 3), np.uint8).tobytes() for _ in range(5)]
        covers += [cover((tuple(int(c) for c in random.integers(0, 256, 3)), 0.6),
                         (tuple(int(c) for c in random.integers(0, 256, 3)), 0.4))
                   for _ in range(60)]
        for rgb in covers:
            themes = album_themes(rgb)
            self.assertEqual(tuple(themes), NAMES)
            self.assertEqual(themes, album_themes(rgb))  # the same cover, the same colors
            for colors in themes.values():
                self.assertEqual(len(colors.overflow), 2)
                for stops in (colors.stops, *colors.overflow):
                    self.assertEqual((stops[0][0], stops[-1][0]), (0.0, 1.0))
                    for _position, color in stops:
                        self.assertTrue(all(0 <= part <= 255 for part in color))
                        # Never so dark that a bar disappears.
                        self.assertGreater(to_lab(np.array(color))[0], 0.35)


class ThemeTests(unittest.TestCase):
    def test_ocean_until_the_first_song(self) -> None:
        for name in NAMES:
            theme, ocean = get_theme(name, 0.5), get_theme("ocean", 0.5)
            theme.update(None, 0.0)
            for ratio in (0.0, 1.0):  # up the bar, or across for the skyline
                self.assertEqual(theme.get_color(ratio, ratio), ocean.get_color(ratio))
                self.assertEqual(theme.get_overflow_color(2, ratio, ratio),
                                 ocean.get_overflow_color(2, ratio))

    def test_the_first_song_is_immediate_and_the_next_fades(self) -> None:
        red, blue = (album_themes(cover((color, 1.0))) for color in (RED, BLUE))
        theme = get_theme("album")
        theme.update(red, 10.0)
        start = theme.get_color(0.5)
        self.assertTrue(near(start, RED))
        theme.update(red, 11.0)
        self.assertEqual(theme.get_color(0.5), start)
        seen = []
        for step in range(130):
            theme.update(blue, 20.0 + step / 100)
            seen.append(theme.get_color(0.5))
        self.assertEqual(seen[0], start)
        self.assertTrue(near(seen[-1], BLUE))
        self.assertEqual(seen[int(FADE_SECONDS * 100) + 5], seen[-1])
        self.assertLessEqual(len(set(seen)), 21)  # a step every 0.05 s, not every frame
        self.assertGreater(len(set(seen)), 10)
        theme.update(None, 30.0)  # nothing known any more: the colors stay
        self.assertEqual(theme.get_color(0.5), seen[-1])

    def test_brightness_and_odd_ratios(self) -> None:
        white = album_themes(cover(((250, 250, 250), 1.0)))
        full, half = get_theme("album"), get_theme("album", 0.5)
        for theme in (full, half):
            theme.update(white, 0.0)
        self.assertAlmostEqual(half.get_color(1.0)[0], full.get_color(1.0)[0] / 2, delta=1)
        self.assertEqual(full.get_color(float("nan")), full.get_color(0.0))
        self.assertEqual(full.get_color(7.0), full.get_color(1.0))
        self.assertEqual(full.get_overflow_color(9, 1.0), full.get_overflow_color(2, 1.0))


class LayerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.runtime = _Runtime()

    def bars(self, **settings) -> dict:
        bars = dict(self.runtime.bars)
        bars["settings"] = {**bars["settings"], **settings}
        return bars

    def shown(self, plan) -> None:
        self.runtime.feed(np.zeros(512))
        plan.prepare_frame()

    def test_only_a_visible_album_theme_asks_for_songs(self) -> None:
        plan = self.runtime.commit([self.bars(theme="aurora", particle_theme="album")])
        self.shown(plan)
        self.assertIsNone(self.runtime.processor.song_finder)  # particle theme unused

        hidden = {**self.bars(theme="album"), "layer_id": "hidden", "visible": False}
        plan = self.runtime.commit([self.bars(), hidden])
        finder = self.runtime.processor.song_finder
        finder._thread = object()  # no thread in this test
        self.shown(plan)
        self.assertEqual(finder._wanted_at, -np.inf)

        for settings in ({"theme": "album"}, {"particles_enabled": True,
                         "particle_color": "theme", "particle_theme": "album_vivid"}):
            with self.subTest(settings=settings):
                finder._wanted_at = -np.inf
                self.shown(self.runtime.commit([self.bars(**settings)]))
                self.assertGreater(finder._wanted_at, 0)

    def test_the_bars_take_the_covers_colors_without_an_album_art_layer(self) -> None:
        plan = self.runtime.commit([self.bars(theme="album_vivid", gradient=True)])
        finder = self.runtime.processor.song_finder
        finder._thread = object()
        finder._show(Cover("1", "T", "A", cover((RED, 0.5), ((90, 90, 90), 0.5))))
        self.assertEqual(finder.state, FOUND)
        self.shown(plan)
        plan.layers[0].presentation_state.smoothed_bars()[:] = 0.5
        canvas = RecordingCanvas()
        plan.draw_frame(canvas)
        self.assertTrue(canvas.pixels)
        self.assertTrue(all(near(color, RED) for color in canvas.pixels.values()))

    def test_colors_outlive_the_cover(self) -> None:
        finder = SongFinder(self.runtime.processor, helper=object())
        finder._show(Cover("1", "T", "A", cover((RED, 1.0))))
        colors = finder.colors
        finder._show(None)
        self.assertIs(finder.colors, colors)
        finder._show(Cover("2", "T", "A", None))  # a song without a cover
        self.assertIs(finder.colors, colors)


if __name__ == "__main__":
    unittest.main()
