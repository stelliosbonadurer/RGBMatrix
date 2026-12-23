"""Hardware-free tests for the compiled standard FFT analysis plan."""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys
from types import ModuleType
import unittest

try:
    import numpy as np
except ModuleNotFoundError as exc:
    raise unittest.SkipTest("FFT analysis-plan tests require NumPy") from exc


FFT_ROOT = Path(__file__).resolve().parent.parent / "my_programs" / "fft_program"
if str(FFT_ROOT) not in sys.path:
    sys.path.insert(0, str(FFT_ROOT))


# Importing the core package also exposes AudioProcessor. Keep these plan-only tests
# independent of the optional PortAudio binding.
_sounddevice = ModuleType("sounddevice")
_prior_sounddevice = sys.modules.get("sounddevice")
_prior_core_modules = {
    name: module
    for name, module in sys.modules.items()
    if name == "core" or name.startswith("core.")
}
sys.modules["sounddevice"] = _sounddevice
try:
    from config.settings import Settings, _AGGREGATIONS  # noqa: E402
    from core.analysis_plan import (  # noqa: E402
        AGGREGATIONS,
        AnalysisPlanValidationError,
        aggregation_scale,
        DEFAULT_FLOOR_POINTS,
        DEFAULT_WEIGHT_POINTS,
        FloorPointsError,
        STANDARD_ANALYSIS_SCHEMA_VERSION,
        StandardAnalysisCandidate,
        WeightPointsError,
        canonical_floor_points,
        canonical_weight_points,
        compile_standard_analysis_plan,
        floor_curve_dbfs,
        floor_points_document,
        legacy_weight_points,
        projection_layout,
        raw_noise_floor,
        weight_points_document,
    )
finally:
    if _prior_sounddevice is None:
        sys.modules.pop("sounddevice", None)
    else:
        sys.modules["sounddevice"] = _prior_sounddevice
    for name in tuple(sys.modules):
        if name == "core" or name.startswith("core."):
            sys.modules.pop(name)
    sys.modules.update(_prior_core_modules)


def _candidate(**overrides) -> StandardAnalysisCandidate:
    values = {
        "schema_version": STANDARD_ANALYSIS_SCHEMA_VERSION,
        "block_size": 512,
        "fft_size": 8192,
        "num_bins": 64,
        "min_freq": 100,
        "max_freq": 6300,
        "weight_points": DEFAULT_WEIGHT_POINTS,
    }
    values.update(overrides)
    return StandardAnalysisCandidate(**values)


class StandardAnalysisCandidateTests(unittest.TestCase):
    def test_rejects_unsupported_version_and_invalid_types(self) -> None:
        invalid_cases = (
            {"schema_version": 2},
            {"schema_version": "1"},
            {"schema_version": 1.0},
            {"schema_version": True},
            {"block_size": True},
            {"fft_size": 8192.0},
            {"num_bins": "64"},
            {"min_freq": "100"},
            {"weight_points": ((0.0, np.inf),)},
            {"weight_points": ((0.0, True),)},
            {"weight_points": [{"position": 0.0, "weight": 1.0}]},
        )

        for overrides in invalid_cases:
            with self.subTest(overrides=overrides), self.assertRaises(
                AnalysisPlanValidationError
            ):
                _candidate(**overrides)

    def test_rejects_invalid_ranges(self) -> None:
        invalid_cases = (
            {"block_size": 0},
            {"fft_size": 511},
            {"num_bins": 0},
            {"min_freq": 0},
            {"max_freq": 100},
            {"weight_points": ((0.0, -0.01),)},
            {"weight_points": ((0.0, 100.01),)},
            {"weight_points": ((1.01, 1.0),)},
            {"weight_points": ()},
            {"weight_points": ((1.0, 1.0), (0.0, 1.0))},
        )

        for overrides in invalid_cases:
            with self.subTest(overrides=overrides), self.assertRaises(
                AnalysisPlanValidationError
            ):
                _candidate(**overrides)

    def test_compile_rejects_maximum_frequency_above_nyquist(self) -> None:
        candidate = _candidate(max_freq=22_051)

        with self.assertRaisesRegex(AnalysisPlanValidationError, "Nyquist"):
            compile_standard_analysis_plan(candidate, sample_rate=44_100)


