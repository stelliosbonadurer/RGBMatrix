"""The analysis window's numerical contract (fft-analysis-window D-006, D-016; M4).

Hardware-free, through the real ``AudioProcessor`` and layer plan:

- the golden 512 reference from the ``79dbe52`` baseline matches exactly, also
  through the D-009 default launch path;
- for every allowed window and aggregation, a bin-centred full-scale sine reads 1.0,
  the noise floor and level meter share one dBFS conversion, and the bar layout is
  the fixed 8192-point one;
- the expected estimator differences for noise and tones are pinned in bands
  (characterization, not identity: windows are not meant to read the same);
- presentation time constants keep their meaning in seconds whatever the analysis
  cadence, with several render frames re-reading each analysis.
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import math
from pathlib import Path
import sys
from dataclasses import replace
from types import ModuleType, SimpleNamespace
import unittest
from unittest import mock

try:
    import numpy as np
except ModuleNotFoundError as exc:
    raise unittest.SkipTest("the FFT window numerics tests require NumPy") from exc


ROOT = Path(__file__).resolve().parents[1]
FFT_ROOT = ROOT / "my_programs" / "fft_program"
if str(FFT_ROOT) not in sys.path:
    sys.path.insert(0, str(FFT_ROOT))

# Import core fresh with a bare sounddevice, then put the previous core modules back,
# so other suites keep their own stubs (as test_fft_analysis_plan does).
_sounddevice = ModuleType("sounddevice")
_prior_sounddevice = sys.modules.get("sounddevice")
_prior_core_modules = {
    name: module
    for name, module in sys.modules.items()
    if name == "core" or name.startswith("core.")
}
for _name in _prior_core_modules:
    sys.modules.pop(_name)
sys.modules["sounddevice"] = _sounddevice
try:
    from config.settings import (  # noqa: E402
        AudioSettings,
        FrequencySettings,
        PeakSettings,
        ScalingSettings,
        SensitivitySettings,
        Settings,
        SmoothingSettings,
    )
    import core.audio as audio_module  # noqa: E402
    from core.analysis_plan import (  # noqa: E402
        AGGREGATIONS,
        StandardAnalysisCandidate,
        compile_standard_analysis_plan,
        floor_curve_dbfs,
        projection_layout,
        raw_noise_floor,
    )
    from core.analysis_window import resolve_analysis_settings  # noqa: E402
    from core.frequency_windows import FrequencyWindows  # noqa: E402
    from core.analyzer_registry import (  # noqa: E402
        STANDARD_ANALYZER_TYPE,
        AnalyzerRegistry,
    )
    from core.layer_plan import (  # noqa: E402
        compile_current_bars_graph,
        compile_current_bars_layer_plan,
    )
    from core.level_meter import level_bars  # noqa: E402
    from core.output import DIRECT_OUTPUT_PATH  # noqa: E402
finally:
    if _prior_sounddevice is None:
        sys.modules.pop("sounddevice", None)
    else:
        sys.modules["sounddevice"] = _prior_sounddevice
    for _name in tuple(sys.modules):
        if _name == "core" or _name.startswith("core."):
            sys.modules.pop(_name)
    sys.modules.update(_prior_core_modules)

from matrix_controller.definitions import application_parameters  # noqa: E402

AudioProcessor = audio_module.AudioProcessor
WINDOW = next(p for p in application_parameters("fft") if p.name == "analysis_window")
WINDOWS = (512, 1024, 2048, 4096, 8192)
FFT_SIZE = 8192
RATE = 44_100
HOP = 512  # these tests' step and callback; AnalysisStepTests covers the default 256

_golden_spec = importlib.util.spec_from_file_location(
    "fft_window_golden", Path(__file__).resolve().parent / "fft_window_golden.py"
)
golden = importlib.util.module_from_spec(_golden_spec)
_golden_spec.loader.exec_module(golden)  # type: ignore[union-attr]


def _setup(processor: AudioProcessor, sample_rate: int = RATE) -> AudioProcessor:
    device = {"name": "test input", "default_samplerate": sample_rate}
    with mock.patch.object(
        audio_module.sd, "query_devices", lambda *_a, **_k: device, create=True
    ), contextlib.redirect_stdout(io.StringIO()):
        processor.setup()
    return processor


def _processor(
    block_size: int,
    aggregation: str = "mean",
    *,
    min_freq: float = 60,
    max_freq: float = 14_000,
    num_bars: int = 64,
    frequency_scale: str = "log",
    floor_dbfs: float = -120.0,
    zoom: bool = False,
) -> AudioProcessor:
    """A flat-weight processor (weight 1 everywhere), so bars are in full scale."""

    return _setup(AudioProcessor(
        AudioSettings(block_size=block_size, max_hop_size=HOP),
        FrequencySettings(
            min_freq=min_freq, max_freq=max_freq, zoom_mode=zoom,
            frequency_scale=frequency_scale,
        ),
        SensitivitySettings(
            noise_floor_dbfs=floor_dbfs,
            aggregation=aggregation,
            weight_points=[{"position": 0.0, "weight": 1.0}],
        ),
        num_bars,
    ))


def _bars(processor: AudioProcessor, samples: np.ndarray) -> np.ndarray:
    hop = processor.audio_settings.callback_size
    for start in range(0, len(samples), hop):  # a longer window fills hop by hop
        block = samples[start:start + hop].reshape(-1, 1).astype(np.float32)
        processor._audio_callback(block, hop, None, None)
    assert processor._process_latest_samples_once()
    bars = processor.get_fft_magnitudes().copy()
    processor.release_fft_magnitudes()
    return bars


def _sine(frequency: float, block_size: int, amplitude: float = 1.0) -> np.ndarray:
    n = np.arange(block_size)
    return amplitude * np.sin(2 * np.pi * frequency * n / RATE)


def _bin_frequency(fft_bin: float) -> float:
    return fft_bin * RATE / FFT_SIZE


def _full_scale_setup(
    block_size: int, aggregation: str, floor_dbfs: float = -120.0
) -> tuple[AudioProcessor, int, int]:
    """A processor, a bar that can hold a full-scale sine, and the sine's FFT bin.

    mean: a bar holding exactly one bin (mean reads 1.0 only in a bar that bin
    fills). max: the second bin of a multi-bin bar (any bin in the bar). band_energy:
    one of four wide linear bars, which holds the sine's whole main lobe (a narrower
    bar holds only a share of the energy, D-038).
    """

    if aggregation == "band_energy":
        processor = _processor(
            block_size, aggregation, min_freq=50, max_freq=22_000, num_bars=4,
            frequency_scale="linear", floor_dbfs=floor_dbfs,
        )
        return processor, 0, 372  # about 2003 Hz, far inside bar 0
    if aggregation == "mean":
        processor = _processor(block_size, aggregation, min_freq=2000, max_freq=2100,
                               floor_dbfs=floor_dbfs)
        bins = processor.active_plan.bin_indices
        index = next(i for i, b in enumerate(bins) if len(b) == 1)
        return processor, index, int(bins[index][0])
    processor = _processor(block_size, aggregation, min_freq=2000, max_freq=3000,
                           floor_dbfs=floor_dbfs)
    bins = processor.active_plan.bin_indices
    index = next(i for i, b in enumerate(bins) if len(b) >= 2)
    return processor, index, int(bins[index][1])


class GoldenReferenceTests(unittest.TestCase):
    """D-016: the 512 path reproduces the 79dbe52 baseline bit for bit."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.fixture = json.loads(golden.FIXTURE_PATH.read_text(encoding="utf-8"))
        cls.modules = SimpleNamespace(
            Settings=Settings,
            AudioProcessor=AudioProcessor,
            StandardAnalysisCandidate=StandardAnalysisCandidate,
            audio_module=audio_module,
        )

    def _assert_matches(self, current: dict) -> None:
        fixture = self.fixture
        hint = (
            f"golden mismatch (fixture numpy {fixture['numpy_version']}, running "
            f"numpy {np.__version__}); if only NumPy changed, regenerate from the "
            f"baseline only: {golden.REGENERATE_COMMAND}"
        )
        for key in ("block_size", "fft_size", "num_bars"):
            self.assertEqual(current[key], fixture[key], key)
        self.assertEqual(current["window"], fixture["window"], hint)
        self.assertEqual(
            [case["name"] for case in current["cases"]],
            [case["name"] for case in fixture["cases"]],
        )
        for mine, theirs in zip(current["cases"], fixture["cases"]):
            with self.subTest(case=theirs["name"]):
                self.assertEqual(mine["sample_rate"], theirs["sample_rate"])
                self.assertEqual(mine["plan"], theirs["plan"], hint)
                self.assertEqual(mine["single"], theirs["single"], hint)
                self.assertEqual(mine["shared"], theirs["shared"], hint)

    def test_the_fixture_names_its_baseline(self) -> None:
        self.assertEqual(self.fixture["source_commit"], "79dbe52")
        self.assertEqual(len(self.fixture["cases"]), len(golden.case_specs()))
        self.assertEqual(set(self.fixture["frames"]), set(golden.make_frames()))

    def test_the_current_tree_matches_the_baseline_exactly(self) -> None:
        self._assert_matches(golden.compute(
            self.modules, self.fixture["frames"],
            audio_hook=lambda audio: replace(audio, max_hop_size=HOP),
        ))

    def test_the_default_launch_path_matches_the_baseline_exactly(self) -> None:
        # D-009: no --analysis-window and no settings file resolves to 512, and that
        # launch reads exactly as the baseline did, whose step was one whole block.
        def launch(audio: AudioSettings) -> AudioSettings:
            return resolve_analysis_settings(
                {"analysis_step": HOP}, audio, application_parameters("fft")
            )

        self.assertEqual(launch(Settings().audio).block_size, 512)
        self.assertEqual(WINDOW.default, 512)
        self._assert_matches(
            golden.compute(self.modules, self.fixture["frames"], audio_hook=launch)
        )

    def test_the_generator_refuses_a_checkout_at_another_commit(self) -> None:
        # This checkout is not at 79dbe52, so it can't be passed off as the baseline.
        self.assertFalse(golden.checkout_head_matches(FFT_ROOT, "79dbe52"))
        self.assertTrue(golden.checkout_head_matches(FFT_ROOT, "HEAD"))

    def test_the_choices_match_the_windows_tested_here(self) -> None:
        self.assertEqual(tuple(WINDOW.choices), WINDOWS)


