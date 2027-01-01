"""Hardware-free tests for the Step 3 in-process ordered layer plan."""

from __future__ import annotations

import copy
import math
import inspect
from pathlib import Path
import sys
from types import ModuleType
import unittest

try:
    import numpy as np
except ModuleNotFoundError as exc:
    raise unittest.SkipTest("FFT layer-plan tests require NumPy") from exc

try:
    from PIL import Image as _PillowImage  # noqa: F401
except ModuleNotFoundError:
    _PillowImage = None


FFT_ROOT = Path(__file__).resolve().parent.parent / "my_programs" / "fft_program"
MAIN_PATH = FFT_ROOT / "main.py"
if str(FFT_ROOT) not in sys.path:
    sys.path.insert(0, str(FFT_ROOT))


_sounddevice = ModuleType("sounddevice")
_prior_sounddevice = sys.modules.get("sounddevice")
sys.modules["sounddevice"] = _sounddevice
try:
    from config.settings import Settings  # noqa: E402
    from core.analyzer_registry import (  # noqa: E402
        AnalyzerRegistry,
        STANDARD_ANALYZER_TYPE,
        standard_analyzer_capabilities,
        standard_analyzer_definition,
    )
    from core.layer_plan import (  # noqa: E402
        ActiveLayerPlan,
        CURRENT_BARS_PROJECTION_SETTING_NAMES,
        LayerRuntimeComponents,
        LayerSettingsError,
        compile_current_bars_graph,
        compile_current_bars_layer_plan,
        compile_ordered_layer_plan,
        current_bars_settings_descriptor,
        current_bars_settings_from_runtime,
        normalize_current_bars_settings,
    )
    from core.output import (  # noqa: E402
        DIRECT_OUTPUT_PATH,
        PILLOW_BULK_OUTPUT_PATH,
        compile_pillow_bulk_bars_output,
    )
    from core.runtime_graph import (  # noqa: E402
        LayerCapability,
        LayerDefinition,
        RuntimeCapabilities,
        RuntimeDefinition,
        RuntimeGraphValidationError,
        compile_runtime_graph,
    )
    from core.scaling import ScalingProcessor  # noqa: E402
    from themes import get_theme  # noqa: E402
    from visualizers.bars_unified import BarsUnifiedVisualizer  # noqa: E402
    from visualizers.peaks import draw_peaks  # noqa: E402
finally:
    if _prior_sounddevice is None:
        sys.modules.pop("sounddevice", None)
    else:
        sys.modules["sounddevice"] = _prior_sounddevice


class RecordingAnalyzer:
    def __init__(self, result: np.ndarray) -> None:
        self.result = result
        self.get_calls = 0
        self.release_calls = 0
        self.leased = False

    def setup(self) -> int:
        return 44_100

    def start(self) -> None:
        pass

    def stop(self) -> None:
        pass

    def get_fft_magnitudes(self):
        if self.leased:
            raise RuntimeError("result already leased")
        self.get_calls += 1
        self.leased = True
        return self.result

    def release_fft_magnitudes(self) -> None:
        if not self.leased:
            raise RuntimeError("no result lease")
        self.release_calls += 1
        self.leased = False


class PixelCanvas:
    def __init__(self, width: int, height: int) -> None:
        self.pixels = np.zeros((height, width, 3), dtype=np.uint8)
        self.clear_calls = 0
        self.pixel_calls = 0

    def Clear(self) -> None:
        self.clear_calls += 1
        self.pixels.fill(0)

    def SetPixel(self, x, y, r, g, b) -> None:
        self.pixel_calls += 1
        self.pixels[y, x] = (r, g, b)

    def SetImage(self, *_args, **_kwargs) -> None:
        raise AssertionError("direct output must not call SetImage")


class BulkCanvas:
    def __init__(self, width: int, height: int) -> None:
        self.pixels = np.zeros((height, width, 3), dtype=np.uint8)
        self.set_image_calls = 0
        self.images = []

    def SetImage(self, image, *_args, **_kwargs) -> None:
        self.set_image_calls += 1
        self.images.append(image)
        self.pixels = np.array(image, dtype=np.uint8, copy=True)

    def Clear(self) -> None:
        raise AssertionError("pillow-bulk must clear its reusable image")

    def SetPixel(self, *_args, **_kwargs) -> None:
        raise AssertionError("pillow-bulk must not fall back to SetPixel")


def _standard_definition(settings: Settings, analyzer_id: str):
    return standard_analyzer_definition(
        analyzer_id,
        audio_settings=settings.audio,
        frequency_settings=settings.frequency,
        sensitivity_settings=settings.sensitivity,
        num_bins=4,
    )


def _test_graph(
    layer_specs: tuple[tuple[str, str, bool], ...],
    *,
    analyzer_ids: tuple[str, ...] = ("shared",),
):
    settings = Settings()
    analyzers = tuple(
        _standard_definition(settings, analyzer_id)
        for analyzer_id in analyzer_ids
    )
    capabilities = RuntimeCapabilities(
        analyzers=standard_analyzer_capabilities().analyzers,
        layers=(
            LayerCapability(
                layer_type="recording-layer",
                analyzer_types=frozenset({STANDARD_ANALYZER_TYPE}),
                output_backends=frozenset({DIRECT_OUTPUT_PATH}),
            ),
        ),
    )
    return compile_runtime_graph(
        RuntimeDefinition(
            analyzers=analyzers,
            layers=tuple(
                LayerDefinition(
                    layer_id=layer_id,
                    layer_type="recording-layer",
                    analyzer_id=analyzer_id,
                    visible=visible,
                )
                for layer_id, analyzer_id, visible in layer_specs
            ),
            output_backend=DIRECT_OUTPUT_PATH,
        ),
        capabilities,
    )