class StandardAnalysisCompilationTests(unittest.TestCase):
    def test_standard_plan_matches_the_projection_formula(self) -> None:
        candidate = _candidate()
        plan = compile_standard_analysis_plan(candidate, sample_rate=44_100)

        expected_window = np.hanning(512)
        frequencies = np.fft.rfftfreq(8192, 1 / 44_100)
        edges = np.logspace(np.log10(100), np.log10(6300), 65)
        expected_indices = tuple(
            np.where(
                (frequencies >= edges[index])
                & (frequencies < edges[index + 1])
            )[0]
            for index in range(64)
        )
        centers = (edges[:-1] + edges[1:]) / 2
        positions = np.log10(centers / 100) / np.log10(6300 / 100)
        expected_weights = np.interp(
            positions,
            [position for position, _weight in DEFAULT_WEIGHT_POINTS],
            [weight for _position, weight in DEFAULT_WEIGHT_POINTS],
        )

        self.assertEqual(plan.fft_size, 8192)
        self.assertEqual(len(plan.bin_indices), 64)
        np.testing.assert_array_equal(plan.window, expected_window)
        for actual, expected in zip(plan.bin_indices, expected_indices):
            np.testing.assert_array_equal(actual, expected)
        # The weights carry the full-scale normalization (D-031).
        scale = 2.0 / float(np.sum(expected_window))
        self.assertEqual(plan.spectrum_scale, scale)
        np.testing.assert_array_equal(
            plan.bin_weights, (expected_weights * scale).astype(np.float32)
        )

    def test_default_points_stay_close_to_the_retired_weight_curve(self) -> None:
        plan = compile_standard_analysis_plan(_candidate(), sample_rate=44_100)
        edges = np.logspace(np.log10(100), np.log10(6300), 65)
        centers = (edges[:-1] + edges[1:]) / 2
        positions = np.log10(centers / 100) / np.log10(6300 / 100)
        retired = 0.45 + (10.0 - 0.45) * positions ** 1.5

        weights = plan.bin_weights / plan.spectrum_scale
        relative_error = np.abs(weights - retired) / retired
        self.assertLess(float(relative_error.max()), 0.09)

    def test_compiled_arrays_are_read_only(self) -> None:
        plan = compile_standard_analysis_plan(_candidate(), sample_rate=44_100)

        self.assertFalse(plan.window.flags.writeable)
        self.assertFalse(plan.bin_weights.flags.writeable)
        self.assertTrue(
            all(not indices.flags.writeable for indices in plan.bin_indices)
        )
        with self.assertRaises(ValueError):
            plan.window[0] = 1.0
        with self.assertRaises(ValueError):
            plan.bin_weights[0] = 1.0
        populated_indices = next(indices for indices in plan.bin_indices if len(indices))
        with self.assertRaises(ValueError):
            populated_indices[0] = 1


GOLDEN_PATH = Path(__file__).resolve().parent / "fixtures" / "projection_layout_vectors.json"
# Inputs for the golden vectors the M5 bin-graph JavaScript must reproduce.
GOLDEN_CASES = (
    {
        "name": "default",
        "min_freq": 100.0,
        "max_freq": 6300.0,
        "weight_points": legacy_weight_points(),
        "sample_rate": 44100,
        "fft_size": 8192,
        "num_bars": 64,
    },
    {
        "name": "narrow-range-with-empty-bars",
        "min_freq": 40.0,
        "max_freq": 200.0,
        "weight_points": [
            {"position": 0.0, "weight": 1.0},
            {"position": 1.0, "weight": 2.0},
        ],
        "sample_rate": 44100,
        "fft_size": 8192,
        "num_bars": 64,
    },
    {
        "name": "unsorted-interior-points-hold-flat-at-the-ends",
        "min_freq": 200.0,
        "max_freq": 8000.0,
        "weight_points": [
            {"position": 0.8, "weight": 3.0},
            {"position": 0.2, "weight": 0.5},
            {"position": 0.5, "weight": 1.5},
        ],
        "sample_rate": 48000,
        "fft_size": 8192,
        "num_bars": 64,
    },
    {
        "name": "single-point-is-flat",
        "min_freq": 100.0,
        "max_freq": 6300.0,
        "weight_points": [{"position": 0.5, "weight": 2.0}],
        "sample_rate": 44100,
        "fft_size": 8192,
        "num_bars": 64,
    },
    # Linear cases (fft-frequency-projection D-019, D-021). The log cases above
    # carry no frequency_scale key, so their stored vectors stay byte-for-byte.
    {
        "name": "linear-bass-range-has-no-empty-bars",
        "min_freq": 20.0,
        "max_freq": 500.0,
        "weight_points": [
            {"position": 0.0, "weight": 1.0},
            {"position": 0.5, "weight": 3.0},
            {"position": 1.0, "weight": 2.0},
        ],
        "sample_rate": 44100,
        "fft_size": 8192,
        "num_bars": 64,
        "frequency_scale": "linear",
    },
    {
        "name": "linear-narrow-range-with-empty-bars",
        "min_freq": 100.0,
        "max_freq": 200.0,
        "weight_points": [
            {"position": 0.0, "weight": 1.0},
            {"position": 1.0, "weight": 2.0},
        ],
        "sample_rate": 44100,
        "fft_size": 8192,
        "num_bars": 64,
        "frequency_scale": "linear",
    },
    {
        "name": "linear-default-range-and-points",
        "min_freq": 100.0,
        "max_freq": 6300.0,
        "weight_points": legacy_weight_points(),
        "sample_rate": 44100,
        "fft_size": 8192,
        "num_bars": 64,
        "frequency_scale": "linear",
    },
)


