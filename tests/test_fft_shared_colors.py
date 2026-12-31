"""The display's shared colors: how the parts look, and how layers follow them together."""

from __future__ import annotations

import colorsys
from pathlib import Path
import sys
import unittest

try:
    import numpy as np
except ModuleNotFoundError as exc:
    raise unittest.SkipTest("shared color tests require NumPy") from exc

ROOT = Path(__file__).resolve().parent.parent
FFT_ROOT = ROOT / "my_programs" / "fft_program"
if str(FFT_ROOT) not in sys.path:
    sys.path.insert(0, str(FFT_ROOT))

# First: it imports the FFT core with a stand-in for sounddevice.
from tests.test_fft_layer_analysis import _Runtime  # noqa: E402
from core import album_palette  # noqa: E402
from core.layer_plan import LayerSettingsError, normalize_current_bars_settings  # noqa: E402
from core.shared_colors import SharedColors, default_shared_colors  # noqa: E402
from core.song_finder import Cover  # noqa: E402
from structural_control import StructuralValidationError, launch_theme_fallbacks  # noqa: E402
from themes import get_theme, list_themes, oklab  # noqa: E402
from themes.parts import ACCENT, ACCENT2, MAIN, PART_NAMES, SCHEMES, SUPPORT  # noqa: E402

STILL = [name for name in list_themes()
         if name not in PART_NAMES and not name.startswith(("album", "dynamic"))
         and name not in ("notes", "notes_chord")]
NO_MAIN_HUE = {"rainbow", "notes_each", "vu_meter"}


def shared(theme="ocean", scheme="neighbors", **settings) -> SharedColors:
    return SharedColors({**default_shared_colors(), "theme": theme, "scheme": scheme, **settings})


def grid(theme, layer=0) -> np.ndarray:
    """A theme's colors over the panel in OKLab."""
    return album_palette.to_lab(np.array([
        [theme.get_overflow_color(layer, row / 15, column / 15) for column in range(16)]
        for row in range(16)
    ]))


def hue_of(lab) -> float:
    return float(np.degrees(np.arctan2(lab[..., 2].mean(), lab[..., 1].mean())) % 360)


def apart(a: float, b: float) -> float:
    return abs((a - b + 180) % 360 - 180)