def _recording_plan(graph, analyzer, events):
    registry = AnalyzerRegistry(
        graph,
        {STANDARD_ANALYZER_TYPE: lambda _definition: analyzer},
    )
    states = {}

    def factory(definition, _runtime, _backend):
        state = {
            "layer_id": definition.layer_id,
            "prepare_count": 0,
            "result_ids": [],
            "smoothed": np.zeros(4, dtype=np.float32),
        }
        states[definition.layer_id] = state

        def prepare(result):
            state["prepare_count"] += 1
            state["result_ids"].append(id(result))
            np.copyto(state["smoothed"], result)
            events.append(("prepare", definition.layer_id))

        def draw(_canvas):
            events.append(("draw", definition.layer_id))

        return LayerRuntimeComponents(
            presentation_state=state,
            prepare=prepare,
            draw=draw,
            smoothed_bars=lambda: state["smoothed"],
        )

    plan = compile_ordered_layer_plan(
        graph,
        registry,
        {"recording-layer": factory},
        begin_draw=lambda _canvas: events.append(("clear",)),
    )
    return plan, states


class OrderedLayerExecutionTests(unittest.TestCase):
    def test_exact_order_visibility_and_one_shared_analyzer_lease(self) -> None:
        graph = _test_graph(
            (
                ("bottom", "primary", True),
                ("hidden", "alias", False),
                ("top", "alias", True),
            ),
            analyzer_ids=("primary", "alias"),
        )
        analyzer = RecordingAnalyzer(np.arange(4, dtype=np.float32))
        events = []
        plan, states = _recording_plan(graph, analyzer, events)

        actual = plan.prepare_frame()
        plan.draw_frame(object())

        self.assertEqual([layer.layer_id for layer in plan.layers], [
            "bottom", "hidden", "top"
        ])
        self.assertEqual([layer.layer_id for layer in plan.visible_layers], [
            "bottom", "top"
        ])
        self.assertEqual(events, [
            ("prepare", "bottom"),
            ("prepare", "top"),
            ("clear",),
            ("draw", "bottom"),
            ("draw", "top"),
        ])
        self.assertEqual(states["hidden"]["prepare_count"], 0)
        self.assertEqual(analyzer.get_calls, 1)
        self.assertEqual(analyzer.release_calls, 1)
        self.assertFalse(analyzer.leased)
        self.assertIs(actual, states["bottom"]["smoothed"])

    def test_shared_result_keeps_layer_presentation_state_independent(self) -> None:
        graph = _test_graph(
            (("first", "shared", True), ("second", "shared", True))
        )
        analyzer = RecordingAnalyzer(np.ones(4, dtype=np.float32))
        plan, states = _recording_plan(graph, analyzer, [])

        plan.prepare_frame()

        self.assertIsNot(states["first"], states["second"])
        self.assertIsNot(states["first"]["smoothed"], states["second"]["smoothed"])
        self.assertEqual(
            states["first"]["result_ids"],
            states["second"]["result_ids"],
        )
        self.assertEqual(states["first"]["prepare_count"], 1)
        self.assertEqual(states["second"]["prepare_count"], 1)

    def test_analyzer_lease_is_released_when_layer_preparation_fails(self) -> None:
        graph = _test_graph((("broken", "shared", True),))
        analyzer = RecordingAnalyzer(np.ones(4, dtype=np.float32))
        registry = AnalyzerRegistry(
            graph,
            {STANDARD_ANALYZER_TYPE: lambda _definition: analyzer},
        )

        def factory(_definition, _runtime, _backend):
            def fail(_result):
                raise RuntimeError("injected preparation failure")

            return LayerRuntimeComponents(
                presentation_state=object(),
                prepare=fail,
                draw=lambda _canvas: None,
                smoothed_bars=lambda: np.zeros(4, dtype=np.float32),
            )

        plan = compile_ordered_layer_plan(
            graph,
            registry,
            {"recording-layer": factory},
            begin_draw=lambda _canvas: None,
        )

        with self.assertRaisesRegex(RuntimeError, "preparation failure"):
            plan.prepare_frame()

        self.assertEqual(analyzer.release_calls, 1)
        self.assertFalse(analyzer.leased)


class PlanReplacementTests(unittest.TestCase):
    def test_complete_candidate_activates_only_at_next_frame_boundary(self) -> None:
        analyzer = RecordingAnalyzer(np.ones(4, dtype=np.float32))
        first, _ = _recording_plan(
            _test_graph((
                ("bottom", "shared", True),
                ("remove-me", "shared", True),
            )), analyzer, []
        )
        second, _ = _recording_plan(
            _test_graph((
                ("added-top", "shared", True),
                ("bottom", "shared", True),
            )), analyzer, []
        )
        owner = ActiveLayerPlan(first)

        current_frame = owner.begin_frame()
        owner.stage(second)

        self.assertIs(current_frame, first)
        self.assertIs(owner.active, first)
        self.assertIs(owner.pending, second)
        self.assertIs(owner.begin_frame(), second)
        self.assertIs(owner.active, second)
        self.assertIsNone(owner.pending)
        self.assertEqual(
            [layer.layer_id for layer in owner.active.visible_layers],
            ["added-top", "bottom"],
        )

    def test_invalid_candidate_leaves_prior_plan_active(self) -> None:
        analyzer = RecordingAnalyzer(np.ones(4, dtype=np.float32))
        active, _ = _recording_plan(
            _test_graph((("active", "shared", True),)), analyzer, []
        )
        owner = ActiveLayerPlan(active)
        settings = Settings()
        capabilities = RuntimeCapabilities(
            analyzers=standard_analyzer_capabilities().analyzers,
            layers=(
                LayerCapability(
                    layer_type="recording-layer",
                    analyzer_types=frozenset({STANDARD_ANALYZER_TYPE}),
                    output_backends=frozenset({DIRECT_OUTPUT_PATH}),
                ),
            ),
        )

        with self.assertRaises(RuntimeGraphValidationError):
            compile_runtime_graph(
                RuntimeDefinition(
                    analyzers=(_standard_definition(settings, "present"),),
                    layers=(
                        LayerDefinition(
                            "invalid", "recording-layer", "missing"
                        ),
                    ),
                    output_backend=DIRECT_OUTPUT_PATH,
                ),
                capabilities,
            )

        self.assertIs(owner.active, active)
        self.assertIsNone(owner.pending)
        with self.assertRaises(TypeError):
            owner.stage(object())
        self.assertIs(owner.active, active)


