"""Layers that listen to the drums or the held sounds (ADR-0024)."""

from __future__ import annotations

import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

try:
    import numpy as np
except ModuleNotFoundError as exc:
    raise unittest.SkipTest("the sound part tests require NumPy") from exc

from tests.test_fft_layer_analysis import BLOCK, add, bars, choice, noise, processor, push

from config.settings import AudioSettings, PeakSettings, ScalingSettings, SmoothingSettings  # noqa: E402
from core.layer_analysis import LayerAnalysis, SharedSpectra, layer_analysis  # noqa: E402
from core.scaling import PART_BOOST, ScalingProcessor  # noqa: E402
from core.sound_parts import BANDS, CUT, DRUMS, HELD, SoundParts  # noqa: E402

RATE = 44_100
WIDTH = 64


def chord(seconds: float) -> np.ndarray:
    """Three held notes with overtones."""
    at = np.arange(int(seconds * RATE)) / RATE
    return sum(0.06 / part * np.sin(2 * np.pi * note * part * at)
               for note in (220.0, 277.2, 329.6) for part in (1, 2, 3, 4)).astype(np.float32)


def hits(seconds: float) -> np.ndarray:
    """A kick and a snare in turn, every 0.4 s."""
    random, out = np.random.default_rng(4), np.zeros(int(seconds * RATE))
    at = np.arange(int(0.3 * RATE)) / RATE
    kick = 0.6 * np.sin(2 * np.pi * (50 * at + 4 * (1 - np.exp(-at / 0.03)))) * np.exp(-at / 0.08)
    for index, start in enumerate(range(0, len(out) - len(at), int(0.4 * RATE))):
        snare = 0.3 * random.standard_normal(len(at)) * np.exp(-at / 0.05)
        out[start:start + len(at)] += snare if index % 2 else kick
    return out.astype(np.float32)