# Floor-curve vectors (fft-frequency-projection D-015, D-030): each bar's effective
# floor in dBFS, for fft_layout.js to reproduce. Kept apart from GOLDEN_CASES so
# those stored vectors stay byte-for-byte.
GOLDEN_FLOOR_CASES = (
    {
        "name": "log-default-range-shaped-floor",
        "min_freq": 100.0,
        "max_freq": 6300.0,
        "sample_rate": 44100,
        "fft_size": 8192,
        "num_bars": 64,
        "frequency_scale": "log",
        "noise_floor_dbfs": -65.0,
        "floor_points": [
            {"position": 1.0, "offset_db": -8.0},
            {"position": 0.0, "offset_db": 12.0},
            {"position": 0.3, "offset_db": 0.0},
        ],
    },
    {
        "name": "linear-bass-clamped-at-the-top",
        "min_freq": 20.0,
        "max_freq": 500.0,
        "sample_rate": 44100,
        "fft_size": 8192,
        "num_bars": 64,
        "frequency_scale": "linear",
        "noise_floor_dbfs": -30.0,
        "floor_points": [
            {"position": 0.0, "offset_db": 20.0},
            {"position": 0.5, "offset_db": 0.0},
            {"position": 1.0, "offset_db": -10.0},
        ],
    },
    {
        "name": "log-clamped-at-the-bottom-and-flat-beyond-the-ends",
        "min_freq": 40.0,
        "max_freq": 200.0,
        "sample_rate": 48000,
        "fft_size": 8192,
        "num_bars": 64,
        "frequency_scale": "log",
        "noise_floor_dbfs": -110.0,
        "floor_points": [
            {"position": 0.2, "offset_db": -30.0},
            {"position": 0.8, "offset_db": 0.5},
        ],
    },
    {
        "name": "flat-default",
        "min_freq": 100.0,
        "max_freq": 6300.0,
        "sample_rate": 44100,
        "fft_size": 8192,
        "num_bars": 64,
        "frequency_scale": "linear",
        "noise_floor_dbfs": -65.0,
        "floor_points": [{"position": 0.0, "offset_db": 0.0}],
    },
)


def _floor_vectors() -> list[dict[str, object]]:
    cases = []
    for case in GOLDEN_FLOOR_CASES:
        layout = projection_layout(
            case["min_freq"],
            case["max_freq"],
            DEFAULT_WEIGHT_POINTS,
            case["sample_rate"],
            case["fft_size"],
            case["num_bars"],
            case["frequency_scale"],
        )
        floor = floor_curve_dbfs(
            layout.positions, case["noise_floor_dbfs"], case["floor_points"]
        )
        cases.append({
            "input": dict(case),
            "canonical_floor_points": floor_points_document(case["floor_points"]),
            "floor_dbfs": [float(value) for value in floor],
        })
    return cases