def _direct_settings() -> Settings:
    settings = Settings()
    settings.shadow.enabled = False
    settings.peak.enabled = True
    settings.overflow.enabled = True
    settings.color.theme = "ocean"
    return settings


def _bulk_settings() -> Settings:
    settings = Settings()
    settings.shadow.enabled = False
    settings.peak.enabled = False
    settings.overflow.enabled = True
    settings.color.theme = "ocean"
    return settings


def _visualizer(width: int, height: int, settings: Settings):
    visualizer = BarsUnifiedVisualizer(width, height, settings)
    visualizer.set_theme(get_theme("ocean"))
    visualizer.gradient_mode = False
    visualizer.bars_enabled = True
    visualizer.full_mode = False
    return visualizer


def _scaler(settings: Settings, width: int) -> ScalingProcessor:
    return ScalingProcessor(
        settings.scaling,
        settings.smoothing,
        settings.peak,
        width,
    )


class _StepClock:
    """A monotonic clock that advances a fixed step per read."""

    def __init__(self, step: float = 1.0 / 86.0) -> None:
        self.step = step
        self.now = 0.0

    def __call__(self) -> float:
        self.now += self.step
        return self.now


def _current_plan(
    settings: Settings,
    analyzer: RecordingAnalyzer,
    backend: str,
    width: int,
    height: int,
    clock=None,
):
    graph = compile_current_bars_graph(
        audio_settings=settings.audio,
        frequency_settings=settings.frequency,
        sensitivity_settings=settings.sensitivity,
        num_bins=width,
        output_backend=backend,
        # The layer definition is authoritative for presentation, so it must be
        # built from the same settings the legacy reference pipeline uses.
        settings=settings,
    )
    registry = AnalyzerRegistry(
        graph,
        {STANDARD_ANALYZER_TYPE: lambda _definition: analyzer},
    )
    return compile_current_bars_layer_plan(
        graph,
        registry,
        settings=settings,
        width=width,
        height=height,
        clock=clock or _StepClock(),
    )


class CurrentSceneEquivalenceTests(unittest.TestCase):
    def test_direct_bars_and_internal_peaks_exactly_match_legacy_sequence(self) -> None:
        width = height = 8
        legacy_settings = _direct_settings()
        planned_settings = copy.deepcopy(legacy_settings)
        legacy_visualizer = _visualizer(width, height, legacy_settings)
        legacy_scaler = _scaler(legacy_settings, width)
        raw_frames = (
            np.linspace(0.0, 0.7, width, dtype=np.float32),
            np.linspace(0.8, 0.1, width, dtype=np.float32),
        )
        analyzer = RecordingAnalyzer(raw_frames[0])
        plan_clock = _StepClock()
        legacy_clock = _StepClock()
        plan = _current_plan(
            planned_settings,
            analyzer,
            DIRECT_OUTPUT_PATH,
            width,
            height,
            plan_clock,
        )
        legacy_canvas = PixelCanvas(width, height)
        planned_canvas = PixelCanvas(width, height)

        for raw in raw_frames:
            analyzer.result = raw
            _normalized, smoothed, peaks = legacy_scaler.process(raw, legacy_clock())
            legacy_visualizer.draw(legacy_canvas, smoothed, None)
            draw_peaks(
                legacy_canvas,
                peaks,
                legacy_visualizer.theme,
                legacy_settings,
                height,
            )

            actual_smoothed = plan.prepare_frame()
            plan.draw_frame(planned_canvas)

            np.testing.assert_array_equal(actual_smoothed, smoothed)
            np.testing.assert_array_equal(planned_canvas.pixels, legacy_canvas.pixels)

        self.assertEqual(planned_canvas.clear_calls, len(raw_frames))
        self.assertEqual(analyzer.get_calls, len(raw_frames))
        self.assertEqual(analyzer.release_calls, len(raw_frames))
        # The compiler builds every layer's own presentation objects.
        presentation = plan.layers[0].presentation_state
        self.assertIsNot(presentation.visualizer, legacy_visualizer)
        self.assertIsNot(presentation.scaler, legacy_scaler)

    @unittest.skipUnless(_PillowImage is not None, "requires Pillow")
    def test_pillow_bulk_scene_matches_existing_reusable_output(self) -> None:
        width = height = 64
        legacy_settings = _bulk_settings()
        planned_settings = copy.deepcopy(legacy_settings)
        legacy_visualizer = _visualizer(width, height, legacy_settings)
        legacy_scaler = _scaler(legacy_settings, width)
        legacy_output = compile_pillow_bulk_bars_output(
            legacy_visualizer, width, height
        )
        raw = np.linspace(0.0, 1.5, width, dtype=np.float32)
        analyzer = RecordingAnalyzer(raw)
        plan = _current_plan(
            planned_settings,
            analyzer,
            PILLOW_BULK_OUTPUT_PATH,
            width,
            height,
        )
        legacy_canvas = BulkCanvas(width, height)
        planned_canvas = BulkCanvas(width, height)

        _normalized, smoothed, _peaks = legacy_scaler.process(raw, _StepClock()())
        legacy_output.draw(legacy_canvas, smoothed, None)
        plan.prepare_frame()
        plan.draw_frame(planned_canvas)

        np.testing.assert_array_equal(planned_canvas.pixels, legacy_canvas.pixels)
        self.assertEqual(planned_canvas.set_image_calls, 1)
        self.assertEqual(len(planned_canvas.images), 1)