class FullScaleTests(unittest.TestCase):
    """D-006 exact level: a bin-centred full-scale sine reads 1.0 at every window."""

    def test_a_full_scale_sine_reads_one_for_every_window_and_aggregation(self) -> None:
        for aggregation in AGGREGATIONS:
            for block_size in WINDOWS:
                with self.subTest(aggregation=aggregation, window=block_size):
                    processor, index, fft_bin = _full_scale_setup(block_size, aggregation)
                    bars = _bars(processor, _sine(_bin_frequency(fft_bin), block_size))
                    # The -120 dBFS floor still subtracts 1e-6 of full scale.
                    self.assertAlmostEqual(float(bars[index]), 1.0, delta=1e-5)

    def test_the_full_scale_constant_follows_the_window(self) -> None:
        for block_size in WINDOWS:
            window = np.hanning(block_size)
            for aggregation in AGGREGATIONS:
                with self.subTest(aggregation=aggregation, window=block_size):
                    plan = _processor(block_size, aggregation).active_plan
                    np.testing.assert_array_equal(plan.window, window)
                    expected = (
                        2.0 / math.sqrt(FFT_SIZE * float(np.sum(window * window)))
                        if aggregation == "band_energy"
                        else 2.0 / float(np.sum(window))
                    )
                    self.assertEqual(plan.spectrum_scale, expected)