def _golden_vectors() -> dict[str, object]:
    cases = []
    for case in GOLDEN_CASES:
        layout = projection_layout(
            case["min_freq"],
            case["max_freq"],
            case["weight_points"],
            case["sample_rate"],
            case["fft_size"],
            case["num_bars"],
            case.get("frequency_scale", "log"),
        )
        cases.append({
            "input": dict(case),
            "canonical_weight_points": weight_points_document(case["weight_points"]),
            "edges": [float(edge) for edge in layout.edges],
            "bin_counts": list(layout.bin_counts),
            "weights": [float(weight) for weight in layout.weights],
        })
    return {
        "description": (
            "Golden vectors for core.analysis_plan.projection_layout "
            "(web-control-refactor D-023). Regenerate with "
            "RGB_MATRIX_REGENERATE_GOLDEN=1 python -m unittest "
            "tests.test_fft_analysis_plan."
        ),
        "cases": cases,
        "floor_cases": _floor_vectors(),
    }


class WeightPointTests(unittest.TestCase):
    def test_points_are_sorted_and_returned_in_document_form(self) -> None:
        document = weight_points_document([
            {"position": 1, "weight": 2},
            {"position": 0.25, "weight": 0},
        ])

        self.assertEqual(
            document,
            [
                {"position": 0.25, "weight": 0.0},
                {"position": 1.0, "weight": 2.0},
            ],
        )
        self.assertIs(type(document[0]["position"]), float)

    def test_negative_zero_is_canonicalized(self) -> None:
        document = weight_points_document([{"position": -0.0, "weight": -0.0}])

        self.assertEqual(repr(document), repr([{"position": 0.0, "weight": 0.0}]))

    def test_invalid_points_name_the_offending_field(self) -> None:
        cases = (
            ("not a list", "weight_points"),
            ([], "weight_points"),
            ([{"position": index / 16, "weight": 1} for index in range(17)], "weight_points"),
            ([{"position": 0.0}], "weight_points[0]"),
            ([{"position": 0.0, "weight": 1, "hz": 9}], "weight_points[0]"),
            ([[0.0, 1.0]], "weight_points[0]"),
            ([{"position": 0.0, "weight": 1}, {"position": -0.1, "weight": 1}], "weight_points[1].position"),
            ([{"position": 0.5, "weight": 100.5}], "weight_points[0].weight"),
            ([{"position": 0.5, "weight": False}], "weight_points[0].weight"),
            ([{"position": "0.5", "weight": 1}], "weight_points[0].position"),
            ([{"position": 0.5, "weight": float("nan")}], "weight_points[0].weight"),
            ([{"position": 0.5, "weight": 10 ** 400}], "weight_points[0].weight"),
            (
                [
                    {"position": 0.5, "weight": 1},
                    {"position": 0.1, "weight": 1},
                    {"position": 0.5, "weight": 2},
                ],
                "weight_points[2].position",
            ),
        )
        for value, field in cases:
            with self.subTest(value=value), self.assertRaises(WeightPointsError) as caught:
                canonical_weight_points(value)
            self.assertEqual(caught.exception.field, field)

    def test_sixteen_points_and_the_bounds_are_accepted(self) -> None:
        points = [{"position": index / 15, "weight": 100 * (index % 2)} for index in range(16)]

        self.assertEqual(len(canonical_weight_points(points)), 16)

    def test_legacy_pair_samples_the_retired_curve(self) -> None:
        points = legacy_weight_points(0.45, 10.0)

        self.assertEqual(
            [point["position"] for point in points], [0.0, 0.1, 0.3, 0.6, 1.0]
        )
        self.assertEqual(points[0]["weight"], 0.45)
        self.assertEqual(points[-1]["weight"], 10.0)
        self.assertEqual(points[2]["weight"], round(0.45 + 9.55 * 0.3 ** 1.5, 3))
        self.assertEqual(canonical_weight_points(points), DEFAULT_WEIGHT_POINTS)
        with self.assertRaises(WeightPointsError):
            legacy_weight_points(-1.0, 10.0)