class LayerPlanHotPathTests(unittest.TestCase):
    def test_backend_and_registry_work_are_compiled_outside_main_loop(self) -> None:
        source = MAIN_PATH.read_text(encoding="utf-8")
        setup, loop = source.split("            while True:", maxsplit=1)

        self.assertIn("current_bars_runtime_definition(", setup)
        self.assertIn("compile_runtime_graph(", setup)
        self.assertIn("compile_layer_plan(", setup)
        self.assertIn("ActiveLayerPlan(initial_layer_plan)", setup)
        self.assertIn("frame_plan.prepare_frame()", loop)
        self.assertIn("frame_plan.draw_frame(app.canvas)", loop)
        # D-016: the launch structure is applied after audio setup, before the
        # control listener can start a transaction and before the first frame.
        launch = setup.index("apply_launch_structure(")
        self.assertLess(setup.index("with ShutdownSignalHandler(), capture:"), launch)
        self.assertLess(launch, setup.index("runtime_thread.start()"))
        self.assertNotIn("apply_launch_structure(", loop)
        for forbidden in (
            "current_bars_runtime_definition(",
            "compile_runtime_graph(",
            "compile_layer_plan(",
            "compile_current_bars_layer_plan(",
            "analyzer_registry.resolve(",
            "OUTPUT_PATH_ENVIRONMENT",
            "PILLOW_BULK_OUTPUT_PATH",
        ):
            self.assertNotIn(forbidden, loop)

    def test_frame_methods_do_not_build_commands_or_resolve_control_ids(self) -> None:
        prepare_source = inspect.getsource(
            sys.modules["core.layer_plan"].OrderedLayerPlan.prepare_frame
        )
        draw_source = inspect.getsource(
            sys.modules["core.layer_plan"].OrderedLayerPlan.draw_frame
        )

        for forbidden in (
            "resolve(",
            "compile_",
            "LayerRuntimeComponents(",
            "dict(",
            "command",
            "compositor",
            "output_backend ==",
        ):
            self.assertNotIn(forbidden, prepare_source)
            self.assertNotIn(forbidden, draw_source)