class FloorAndMeterTests(unittest.TestCase):
    """D-006 exact level: the floor and level meter share one dBFS conversion."""

    def test_raw_floor_reads_its_dbfs_through_the_meter_at_every_window(self) -> None:
        for aggregation in AGGREGATIONS:
            for block_size in WINDOWS:
                plan = _processor(block_size, aggregation).active_plan
                for dbfs in (-110.0, -65.0, -30.0):
                    with self.subTest(aggregation=aggregation, window=block_size, dbfs=dbfs):
                        raw = np.full(64, raw_noise_floor(dbfs, plan.spectrum_scale),
                                      dtype=np.float32)
                        levels = level_bars(raw, raw * 3, 3, plan.bin_indices,
                                            plan.spectrum_scale)
                        for level, bins in zip(levels, plan.bin_indices):
                            if len(bins):
                                self.assertEqual(level, {"peak": dbfs, "mean": dbfs})
                            else:
                                self.assertIsNone(level)

    def test_a_sine_at_the_floor_reads_the_floor_and_is_removed(self) -> None:
        # End to end: a -20 dBFS sine reads -20.0 dBFS on the meter, and a -20 dBFS
        # floor takes that bar to (almost) nothing, at every window and method.
        amplitude = 10 ** (-20 / 20)
        for aggregation in AGGREGATIONS:
            for block_size in WINDOWS:
                with self.subTest(aggregation=aggregation, window=block_size):
                    processor, index, fft_bin = _full_scale_setup(block_size, aggregation)
                    samples = _sine(_bin_frequency(fft_bin), block_size, amplitude)
                    processor.read_levels()  # arms the meter
                    _bars(processor, samples)
                    level = processor.read_levels()["bars"][index]
                    self.assertEqual(level, {"peak": -20.0, "mean": -20.0})

                    floored, floored_index, _bin = _full_scale_setup(
                        block_size, aggregation, floor_dbfs=-20.0
                    )
                    self.assertEqual(floored_index, index)
                    bars = _bars(floored, samples)
                    self.assertLess(float(bars[floored_index]), 1e-6)


class FixedLayoutTests(unittest.TestCase):
    """D-006 exact level: bars, positions, weights, and empty bars ignore the window."""

    def _plans(self, settings_factory, sample_rate: int):
        plans = {}
        for block_size in WINDOWS:
            settings = settings_factory()
            settings.audio.block_size = block_size
            candidate = StandardAnalysisCandidate.from_settings(
                settings.audio, settings.frequency, settings.sensitivity, 64
            )
            plans[block_size] = (candidate, compile_standard_analysis_plan(candidate, sample_rate))
        return plans

    def _settings_variants(self):
        def default() -> Settings:
            return Settings()

        def linear_full_range() -> Settings:
            settings = Settings()
            settings.frequency.zoom_mode = False
            settings.frequency.frequency_scale = "linear"
            settings.sensitivity.floor_points = golden.FLOOR_POINTS
            return settings

        def narrow_with_empty_bars() -> Settings:
            settings = Settings()
            settings.frequency.zoom_mode = False
            settings.frequency.min_freq = 40
            settings.frequency.max_freq = 400
            return settings

        return {"default": default, "linear-floor-curve": linear_full_range,
                "narrow": narrow_with_empty_bars}

    def test_the_layout_is_the_fixed_8192_point_one_at_every_window(self) -> None:
        for name, factory in self._settings_variants().items():
            for sample_rate in (44_100, 48_000):
                plans = self._plans(factory, sample_rate)
                reference_candidate, _plan = plans[512]
                layout = projection_layout(
                    reference_candidate.min_freq, reference_candidate.max_freq,
                    reference_candidate.weight_points, sample_rate, FFT_SIZE, 64,
                    reference_candidate.frequency_scale,
                )
                floors = floor_curve_dbfs(
                    layout.positions, reference_candidate.noise_floor_dbfs,
                    reference_candidate.floor_points,
                )
                for block_size, (candidate, plan) in plans.items():
                    with self.subTest(settings=name, rate=sample_rate, window=block_size):
                        self.assertEqual(len(plan.bin_indices), 64)
                        for mine, expected in zip(plan.bin_indices, layout.bin_indices):
                            np.testing.assert_array_equal(mine, expected)
                        self.assertEqual(
                            sum(len(b) == 0 for b in plan.bin_indices),
                            sum(len(b) == 0 for b in layout.bin_indices),
                        )
                        # Weights and floors are the layout's, at the layout's
                        # positions; only the full-scale constant depends on N.
                        np.testing.assert_array_equal(
                            plan.bin_weights,
                            (layout.weights * plan.spectrum_scale).astype(np.float32),
                        )
                        np.testing.assert_array_equal(
                            plan.bar_floor,
                            np.array([raw_noise_floor(v, plan.spectrum_scale)
                                      for v in floors.tolist()], dtype=np.float32),
                        )

    def test_the_narrow_range_has_empty_bars_at_every_window(self) -> None:
        plans = self._plans(self._settings_variants()["narrow"], RATE)
        counts = {n: sum(len(b) == 0 for b in plan.bin_indices)
                  for n, (_c, plan) in plans.items()}
        self.assertGreater(counts[512], 0)
        self.assertEqual(set(counts.values()), {counts[512]})


