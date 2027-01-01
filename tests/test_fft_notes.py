"""The 12 notes and the keys in a spectrum (ADR-0013, ADR-0032)."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

try:
    import numpy as np
except ModuleNotFoundError as exc:
    raise unittest.SkipTest("notes tests require NumPy") from exc

ROOT = Path(__file__).resolve().parent.parent
FFT_ROOT = ROOT / "my_programs" / "fft_program"
if str(FFT_ROOT) not in sys.path:
    sys.path.insert(0, str(FFT_ROOT))

# First: it imports the FFT core with a stand-in for sounddevice.
from tests.test_fft_layer_analysis import choice, processor  # noqa: E402
from config.settings import AudioSettings  # noqa: E402
from core.analysis_plan import (  # noqa: E402
    AnalysisPlanValidationError, StandardAnalysisCandidate, compile_standard_analysis_plan,
    spectrum_scale,
)
from core.audio import AudioProcessor  # noqa: E402
from core.layer_analysis import LayerAnalysis, layer_analysis  # noqa: E402
from core.notes import KeyMap, NOTE_NAMES, NoteMap, note_columns  # noqa: E402

RATE = 44_100
FFT = 8192


def hertz(midi: float) -> float:
    return 440.0 * 2 ** ((midi - 69) / 12)


def tone(frequency: float, amplitude: float = 1.0, partials: int = 1) -> np.ndarray:
    time = np.arange(FFT) / RATE
    return sum(amplitude / part**1.2 * np.sin(2 * np.pi * frequency * part * time + part)
               for part in range(1, partials + 1))


def spectrum(samples: np.ndarray, window: int = FFT) -> np.ndarray:
    return np.abs(np.fft.rfft(samples[-window:] * np.hanning(window), FFT))


def levels(samples: np.ndarray, window: int = FFT, low: float = 60, high: float = 6300) -> dict:
    read = NoteMap(RATE, FFT, low, high, 64).read(spectrum(samples, window))
    return dict(zip(NOTE_NAMES, (read * spectrum_scale(np.hanning(window))).tolist()))


def heard(result: dict, share: float = 0.5) -> set[str]:
    return {name for name, level in result.items() if level > share * max(result.values())}


def plan(**changes):
    return compile_standard_analysis_plan(StandardAnalysisCandidate(**{**dict(
        schema_version=1, block_size=FFT, fft_size=FFT, num_bins=64, min_freq=60.0,
        max_freq=6300.0, weight_points=((0.0, 1.0),), frequency_scale="notes",
        noise_floor_dbfs=-120.0), **changes}), RATE)


class NoteMapTests(unittest.TestCase):
    def test_every_plucked_note_from_c2_to_b6_is_named(self) -> None:
        for midi in range(36, 96):
            for cents in (-30, 0, 30):
                result = levels(tone(hertz(midi + cents / 100), 0.1, partials=6))
                self.assertEqual(max(result, key=result.get), NOTE_NAMES[midi % 12], (midi, cents))

    def test_a_full_scale_tone_reads_one_and_lights_nothing_else(self) -> None:
        for window in (FFT, 2048):
            result = levels(tone(440.0), window)
            self.assertAlmostEqual(result["A"], 1.0, delta=0.03)
            self.assertLess(max(level for name, level in result.items() if name != "A"), 0.03)

    def test_octaves_add_up(self) -> None:
        both = levels(tone(220.0, 0.3) + tone(440.0, 0.4))
        self.assertAlmostEqual(both["A"], 0.5, delta=0.02)

    def test_chords_light_their_notes(self) -> None:
        for name, notes, expected in (
            ("C", (60, 64, 67), {"C", "E", "G"}), ("Am", (57, 60, 64), {"A", "C", "E"}),
            ("open E", (40, 47, 52, 56, 59, 64), {"E", "G#", "B"}),
            ("open G", (43, 47, 50, 55, 59, 67), {"G", "B", "D"}),
        ):
            with self.subTest(name):
                sound = sum(tone(hertz(midi), 0.05, partials=5) for midi in notes)
                self.assertEqual(heard(levels(sound)), expected)

    def test_neighbors_come_apart_from_the_third_octave_up(self) -> None:
        for midi in range(57, 90):  # A3, 220 Hz, and up
            sound = tone(hertz(midi), 0.3) + tone(hertz(midi + 1), 0.3)
            self.assertEqual(heard(levels(sound)), {NOTE_NAMES[midi % 12], NOTE_NAMES[(midi + 1) % 12]})

    def test_only_the_range_counts_and_silence_is_zero(self) -> None:
        sound = tone(110.0, 0.5) + tone(hertz(76), 0.1)
        self.assertEqual(heard(levels(sound, low=200)), {"E"})
        self.assertEqual(heard(levels(sound, high=300)), {"A"})
        self.assertEqual(set(levels(np.zeros(FFT)).values()), {0.0})
        noise = levels(np.random.default_rng(1).standard_normal(FFT))
        self.assertTrue(all(np.isfinite(level) for level in noise.values()))
        self.assertEqual(len(levels(tone(440.0), low=439, high=441)), 12)  # hardly a bin


class KeyMapTests(unittest.TestCase):
    def keys(self, samples: np.ndarray, columns: int = 49) -> np.ndarray:
        levels = np.ones(columns)
        KeyMap(RATE, FFT, 20, 6300, columns).fill(spectrum(samples), levels)
        return levels * spectrum_scale(np.hanning(FFT))

    def test_every_key_from_c2_to_c6_has_its_column(self) -> None:
        for midi in range(36, 85):
            levels = self.keys(tone(hertz(midi), 0.5))
            self.assertEqual(int(np.argmax(levels)), midi - 36)
            self.assertAlmostEqual(levels.max(), 0.5, delta=0.03)

    def test_a_key_beyond_the_ends_goes_to_the_nearest_of_its_name(self) -> None:
        for midi, column in ((28, 4), (35, 11), (85, 37), (96, 48), (97, 37)):  # E1 B1 C#6 C7 C#7
            self.assertEqual(int(np.argmax(self.keys(tone(hertz(midi), 0.5)))), column, midi)
        self.assertEqual(int(np.argmax(self.keys(tone(hertz(60), 0.5), 12))), 0)
        with self.assertRaises(ValueError):
            KeyMap(RATE, FFT, 20, 6300, 11)

    def test_folded_they_are_the_12_notes(self) -> None:
        sound = tone(110.0, 0.3, partials=8) + tone(330.0, 0.2, partials=4)
        keys = np.append(self.keys(sound), np.zeros(11)).reshape(-1, 12)
        np.testing.assert_allclose(
            np.sqrt((keys**2).sum(axis=0)), list(levels(sound, low=20).values()), rtol=1e-6)
        self.assertEqual(float(self.keys(np.zeros(FFT)).max()), 0.0)


class NoteBarsTests(unittest.TestCase):
    def test_the_bars_are_equal_and_centered(self) -> None:
        for columns, wide in ((12, 1), (32, 2), (64, 4), (128, 9)):
            lit, note = note_columns(columns)
            self.assertEqual(np.bincount(note).tolist(), [wide] * 12)
            self.assertEqual(len(set(lit.tolist())), len(lit))
            self.assertLessEqual(abs(lit[0] - (columns - 1 - lit[-1])), 1)
        with self.assertRaises(ValueError):
            note_columns(11)
        with self.assertRaises(AnalysisPlanValidationError):
            plan(num_bins=8)

    def test_a_projection_draws_the_notes_above_its_floor(self) -> None:
        bars = np.ones(64, np.float32)
        sound = spectrum(tone(440.0, 0.1) + tone(hertz(60), 0.001))
        AudioProcessor._project_into(sound, plan(), bars)
        lit, note = note_columns(64)
        np.testing.assert_allclose(bars[lit[note == 9]], 0.1, rtol=0.03)
        np.testing.assert_allclose(bars[lit[note == 0]], 0.001, rtol=0.05)
        self.assertEqual(set(np.delete(bars, lit).tolist()), {0.0})
        AudioProcessor._project_into(sound, plan(noise_floor_dbfs=-50.0), bars)
        self.assertEqual(set(bars[lit[note == 0]].tolist()), {0.0})

    def test_twelve_columns_are_the_bare_notes(self) -> None:
        bars = np.zeros(12, np.float32)
        AudioProcessor._project_into(spectrum(tone(hertz(62), 0.2)), plan(num_bins=12), bars)
        self.assertEqual(NOTE_NAMES[int(np.argmax(bars))], "D")

    def test_other_bars_are_untouched_by_the_choice(self) -> None:
        self.assertIsNone(plan(frequency_scale="log").reading)
        same = [plan(aggregation=name, weight_points=((0.0, weight),))
                for name, weight in (("mean", 1.0), ("band_energy", 5.0))]
        np.testing.assert_array_equal(same[0].bin_weights, same[1].bin_weights)


class NoteWindowTests(unittest.TestCase):
    def test_notes_get_the_long_window_unless_the_layer_chose_one(self) -> None:
        audio = AudioSettings()
        notes = {**choice(), "frequency_scale": "notes"}
        self.assertEqual(layer_analysis(notes, audio), LayerAnalysis(8192, audio.hop_size))
        self.assertIsNone(layer_analysis(notes, AudioSettings(block_size=8192)))
        self.assertEqual(
            layer_analysis({**notes, "analysis_method": "separate", "analysis_window": "4096"}, audio),
            LayerAnalysis(4096, 4096))
        self.assertIsNone(layer_analysis({**notes, "frequency_scale": "log"}, audio))


class NoteReadingTests(unittest.TestCase):
    def test_a_twelve_value_view_reads_beside_the_bars(self) -> None:
        """How another layer or a color would read the notes."""
        owner = processor(block_size=1024)
        candidate = StandardAnalysisCandidate(
            schema_version=1, block_size=8192, fft_size=owner.analysis_candidate.fft_size,
            num_bins=12, min_freq=60.0, max_freq=2000.0, weight_points=((0.0, 1.0),),
            frequency_scale="notes", noise_floor_dbfs=-90.0)
        view = owner.create_projection(candidate, LayerAnalysis(8192, 512))
        sound = (0.1 * np.sin(2 * np.pi * 440.0 * np.arange(256 * 40) / RATE)).astype(np.float32)
        for block in sound.reshape(40, 256):
            owner._audio_callback(block.reshape(-1, 1), 256, None, None)
            owner._process_latest_samples_once()
        notes = view.get_fft_magnitudes()
        self.assertEqual((notes.shape, int(np.argmax(notes))), ((12,), 9))
        view.release_fft_magnitudes()


if __name__ == "__main__":
    unittest.main()