class CurrentBarsDescriptorTests(unittest.TestCase):
    def test_every_field_has_help_and_the_defaults_normalize(self) -> None:
        descriptor = current_bars_settings_descriptor()
        fields = descriptor["fields"]
        for field in fields:
            with self.subTest(field=field["name"]):
                self.assertIsInstance(field.get("help"), str)
                self.assertTrue(field["help"].strip())
        defaults = {field["name"]: field["default"] for field in fields}
        self.assertEqual(normalize_current_bars_settings(defaults, DIRECT_OUTPUT_PATH), defaults)
        self.assertEqual(defaults, current_bars_settings_from_runtime(Settings()))

    def test_new_layers_use_the_requested_level_and_motion_defaults(self) -> None:
        defaults = {
            field["name"]: field["default"]
            for field in current_bars_settings_descriptor()["fields"]
        }
        self.assertEqual(
            {
                name: defaults[name]
                for name in (
                    "gain",
                    "response_curve",
                    "auto_level_headroom",
                    "auto_level_attack_seconds",
                    "auto_level_release_seconds",
                    "smoothing_rise_seconds",
                    "smoothing_fall_seconds",
                )
            },
            {
                "gain": 1.5,
                "response_curve": 1.0,
                "auto_level_headroom": 2.0,
                "auto_level_attack_seconds": 20.0,
                "auto_level_release_seconds": 10.0,
                "smoothing_rise_seconds": 0.2,
                "smoothing_fall_seconds": 0.2,
            },
        )

    def test_every_field_has_a_known_group_and_a_label(self) -> None:
        # M5 slice 1 criterion 4 (D-053): the page draws headings and names from
        # the descriptor alone.
        descriptor = current_bars_settings_descriptor()
        group_ids = [group["id"] for group in descriptor["groups"]]
        self.assertEqual(
            group_ids,
            ["analysis", "range", "level", "look", "peaks", "motion", "dynamic", "particles"],
        )
        self.assertTrue(all(group["label"].strip() for group in descriptor["groups"]))
        labels = []
        for field in descriptor["fields"]:
            with self.subTest(field=field["name"]):
                self.assertIn(field["group"], group_ids)
                self.assertTrue(field["label"].strip())
                labels.append(field["label"])
        self.assertEqual(len(labels), len(set(labels)))
        used = {field["group"] for field in descriptor["fields"]}
        self.assertEqual(used, set(group_ids))

    def test_show_conditions_name_real_fields_and_allowed_values(self) -> None:
        fields = {
            field["name"]: field
            for field in current_bars_settings_descriptor()["fields"]
        }
        conditional = {
            name: field["shown_when"]
            for name, field in fields.items()
            if "shown_when" in field
        }
        self.assertEqual(
            {name: condition["field"] for name, condition in conditional.items()},
            {
                "sound_part_strength": "sound_part",
                "analysis_window": "analysis_method",
                "window_cycles": "analysis_method",
                "peak_color_mode": "peak_enabled",
                "peak_hold_seconds": "peak_enabled",
                "peak_fall_rate": "peak_enabled",
                "auto_level_headroom": "auto_level",
                "auto_level_attack_seconds": "auto_level",
                "auto_level_release_seconds": "auto_level",
                "auto_level_max_boost_db": "auto_level",
                "dynamic_cycle_speed": "theme",
                "dynamic_frozen": "theme",
                "rotation_enabled": "theme",
                "rotation_themes": "rotation_enabled",
                "rotation_change": "rotation_enabled",
                "rotation_seconds": "rotation_change",
                "rotation_fade_seconds": "rotation_enabled",
                "average_strength": "average_window",
                "aggregation": "frequency_scale",
                "floor_points": "frequency_scale",
                "weight_points": "frequency_scale",
                "particle_count": "particles_enabled",
                "particle_radius": "particles_enabled",
                "particle_color": "particles_enabled",
                "particle_theme": "particle_color",
                "particle_gravity": "particles_enabled",
                "particle_kick": "particles_enabled",
                "particle_bounce": "particles_enabled",
                "particle_slide": "particles_enabled",
                "particle_scatter": "particles_enabled",
                "particle_fade_seconds": "particles_enabled",
                "particle_interact": "particles_enabled",
            },
        )
        # Those that name what hides them: the display's own colors, no average, and the whole sound.
        self.assertEqual(conditional.pop("rotation_enabled")["except"],
                         ["display_color_1", "display_color_2", "display_color_3", "display_color_4"])
        self.assertEqual(conditional.pop("average_strength"), {"field": "average_window", "except": ["off"]})
        self.assertEqual(conditional.pop("sound_part_strength"), {"field": "sound_part", "except": ["everything"]})
        for name, condition in conditional.items():
            with self.subTest(field=name):
                self.assertEqual(set(condition) - {"or"}, {"field", "values"})
                target = fields[condition["field"]]
                self.assertNotEqual(condition["field"], name)
                # One chain, which the page follows: a hidden condition hides both.
                if name != "particle_theme" and not name.startswith("rotation_"):
                    self.assertNotIn("shown_when", target)
                self.assertTrue(condition["values"])
                if target["type"] == "boolean":
                    allowed = [True, False]
                elif target["type"] == "choice":
                    allowed = target["choices"]
                elif target["type"] == "integer":
                    allowed = list(range(target["min"], target["max"] + 1))
                else:
                    self.fail(f"{name} depends on a {target['type']} field")
                for value in condition["values"]:
                    self.assertIn(value, allowed)
        self.assertEqual(
            fields["dynamic_frozen"]["shown_when"]["values"],
            ["dynamic", "dynamic_lateral_gradient"],
        )
        self.assertEqual(fields["dynamic_frozen"]["shown_when"]["or"],
                         {"field": "rotation_themes", "values": ["dynamic", "dynamic_lateral_gradient"]})

    def test_weight_points_field_describes_its_items(self) -> None:
        fields = {
            field["name"]: field
            for field in current_bars_settings_descriptor()["fields"]
        }
        self.assertNotIn("low_freq_weight", fields)
        self.assertNotIn("high_freq_weight", fields)
        points = fields["weight_points"]
        self.assertEqual(points["type"], "points")
        self.assertEqual((points["min_items"], points["max_items"]), (1, 16))
        self.assertEqual(
            [
                (item["name"], item["min"], item["max"], bool(item["help"]))
                for item in points["item_fields"]
            ],
            [("position", 0.0, 1.0, True), ("weight", 0.0, 100.0, True)],
        )
        self.assertEqual(
            [point["position"] for point in points["default"]],
            [0.0, 0.1, 0.3, 0.6, 1.0],
        )