class ProjectionLayoutTests(unittest.TestCase):
    def test_layout_is_linear_between_points_and_flat_beyond_them(self) -> None:
        layout = projection_layout(
            200.0,
            8000.0,
            [
                {"position": 0.75, "weight": 3.0},
                {"position": 0.25, "weight": 1.0},
            ],
            48000,
            8192,
            64,
        )
        centers = (layout.edges[:-1] + layout.edges[1:]) / 2
        positions = np.log10(centers / 200.0) / np.log10(8000.0 / 200.0)

        for position, weight in zip(positions, layout.weights):
            if position <= 0.25:
                self.assertEqual(weight, 1.0)
            elif position >= 0.75:
                self.assertEqual(weight, 3.0)
            else:
                self.assertAlmostEqual(weight, 1.0 + 4.0 * (position - 0.25))
        self.assertEqual(len(layout.edges), 65)
        self.assertFalse(layout.edges.flags.writeable)
        self.assertFalse(layout.weights.flags.writeable)

    def test_empty_bars_have_no_fft_bins(self) -> None:
        layout = projection_layout(
            40.0, 200.0, legacy_weight_points(), 44100, 8192, 64
        )

        self.assertIn(0, layout.bin_counts)
        self.assertEqual(sum(layout.bin_counts), sum(len(i) for i in layout.bin_indices))

    def test_plan_uses_the_layout(self) -> None:
        points = ((0.2, 0.5), (0.9, 4.0))
        plan = compile_standard_analysis_plan(
            _candidate(weight_points=points), sample_rate=44_100
        )
        layout = projection_layout(100, 6300, points, 44_100, 8192, 64)

        np.testing.assert_array_equal(
            plan.bin_weights,
            (layout.weights * plan.spectrum_scale).astype(np.float32),
        )
        for actual, expected in zip(plan.bin_indices, layout.bin_indices):
            np.testing.assert_array_equal(actual, expected)

    def test_golden_vectors_match_the_fixture(self) -> None:
        expected = _golden_vectors()
        if os.environ.get("RGB_MATRIX_REGENERATE_GOLDEN") == "1":
            GOLDEN_PATH.parent.mkdir(exist_ok=True)
            GOLDEN_PATH.write_text(json.dumps(expected, indent=1) + "\n")
        fixture = json.loads(GOLDEN_PATH.read_text())

        self.assertEqual(
            [case["input"]["name"] for case in fixture["cases"]],
            [case["name"] for case in GOLDEN_CASES],
        )
        for actual, stored in zip(expected["cases"], fixture["cases"]):
            with self.subTest(case=stored["input"]["name"]):
                self.assertEqual(actual["input"], stored["input"])
                self.assertEqual(
                    actual["canonical_weight_points"],
                    stored["canonical_weight_points"],
                )
                self.assertEqual(actual["bin_counts"], stored["bin_counts"])
                np.testing.assert_allclose(actual["edges"], stored["edges"], rtol=1e-12)
                np.testing.assert_allclose(actual["weights"], stored["weights"], rtol=1e-12)
        empty_case = fixture["cases"][1]
        self.assertIn(0, empty_case["bin_counts"])

    def test_golden_floor_vectors_match_the_fixture(self) -> None:
        fixture = json.loads(GOLDEN_PATH.read_text())
        stored_cases = fixture["floor_cases"]
        self.assertEqual(
            [case["input"]["name"] for case in stored_cases],
            [case["name"] for case in GOLDEN_FLOOR_CASES],
        )
        for actual, stored in zip(_floor_vectors(), stored_cases):
            with self.subTest(case=stored["input"]["name"]):
                self.assertEqual(actual["input"], stored["input"])
                self.assertEqual(
                    actual["canonical_floor_points"], stored["canonical_floor_points"]
                )
                np.testing.assert_allclose(
                    actual["floor_dbfs"], stored["floor_dbfs"], rtol=1e-12
                )
        # The cases reach both clamps and the flat default.
        values = [value for case in stored_cases for value in case["floor_dbfs"]]
        self.assertIn(-20.0, values)
        self.assertIn(-120.0, values)
        self.assertEqual(set(stored_cases[-1]["floor_dbfs"]), {-65.0})


def _empty_bars(layout) -> int:
    return sum(1 for count in layout.bin_counts if count == 0)