def shown(sound: np.ndarray, *chosen: dict, **launch) -> list[np.ndarray]:
    """Each layer's slots for every block after the first second: a part's bars, then the whole's."""
    owner = processor("band_energy", **launch)
    size = owner.audio_settings.callback_size
    views = [add(owner, one) for one in chosen]
    found: list[list[np.ndarray]] = [[] for _ in views]
    for index in range(len(sound) // size):
        push(owner, sound[index * size:(index + 1) * size])
        for view, rows in zip(views, found):
            row = bars(view)
            if row is not None and index * size >= RATE:
                rows.append(row)
    return [np.array(rows) for rows in found]


def share(rows: np.ndarray) -> float:
    return float(rows[:, :WIDTH].sum() / rows[:, WIDTH:].sum())


class SplitTests(unittest.TestCase):
    def test_a_chord_is_held_and_hits_are_drums(self) -> None:
        both = ({"sound_part": DRUMS}, {"sound_part": HELD})
        for launch in ({}, {"block_size": 2048}, {"capture_block_size": 512}):
            with self.subTest(launch=launch):
                drums, held = shown(chord(3), *both, **launch)
                self.assertLess(share(drums), 0.1)
                self.assertGreater(share(held), 0.9)
                drums, held = shown(hits(3), *both, **launch)
                self.assertGreater(share(drums), 0.75)
                self.assertLess(share(held), 0.35)

    def test_strength_cuts_more_of_the_other_part(self) -> None:
        weak, strong = shown(chord(3) + hits(3), *(
            {"sound_part": DRUMS, "sound_part_strength": strength} for strength in (0.2, 1.0)))
        self.assertLess(share(strong), share(weak) - 0.05)

    def test_every_kind_of_analysis_can_be_split(self) -> None:
        for own in ({"analysis_method": "overlapping", "analysis_window": "512"},
                    {"analysis_method": "separate", "analysis_window": "4096"}, {"analysis_method": "per_frequency"}):
            with self.subTest(own=own):
                drums, held = shown(chord(2.5), {**own, "sound_part": DRUMS}, {**own, "sound_part": HELD})
                self.assertLess(share(drums), 0.15)
                self.assertGreater(share(held), 0.85)


class PlaceInTheAnalysisTests(unittest.TestCase):
    def test_everything_or_no_strength_is_the_shared_analysis(self) -> None:
        audio = AudioSettings(capture_block_size=BLOCK)
        self.assertIsNone(layer_analysis(choice(sound_part_strength=1.0), audio))
        self.assertIsNone(layer_analysis(choice(sound_part=DRUMS, sound_part_strength=0.0), audio))
        self.assertEqual(layer_analysis(choice(sound_part=DRUMS, sound_part_strength=1.0), audio),
                         LayerAnalysis(audio.block_size, audio.hop_size, 0, DRUMS, CUT))

    def test_the_whole_sound_beside_a_part_is_what_a_plain_layer_shows(self) -> None:
        own = {"analysis_method": "overlapping", "analysis_window": "1024"}
        plain, drums = shown(noise(260).ravel(), own, {**own, "sound_part": DRUMS})
        np.testing.assert_array_equal(drums[:, WIDTH:], plain)
        self.assertTrue((drums[:, :WIDTH] <= plain + 1e-9).all())

    def test_layers_share_one_model_and_a_hidden_one_does_not_run_it(self) -> None:
        owner = processor()
        with mock.patch.object(SoundParts, "hear", autospec=True, side_effect=SoundParts.hear) as hear:
            hidden = add(owner, {"sound_part": DRUMS}, idle=True)
            for block in noise(8):
                push(owner, block)
            self.assertEqual(hear.call_count, 0)
            views = [add(owner, {"sound_part": DRUMS}), add(owner, {"sound_part": HELD, "analysis_window": "4096",
                                                                   "analysis_method": "separate"})]
            for block in noise(8):
                push(owner, block)
            self.assertEqual(hear.call_count, 8)  # one for each step, not for each layer
            for view in (*views, hidden):
                owner.remove_projection(view)
            push(owner, noise(1)[0])
            self.assertEqual(hear.call_count, 8)

    def test_notes_can_be_split(self) -> None:
        analysis = layer_analysis(choice(sound_part=HELD, frequency_scale="notes"), AudioSettings())
        self.assertEqual((analysis.block_size, analysis.part), (8192, HELD))


class ModelTests(unittest.TestCase):
    def test_it_starts_over_after_a_gap(self) -> None:
        sound = (chord(1.5) + hits(1.5)).astype(np.float64)

        class Spectra:
            def own_bins(self, size: int) -> np.ndarray:
                return np.fft.rfft(sound[self.end - size:self.end] * np.hanning(size))

        spectra = Spectra()

        def run(model: SoundParts, first: int, offset: int) -> np.ndarray:
            for count in range(first, first + 20):
                spectra.end = count * BLOCK
                model.hear(spectra, count + offset)
            return model.share

        fresh = run(SoundParts(RATE, BLOCK, 8192), 100, 0)
        used = SoundParts(RATE, BLOCK, 8192)
        run(used, 40, 0)
        np.testing.assert_array_equal(run(used, 100, 500), fresh)

    def test_the_gains_lie_between_nothing_and_all(self) -> None:
        model = SoundParts(48_000, BLOCK, 8192)
        model.share = np.linspace(0, 1, BANDS, dtype=np.float32)
        for part in (DRUMS, HELD):
            gains = model.gains(part, 1.5)
            self.assertEqual(gains.shape, (4097,))
            self.assertTrue(((gains >= 0) & (gains <= 1)).all())
            self.assertIs(model.gains(part, 1.5), gains)
            np.testing.assert_array_equal(model.gains(part, 1.5, slice(40, 900)), gains[40:900])

    def test_it_hears_the_same_from_a_shared_fft_as_from_its_own(self) -> None:
        sound = (chord(1.5) + hits(1.5)).astype(np.float32)
        shares = []
        for shared in (False, True):
            model, spectra = SoundParts(RATE, BLOCK, 8192), SharedSpectra(8192)
            for count in range(40, 80):
                spectra.load(sound[count * BLOCK - 8192:count * BLOCK], count)
                if shared:
                    spectra.spectrum(2048), spectra.spectrum(512)
                model.hear(spectra, count)
            shares.append(model.share)
        np.testing.assert_allclose(*shares, atol=1e-5)

    def test_a_deaf_or_loud_microphone_gives_numbers(self) -> None:
        for level in (0.0, 1e-5, 1.0):
            rows, = shown(np.full(RATE * 3 // 2, level, np.float32) * noise(1, block=RATE * 3 // 2)[0] * 10,
                          {"sound_part": DRUMS})
            self.assertTrue(np.isfinite(rows).all())


class PartLevelTests(unittest.TestCase):
    def scaler(self, **smoothing) -> ScalingProcessor:
        return ScalingProcessor(ScalingSettings(), SmoothingSettings(**smoothing), PeakSettings(), WIDTH)

    def test_a_part_that_hardly_plays_is_not_raised_to_the_top(self) -> None:
        whole = np.full(WIDTH, 0.1, np.float32)
        for window in ("off", "5"):
            plain, part = self.scaler(average_window=window), self.scaler(average_window=window)
            plain.process(whole, 0.0)
            part.process(np.concatenate([whole * 0.02, whole]), 0.0)
            self.assertAlmostEqual(part.scale, plain.scale / PART_BOOST, places=6)
            # One that is most of the sound goes by its own level.
            part.reset()
            part.process(np.concatenate([whole * 0.8, whole]), 0.0)
            self.assertAlmostEqual(part.scale, plain.scale * 0.8, places=6)

    def test_back_to_everything_forgets_the_whole_sound(self) -> None:
        part, after = self.scaler(), self.scaler()
        part.process(np.concatenate([np.full(WIDTH, 0.001), np.full(WIDTH, 0.5)]), 0.0)
        after.adopt_state(part)
        self.assertEqual(after.scale, part.scale)
        after.process(np.full(WIDTH, 0.001, np.float32), 0.01)
        self.assertEqual(after.whole_envelope, 0.0)


class MathThreadsTests(unittest.TestCase):
    """More threads took the Pi's cores from the drawing and made no analysis faster."""

    PROBE = """
import os, runpy, sys
class Stop:
    def find_spec(self, name, path=None, target=None):
        if name == "numpy":
            print("threads", os.environ.get("OPENBLAS_NUM_THREADS"), flush=True)
            os._exit(0)
sys.meta_path.insert(0, Stop())
runpy.run_path(sys.argv[1])
"""

    def threads(self, **environment: str) -> str:
        main = Path(__file__).resolve().parents[1] / "my_programs/fft_program/main.py"
        clean = {name: value for name, value in os.environ.items() if name != "OPENBLAS_NUM_THREADS"}
        return subprocess.run([sys.executable, "-c", self.PROBE, str(main)], env={**clean, **environment},
                              capture_output=True, text=True, timeout=30, check=True).stdout.strip()

    def test_numpy_loads_with_one_math_thread(self) -> None:
        self.assertEqual(self.threads(), "threads 1")

    def test_a_measurement_can_set_another_number(self) -> None:
        self.assertEqual(self.threads(OPENBLAS_NUM_THREADS="3"), "threads 3")


if __name__ == "__main__":
    unittest.main()