class ColorTests(unittest.TestCase):
    def test_oklab_agrees_with_the_numpy_version(self) -> None:
        rng = np.random.default_rng(5)
        for rgb in rng.integers(0, 256, (200, 3)).tolist():
            lab = oklab.to_lab(rgb)
            np.testing.assert_allclose(lab, album_palette.to_lab(np.array(rgb)), atol=1e-6)
            np.testing.assert_allclose(oklab.to_rgb(lab), rgb, atol=1)
            strong = (lab[0], lab[1] * 3, lab[2] * 3)  # past what a screen can show
            ours, theirs = (album_palette.to_lab(np.array(color)) for color in (
                oklab.to_rgb(strong), album_palette.to_rgb(np.array(strong))))
            self.assertLess(np.linalg.norm(ours - theirs), 0.02)

    def test_main_is_exactly_the_theme(self) -> None:
        for name in STILL:
            theme, own = shared(name).theme(MAIN, 0.6), get_theme(name, 0.6)
            self.assertEqual(theme.gradient_axis, own.gradient_axis)
            for layer in range(4):
                np.testing.assert_array_equal(grid(theme, layer), grid(own, layer))

    def test_support_is_darker_than_main_at_every_place(self) -> None:
        for name in STILL:
            main = grid(get_theme(name))
            for scheme in SCHEMES:
                with self.subTest(theme=name, scheme=scheme):
                    support = grid(shared(name, scheme).theme(SUPPORT, 1.0))
                    lit = main[..., 0] > 0.3  # darker than this, neither shows much
                    self.assertLess((support[..., 0] / main[..., 0])[lit].max(), 0.72)
                    self.assertGreater(support[..., 0].min(), 0.1)

    def test_the_accent_stands_out_from_main_and_from_support(self) -> None:
        for name in STILL:
            main = grid(get_theme(name))
            for scheme in SCHEMES[:-1]:  # free is up to the user
                with self.subTest(theme=name, scheme=scheme):
                    colors = shared(name, scheme)
                    accent = grid(colors.theme(ACCENT, 1.0))
                    support = grid(colors.theme(SUPPORT, 1.0))
                    self.assertGreater(accent[..., 0].min(), 0.7)
                    self.assertGreater(np.linalg.norm(accent - support, axis=-1).min(), 0.25)
                    # Over most of the panel; a theme's own bright tip may come close.
                    distance = np.linalg.norm(accent - main, axis=-1)
                    self.assertGreater(np.quantile(distance, 0.2), 0.075)
                    self.assertGreater(np.median(distance), 0.12)

    def test_the_schemes_place_the_accents_hue(self) -> None:
        for name in STILL:
            main = grid(get_theme(name))
            chroma = np.hypot(main[..., 1], main[..., 2])
            agree = np.hypot(main[..., 1].sum(), main[..., 2].sum()) / chroma.sum()
            if agree < 0.7 or chroma.mean() < 0.05:
                continue
            for scheme, low, high in (("family", 0, 25), ("neighbors", 30, 75), ("opposite", 150, 180),
                                      ("triad", 105, 165), ("tetrad", 150, 180), ("free", 15, 75)):
                with self.subTest(theme=name, scheme=scheme):
                    accent = grid(shared(name, scheme).theme(ACCENT, 1.0))
                    self.assertGreaterEqual(apart(hue_of(accent), hue_of(main)), low)
                    self.assertLessEqual(apart(hue_of(accent), hue_of(main)), high)

    def test_a_theme_with_every_hue_has_a_near_white_accent(self) -> None:
        for scheme in SCHEMES:
            accent = grid(shared("rainbow", scheme).theme(ACCENT, 1.0))
            self.assertLess(np.hypot(accent[..., 1], accent[..., 2]).max(), 0.03)

    def test_brightness_dims_every_part(self) -> None:
        for part in PART_NAMES:
            full, dim = (np.array(shared("warm").theme(part, b).get_color(0.8)) for b in (1.0, 0.5))
            np.testing.assert_allclose(dim, full * 0.5, atol=1)


class LayerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.runtime = _Runtime()
        self.colors = default_shared_colors()

    def layer(self, name: str, theme: str, visible=True, **settings) -> dict:
        return {**self.runtime.bars, "layer_id": name, "visible": visible,
                "settings": {**self.runtime.bars["settings"], "theme": theme, **settings}}

    def commit(self, *layers, previous=None, **colors):
        plan = self.runtime.commit(list(layers), colors={**self.colors, **colors})
        if previous is not None:
            plan.adopt_state_from(previous)
        return plan

    def frame(self, plan, now: float | None = None):
        if now is not None:
            self.runtime.clock.now = now
        self.runtime.feed(np.zeros(512))
        plan.prepare_frame()
        return [layer.presentation_state for layer in plan.layers]

    def test_layers_rotate_together_and_a_new_one_joins_where_they_are(self) -> None:
        rotation = {"rotation_enabled": True, "rotation_themes": ["warm", "forest"], "rotation_seconds": 10.0,
                    "rotation_fade_seconds": 2.0}
        trio = [self.layer(part, part) for part in PART_NAMES]
        plan = self.commit(*trio, **rotation)
        self.frame(plan, 100.0)
        states = self.frame(plan, 110.0)
        self.assertEqual({state.rotation.rotation.index for state in states}, {1})
        self.frame(plan, 111.0)
        # In the middle of the fade, an edit keeps it, and a layer that joins shows the new theme.
        plan = self.commit(*trio, self.layer("late", MAIN), previous=plan, **rotation)
        states = self.frame(plan, 111.0)
        self.assertEqual([state.rotation._from is not None for state in states], [True, True, True, True, False])
        self.assertEqual(states[4].visualizer.theme.get_color(0.7), get_theme("warm").get_color(0.7))
        states = self.frame(plan, 113.0)
        warm = shared("warm")
        for state, part in zip(states, (*PART_NAMES, MAIN)):
            self.assertEqual(state.visualizer.theme.get_color(0.7), warm.theme(part, 1.0).get_color(0.7))

    def test_a_layers_own_rotation_does_not_move_the_shared_one(self) -> None:
        rotation = {"rotation_enabled": True, "rotation_themes": ["warm", "forest"]}
        plan = self.commit(self.layer("a", "ocean", **rotation), self.layer("b", MAIN), **rotation)
        self.frame(plan, 0.0)
        plan.layers[0].presentation_state.rotation.rotation.index = 2
        plan = self.commit(self.layer("a", MAIN, **rotation), self.layer("b", MAIN), previous=plan, **rotation)
        states = self.frame(plan, 1.0)
        self.assertEqual([state.rotation.rotation.index for state in states], [0, 0])
        self.assertIs(states[0].rotation.rotation, states[1].rotation.rotation)

    def test_a_part_ignores_the_layers_own_rotation(self) -> None:
        plan = self.commit(self.layer("a", ACCENT, rotation_enabled=True, rotation_themes=["warm"]))
        self.assertIsNone(plan.layers[0].presentation_state.rotation)

    def test_particles_can_have_another_part(self) -> None:
        particles = {"particles_enabled": True, "particle_color": "theme", "particle_theme": ACCENT}
        rotation = {"rotation_enabled": True, "rotation_themes": ["warm"], "rotation_seconds": 5.0,
                    "rotation_fade_seconds": 0.0}
        plan = self.commit(self.layer("a", "forest", **particles), **rotation)
        self.frame(plan, 0.0)
        state, = self.frame(plan, 5.0)
        self.assertEqual(state.visualizer.theme.name, "forest")
        self.assertEqual(state.particle_theme.get_color(0.5), shared("warm").theme(ACCENT, 1.0).get_color(0.5))

    def test_cycling_themes_agree_and_their_parts_follow(self) -> None:
        plan = self.commit(self.layer("a", MAIN), self.layer("b", MAIN), self.layer("c", ACCENT),
                           theme="dynamic", scheme="opposite")
        a, b, c = self.frame(plan, 0.0)
        start = [state.visualizer.theme for state in (a, b)]
        self.assertEqual(start[0].start_hue, start[1].start_hue)
        self.assertEqual(start[0]._start_time, start[1]._start_time)
        source = c.visualizer.theme.source.theme
        source.toggle_frozen()
        for now, turn in ((1.0, 0.0), (2.0, 0.5)):
            source.start_hue = turn
            source._elapsed_offset = 0.0
            self.frame(plan, now)
            hue = hue_of(album_palette.to_lab(np.array(
                [[int(v * 255) for v in colorsys.hsv_to_rgb(turn + 0.075, 1, 1)]])))
            self.assertGreater(apart(hue, hue_of(grid(c.visualizer.theme))), 120)

    def test_a_cover_colors_the_parts_with_its_own_hues(self) -> None:
        plan = self.commit(self.layer("a", MAIN), self.layer("b", SUPPORT), self.layer("c", ACCENT),
                           theme="album", scheme="opposite")
        finder = self.runtime.processor.song_finder
        self.assertIsNotNone(finder)
        finder._thread = object()  # no thread in this test
        cover = np.zeros((64, 64, 3), np.uint8)
        cover[:] = (30, 60, 200)
        cover[50:, 40:] = (230, 60, 40)  # not straight across from blue, which is yellow
        finder._show(Cover("1", "One", "Artist", cover.tobytes()))
        states = self.frame(plan, 0.0)
        main, support, accent = (grid(state.visualizer.theme) for state in states)
        self.assertLess(apart(hue_of(accent), hue_of(album_palette.to_lab(cover[60:61, 60:61]))), 12)
        self.assertLess(support[..., 0].mean(), 0.7 * main[..., 0].mean())

    def test_only_layers_with_a_part_ask_for_songs_and_notes(self) -> None:
        plan = self.commit(self.layer("a", "warm"), theme="album")
        self.assertIsNone(self.runtime.processor.song_finder)
        self.assertIsNone(plan.layers[0].presentation_state.shared_colors)
        plan = self.commit(self.layer("a", SUPPORT), self.layer("b", SUPPORT, visible=False), theme="notes")
        self.assertIsNotNone(plan.layers[0].presentation_state.note_colors)
        self.assertIsNone(plan.layers[1].presentation_state.note_colors)

    def test_still_colors_are_never_worked_out_again(self) -> None:
        plan = self.commit(self.layer("a", SUPPORT))
        state, = self.frame(plan, 0.0)
        theme = state.visualizer.theme
        before = theme._shown, theme.source.support
        for now in range(1, 5):
            self.frame(plan, float(now))
        self.assertIs(theme._shown, before[0])
        self.assertIs(theme.source.support, before[1])