class FrequencyScaleLayoutTests(unittest.TestCase):
    """fft-frequency-projection M2 criteria 2-4 (D-019)."""

    def test_linear_edges_positions_and_weights_follow_the_contract(self) -> None:
        points = ((0.0, 1.0), (0.5, 3.0), (1.0, 2.0))
        layout = projection_layout(100, 6300, points, 44_100, 8192, 64, "linear")

        edges = np.linspace(100, 6300, 65)
        np.testing.assert_array_equal(layout.edges, edges)
        frequencies = np.fft.rfftfreq(8192, 1 / 44_100)
        for index, indices in enumerate(layout.bin_indices):
            expected = np.where(
                (frequencies >= edges[index]) & (frequencies < edges[index + 1])
            )[0]
            np.testing.assert_array_equal(indices, expected)
        centers = (edges[:-1] + edges[1:]) / 2
        positions = (centers - 100) / (6300 - 100)
        np.testing.assert_array_equal(
            layout.weights, np.interp(positions, [0.0, 0.5, 1.0], [1.0, 3.0, 2.0])
        )
        self.assertFalse(layout.edges.flags.writeable)
        self.assertFalse(layout.weights.flags.writeable)

    def test_log_is_the_default_and_unchanged(self) -> None:
        implicit = projection_layout(100, 6300, DEFAULT_WEIGHT_POINTS, 44_100, 8192, 64)
        explicit = projection_layout(
            100, 6300, DEFAULT_WEIGHT_POINTS, 44_100, 8192, 64, "log"
        )
        np.testing.assert_array_equal(implicit.edges, explicit.edges)
        np.testing.assert_array_equal(implicit.weights, explicit.weights)
        np.testing.assert_array_equal(
            implicit.edges, np.logspace(np.log10(100), np.log10(6300), 65)
        )

    def test_empty_bar_counts_on_each_scale(self) -> None:
        points = DEFAULT_WEIGHT_POINTS
        cases = (
            (20, 500, "linear", 0),
            (20, 500, "log", 17),
            (100, 200, "linear", 45),
        )
        for low, high, scale, empty in cases:
            with self.subTest(range=(low, high), scale=scale):
                layout = projection_layout(low, high, points, 44_100, 8192, 64, scale)
                self.assertEqual(_empty_bars(layout), empty)

    def test_an_unknown_scale_is_refused(self) -> None:
        for bad in ("mel", "", None):
            with self.subTest(scale=bad), self.assertRaises(AnalysisPlanValidationError):
                projection_layout(100, 6300, DEFAULT_WEIGHT_POINTS, 44_100, 8192, 64, bad)

    def test_candidate_validates_the_scale_and_the_plan_uses_it(self) -> None:
        self.assertEqual(_candidate().frequency_scale, "log")
        for bad in ("Log", "", None, 1):
            with self.subTest(frequency_scale=bad):
                with self.assertRaises(AnalysisPlanValidationError):
                    _candidate(frequency_scale=bad)
        plan = compile_standard_analysis_plan(
            _candidate(frequency_scale="linear"), sample_rate=44_100
        )
        layout = projection_layout(
            100, 6300, DEFAULT_WEIGHT_POINTS, 44_100, 8192, 64, "linear"
        )
        for actual, expected in zip(plan.bin_indices, layout.bin_indices):
            np.testing.assert_array_equal(actual, expected)
        np.testing.assert_array_equal(
            plan.bin_weights,
            (layout.weights * plan.spectrum_scale).astype(np.float32),
        )

    def test_from_settings_reads_the_launch_scale(self) -> None:
        settings = Settings()
        settings.frequency.frequency_scale = "linear"
        candidate = StandardAnalysisCandidate.from_settings(
            settings.audio, settings.frequency, settings.sensitivity, 64
        )
        self.assertEqual(candidate.frequency_scale, "linear")