class CurveSpreadAggregationFieldTests(unittest.TestCase):
    """fft-level-controls M4 criterion 8 (D-039, D-040)."""

    def setUp(self) -> None:
        self.fields = {
            field["name"]: field
            for field in current_bars_settings_descriptor()["fields"]
        }
        self.defaults = current_bars_settings_from_runtime(Settings())

    def test_the_four_fields_have_their_bounds_defaults_and_groups(self) -> None:
        expected = {
            "response_curve": ("level", "number", 0.25, 4.0, 1.0),
            "average_strength": ("look", "number", 0.0, 1.0, 1.0),
        }
        for name, (group, kind, low, high, default) in expected.items():
            with self.subTest(field=name):
                field = self.fields[name]
                self.assertEqual(
                    (field["group"], field["type"], field["min"], field["max"], field["default"]),
                    (group, kind, low, high, default),
                )
        aggregation = self.fields["aggregation"]
        self.assertEqual(
            (aggregation["group"], aggregation["type"], aggregation["choices"], aggregation["default"]),
            ("range", "choice", ["mean", "band_energy", "max"], "mean"),
        )
        names = [field["name"] for field in current_bars_settings_descriptor()["fields"]]
        self.assertEqual(names.index("response_curve"), names.index("gain") + 1)

    def test_bad_values_fail_naming_the_field(self) -> None:
        cases = (
            ("sound_part", "bass"),
            ("sound_part", True),
            ("sound_part_strength", 1.5),
            ("sound_part_strength", "1"),
            ("average_window", "4"),
            ("average_window", 5),
            ("average_window", True),
            ("average_window", ["5"]),
            ("average_strength", 1.5),
            ("average_strength", "1"),
            ("response_curve", 0.2),
            ("response_curve", 4.5),
            ("aggregation", "median"),
            ("aggregation", 1),
        )
        for name, value in cases:
            with self.subTest(field=name, value=value):
                with self.assertRaises(LayerSettingsError) as caught:
                    normalize_current_bars_settings(
                        {**self.defaults, name: value}, DIRECT_OUTPUT_PATH
                    )
                self.assertEqual(caught.exception.field, name)

    def test_a_settings_file_window_that_is_not_there_fails(self) -> None:
        settings = Settings()
        settings.smoothing.average_window = 5
        with self.assertRaises(LayerSettingsError) as caught:
            normalize_current_bars_settings(
                current_bars_settings_from_runtime(settings), DIRECT_OUTPUT_PATH
            )
        self.assertEqual(caught.exception.field, "average_window")

    def test_the_launch_layer_takes_the_settings_files_aggregation(self) -> None:
        settings = Settings()
        settings.sensitivity.aggregation = "band_energy"
        self.assertEqual(
            current_bars_settings_from_runtime(settings)["aggregation"], "band_energy"
        )

    def test_only_range_floor_aggregation_points_and_scale_pick_a_projection(self) -> None:
        self.assertEqual(
            CURRENT_BARS_PROJECTION_SETTING_NAMES,
            (
                "min_freq", "max_freq", "noise_floor_dbfs", "aggregation",
                "weight_points", "frequency_scale", "floor_points",
            ),
        )

    def test_layer_settings_reach_the_scaler(self) -> None:
        from core.layer_plan import _settings_for_layer

        normalized = normalize_current_bars_settings(
            {**self.defaults, "response_curve": 0.5, "average_window": "5", "average_strength": 0.7},
            DIRECT_OUTPUT_PATH,
        )
        settings = _settings_for_layer(Settings(), normalized)
        self.assertEqual(settings.scaling.response_curve, 0.5)
        self.assertEqual(settings.smoothing.average_window, "5")
        self.assertEqual(settings.smoothing.average_strength, 0.7)


class FrequencyScaleFieldTests(unittest.TestCase):
    """fft-frequency-projection M2 criteria 1 and 6 (D-019, D-023)."""

    def setUp(self) -> None:
        self.descriptor_fields = current_bars_settings_descriptor()["fields"]
        self.defaults = current_bars_settings_from_runtime(Settings())

    def test_the_descriptor_offers_log_linear_and_notes_after_max_hz(self) -> None:
        names = [field["name"] for field in self.descriptor_fields]
        self.assertEqual(names.index("frequency_scale"), names.index("max_freq") + 1)
        field = self.descriptor_fields[names.index("frequency_scale")]
        self.assertEqual(
            (field["label"], field["group"], field["type"], field["choices"], field["default"]),
            ("Bars show", "range", "choice", ["log", "linear", "notes"], "log"),
        )
        # The help explains each and recommends none (D-001).
        self.assertEqual(set(field["choice_help"]), set(field["choices"]))
        self.assertEqual(set(field["choice_labels"]), set(field["choices"]))
        points = self.descriptor_fields[names.index("weight_points")]
        position = next(item for item in points["item_fields"] if item["name"] == "position")
        self.assertNotIn("log-spaced", position["help"])
        self.assertIn("as the bars are", position["help"])

    def test_the_launch_default_is_log_and_every_choice_validates(self) -> None:
        self.assertEqual(Settings().frequency.frequency_scale, "log")
        self.assertEqual(self.defaults["frequency_scale"], "log")
        for scale in ("log", "linear", "notes"):
            with self.subTest(scale=scale):
                normalized = normalize_current_bars_settings(
                    {**self.defaults, "frequency_scale": scale}, DIRECT_OUTPUT_PATH
                )
                self.assertEqual(normalized["frequency_scale"], scale)

    def test_bad_values_fail_naming_the_field(self) -> None:
        for bad in ("Log", "logarithmic", "", 1, None, True, ["log"]):
            with self.subTest(value=bad):
                with self.assertRaises(LayerSettingsError) as caught:
                    normalize_current_bars_settings(
                        {**self.defaults, "frequency_scale": bad}, DIRECT_OUTPUT_PATH
                    )
                self.assertEqual(caught.exception.field, "frequency_scale")

    def test_a_document_without_the_scale_is_refused(self) -> None:
        # The runtime stays strict; older documents get log on the page (D-014).
        settings = dict(self.defaults)
        del settings["frequency_scale"]
        with self.assertRaisesRegex(LayerSettingsError, "missing.*frequency_scale"):
            normalize_current_bars_settings(settings, DIRECT_OUTPUT_PATH)

    def test_a_settings_file_scale_reaches_the_launch_layer_or_fails(self) -> None:
        settings = Settings()
        settings.frequency.frequency_scale = "linear"
        layer = current_bars_settings_from_runtime(settings)
        self.assertEqual(
            normalize_current_bars_settings(layer, DIRECT_OUTPUT_PATH)["frequency_scale"],
            "linear",
        )
        settings.frequency.frequency_scale = "mel"
        with self.assertRaises(LayerSettingsError) as caught:
            normalize_current_bars_settings(
                current_bars_settings_from_runtime(settings), DIRECT_OUTPUT_PATH
            )
        self.assertEqual(caught.exception.field, "frequency_scale")



