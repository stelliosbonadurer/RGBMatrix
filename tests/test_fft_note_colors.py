"""Color from the notes: the hues, the themes, and who reads the notes (ADR-0014)."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

try:
    import numpy as np
except ModuleNotFoundError as exc:
    raise unittest.SkipTest("note color tests require NumPy") from exc

ROOT = Path(__file__).resolve().parent.parent
FFT_ROOT = ROOT / "my_programs" / "fft_program"
if str(FFT_ROOT) not in sys.path:
    sys.path.insert(0, str(FFT_ROOT))

# First: it imports the FFT core with a stand-in for sounddevice.
from tests.test_fft_layer_analysis import _Runtime, _test_input  # noqa: E402
from core.album_palette import to_lab  # noqa: E402
from core.note_colors import NoteColors, blended_hue, shares_of, side_by_side  # noqa: E402
from core.notes import NOTE_NAMES, note_columns  # noqa: E402
from themes import get_theme  # noqa: E402
from themes.notes import CIRCLE_COLORS, NOTE_COLORS  # noqa: E402

RATE = 44_100
CHORDS = {"C": (48, 60, 64, 67), "G": (43, 55, 59, 62), "Am": (45, 57, 60, 64), "F#": (42, 54, 58, 61)}


def levels(*notes: str) -> np.ndarray:
    return np.array([1.0 if name in notes else 0.0 for name in NOTE_NAMES], np.float32)


def color(name: str) -> tuple[int, int, int]:
    return NOTE_COLORS[NOTE_NAMES.index(name)]


def apart(one, other) -> float:
    return float(np.linalg.norm(to_lab(np.array(one)) - to_lab(np.array(other))))


def sound(midis, seconds: float, amplitude: float = 0.05) -> np.ndarray:
    time = np.arange(int(RATE * seconds)) / RATE
    return sum(amplitude / part**1.2 * np.sin(2 * np.pi * 440 * 2 ** ((midi - 69) / 12) * part * time + part)
               for midi in midis for part in range(1, 6)).astype(np.float32)


class View:
    """A notes view that a test sets."""

    def __init__(self) -> None:
        self.levels: np.ndarray | None = None
        self.leases = self.reads = 0

    def get_fft_magnitudes(self):
        self.reads += 1
        self.leases += self.levels is not None
        return self.levels

    def release_fft_magnitudes(self) -> None:
        self.leases -= 1


class HueTests(unittest.TestCase):
    def test_each_note_has_its_own_color_and_a_fifth_is_the_next_one(self) -> None:
        self.assertEqual(len(set(NOTE_COLORS)), 12)
        for name, fifth in (("C", "G"), ("G", "D"), ("A", "E"), ("F", "C")):
            place = CIRCLE_COLORS.index(color(name))
            self.assertEqual(CIRCLE_COLORS[(place + 1) % 12], color(fifth))
        for index, one in enumerate(CIRCLE_COLORS):
            self.assertGreater(apart(one, CIRCLE_COLORS[(index + 1) % 12]), 0.1)

    def test_the_strongest_note_decides_and_ties_blend(self) -> None:
        for name in NOTE_NAMES:
            sounding = levels(name) + 0.6 * levels("C", "E", "G") * (1 - levels(name))
            self.assertLess(apart(blended_hue(shares_of(sounding)), color(name)), 0.06, name)
        between = blended_hue(shares_of(levels("C", "G")))
        np.testing.assert_allclose(between, np.mean((color("C"), color("G")), axis=0), atol=1e-6)

    def test_no_clear_note_has_no_hue_and_silence_no_shares(self) -> None:
        self.assertIsNone(blended_hue(shares_of(np.ones(12, np.float32))))
        self.assertIsNone(blended_hue(shares_of(levels("C", "F#"))))
        self.assertIsNone(shares_of(np.zeros(12, np.float32)))

    def test_side_by_side_gives_each_note_its_share_of_the_columns(self) -> None:
        columns = side_by_side(np.array([0.5, 0.25, 0, 0, 0.25] + [0] * 7))
        self.assertEqual(columns.shape, (64, 3))
        for column, place in ((0, 0), (28, 0), (40, 1), (56, 4), (63, 4)):
            np.testing.assert_allclose(columns[column], CIRCLE_COLORS[place], atol=1e-6)
        self.assertTrue((columns > -1e-6).all() and (columns < 255.001).all())
        # A note that fades out takes its color with it, without a jump.
        gone = side_by_side(np.array([0.5, 0.5] + [0.0] * 10))
        faint = side_by_side(np.array([0.5, 0.499, 0.001] + [0.0] * 9))
        self.assertLess(np.abs(gone - faint).max(), 5)


class FollowingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.view = View()
        self.colors = NoteColors(self.view)
        self.theme = get_theme("notes")

    def run_for(self, seconds: float, now: float) -> float:
        for _ in range(round(seconds * 120)):
            now += 1 / 120
            self.theme.update(self.colors.update(now), now)
        return now

    def test_it_is_ocean_until_a_note_then_fades_between_them(self) -> None:
        ocean = get_theme("ocean").get_color(1.0)
        now = self.run_for(0.2, 0.0)
        self.assertEqual(self.theme.get_color(1.0), ocean)
        self.view.levels = levels("C")
        now = self.run_for(0.1, now)
        self.assertEqual(self.theme.get_color(1.0), color("C"))
        self.view.levels = levels("A")
        now = self.run_for(0.1, now)
        self.assertNotIn(self.theme.get_color(1.0), (color("C"), color("A")))
        now = self.run_for(1.5, now)
        self.assertLess(apart(self.theme.get_color(1.0), color("A")), 0.02)
        self.assertLess(sum(self.theme.get_color(0.0)), sum(self.theme.get_color(1.0)) / 2)
        self.assertEqual(self.view.leases, 0)

    def test_silence_and_noise_keep_the_last_color(self) -> None:
        self.view.levels = levels("D")
        now = self.run_for(0.2, 0.0)
        for quiet in (np.zeros(12, np.float32), np.ones(12, np.float32), None):
            self.view.levels = quiet
            now = self.run_for(0.5, now)
            self.assertEqual(self.theme.get_color(1.0), color("D"))

    def test_the_notes_are_read_30_times_a_second_at_most(self) -> None:
        self.view.levels = levels("D")
        self.run_for(1.0, 0.0)
        self.assertLessEqual(self.view.reads, 31)

    def test_brightness_scales_and_overflow_goes_toward_white(self) -> None:
        self.view.levels = levels("C")
        dim = get_theme("notes", brightness_boost=0.5)
        dim.update(self.colors.update(1.0), 1.0)
        self.assertEqual(dim.get_color(1.0), (127, 0, 0))
        self.theme.update(self.colors.update(1.01), 1.01)
        steps = [self.theme.get_overflow_color(layer, 1.0)[1] for layer in range(4)]
        self.assertTrue(0 == steps[0] < steps[1] < steps[2] == steps[3])


class NotesEachThemeTests(unittest.TestCase):
    def test_every_bar_of_a_notes_layer_has_its_notes_color(self) -> None:
        theme = get_theme("notes_each")
        for column, note in zip(*(part.tolist() for part in note_columns(64))):
            self.assertEqual(theme.get_color(0.5, column / 64), NOTE_COLORS[note], (column, note))


class LayerTests(unittest.TestCase):
    def setUp(self) -> None:
        with _test_input():
            self.runtime = _Runtime()
        self.owner = self.runtime.processor
        self.blocks = 0

    def layer(self, layer_id: str, visible: bool = True, **settings):
        bars = self.runtime.bars
        return {**bars, "layer_id": layer_id, "visible": visible, "settings": {**bars["settings"], **settings}}

    def projections(self) -> int:
        return sum(not record.idle for record in self.owner._projection_records.values())

    def play(self, plan, samples: np.ndarray, clock: list[float]) -> None:
        for layer in plan.layers:
            layer.presentation_state.clock = lambda: clock[0]
        size = self.owner.audio_settings.callback_size
        for start in range(0, len(samples) - size, size):
            self.owner._audio_callback(samples[start:start + size].reshape(-1, 1), size, None, None)
            self.owner._process_latest_samples_once()
            clock[0] += size / RATE
            plan.prepare_frame()

    def test_a_layer_takes_the_chords_color_and_an_edit_keeps_it(self) -> None:
        clock = [0.0]
        plan = self.runtime.commit([self.layer("a", theme="notes")])
        shown = {}
        for name, midis in CHORDS.items():
            self.play(plan, sound(midis, 1.2), clock)
            shown[name] = plan.layers[0].presentation_state.visualizer.theme.get_color(1.0)
            self.assertLess(apart(shown[name], color(name.rstrip("m"))), 0.3, (name, shown[name]))
        self.assertLess(apart(shown["C"], shown["G"]), apart(shown["C"], shown["F#"]))

        edited = self.runtime.commit([self.layer("a", theme="notes", gain=2.0)])
        edited.adopt_state_from(plan)
        self.play(edited, np.zeros(2048, np.float32), clock)
        after = edited.layers[0].presentation_state.visualizer.theme.get_color(1.0)
        self.assertLess(apart(after, shown["F#"]), 0.05)

    def test_particles_can_follow_the_notes_by_themselves(self) -> None:
        plan = self.runtime.commit([self.layer(
            "a", theme="ocean", particles_enabled=True, particle_count=8, particle_color="theme", particle_theme="notes")])
        self.play(plan, sound((57,), 0.6), [0.0])
        state = plan.layers[0].presentation_state
        self.assertLess(apart(state.particle_theme.get_color(1.0), color("A")), 0.05)
        self.assertEqual(state.visualizer.theme.name, "ocean")

    def test_layers_share_one_reading_and_only_visible_ones_ask_for_it(self) -> None:
        self.runtime.commit([self.layer("a"), self.layer("b")])
        plain = self.projections()
        self.runtime.commit([self.layer("a", theme="notes"), self.layer("b", theme="notes_chord")])
        self.assertEqual(self.projections(), plain + 1)
        self.runtime.commit([self.layer("a"), self.layer("b", visible=False, theme="notes")])
        self.assertEqual(self.projections(), plain)
        self.runtime.commit([self.layer("a", theme="notes_each")])  # needs no sound
        self.assertEqual(self.projections(), plain)


if __name__ == "__main__":
    unittest.main()