class AggregationPlanTests(unittest.TestCase):
    """fft-level-controls M4: aggregation picks the plan's full-scale constant."""

    def test_candidate_accepts_only_the_three_methods(self) -> None:
        self.assertEqual(_candidate().aggregation, "mean")
        for aggregation in AGGREGATIONS:
            self.assertEqual(_candidate(aggregation=aggregation).aggregation, aggregation)
        for bad in ("median", "", None, 1):
            with self.subTest(aggregation=bad):
                with self.assertRaises(AnalysisPlanValidationError):
                    _candidate(aggregation=bad)

    def test_config_mirror_matches_the_methods(self) -> None:
        # config can't import core (sounddevice); keep its copy in step.
        self.assertEqual(_AGGREGATIONS, AGGREGATIONS)

    def test_each_method_compiles_its_constant(self) -> None:
        window = np.hanning(512)
        mean_scale = 2.0 / float(np.sum(window))
        for fft_size in (8192, 4096):
            energy_scale = 2.0 / np.sqrt(fft_size * float(np.sum(window * window)))
            for aggregation, scale in (
                ("mean", mean_scale), ("max", mean_scale), ("band_energy", energy_scale),
            ):
                with self.subTest(fft_size=fft_size, aggregation=aggregation):
                    plan = compile_standard_analysis_plan(
                        _candidate(fft_size=fft_size, aggregation=aggregation),
                        sample_rate=44_100,
                    )
                    self.assertEqual(plan.aggregation, aggregation)
                    self.assertAlmostEqual(plan.spectrum_scale, scale, places=15)
                    self.assertEqual(
                        aggregation_scale(aggregation, plan.window, fft_size),
                        plan.spectrum_scale,
                    )
                    layout = projection_layout(
                        100, 6300, DEFAULT_WEIGHT_POINTS, 44_100, fft_size, 64
                    )
                    np.testing.assert_array_equal(
                        plan.bin_weights,
                        (layout.weights * plan.spectrum_scale).astype(np.float32),
                    )

    def test_launch_settings_carry_the_method_into_the_candidate(self) -> None:
        settings = Settings()
        settings.sensitivity.aggregation = "band_energy"
        candidate = StandardAnalysisCandidate.from_settings(
            settings.audio, settings.frequency, settings.sensitivity, 64
        )
        self.assertEqual(candidate.aggregation, "band_energy")


class FloorPointTests(unittest.TestCase):
    """floor_points validation (fft-frequency-projection D-015)."""

    def test_points_are_sorted_and_returned_in_document_form(self) -> None:
        self.assertEqual(
            floor_points_document([
                {"position": 1, "offset_db": -3},
                {"position": 0.25, "offset_db": 4.5},
            ]),
            [
                {"position": 0.25, "offset_db": 4.5},
                {"position": 1.0, "offset_db": -3.0},
            ],
        )
        self.assertEqual(canonical_floor_points(DEFAULT_FLOOR_POINTS), ((0.0, 0.0),))

    def test_the_bounds_and_sixteen_points_are_accepted(self) -> None:
        canonical_floor_points([
            {"position": 0.0, "offset_db": -30.0},
            {"position": 1.0, "offset_db": 30.0},
        ])
        canonical_floor_points([
            {"position": index / 15, "offset_db": 0.0} for index in range(16)
        ])

    def test_invalid_points_name_the_offending_field(self) -> None:
        cases = (
            ("not a list", "floor_points"),
            ([], "floor_points"),
            ([{"position": index / 16, "offset_db": 0} for index in range(17)],
             "floor_points"),
            ([{"position": 0.0}], "floor_points[0]"),
            ([{"position": 0.0, "offset_db": 0, "weight": 1}], "floor_points[0]"),
            ([{"position": 0.0, "weight": 1}], "floor_points[0]"),
            ([0.5], "floor_points[0]"),
            ([{"position": 1.5, "offset_db": 0}], "floor_points[0].position"),
            ([{"position": 0, "offset_db": 0}, {"position": 0.5, "offset_db": 100.1}],
             "floor_points[1].offset_db"),
            ([{"position": 0, "offset_db": -100.5}], "floor_points[0].offset_db"),
            ([{"position": 0, "offset_db": True}], "floor_points[0].offset_db"),
            ([{"position": 0, "offset_db": float("nan")}], "floor_points[0].offset_db"),
            ([{"position": 0.5, "offset_db": 1}, {"position": 0.5, "offset_db": 2}],
             "floor_points[1].position"),
        )
        for value, field in cases:
            with self.subTest(value=value):
                with self.assertRaises(FloorPointsError) as caught:
                    canonical_floor_points(value)
                self.assertEqual(caught.exception.field, field)

    def test_weight_and_floor_errors_are_distinct(self) -> None:
        with self.assertRaises(FloorPointsError):
            canonical_floor_points([{"position": 0, "weight": 1}])
        with self.assertRaises(WeightPointsError) as caught:
            canonical_weight_points([{"position": 0, "offset_db": 1}])
        self.assertNotIsInstance(caught.exception, FloorPointsError)
        self.assertEqual(caught.exception.field, "weight_points[0]")