class FloorPointsFieldTests(unittest.TestCase):
    """fft-frequency-projection M5 criteria 1 and 7 (D-015)."""

    def setUp(self) -> None:
        self.descriptor_fields = current_bars_settings_descriptor()["fields"]
        self.defaults = current_bars_settings_from_runtime(Settings())

    def test_the_descriptor_offers_floor_points_after_the_noise_floor(self) -> None:
        names = [field["name"] for field in self.descriptor_fields]
        self.assertEqual(names.index("floor_points"), names.index("noise_floor_dbfs") + 1)
        field = self.descriptor_fields[names.index("floor_points")]
        self.assertEqual(
            (field["label"], field["group"], field["type"], field["min_items"],
             field["max_items"], field["default"]),
            ("Floor points", "range", "points", 1, 16,
             [{"position": 0.0, "offset_db": 0.0}]),
        )
        items = {item["name"]: item for item in field["item_fields"]}
        self.assertEqual(set(items), {"position", "offset_db"})
        self.assertEqual((items["offset_db"]["min"], items["offset_db"]["max"]), (-100.0, 100.0))
        self.assertEqual((items["position"]["min"], items["position"]["max"]), (0.0, 1.0))
        self.assertIn("-120 and -20 dBFS", field["help"])

    def test_the_launch_default_is_flat_and_points_are_sorted(self) -> None:
        self.assertEqual(self.defaults["floor_points"], [{"position": 0.0, "offset_db": 0.0}])
        normalized = normalize_current_bars_settings(
            {**self.defaults, "floor_points": [
                {"position": 1, "offset_db": 5},
                {"position": 0, "offset_db": -5},
            ]},
            DIRECT_OUTPUT_PATH,
        )
        self.assertEqual(
            normalized["floor_points"],
            [{"position": 0.0, "offset_db": -5.0}, {"position": 1.0, "offset_db": 5.0}],
        )

    def test_bad_points_fail_naming_the_field(self) -> None:
        cases = (
            ([], "floor_points"),
            ([{"position": 0.0, "offset_db": 101}], "floor_points[0].offset_db"),
            ([{"position": 0.0, "weight": 1}], "floor_points[0]"),
            ([{"position": 0.2, "offset_db": 0}, {"position": 0.2, "offset_db": 1}],
             "floor_points[1].position"),
        )
        for value, field in cases:
            with self.subTest(value=value):
                with self.assertRaises(LayerSettingsError) as caught:
                    normalize_current_bars_settings(
                        {**self.defaults, "floor_points": value}, DIRECT_OUTPUT_PATH
                    )
                self.assertEqual(caught.exception.field, field)

    def test_a_document_without_floor_points_is_refused(self) -> None:
        # The runtime stays strict; older documents get the flat default on the page.
        settings = dict(self.defaults)
        del settings["floor_points"]
        with self.assertRaisesRegex(LayerSettingsError, "missing.*floor_points"):
            normalize_current_bars_settings(settings, DIRECT_OUTPUT_PATH)

    def test_a_settings_file_floor_reaches_the_launch_layer(self) -> None:
        settings = Settings()
        settings.sensitivity.floor_points = [{"position": 0.5, "offset_db": 3}]
        layer = current_bars_settings_from_runtime(settings)
        self.assertEqual(layer["floor_points"], [{"position": 0.5, "offset_db": 3.0}])
        settings.sensitivity.floor_points = [{"position": 0.5, "offset_db": 101}]
        with self.assertRaises(ValueError):
            current_bars_settings_from_runtime(settings)



class LayerBrightnessFieldTests(unittest.TestCase):
    """fft-frequency-projection M8 criteria 1-3 and 5-6 (D-009, D-017, D-036, D-037)."""

    def setUp(self) -> None:
        self.descriptor_fields = current_bars_settings_descriptor()["fields"]
        self.defaults = current_bars_settings_from_runtime(Settings())

    def test_the_descriptor_offers_brightness_after_the_theme(self) -> None:
        names = [field["name"] for field in self.descriptor_fields]
        self.assertEqual(names.index("brightness"), names.index("theme") + 1)
        field = self.descriptor_fields[names.index("brightness")]
        self.assertEqual(
            (field["label"], field["group"], field["type"], field["min"], field["max"],
             field["default"], field["display"]),
            ("Layer brightness", "look", "number", 0.1, 1.0, 1.0,
             {"scale": 100, "unit": "%", "step": 5}),
        )
        self.assertEqual(
            field["help"],
            "Scales this layer's colors, peaks included. It doesn't change bar height. "
            "100 % is the theme's own colors; the panel's LED brightness still applies on top.",
        )

    def test_the_launch_default_is_full_and_the_range_validates(self) -> None:
        self.assertEqual(Settings().color.brightness_boost, 1.0)
        self.assertEqual(self.defaults["brightness"], 1.0)
        self.assertEqual(len(self.defaults), 53)
        for value in (0.1, 0.37, 0.55, 1.0, 1):
            with self.subTest(value=value):
                normalized = normalize_current_bars_settings(
                    {**self.defaults, "brightness": value}, DIRECT_OUTPUT_PATH
                )
                self.assertEqual(normalized["brightness"], float(value))
                self.assertIsInstance(normalized["brightness"], float)

    def test_bad_values_fail_naming_the_field(self) -> None:
        for bad in (0, 0.0, 0.09, 1.01, 1.2, -1, True, False, "1", None, [1.0],
                    math.nan, math.inf):
            with self.subTest(value=bad):
                with self.assertRaises(LayerSettingsError) as caught:
                    normalize_current_bars_settings(
                        {**self.defaults, "brightness": bad}, DIRECT_OUTPUT_PATH
                    )
                self.assertEqual(caught.exception.field, "brightness")

    def test_a_document_without_brightness_is_refused(self) -> None:
        # The runtime stays strict; older documents get 1.0 on the page.
        settings = dict(self.defaults)
        del settings["brightness"]
        with self.assertRaisesRegex(LayerSettingsError, "missing.*brightness"):
            normalize_current_bars_settings(settings, DIRECT_OUTPUT_PATH)

    def test_a_settings_file_brightness_reaches_the_launch_layer_or_fails(self) -> None:
        # D-037: the launch layer reads color.brightness_boost uncast; a boost
        # above 1 is refused rather than clamped.
        settings = Settings()
        settings.color.brightness_boost = 0.5
        layer = current_bars_settings_from_runtime(settings)
        self.assertEqual(
            normalize_current_bars_settings(layer, DIRECT_OUTPUT_PATH)["brightness"], 0.5
        )
        settings.color.brightness_boost = 1.2
        with self.assertRaises(LayerSettingsError) as caught:
            normalize_current_bars_settings(
                current_bars_settings_from_runtime(settings), DIRECT_OUTPUT_PATH
            )
        self.assertEqual(caught.exception.field, "brightness")

    def test_brightness_is_presentation_not_projection(self) -> None:
        self.assertNotIn("brightness", CURRENT_BARS_PROJECTION_SETTING_NAMES)

    def test_the_layer_theme_is_built_at_the_layer_brightness(self) -> None:
        from core.layer_plan import _presentation_objects
        from core.shared_colors import SharedColors, default_shared_colors

        shared = SharedColors(default_shared_colors())
        base = Settings()
        normalized = normalize_current_bars_settings(
            {**self.defaults, "brightness": 0.4}, DIRECT_OUTPUT_PATH
        )
        _settings, visualizer = _presentation_objects(normalized, base, 8, 8, shared)
        self.assertEqual(visualizer.theme.brightness_boost, 0.4)
        # The launch-wide value no longer reaches a layer's theme.
        base.color.brightness_boost = 0.7
        _settings, visualizer = _presentation_objects(normalized, base, 8, 8, shared)
        self.assertEqual(visualizer.theme.brightness_boost, 0.4)


