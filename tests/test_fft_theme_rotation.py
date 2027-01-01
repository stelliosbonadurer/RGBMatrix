"""A layer's theme rotation: when it changes, how it fades, and what an edit keeps."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

try:
    import numpy as np
except ModuleNotFoundError as exc:
    raise unittest.SkipTest("theme rotation tests require NumPy") from exc

ROOT = Path(__file__).resolve().parent.parent
FFT_ROOT = ROOT / "my_programs" / "fft_program"
if str(FFT_ROOT) not in sys.path:
    sys.path.insert(0, str(FFT_ROOT))

# First: it imports the FFT core with a stand-in for sounddevice.
from tests.test_fft_layer_analysis import _Runtime  # noqa: E402
from core.layer_plan import LayerSettingsError, normalize_current_bars_settings  # noqa: E402
from core.song_finder import Cover  # noqa: E402
from structural_control import launch_theme_fallbacks  # noqa: E402
from themes import get_theme, list_themes  # noqa: E402
from themes.rotation import RotatingTheme, Rotation  # noqa: E402


def rotating(names, change="time", seconds=10.0, fade=2.0) -> RotatingTheme:
    return RotatingTheme([get_theme(name) for name in names], Rotation(names, change, seconds), fade)


def song(title: str, key: str = "1") -> Cover:
    return Cover(key, title, "Artist", None)


def colors(theme) -> list:
    """What a layer reads from a theme: bars, overflow, and every peak mode."""
    return [
        color
        for row in (0.0, 0.3, 1.0) for column in (0.0, 0.6)
        for color in (
            theme.get_color(row, column),
            *(theme.get_overflow_color(layer, row, column, 5, 1.2) for layer in range(4)),
            *(theme.get_peak_color(mode, theme.get_color(row, column), column)
              for mode in ("white", "bar", "contrast", "peak")),
        )
    ]


class WhenTests(unittest.TestCase):
    def test_a_time_moves_through_the_list_and_starts_again(self) -> None:
        rotation = Rotation(("a", "b", "c"), "time", 10.0)
        seen = [rotation.update(100.0 + second) for second in range(0, 41, 5)]
        self.assertEqual(seen, [0, 0, 1, 1, 2, 2, 0, 0, 1])
        # A layer not drawn for minutes moves one on, not through all it missed.
        self.assertEqual([rotation.update(500.0), rotation.update(501.0)], [2, 2])

    def test_a_new_song_counts_but_not_the_first_the_same_or_silence(self) -> None:
        rotation = Rotation(("a", "b", "c"), "song", 5.0)
        self.assertEqual(rotation.update(0.0, None), 0)
        self.assertEqual(rotation.update(1.0, song("One")), 0)
        self.assertEqual(rotation.update(999.0, None), 0)  # no time counts here
        self.assertEqual(rotation.update(1000.0, song("One", "2")), 0)  # another key, one song
        self.assertEqual(rotation.update(1001.0, None), 0)
        self.assertEqual(rotation.update(1002.0, song("Two")), 1)
        self.assertEqual(rotation.update(1003.0, song("Two")), 1)

    def test_time_alone_ignores_songs_and_both_restart_the_time(self) -> None:
        for change, expected in (("time", [0, 0, 1, 1]), ("time_or_song", [0, 1, 1, 2])):
            rotation = Rotation(("a", "b", "c"), change, 10.0)
            rotation.update(0.0, song("One"))
            self.assertEqual([rotation.update(1.0, song("One")), rotation.update(8.0, song("Two")),
                              rotation.update(12.0), rotation.update(18.0)], expected)


class FadeTests(unittest.TestCase):
    def test_between_changes_it_is_exactly_the_shown_theme(self) -> None:
        theme = rotating(("fire", "rainbow") if "fire" in list_themes() else ("warm", "rainbow"))
        theme.update(0.0)
        self.assertEqual(colors(theme), colors(theme.themes[0]))
        self.assertEqual(theme.gradient_axis, theme.themes[0].gradient_axis)
        for now in (10.0, 11.0, 12.0):
            theme.update(now)
        self.assertEqual(colors(theme), colors(theme.themes[1]))
        self.assertEqual(theme.gradient_axis, theme.themes[1].gradient_axis)

    def test_themes_that_run_the_same_way_blend(self) -> None:
        theme = rotating(("ocean", "warm"))
        for now in (0.0, 10.0, 11.0):
            theme.update(now)
        self.assertEqual(theme.gradient_axis, "height")
        old, new = theme.themes
        for layer in range(4):
            middle = np.mean((old.get_overflow_color(layer, 0.7), new.get_overflow_color(layer, 0.7)), axis=0)
            np.testing.assert_allclose(theme.get_overflow_color(layer, 0.7), middle, atol=1)

    def test_others_dip_through_dark_each_along_its_own_way(self) -> None:
        theme = rotating(("ocean", "rainbow"))
        old, new = theme.themes
        theme.update(0.0)
        levels = []
        for step in range(0, 9):
            theme.update(10.0 + step / 4)
            lit = old if step < 4 else new
            self.assertEqual(theme.gradient_axis, lit.gradient_axis)
            levels.append(sum(theme.get_color(0.8, 0.3)) / sum(lit.get_color(0.8, 0.3)))
        np.testing.assert_allclose(levels, [1, .75, .5, .25, 0, .25, .5, .75, 1], atol=0.03)

    def test_contrasting_peaks_do_not_flash_white_in_the_dip(self) -> None:
        theme = rotating(("ocean", "rainbow"))
        for now in (0.0, 10.0, 11.0):
            theme.update(now)
        self.assertEqual(theme.get_peak_color("contrast", theme.get_color(0.5)), (0, 0, 0))

    def test_no_fade_cuts_and_a_change_during_a_fade_waits(self) -> None:
        cut = rotating(("ocean", "rainbow"), fade=0.0)
        cut.update(0.0)
        cut.update(10.0)
        self.assertEqual(colors(cut), colors(cut.themes[1]))

        theme = rotating(("ocean", "warm", "forest"), change="song")
        theme.update(0.0, song("One"))
        theme.update(5.0, song("Two"))
        theme.update(6.0, song("Three"))
        self.assertIs(theme._to, theme.themes[1])
        theme.update(7.0, song("Three"))
        theme.update(7.01, song("Three"))
        self.assertIs(theme._to, theme.themes[2])

    def test_every_pair_fades_without_a_jump(self) -> None:
        names = [name for name in list_themes() if not name.startswith("dynamic")]
        for old, new in zip(names, names[1:] + names[:1]):
            with self.subTest(old=old, new=new):
                theme = rotating((old, new), fade=1.0)
                theme.update(0.0)
                last = np.array(theme.get_color(0.7, 0.4))
                for frame in range(0, 130):
                    theme.update(10.0 + frame / 120)
                    color = np.array(theme.get_color(0.7, 0.4))
                    self.assertLess(np.abs(color - last).max(), 8)
                    last = color


class LayerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.runtime = _Runtime()

    def bars(self, **settings) -> dict:
        bars = dict(self.runtime.bars)
        bars["settings"] = {**bars["settings"], "rotation_enabled": True, **settings}
        return bars

    def commit(self, **settings):
        plan = self.runtime.commit([self.bars(**settings)])
        self.runtime.feed(np.zeros(512))
        plan.prepare_frame()
        return plan, plan.layers[0].presentation_state

    def test_the_theme_leads_and_its_own_name_in_the_list_is_not_repeated(self) -> None:
        _plan, state = self.commit(theme="warm", rotation_themes=["ocean", "warm", "forest"])
        self.assertEqual(state.rotation.rotation.names, ("warm", "ocean", "forest"))
        for settings in ({"rotation_themes": []}, {"rotation_themes": ["warm"]},
                         {"rotation_themes": ["ocean"], "rotation_enabled": False}):
            with self.subTest(settings=settings):
                _plan, state = self.commit(theme="warm", **settings)
                self.assertIsNone(state.rotation)
                self.assertEqual(state.visualizer.theme.name, "warm")

    def test_an_edit_keeps_the_place_and_a_fade_but_a_new_theme_shows_at_once(self) -> None:
        many = {"theme": "warm", "rotation_themes": ["ocean", "forest", "autumn"]}
        def edit(previous, **settings):
            plan = self.runtime.commit([self.bars(**settings)])
            plan.adopt_state_from(previous)
            return plan, plan.layers[0].presentation_state

        plan, state = self.commit(**many)
        rotation = state.rotation
        now = rotation.rotation._since
        rotation.update(now + 60.0)
        rotation.update(now + 60.5)
        self.assertEqual(rotation._to.name, "ocean")
        plan, state = edit(plan, **many, gain=2.0)
        self.assertEqual((state.rotation._from.name, state.rotation._to.name), ("warm", "ocean"))
        self.assertEqual(state.rotation._started, now + 60.0)
        # Its place is kept by name, wherever the theme now is in the list.
        plan, state = edit(plan, **{**many, "rotation_themes": ["forest", "ocean"]})
        self.assertEqual(state.rotation._to.name, "ocean")
        self.assertEqual(state.rotation.rotation.index, 2)
        plan, state = edit(plan, **{**many, "theme": "rainbow"})
        self.assertEqual(state.rotation._to.name, "rainbow")
        self.assertIsNone(state.rotation._from)

    def test_song_and_note_themes_in_the_list_get_their_colors(self) -> None:
        self.commit(rotation_themes=["warm"])
        self.assertIsNone(self.runtime.processor.song_finder)  # nothing here needs songs
        _plan, state = self.commit(rotation_themes=["album", "notes"])
        self.assertEqual([t.name for t in state.feed.album_themes], ["album"])
        self.assertEqual([t.name for t in state.feed.note_themes], ["notes"])
        self.assertIsNotNone(state.feed.note_colors)
        self.assertIsNotNone(state.feed.song_finder)

    def test_a_rotation_by_song_asks_for_songs(self) -> None:
        plan, state = self.commit(rotation_themes=["warm"], rotation_change="song", rotation_fade_seconds=0.0)
        finder = self.runtime.processor.song_finder
        finder._thread = object()  # no thread in this test
        for title, shown in (("One", "ocean"), ("Two", "warm")):
            finder._show(song(title, title))
            self.runtime.feed(np.zeros(512))
            plan.prepare_frame()
            self.assertEqual(state.rotation._to.name, shown)
        self.assertGreater(finder._wanted_at, 0)

    def test_dynamic_themes_in_the_list_take_the_layers_speed(self) -> None:
        _plan, state = self.commit(rotation_themes=["dynamic"], dynamic_cycle_speed=0.5, dynamic_frozen=True)
        dynamic = state.rotation.themes[1]
        self.assertEqual((dynamic.cycle_speed, dynamic.frozen), (0.5, True))

    def test_bad_settings_name_their_field(self) -> None:
        good = self.bars()["settings"]
        for name, value in (
            ("rotation_themes", "ocean"), ("rotation_themes", ["nope"]), ("rotation_themes", [1]),
            ("rotation_themes", ["warm", "warm"]), ("rotation_themes", list_themes()[:9]),
            ("rotation_change", "beat"), ("rotation_change", []), ("rotation_seconds", 4.0),
            ("rotation_fade_seconds", 11.0), ("rotation_enabled", 1),
        ):
            with self.subTest(name=name, value=value), self.assertRaises(LayerSettingsError) as caught:
                normalize_current_bars_settings({**good, name: value}, "direct")
            self.assertEqual(caught.exception.field, name)

    def test_a_missing_custom_theme_leaves_the_rotation_at_launch(self) -> None:
        layer = self.bars(theme="my_gone", rotation_themes=["warm", "my_lost", "nope"])
        fixed, notes = launch_theme_fallbacks({"output_backend": "direct", "layers": [layer]})
        settings = fixed["layers"][0]["settings"]
        # An unknown name that isn't a custom theme's is left for the validator.
        self.assertEqual((settings["theme"], settings["rotation_themes"]), ("ocean", ["warm", "nope"]))
        self.assertEqual([(n["path"].rsplit(".", 1)[1], n["theme"]) for n in notes],
                         [("theme", "my_gone"), ("rotation_themes", "my_lost")])
        self.assertEqual(layer["settings"]["rotation_themes"], ["warm", "my_lost", "nope"])


if __name__ == "__main__":
    unittest.main()