def _db(value: float) -> float:
    return 20 * math.log10(value)


class CharacterizationTests(unittest.TestCase):
    """D-006 characterization: how readings are expected to differ between windows.

    Seeded and deterministic, but the bands are wide enough for any seed; the
    numbers are documented in docs/configuration.md. Input is white noise at
    0.1 RMS through the default (zoom) layout with flat weights.
    """

    FRAMES = 100

    @classmethod
    def setUpClass(cls) -> None:
        rng = np.random.default_rng(20261129)
        cls.noise = {}  # (aggregation, window) -> (mean amplitude dB, mean power dB)
        for aggregation in AGGREGATIONS:
            for block_size in WINDOWS:
                processor = _processor(block_size, aggregation, zoom=True)
                frames = np.array([
                    _bars(processor, rng.standard_normal(block_size) * 0.1)
                    for _frame in range(cls.FRAMES)
                ])
                lit = [len(b) > 0 for b in processor.active_plan.bin_indices]
                values = frames[:, lit].astype(np.float64)
                cls.noise[aggregation, block_size] = (
                    _db(float(np.mean(values))),
                    10 * math.log10(float(np.mean(values ** 2))),
                )

    def _steps(self, aggregation: str, which: int) -> list[float]:
        values = [self.noise[aggregation, n][which] for n in WINDOWS]
        return [b - a for a, b in zip(values, values[1:])]

    def test_mean_noise_falls_about_3_db_per_doubling(self) -> None:
        steps = self._steps("mean", 0)
        for step in steps:
            self.assertTrue(-3.6 < step < -2.4, steps)
        self.assertTrue(-12.9 < sum(steps) < -11.1, sum(steps))

    def test_max_noise_falls_about_2_db_per_doubling(self) -> None:
        # Less than mean's 3 dB: a longer window gives a bar more independent bins,
        # and the maximum of more noise bins is higher.
        steps = self._steps("max", 0)
        for step in steps:
            self.assertTrue(-2.8 < step < -1.6, steps)
        self.assertTrue(-9.6 < sum(steps) < -7.8, sum(steps))

    def test_band_energy_noise_power_is_flat(self) -> None:
        # Parseval: a bar's noise energy doesn't depend on the window.
        reference = self.noise["band_energy", 512][1]
        for block_size in WINDOWS:
            self.assertAlmostEqual(
                self.noise["band_energy", block_size][1], reference, delta=0.3
            )
        # Its average amplitude rises slightly (sqrt of fewer correlated bins is
        # biased low at short windows), but stays within 1 dB.
        rise = self.noise["band_energy", 8192][0] - self.noise["band_energy", 512][0]
        self.assertTrue(0.0 <= rise < 1.0, rise)

    def test_an_off_bin_tone_loses_up_to_the_hann_scalloping_loss(self) -> None:
        # A tone halfway between two FFT bins of a two-bin bar. Zero padding samples
        # a short window's main lobe finely, so the loss grows with the window up to
        # Hann's 1.42 dB at 8192 (half a natural bin).
        for aggregation in ("mean", "max"):
            readings = []
            for block_size in WINDOWS:
                processor = _processor(block_size, aggregation, min_freq=2000, max_freq=3000)
                bins = processor.active_plan.bin_indices
                index = next(i for i, b in enumerate(bins) if len(b) == 2)
                frequency = _bin_frequency(int(bins[index][0]) + 0.5)
                readings.append(_db(float(_bars(processor, _sine(frequency, block_size))[index])))
            with self.subTest(aggregation=aggregation):
                self.assertGreater(readings[0], -0.02)
                self.assertTrue(all(a > b for a, b in zip(readings, readings[1:])), readings)
                self.assertAlmostEqual(readings[-1], -1.42, delta=0.05)
        for block_size in WINDOWS:
            processor = _processor(block_size, "band_energy", min_freq=50,
                                   max_freq=22_000, num_bars=4, frequency_scale="linear")
            bars = _bars(processor, _sine(_bin_frequency(372.5), block_size))
            self.assertAlmostEqual(_db(float(bars[0])), 0.0, delta=0.01)

    def test_a_tone_in_a_wide_bar_reads_lower_under_mean_as_the_window_grows(self) -> None:
        # Mean divides a narrowing main lobe by a fixed bin count: about -6 dB per
        # doubling in a 60-bin bar. Max and band_energy hold the tone at full scale.
        readings = {aggregation: [] for aggregation in AGGREGATIONS}
        for aggregation in AGGREGATIONS:
            for block_size in WINDOWS:
                processor = _processor(block_size, aggregation, zoom=True)
                bins = processor.active_plan.bin_indices[60]
                self.assertGreaterEqual(len(bins), 50)
                frequency = _bin_frequency(int(bins[len(bins) // 2]))
                bars = _bars(processor, _sine(frequency, block_size))
                readings[aggregation].append(_db(float(bars[60])))
        mean_steps = [b - a for a, b in zip(readings["mean"], readings["mean"][1:])]
        for step in mean_steps:
            self.assertTrue(-6.6 < step < -5.4, mean_steps)
        for aggregation in ("max", "band_energy"):
            for value in readings[aggregation]:
                self.assertAlmostEqual(value, 0.0, delta=0.05)


class _SimClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


RENDER_HZ = 100.0
SIM_SECONDS = 3.0
TONE_ON, TONE_OFF = 0.5, 1.6


def _presentation_settings(*, auto_level: bool) -> Settings:
    settings = Settings()
    settings.frequency.min_freq = 2000
    settings.frequency.max_freq = 3000
    settings.frequency.zoom_mode = False
    settings.sensitivity.aggregation = "max"  # a bin-centred tone reads 1.0 at any N
    settings.sensitivity.weight_points = [{"position": 0.0, "weight": 1.0}]
    settings.scaling = ScalingSettings(
        auto_level=auto_level, attack_seconds=0.1, release_seconds=0.5, gain=1.0
    )
    settings.smoothing = SmoothingSettings(rise_seconds=0.1, fall_seconds=0.3)
    settings.peak = PeakSettings(enabled=True, hold_seconds=0.25, fall_rate=2.0)
    return settings


def _simulate(block_size: int, *, auto_level: bool) -> dict:
    """Render at 100 Hz while the analyzer publishes at fs/N.

    A tone is on from TONE_ON to TONE_OFF (by audio time). Before each render, every
    callback due by then is delivered and, as the worker does, only the newest block
    is analyzed. Each render reads the newest result through the real layer plan.
    """

    settings = _presentation_settings(auto_level=auto_level)
    settings.audio.block_size = block_size
    settings.audio.analysis_method = "separate"  # the slow cadences
    processor = _setup(AudioProcessor(
        settings.audio, settings.frequency, settings.sensitivity, 64
    ))
    graph = compile_current_bars_graph(
        audio_settings=settings.audio,
        frequency_settings=settings.frequency,
        sensitivity_settings=settings.sensitivity,
        num_bins=64,
        output_backend=DIRECT_OUTPUT_PATH,
        settings=settings,
    )
    registry = AnalyzerRegistry(graph, {STANDARD_ANALYZER_TYPE: lambda _d: processor})
    clock = _SimClock()
    plan = compile_current_bars_layer_plan(
        graph, registry, settings=settings, width=64, height=32, clock=clock
    )
    scaler = plan._visible_layers[0].presentation_state.scaler
    bins = processor.active_plan.bin_indices
    index = next(i for i, b in enumerate(bins) if len(b) >= 2)
    tone = _sine(_bin_frequency(int(bins[index][1])), block_size).astype(np.float32)
    silence = np.zeros(block_size, dtype=np.float32)
    hop = block_size / RATE

    callbacks = 0
    rows = []
    for tick in range(1, int(SIM_SECONDS * RENDER_HZ) + 1):
        clock.now = tick / RENDER_HZ
        due = int(clock.now / hop)
        if due > callbacks:
            for k in range(callbacks + 1, due + 1):
                block_end = k * hop
                samples = tone if TONE_ON < block_end <= TONE_OFF else silence
                for start in range(0, block_size, HOP):
                    processor._audio_callback(
                        samples[start:start + HOP].reshape(-1, 1), HOP, None, None
                    )
            callbacks = due
            processor._process_latest_samples_once()
        smoothed = plan.prepare_frame()
        if smoothed is None:  # nothing published yet; the renderer skips the frame
            continue
        rows.append({
            "t": clock.now,
            "sequence": processor.analysis_sequence,
            "bar": float(smoothed[index]),
            "peak": float(scaler.peak_heights[index]),
            "scale": float(scaler.scale),
        })
    return {"rows": rows, "callbacks": callbacks, "dt": 1.0 / RENDER_HZ}


def _first_tick(rows: list, after: int, predicate) -> int:
    return next(i for i in range(after, len(rows)) if predicate(rows[i]))


class OverlappingWindowTests(unittest.TestCase):
    """A window longer than one 512-sample callback overlaps the one before it."""

    def _push(self, processor: AudioProcessor, block: np.ndarray) -> None:
        processor._audio_callback(block.reshape(-1, 1).astype(np.float32), HOP, None, None)

    def test_each_callback_gives_a_result_over_the_newest_window(self) -> None:
        rng = np.random.default_rng(3)
        for window in WINDOWS:
            blocks = window // HOP
            audio = (rng.standard_normal(window + 4 * HOP) * 0.1).astype(np.float32)
            processor = _processor(window)
            for index in range(len(audio) // HOP):
                self._push(processor, audio[index * HOP:(index + 1) * HOP])
                self.assertTrue(processor._process_latest_samples_once())
                if index + 1 < blocks:
                    continue
                end = (index + 1) * HOP
                expected = np.zeros(64, dtype=np.float32)
                processor._analyze_into(
                    audio[end - window:end], processor.active_plan, expected
                )
                with self.subTest(window=window, end=end):
                    np.testing.assert_array_equal(
                        processor.get_fft_magnitudes(), expected
                    )
                processor.release_fft_magnitudes()

    def test_a_block_the_worker_skipped_is_still_in_the_window(self) -> None:
        audio = _sine(1000.0, 2048).astype(np.float32)
        late, prompt = _processor(2048), _processor(2048)
        for start in range(0, 2048, HOP):
            self._push(late, audio[start:start + HOP])
            self._push(prompt, audio[start:start + HOP])
            prompt._process_latest_samples_once()
        self.assertTrue(late._process_latest_samples_once())
        self.assertEqual(late.skipped_generation_count, 3)
        np.testing.assert_array_equal(late.get_fft_magnitudes(), prompt.get_fft_magnitudes())

    def test_the_window_reuses_one_buffer_and_512_needs_none(self) -> None:
        self.assertIsNone(_processor(HOP)._window_buffer)
        processor = _processor(4096)
        buffer = processor._window_buffer
        for _ in range(20):
            self._push(processor, np.ones(HOP))
            processor._process_latest_samples_once()
        self.assertIs(processor._window_buffer, buffer)
        self.assertEqual(len(processor._window_blocks), 8)
        processor._clear_window()
        self.assertFalse(any(block.any() for block in processor._window_blocks))

    def test_a_hop_that_does_not_divide_the_window_is_refused(self) -> None:
        with self.assertRaisesRegex(ValueError, "multiple of the callback"):
            AudioProcessor(
                AudioSettings(block_size=1024, max_hop_size=HOP, capture_block_size=500),
                Settings().frequency, Settings().sensitivity, 64,
            )


class SeparateWindowTests(unittest.TestCase):
    """The separate method: callbacks stay at 512 samples, each window is all new."""

    _push = OverlappingWindowTests._push

    def _separate(self, window: int) -> AudioProcessor:
        processor = _processor(window)
        return _setup(AudioProcessor(
            AudioSettings(block_size=window, max_hop_size=HOP, analysis_method="separate"),
            processor.freq_settings, processor.sensitivity_settings, 64,
        ))

    def _expected(self, processor: AudioProcessor, samples: np.ndarray) -> np.ndarray:
        bars = np.zeros(64, dtype=np.float32)
        processor._analyze_into(samples, processor.active_plan, bars)
        return bars

    def test_one_result_per_window_over_exactly_its_own_samples(self) -> None:
        rng = np.random.default_rng(4)
        for window in WINDOWS:
            audio = (rng.standard_normal(3 * window) * 0.1).astype(np.float32)
            processor = self._separate(window)
            self.assertEqual(processor.audio_settings.callback_size, HOP)
            for start in range(0, len(audio), HOP):
                self._push(processor, audio[start:start + HOP])
                end = start + HOP
                analyzed = processor._process_latest_samples_once()
                with self.subTest(window=window, end=end):
                    self.assertEqual(analyzed, end % window == 0)
                    if analyzed:
                        np.testing.assert_array_equal(
                            processor.get_fft_magnitudes(),
                            self._expected(processor, audio[end - window:end]),
                        )
                        processor.release_fft_magnitudes()
            # Counted in windows, so nothing reads as skipped.
            self.assertEqual(processor.sample_generation, 3)
            self.assertEqual(processor.skipped_generation_count, 0)

    def test_a_late_worker_still_gets_the_finished_window(self) -> None:
        audio = (np.random.default_rng(5).standard_normal(2048 + 3 * HOP) * 0.1).astype(np.float32)
        processor = self._separate(2048)
        for start in range(0, len(audio), HOP):
            self._push(processor, audio[start:start + HOP])
        self.assertTrue(processor._process_latest_samples_once())
        np.testing.assert_array_equal(
            processor.get_fft_magnitudes(), self._expected(processor, audio[:2048])
        )

    def test_a_restart_forgets_a_part_filled_window(self) -> None:
        processor = self._separate(1024)
        self._push(processor, np.ones(HOP))
        processor._clear_window()
        self._push(processor, np.ones(HOP))
        self.assertEqual(processor.sample_generation, 0)
        self._push(processor, np.ones(HOP))
        self.assertEqual(processor.sample_generation, 1)

    def test_a_callback_status_counts_while_a_window_fills(self) -> None:
        processor = self._separate(2048)
        processor._audio_callback(np.zeros((HOP, 1), dtype=np.float32), HOP, None, "overflow")
        self.assertEqual((processor.callback_status_count, processor.sample_generation), (1, 0))

    def test_512_is_the_same_with_either_method(self) -> None:
        processor = self._separate(HOP)
        self.assertIsNone(processor._window_buffer)
        self.assertEqual(processor.audio_settings.hop_size, HOP)


class CaptureBlockTests(unittest.TestCase):
    """Smaller capture blocks give the same results, as often, as 512-sample ones."""

    def _results(self, window: int, method: str, block: int) -> list:
        base = _processor(window)
        processor = _setup(AudioProcessor(
            AudioSettings(
                block_size=window, max_hop_size=HOP, analysis_method=method,
                capture_block_size=block,
            ),
            base.freq_settings, base.sensitivity_settings, 64,
        ))
        audio = np.random.default_rng(6).standard_normal(2 * window + 1024) * 0.1
        results = []
        for start in range(0, len(audio), block):
            chunk = audio[start:start + block].reshape(-1, 1).astype(np.float32)
            processor._audio_callback(chunk, block, None, None)
            if processor._process_latest_samples_once():
                results.append((start + block, processor.get_fft_magnitudes().copy()))
                processor.release_fft_magnitudes()
        self.assertEqual(processor.sample_generation, len(results))
        self.assertEqual(processor.skipped_generation_count, 0)
        return results

    def test_256_and_128_match_512_exactly(self) -> None:
        for window in WINDOWS:
            for method in ("overlapping", "separate"):
                expected = self._results(window, method, 512)
                for block in (256, 128):
                    with self.subTest(window=window, method=method, block=block):
                        got = self._results(window, method, block)
                        self.assertEqual([end for end, _ in got], [end for end, _ in expected])
                        for (_, mine), (_, theirs) in zip(got, expected):
                            np.testing.assert_array_equal(mine, theirs)


class AnalysisStepTests(unittest.TestCase):
    def test_a_256_step_adds_results_between_the_512_ones(self) -> None:
        audio = (np.random.default_rng(7).standard_normal(8192) * 0.1).astype(np.float32)
        for window in (512, 2048, 8192):
            for block in (128, 256, 512):  # a capture block longer than the step is cut to it
                base = _processor(window)
                processor = _setup(AudioProcessor(
                    AudioSettings(block_size=window, max_hop_size=256, capture_block_size=block),
                    base.freq_settings, base.sensitivity_settings, 64,
                ))
                size = processor.audio_settings.callback_size
                self.assertEqual(size, min(block, 256))
                padded = np.concatenate([np.zeros(window, dtype=np.float32), audio])
                results = 0
                for start in range(0, len(audio), size):
                    end = start + size
                    processor._audio_callback(audio[start:end].reshape(-1, 1), size, None, None)
                    if not processor._process_latest_samples_once():
                        continue
                    results += 1
                    self.assertEqual(end, results * 256)
                    expected = np.zeros(64, dtype=np.float32)
                    processor._analyze_into(padded[end:end + window], processor.active_plan, expected)
                    np.testing.assert_array_equal(processor.get_fft_magnitudes(), expected)
                    processor.release_fft_magnitudes()
                self.assertEqual(results, 32)


class FrequencyWindowTests(unittest.TestCase):
    """The per_frequency method: long windows for bass, short ones for treble."""

    def _spectrum(self, samples, cycles=16):
        windows = FrequencyWindows(RATE, FFT_SIZE, cycles)
        return tuple(part.copy() for part in windows.analyze(samples, True))

    def _single(self, samples, size):
        """One window's spectrum, in the longest window's full-scale units."""
        window = np.hanning(size)
        gain = np.hanning(8192).sum() / window.sum()
        return np.abs(np.fft.rfft(samples[-size:] * window, n=FFT_SIZE)) * gain

    def test_the_ends_of_the_range_are_the_longest_and_shortest_windows(self) -> None:
        samples = np.random.default_rng(8).standard_normal(8192) * 0.1
        for cycles in (8, 16, 32):
            amplitude, _ = self._spectrum(samples, cycles)
            low = int(cycles * RATE / 8192 / (RATE / FFT_SIZE))
            high = math.ceil(cycles * RATE / 512 / (RATE / FFT_SIZE))
            with self.subTest(cycles=cycles):
                np.testing.assert_allclose(amplitude[:low], self._single(samples, 8192)[:low], rtol=1e-9)
                np.testing.assert_allclose(amplitude[high:], self._single(samples, 512)[high:], rtol=1e-9)

    def test_a_full_scale_tone_reads_one_at_every_frequency(self) -> None:
        # Its peak for mean and max, its total for band energy, between sizes too.
        peak = 2.0 / np.hanning(8192).sum()
        total = 2.0 / math.sqrt(FFT_SIZE * np.sum(np.hanning(8192) ** 2))
        for fft_bin in (12, 16, 20, 27, 40, 64, 90, 150, 220, 256, 400, 1500, 3000):
            amplitude, energy = self._spectrum(_sine(_bin_frequency(fft_bin), 8192))
            with self.subTest(hz=round(_bin_frequency(fft_bin))):
                self.assertAlmostEqual(amplitude[fft_bin] * peak, 1.0, delta=0.01)
                self.assertAlmostEqual(math.sqrt(np.sum(energy ** 2)) * total, 1.0, delta=0.03)

    def _per_frequency(self, aggregation="mean", **settings):
        base = _processor(8192, aggregation)
        return _setup(AudioProcessor(
            AudioSettings(block_size=8192, analysis_method="per_frequency", **settings),
            base.freq_settings, base.sensitivity_settings, 64,
        ))

    def test_bars_read_the_blended_spectrum_for_their_aggregation(self) -> None:
        samples = (np.random.default_rng(9).standard_normal(8192) * 0.1).astype(np.float32)
        amplitude, energy = self._spectrum(samples)
        for aggregation in AGGREGATIONS:
            processor = self._per_frequency(aggregation)
            expected = np.zeros(64, dtype=np.float32)
            processor._project_into(
                energy if aggregation == "band_energy" else amplitude,
                processor.active_plan, expected,
            )
            with self.subTest(aggregation=aggregation):
                np.testing.assert_allclose(_bars(processor, samples), expected, rtol=1e-6)

    def test_it_steps_like_overlapping_windows_and_reuses_its_buffers(self) -> None:
        processor = self._per_frequency(max_hop_size=256)
        windows = processor._frequency_windows
        buffers = [windows._amplitude, *(stage.windowed for stage in windows._stages)]
        for _ in range(6):
            processor._audio_callback(np.ones((256, 1), dtype=np.float32), 256, None, None)
            self.assertTrue(processor._process_latest_samples_once())
        now = [windows._amplitude, *(stage.windowed for stage in windows._stages)]
        self.assertTrue(all(a is b for a, b in zip(buffers, now)))
        self.assertIsNone(_processor(8192)._frequency_windows)

    def test_it_refuses_a_shorter_block(self) -> None:
        with self.assertRaisesRegex(ValueError, "per_frequency needs"):
            AudioProcessor(
                AudioSettings(block_size=2048, analysis_method="per_frequency"),
                Settings().frequency, Settings().sensitivity, 64,
            )


class CadenceTimingTests(unittest.TestCase):
    """Presentation controls keep their meaning in seconds at every analyzer cadence.

    The render loop doesn't wait for analyses: at 8192 samples (about 5.4 analyses/s)
    each one is re-read by about 18 frames at 100 Hz. Rise, fall, and peak timing are
    measured from the frame that first sees a new analysis.
    """

    @classmethod
    def setUpClass(cls) -> None:
        cls.runs = {n: _simulate(n, auto_level=False) for n in WINDOWS}
        cls.auto = {n: _simulate(n, auto_level=True) for n in (512, 8192)}

    def _onset(self, rows: list) -> int:
        return _first_tick(rows, 0, lambda r: r["bar"] > 0)

    def _release(self, rows: list) -> int:
        top = max(r["bar"] for r in rows)
        peak_tick = _first_tick(rows, 0, lambda r: r["bar"] >= top)
        return _first_tick(rows, peak_tick, lambda r: r["bar"] < top * (1 - 1e-6))

    def test_frames_outnumber_analyses_and_keep_moving_between_them(self) -> None:
        for block_size, run in self.runs.items():
            with self.subTest(window=block_size):
                rows = run["rows"]
                analyses = rows[-1]["sequence"]
                self.assertAlmostEqual(analyses, SIM_SECONDS * RATE / block_size, delta=1.5)
                if block_size >= 1024:
                    self.assertLess(analyses, len(rows))
                # Within the rise, frames that share one analysis still advance.
                start = self._onset(rows)
                held = [
                    (a, b) for a, b in zip(rows[start:start + 30], rows[start + 1:start + 31])
                    if a["sequence"] == b["sequence"]
                ]
                if block_size >= 1024:
                    self.assertTrue(held)
                for a, b in held:
                    self.assertGreater(b["bar"], a["bar"])

    def test_rise_and_fall_follow_their_time_constants_in_seconds(self) -> None:
        dt = 1.0 / RENDER_HZ
        rise, fall = 0.1, 0.3
        for block_size, run in self.runs.items():
            rows = run["rows"]
            with self.subTest(window=block_size, phase="rise"):
                start = self._onset(rows)
                target = rows[_first_tick(rows, start, lambda r: r["t"] >= TONE_OFF) - 1]["bar"]
                for offset in (0, 5, 10, 20):
                    elapsed = offset * dt + dt  # the first frame advances one dt
                    expected = target * (1 - math.exp(-elapsed / rise))
                    self.assertAlmostEqual(rows[start + offset]["bar"], expected,
                                           delta=1e-4 * target)
            with self.subTest(window=block_size, phase="fall"):
                start = self._release(rows)
                level = rows[start - 1]["bar"]
                for offset in (0, 10, 30, 60):
                    elapsed = offset * dt + dt
                    expected = level * math.exp(-elapsed / fall)
                    self.assertAlmostEqual(rows[start + offset]["bar"], expected,
                                           delta=1e-4 * level)

    def test_peak_hold_and_fall_are_the_same_in_seconds_at_every_window(self) -> None:
        def after_release(run: dict) -> list[float]:
            rows = run["rows"]
            start = self._release(rows)
            return [r["peak"] for r in rows[start:start + 120]]

        reference = after_release(self.runs[512])
        top = reference[0]
        # Held for hold_seconds (25 frames), then falling at fall_rate heights/s.
        self.assertTrue(all(v == top for v in reference[:24]))
        self.assertAlmostEqual(reference[24] - reference[60], 2.0 * 0.36, delta=0.03)
        for block_size in WINDOWS[1:]:
            with self.subTest(window=block_size):
                peaks = after_release(self.runs[block_size])
                np.testing.assert_allclose(
                    np.array(peaks) / peaks[0], np.array(reference) / top, atol=2e-3
                )

    def test_auto_level_attack_and_release_are_the_same_in_seconds(self) -> None:
        def scale_after(run: dict, onset: bool) -> np.ndarray:
            rows = run["rows"]
            start = self._onset(rows) if onset else self._release(rows)
            return np.array([r["scale"] for r in rows[start:start + 80]])

        for onset in (True, False):
            with self.subTest(phase="attack" if onset else "release"):
                short = scale_after(self.auto[512], onset)
                long = scale_after(self.auto[8192], onset)
                np.testing.assert_allclose(long, short, rtol=2e-3)
                self.assertGreater(abs(short[-1] - short[0]), 0.05 * short[0])


if __name__ == "__main__":
    unittest.main()