class LayerBrightnessSceneTests(unittest.TestCase):
    """fft-frequency-projection M8 criteria 4 and 5: the rendered layer is dimmed."""

    def _direct_scene(self, brightness: float, *, shadow: bool, mode: str):
        width = height = 8
        settings = _direct_settings()
        settings.shadow.enabled = shadow
        settings.peak.color_mode = mode
        settings.color.brightness_boost = brightness
        raw_frames = (
            np.linspace(0.0, 1.4, width, dtype=np.float32),
            np.linspace(0.9, 0.0, width, dtype=np.float32),
            np.zeros(width, dtype=np.float32),
        )
        analyzer = RecordingAnalyzer(raw_frames[0])
        plan = _current_plan(settings, analyzer, DIRECT_OUTPUT_PATH, width, height)

        legacy_settings = copy.deepcopy(settings)
        legacy = BarsUnifiedVisualizer(width, height, legacy_settings)
        legacy.set_theme(get_theme("ocean", brightness_boost=brightness))
        legacy.overflow_mode = True
        legacy_scaler = _scaler(legacy_settings, width)
        clock = _StepClock()

        frames = []
        for raw in raw_frames:
            analyzer.result = raw
            planned = PixelCanvas(width, height)
            plan.prepare_frame()
            plan.draw_frame(planned)
            expected = PixelCanvas(width, height)
            _normalized, smoothed, peaks = legacy_scaler.process(raw, clock())
            legacy.draw(expected, smoothed, None)
            draw_peaks(expected, peaks, legacy.theme, legacy_settings, height)
            frames.append((planned.pixels, expected.pixels))
        return frames

    def test_direct_bars_shadows_and_peaks_are_dimmed_and_full_is_unchanged(self) -> None:
        for mode in ("white", "bar", "contrast", "peak"):
            for shadow in (False, True):
                with self.subTest(mode=mode, shadow=shadow):
                    half = self._direct_scene(0.5, shadow=shadow, mode=mode)
                    full = self._direct_scene(1.0, shadow=shadow, mode=mode)
                    for planned, expected in half + full:
                        np.testing.assert_array_equal(planned, expected)
                    for planned, _expected in half:
                        self.assertLessEqual(int(planned.max()), int(255 * 0.5))
                    self.assertGreater(max(int(planned.max()) for planned, _ in half), 0)
                    self.assertGreater(
                        max(int(planned.max()) for planned, _ in full), int(255 * 0.5)
                    )

    def test_pillow_bulk_fixes_brightness_at_full(self) -> None:
        # D-038: pillow-bulk paints every layer from one table compiled from the
        # first layer's theme, so brightness is a backend constraint there.
        descriptor = current_bars_settings_descriptor()
        self.assertEqual(
            descriptor["backend_constraints"][PILLOW_BULK_OUTPUT_PATH]["brightness"], 1.0
        )
        bulk = current_bars_settings_from_runtime(_bulk_settings())
        bulk.update(descriptor["backend_constraints"][PILLOW_BULK_OUTPUT_PATH])
        self.assertEqual(
            normalize_current_bars_settings(bulk, PILLOW_BULK_OUTPUT_PATH)["brightness"], 1.0
        )
        with self.assertRaises(LayerSettingsError) as caught:
            normalize_current_bars_settings(
                {**bulk, "brightness": 0.5}, PILLOW_BULK_OUTPUT_PATH
            )
        self.assertEqual(caught.exception.field, "brightness")
        self.assertEqual(
            normalize_current_bars_settings(
                {**bulk, "brightness": 0.5}, DIRECT_OUTPUT_PATH
            )["brightness"],
            0.5,
        )

if __name__ == "__main__":
    unittest.main()