class FloorCurveCompilationTests(unittest.TestCase):
    """The compiled per-bar floor (fft-frequency-projection D-015, D-030)."""

    SHAPED = ((0.0, 12.0), (0.3, 0.0), (1.0, -8.0))

    def test_the_candidate_validates_the_floor(self) -> None:
        for overrides in (
            {"noise_floor_dbfs": -120.5},
            {"noise_floor_dbfs": -19.0},
            {"noise_floor_dbfs": True},
            {"floor_points": ()},
            {"floor_points": ((1.0, 0.0), (0.0, 0.0))},  # not sorted
            {"floor_points": [{"position": 0.0, "offset_db": 0.0}]},  # not canonical
            {"floor_points": ((0.0, 101.0),)},
        ):
            with self.subTest(overrides=overrides):
                with self.assertRaises(AnalysisPlanValidationError):
                    _candidate(**overrides)

    def test_the_flat_default_is_the_single_floor_in_every_bar(self) -> None:
        for scale in ("log", "linear"):
            for aggregation in AGGREGATIONS:
                with self.subTest(scale=scale, aggregation=aggregation):
                    plan = compile_standard_analysis_plan(
                        _candidate(frequency_scale=scale, aggregation=aggregation),
                        44100,
                    )
                    expected = np.float32(
                        raw_noise_floor(-65.0, plan.spectrum_scale)
                    )
                    self.assertEqual(plan.bar_floor.dtype, np.float32)
                    self.assertEqual(plan.bar_floor.shape, (64,))
                    self.assertFalse(plan.bar_floor.flags.writeable)
                    self.assertTrue(
                        np.array_equal(
                            plan.bar_floor.view(np.uint32),
                            np.full(64, expected).view(np.uint32),
                        )
                    )

    def test_each_bar_takes_the_offset_at_its_weight_position(self) -> None:
        for scale in ("log", "linear"):
            with self.subTest(scale=scale):
                candidate = _candidate(
                    frequency_scale=scale,
                    noise_floor_dbfs=-60.0,
                    floor_points=self.SHAPED,
                )
                plan = compile_standard_analysis_plan(candidate, 44100)
                layout = projection_layout(
                    100, 6300, DEFAULT_WEIGHT_POINTS, 44100, 8192, 64, scale
                )
                offsets = np.interp(layout.positions, [0.0, 0.3, 1.0], [12.0, 0.0, -8.0])
                expected = np.array(
                    [raw_noise_floor(-60.0 + offset, plan.spectrum_scale)
                     for offset in offsets],
                    dtype=np.float32,
                )
                np.testing.assert_array_equal(plan.bar_floor, expected)
                # The weights use the same positions.
                np.testing.assert_allclose(
                    layout.weights,
                    np.interp(
                        layout.positions,
                        [p for p, _w in DEFAULT_WEIGHT_POINTS],
                        [w for _p, w in DEFAULT_WEIGHT_POINTS],
                    ),
                )
                self.assertFalse(layout.positions.flags.writeable)

    def test_the_sum_is_clamped_to_the_floor_bounds(self) -> None:
        positions = np.array([0.0, 0.25, 0.5, 0.75, 1.0])
        np.testing.assert_array_equal(
            floor_curve_dbfs(positions, -30.0, ((0.0, 30.0), (1.0, -30.0))),
            [-20.0, -20.0, -30.0, -45.0, -60.0],
        )
        np.testing.assert_array_equal(
            floor_curve_dbfs(positions, -110.0, ((0.5, -30.0),)),
            [-120.0] * 5,
        )

    def test_from_settings_reads_the_launch_floor(self) -> None:
        settings = Settings()
        settings.sensitivity.noise_floor_dbfs = -50.0
        settings.sensitivity.floor_points = [
            {"position": 1.0, "offset_db": 6.0},
            {"position": 0.0, "offset_db": -6.0},
        ]
        candidate = StandardAnalysisCandidate.from_settings(
            settings.audio, settings.frequency, settings.sensitivity, 64
        )
        self.assertEqual(candidate.noise_floor_dbfs, -50.0)
        self.assertEqual(candidate.floor_points, ((0.0, -6.0), (1.0, 6.0)))
        self.assertEqual(
            Settings().sensitivity.floor_points, [{"position": 0.0, "offset_db": 0.0}]
        )


if __name__ == "__main__":
    unittest.main()
