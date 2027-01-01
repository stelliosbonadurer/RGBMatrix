"""The notes layer type: a grid, bars, and a music staff (ADR-0032)."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

try:
    import numpy as np
except ModuleNotFoundError as exc:
    raise unittest.SkipTest("notes layer tests require NumPy") from exc

ROOT = Path(__file__).resolve().parent.parent
FFT_ROOT = ROOT / "my_programs" / "fft_program"
if str(FFT_ROOT) not in sys.path:
    sys.path.insert(0, str(FFT_ROOT))

# First: it imports the FFT core with a stand-in for sounddevice.
from tests.test_fft_music_automata import (  # noqa: E402
    FPS, SAMPLE_RATE, RecordingCanvas, _Runtime, amplitude, play,
)
from core.layer_plan import LayerSettingsError  # noqa: E402
from core.notes import NOTE_COUNT, NOTE_NAMES, note_columns  # noqa: E402
from core.notes_layer import (  # noqa: E402
    BARS, CLEF_WIDTH, GRID, KEYS, NOTES_LAYER_TYPE, STAFF, _extra_lines, default_notes_settings,
    normalize_notes_settings,
)
from core.output import DIRECT_OUTPUT_PATH, PILLOW_BULK_OUTPUT_PATH  # noqa: E402
from structural_control import StructuralValidationError  # noqa: E402
from themes.notes import NOTE_COLORS  # noqa: E402

C2 = 36  # the lowest key of the staff, as a MIDI number


def notes_layer(layer_id: str = "notes", *, visible: bool = True, **changes) -> dict:
    return {
        "layer_id": layer_id, "layer_type": NOTES_LAYER_TYPE, "analyzer_id": "main-audio",
        "visible": visible, "settings": {**default_notes_settings(), **changes},
    }


def note(name: str) -> int:
    return NOTE_NAMES.index(name)


def tone(midi: float, seconds: float = 0.5) -> np.ndarray:
    time = np.arange(round(SAMPLE_RATE * seconds)) / SAMPLE_RATE
    hertz = 440.0 * 2 ** ((midi - 69) / 12)
    pluck = np.minimum(1.0, time / 0.01)  # without the click of a sudden start
    return pluck * sum(
        0.1 / part * np.sin(2 * np.pi * hertz * part * time + part) for part in range(1, 5))


class _Case(unittest.TestCase):
    def setUp(self) -> None:
        self.runtime = _Runtime()

    def layer(self, below: list | None = None, **changes):
        plan = self.runtime.commit([*(below or []), notes_layer(**changes)])
        return plan, plan.layers[-1].presentation_state

    def frames(self, plan, levels, seconds: float) -> None:
        for _ in range(max(1, round(seconds * FPS))):
            self.runtime.clock.now += 1 / FPS
            plan.layers[-1].prepare(np.array(levels, np.float32))

    def drawn(self, plan) -> dict:
        canvas = RecordingCanvas()
        plan.layers[-1].draw(canvas)
        return {place: color for place, color in canvas.pixels.items() if any(color)}


class SettingsTests(unittest.TestCase):
    def test_the_defaults_are_valid(self) -> None:
        defaults = default_notes_settings()
        self.assertEqual(normalize_notes_settings(defaults, DIRECT_OUTPUT_PATH), defaults)

    def test_a_bad_value_names_its_field(self) -> None:
        for field, value in (
            ("display", "piano"), ("theme", "nothing"), ("fade_seconds", 0), ("gain", True),
            ("gradient", 1), ("note_window", 4096), ("min_freq", 10), ("max_freq", 80.0),
            ("rest_brightness", 0.9),
        ):
            with self.subTest(field=field), self.assertRaises(LayerSettingsError) as caught:
                normalize_notes_settings({**default_notes_settings(), field: value}, DIRECT_OUTPUT_PATH)
            self.assertEqual(caught.exception.field, field)
        with self.assertRaises(LayerSettingsError):
            normalize_notes_settings({}, DIRECT_OUTPUT_PATH)

    def test_only_direct(self) -> None:
        with self.assertRaises(StructuralValidationError):
            _Runtime().document([notes_layer()], backend=PILLOW_BULK_OUTPUT_PATH)


class GridTests(_Case):
    def levels(self, **notes: float) -> list[float]:
        return [amplitude(notes[name]) if name in notes else 0.0 for name in NOTE_NAMES]

    def cell(self, pixels: dict, which: int) -> dict:
        """The pixels of one note's cell: four across, three down."""
        column, row = which % 4, which // 4
        return {(x, y): color for (x, y), color in pixels.items()
                if x // 16 == column and 64 * row // 3 <= y < 64 * (row + 1) // 3}

    def test_a_hit_note_lights_its_own_cell_which_then_fades(self) -> None:
        plan, _state = self.layer(rest_brightness=0.0, fade_seconds=1.0)
        self.frames(plan, self.levels(), 0.2)
        self.assertEqual(self.drawn(plan), {})
        self.frames(plan, self.levels(F=-20), 0.05)
        pixels = self.drawn(plan)
        self.assertEqual(pixels, self.cell(pixels, note("F")))
        self.assertGreater(len(pixels), 200)
        first = max(map(max, pixels.values()))
        self.frames(plan, self.levels(F=-20), 0.5)  # held, which is no new hit
        later = max(map(max, self.drawn(plan).values()))
        self.assertTrue(0 < later < first / 2, (first, later))
        self.frames(plan, self.levels(F=-20), 0.6)
        self.assertEqual(self.drawn(plan), {})

    def test_every_note_has_its_color_and_its_letter(self) -> None:
        plan, _state = self.layer(rest_brightness=0.5)
        self.frames(plan, self.levels(), 0.1)
        pixels = self.drawn(plan)
        for which, color in enumerate(NOTE_COLORS):
            letter = self.cell(pixels, which)
            self.assertTrue(28 <= len(letter) <= 70, (NOTE_NAMES[which], len(letter)))
            self.assertEqual(set(letter.values()), {tuple(channel // 2 for channel in color)})
        sharp = {which for which, name in enumerate(NOTE_NAMES) if len(name) > 1}
        widths = [max(x for x, _y in self.cell(pixels, which)) % 16 for which in range(NOTE_COUNT)]
        self.assertEqual({which for which, width in enumerate(widths) if width > 11}, sharp)

    def test_a_dark_letter_stands_in_a_lit_cell(self) -> None:
        plan, _state = self.layer()
        self.frames(plan, self.levels(), 0.1)
        at_rest = set(self.cell(self.drawn(plan), note("E")))
        self.frames(plan, self.levels(E=-20), 0.05)
        lit = set(self.cell(self.drawn(plan), note("E")))
        self.assertFalse(at_rest & lit)
        self.assertEqual(len(at_rest | lit), 15 * 20)

    def test_it_makes_a_picture_only_when_something_changes(self) -> None:
        plan, state = self.layer()
        self.frames(plan, self.levels(), 0.1)
        self.drawn(plan)
        self.frames(plan, self.levels(), 0.5)
        self.assertFalse(state._changed)
        self.frames(plan, self.levels(A=-20), 0.02)
        self.assertTrue(state._changed)

    def test_sound_lights_the_note_in_any_octave(self) -> None:
        for midi in (45, 57, 69, 81):  # A2 to A5
            plan, state = self.layer()
            play(self.runtime, plan, np.concatenate((np.zeros(SAMPLE_RATE // 4), tone(midi, 0.25))))
            self.assertEqual(int(np.argmax(state.shown.light)), note("A"))

    def test_over_other_layers_only_what_is_lit_is_drawn(self) -> None:
        pictures = []
        for below in (None, [self.runtime.bars]):
            plan, _state = self.layer(below=below)
            self.frames(plan, self.levels(), 0.1)
            self.frames(plan, self.levels(C=-20), 0.05)
            pictures.append(self.drawn(plan))
        self.assertEqual(*pictures)

    def test_an_edit_keeps_what_is_lit_and_sounds(self) -> None:
        plan, state = self.layer()
        self.frames(plan, self.levels(), 0.1)
        self.frames(plan, self.levels(C=-20), 0.05)
        other, new = self.layer(theme="ocean")
        other.adopt_state_from(plan)
        self.assertEqual(new.shown.light, state.shown.light)
        self.frames(other, self.levels(C=-20), 0.05)
        self.assertLess(new.shown.light[0], state.shown.light[0])  # not hit again
        staff, notes = self.layer(display=STAFF)
        staff.adopt_state_from(plan)  # another display: nothing to take over but the hearing
        self.assertEqual(len(notes.shown.notes), 0)


class StaffTests(_Case):
    def keys(self, **keys: float) -> np.ndarray:
        levels = np.zeros(KEYS, np.float32)
        for name, decibels in keys.items():
            levels[note(name[:-1].replace("s", "#")) + 12 * (int(name[-1]) - 2)] = amplitude(decibels)
        return levels

    def rows(self, **keys: float) -> set[int]:
        """The rows of the notes' heads, as they stand at the right edge."""
        plan, state = self.layer(display=STAFF, rest_brightness=0.0)
        self.frames(plan, self.keys(), 0.1)
        self.frames(plan, self.keys(**keys), 0.02)
        pixels = self.drawn(plan)
        self.assertTrue(pixels)
        return {y for x, y in pixels if all((x + dx, y) in pixels for dx in range(4)) and x == 60}

    def test_notes_sit_where_they_are_written(self) -> None:
        # The lines of the treble staff are E G B D F from the bottom, of the bass staff G B D F A.
        for name, row in (("E4", 29), ("G4", 25), ("B4", 21), ("D5", 17), ("F5", 13),
                          ("G2", 53), ("B2", 49), ("D3", 45), ("F3", 41), ("A3", 37), ("C4", 33)):
            with self.subTest(name):
                self.assertEqual(self.rows(**{name: -20}), {row})
        self.assertEqual(self.rows(Fs4=-20), self.rows(F4=-20))

    def test_a_sharp_has_its_sign_and_middle_c_its_line(self) -> None:
        plan, state = self.layer(display=STAFF, rest_brightness=0.0)
        columns = {}
        for name in ("F4", "Fs4"):
            plan, state = self.layer(display=STAFF, rest_brightness=0.0)
            self.frames(plan, self.keys(), 0.1)
            self.frames(plan, self.keys(**{name: -20}), 0.02)
            columns[name] = min(x for x, _y in self.drawn(plan))
        self.assertEqual(columns, {"F4": 60, "Fs4": 56})
        for key, rows in ((24, (33,)), (25, (33,)), (26, ()), (0, (61, 57)), (4, (57,)), (5, ()),
                          (44, ()), (45, (9,)), (48, (9, 5))):
            self.assertEqual(_extra_lines(key), tuple(sorted(rows, reverse=True)), key)

    def test_notes_move_left_at_the_set_speed_and_end_at_the_clefs(self) -> None:
        plan, state = self.layer(display=STAFF, rest_brightness=0.0, scroll_speed=20.0)
        self.frames(plan, self.keys(), 0.1)
        self.frames(plan, self.keys(B4=-20), 0.02)
        self.assertEqual(min(x for x, _y in self.drawn(plan)), 60)
        self.frames(plan, self.keys(B4=-20), 1.0)
        self.assertAlmostEqual(min(x for x, _y in self.drawn(plan)), 40, delta=1)
        self.frames(plan, self.keys(B4=-20), 1.4)
        self.assertGreaterEqual(min(x for x, _y in self.drawn(plan)), CLEF_WIDTH)
        self.frames(plan, self.keys(B4=-20), 1.0)
        self.assertEqual((self.drawn(plan), len(state.shown.notes)), ({}, 0))

    def test_overtones_are_left_out_unless_they_come_later(self) -> None:
        loud = self.keys(A2=-25, A3=-20, E4=-22, A4=-26)
        plan, state = self.layer(display=STAFF)
        self.frames(plan, self.keys(), 0.1)
        self.frames(plan, loud, 0.3)
        self.assertEqual([key for _born, key, _color in state.shown.notes], [9])
        self.frames(plan, np.maximum(loud, self.keys(A4=-16)), 0.1)  # played on top of it
        self.assertEqual([key for _born, key, _color in state.shown.notes], [9, 33])

    def test_a_chord_stands_in_one_place(self) -> None:
        plan, state = self.layer(display=STAFF)
        self.frames(plan, self.keys(), 0.1)
        self.frames(plan, self.keys(C4=-20), 1 / FPS)
        self.frames(plan, self.keys(C4=-20, E4=-20, G4=-20), 2 / FPS)
        self.assertEqual([key for _born, key, _color in state.shown.notes], [24, 28, 31])
        self.assertEqual(len({born for born, _key, _color in state.shown.notes}), 1)

    def test_a_tune_comes_in_with_its_octaves(self) -> None:
        # A new note is heard a little wrong until it fills the window, so some are too many.
        tune = (41, 50, 60, 66, 76, 84, 72, 64, 57, 69, 45, 62)
        plan, state = self.layer(display=STAFF)
        play(self.runtime, plan, np.concatenate((
            np.zeros(SAMPLE_RATE // 4), *(tone(midi, 0.25) for midi in tune))))
        start = self.runtime.clock.now - 0.25 * len(tune)
        heard = {(key + C2, int((born - start) / 0.25)) for born, key, _color in state.shown.notes}
        self.assertGreaterEqual(len(heard & {(midi, place) for place, midi in enumerate(tune)}), 10)
        self.assertLessEqual(len(state.shown.notes), len(tune) + 3)

    def test_an_edit_keeps_the_notes(self) -> None:
        plan, state = self.layer(display=STAFF)
        self.frames(plan, self.keys(), 0.1)
        self.frames(plan, self.keys(C4=-20), 0.02)
        other, new = self.layer(display=STAFF, scroll_speed=30.0)
        other.adopt_state_from(plan)
        self.assertEqual(new.shown.notes, state.shown.notes)


class BarsTests(_Case):
    def test_the_bars_are_those_of_a_bars_layer(self) -> None:
        plan, _state = self.layer(display=BARS, overflow=False)
        play(self.runtime, plan, tone(55))  # a G
        lit, which = note_columns(64)
        bars = plan.layers[0].smoothed_bars()
        self.assertEqual(int(which[np.argmax(bars[lit])]), note("G"))
        self.assertEqual(float(np.delete(bars, lit).max()), 0.0)
        pixels = self.drawn(plan)
        self.assertTrue(any(color == NOTE_COLORS[note("G")] for color in pixels.values()))

    def test_a_display_change_makes_the_other_reading(self) -> None:
        for display, count in ((GRID, NOTE_COUNT), (STAFF, KEYS), (BARS, 64)):
            plan, _state = self.layer(display=display)
            play(self.runtime, plan, tone(60, 0.1))
            levels = plan.layers[0].analyzer.get_fft_magnitudes()
            self.assertEqual(len(levels), count)
            plan.layers[0].analyzer.release_fft_magnitudes()

    def test_a_part_of_the_sound_works_with_every_display(self) -> None:
        for display in (GRID, STAFF, BARS):
            plan, _state = self.layer(display=display, sound_part="held")
            play(self.runtime, plan, tone(60, 0.1))


if __name__ == "__main__":
    unittest.main()