class DocumentTests(unittest.TestCase):
    def setUp(self) -> None:
        self.runtime = _Runtime()

    def test_colors_may_be_left_out_and_then_are_the_defaults(self) -> None:
        self.assertEqual(self.runtime.document([]).colors, default_shared_colors())
        chosen = {**default_shared_colors(), "theme": "warm", "rotation_seconds": 30}
        self.assertEqual(self.runtime.document([], colors=chosen).colors, chosen)

    def test_bad_colors_name_their_path(self) -> None:
        good = default_shared_colors()
        for colors, path in (
            (None, "structure.colors"), ({"theme": "ocean"}, "structure.colors"),
            ({**good, "more": 1}, "structure.colors"),
            ({**good, "theme": "nope"}, "structure.colors.theme"),
            ({**good, "theme": MAIN}, "structure.colors.theme"),
            ({**good, "scheme": "square"}, "structure.colors.scheme"),
            ({**good, "scheme": []}, "structure.colors.scheme"),
            ({**good, "rotation_themes": [ACCENT]}, "structure.colors.rotation_themes"),
            ({**good, "rotation_seconds": 1}, "structure.colors.rotation_seconds"),
            ({**good, "rotation_enabled": 1}, "structure.colors.rotation_enabled"),
        ):
            with self.subTest(path=path, colors=colors), self.assertRaises(StructuralValidationError) as caught:
                self.runtime.document([], colors=colors)
            self.assertEqual((caught.exception.code, caught.exception.path), ("invalid_value", path))

    def test_a_layers_rotation_cannot_list_a_part(self) -> None:
        settings = {**self.runtime.bars["settings"], "rotation_themes": ["warm", SUPPORT]}
        with self.assertRaises(LayerSettingsError) as caught:
            normalize_current_bars_settings(settings, "direct")
        self.assertEqual(caught.exception.field, "rotation_themes")

    def test_a_missing_custom_theme_falls_back_at_launch(self) -> None:
        colors = {**default_shared_colors(), "theme": "my_gone", "rotation_themes": ["my_lost", "warm"]}
        fixed, notes = launch_theme_fallbacks({"output_backend": "direct", "layers": [], "colors": colors})
        self.assertEqual((fixed["colors"]["theme"], fixed["colors"]["rotation_themes"]), ("ocean", ["warm"]))
        self.assertEqual([(note["path"], note["theme"]) for note in notes], [
            ("structure.colors.theme", "my_gone"), ("structure.colors.rotation_themes", "my_lost")])
        self.assertEqual(colors["theme"], "my_gone")


if __name__ == "__main__":
    unittest.main()
