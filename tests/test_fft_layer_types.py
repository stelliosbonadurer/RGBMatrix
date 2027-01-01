"""Pluggable FFT layer types (music-automata M1, D-009–D-011).

A test-only second type (``tests/fft_test_layer_type.py``) goes through the same
table, validation, compiler, snapshot, and preset store as ``current-bars``.
Production still offers only ``current-bars``.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import threading
import time
from types import ModuleType
import unittest

try:
    import numpy as np
except ModuleNotFoundError as exc:
    raise unittest.SkipTest("FFT layer type tests require NumPy") from exc


ROOT = Path(__file__).resolve().parent.parent
FFT_ROOT = ROOT / "my_programs" / "fft_program"
if str(FFT_ROOT) not in sys.path:
    sys.path.insert(0, str(FFT_ROOT))

# Same stub as the structural tests, so core.audio imports without PortAudio.
_sounddevice = ModuleType("sounddevice")
_sounddevice.query_devices = lambda *_args, **_kwargs: {
    "name": "test input",
    "default_samplerate": 44_100,
}
_sounddevice.InputStream = object
_prior_sounddevice = sys.modules.get("sounddevice")
sys.modules["sounddevice"] = _sounddevice
try:
    from config import Settings  # noqa: E402
    from core.analyzer_registry import (  # noqa: E402
        AnalyzerRegistry,
        STANDARD_ANALYZER_TYPE,
    )
    from core.layer_plan import (  # noqa: E402
        ActiveLayerPlan,
        CURRENT_BARS,
        LayerPlanCompilationError,
        compile_layer_plan,
        current_bars_runtime_capabilities,
        current_bars_runtime_definition,
        current_bars_settings_from_runtime,
        runtime_capabilities,
    )
    from core.layer_types import (  # noqa: E402
        PRODUCTION_LAYER_TYPES,
        production_runtime_capabilities,
    )
    from core.album_art_layer import ALBUM_ART  # noqa: E402
    from core.clock_layer import CLOCK  # noqa: E402
    from core.music_automata import MUSIC_AUTOMATA  # noqa: E402
    from core.notes_layer import NOTES  # noqa: E402
    from core.output import DIRECT_OUTPUT_PATH, PILLOW_BULK_OUTPUT_PATH  # noqa: E402
    from core.runtime_graph import (  # noqa: E402
        MAX_RUNTIME_LAYERS,
        compile_runtime_graph,
        runtime_capabilities_to_dict,
    )
    from matrix_controller.presets import PresetStore  # noqa: E402
    from matrix_controller.runtime_transport import FrameBoundaryRuntimeBridge  # noqa: E402
    from matrix_controller.web_service import validate_launch_structure  # noqa: E402
    from runtime_control import FftRuntimeController  # noqa: E402
    from structural_control import (  # noqa: E402
        PreparedStructuralPlan,
        StructuralRuntimeCoordinator,
        StructuralValidationError,
        structure_document_to_definition,
    )
    from tests.fft_test_layer_type import (  # noqa: E402
        TEST_DOTS,
        TEST_DOTS_LAYER_TYPE,
        TestDotsPresentation,
        test_dots_layer,
        test_dots_settings_descriptor,
    )
finally:
    if _prior_sounddevice is None:
        sys.modules.pop("sounddevice", None)
    else:
        sys.modules["sounddevice"] = _prior_sounddevice


WIDTH = 8
LAYER_TYPES = (CURRENT_BARS, TEST_DOTS)


class _Analyzer:
    def __init__(self, width: int) -> None:
        self.result = np.linspace(0.0, 1.0, width, dtype=np.float32)
        self.get_calls = 0
        self.release_calls = 0
        self.projections = []

    def setup(self): return 44_100
    def start(self): pass
    def stop(self): pass

    def get_fft_magnitudes(self):
        self.get_calls += 1
        return self.result

    def release_fft_magnitudes(self):
        self.release_calls += 1

    def create_projection(self, candidate, analysis=None, *, idle=False):
        projection = _Analyzer(len(self.result))
        self.projections.append(projection)
        return projection

    def remove_projection(self, projection):
        self.projections.remove(projection)


class _OrderCanvas:
    """Records which color wrote each SetPixel, in call order."""

    def __init__(self) -> None:
        self.clear_calls = 0
        self.writes = []

    def Clear(self): self.clear_calls += 1

    def SetPixel(self, x, y, r, g, b):
        self.writes.append((x, y, (r, g, b)))


def _bars_layer(settings, layer_id="bars", visible=True):
    return {
        "layer_id": layer_id,
        "layer_type": "current-bars",
        "analyzer_id": "main-audio",
        "visible": visible,
        "settings": dict(settings),
    }


def _document(layers, backend=DIRECT_OUTPUT_PATH):
    return {"output_backend": backend, "layers": list(layers)}


class _Runtime:
    """The default one-bars-layer launch, as main.py builds it, with a test table."""

    def __init__(self, layer_types=LAYER_TYPES, backend=DIRECT_OUTPUT_PATH) -> None:
        self.layer_types = layer_types
        self.settings = Settings()
        self.settings.shadow.enabled = False
        self.settings.peak.enabled = False
        self.width = 64 if backend == PILLOW_BULK_OUTPUT_PATH else WIDTH
        self.definition = current_bars_runtime_definition(
            audio_settings=self.settings.audio,
            frequency_settings=self.settings.frequency,
            sensitivity_settings=self.settings.sensitivity,
            num_bins=self.width,
            output_backend=backend,
            layer_settings=current_bars_settings_from_runtime(self.settings),
        )
        self.bars_settings = dict(self.definition.layers[0].settings)
        self.capabilities = runtime_capabilities(layer_types)
        graph = compile_runtime_graph(self.definition, self.capabilities)
        self.analyzer = _Analyzer(self.width)
        self.registry = AnalyzerRegistry(
            graph, {STANDARD_ANALYZER_TYPE: lambda _definition: self.analyzer}
        )
        self.plan = compile_layer_plan(
            graph, self.registry, layer_types,
            settings=self.settings, width=self.width, height=self.width,
        )

    def candidate(self, document):
        return structure_document_to_definition(
            self.definition, document, self.capabilities
        )

    def compile(self, definition):
        """The same projection transaction main.py uses."""
        graph = compile_runtime_graph(definition, self.capabilities)
        prepared = self.registry.begin_projection_prepare()
        try:
            plan = compile_layer_plan(
                graph, self.registry, self.layer_types,
                settings=self.settings, width=self.width, height=self.width,
            )
        except BaseException:
            prepared.rollback()
            raise
        return PreparedStructuralPlan(
            plan=plan, commit=prepared.commit, rollback=prepared.rollback
        )

    def plan_for(self, document):
        prepared = self.compile(self.candidate(document))
        prepared.commit()
        return prepared.plan


class CapabilityTests(unittest.TestCase):
    def test_both_types_are_published_with_their_descriptors(self) -> None:
        published = runtime_capabilities_to_dict(runtime_capabilities(LAYER_TYPES))
        by_type = {item["layer_type"]: item for item in published["layer_types"]}
        self.assertEqual(list(by_type), ["current-bars", TEST_DOTS_LAYER_TYPE])
        self.assertEqual(by_type[TEST_DOTS_LAYER_TYPE]["settings"], test_dots_settings_descriptor())
        self.assertEqual(by_type[TEST_DOTS_LAYER_TYPE]["output_backends"], [DIRECT_OUTPUT_PATH])
        self.assertEqual(by_type[TEST_DOTS_LAYER_TYPE]["analyzer_types"], [STANDARD_ANALYZER_TYPE])
        # The normalizer is code, never published.
        self.assertNotIn("settings_normalizer", json.dumps(published))

    def test_production_offers_bars_then_the_other_types(self) -> None:
        self.assertEqual(PRODUCTION_LAYER_TYPES, (CURRENT_BARS, NOTES, MUSIC_AUTOMATA, CLOCK, ALBUM_ART))
        production = runtime_capabilities_to_dict(production_runtime_capabilities())
        self.assertEqual(
            [item["layer_type"] for item in production["layer_types"]],
            ["current-bars", "notes", "music-automata", "clock", "album-art"],
        )
        self.assertEqual(
            [item["label"] for item in production["layer_types"]],
            ["Frequency Bars", "Notes", "Music Automata", "Clock", "Album Art"],
        )
        bars_only = runtime_capabilities_to_dict(current_bars_runtime_capabilities())
        self.assertEqual(
            [item["layer_type"] for item in bars_only["layer_types"]], ["current-bars"]
        )
        self.assertEqual(
            production, runtime_capabilities_to_dict(runtime_capabilities(PRODUCTION_LAYER_TYPES))
        )


class StructureValidationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.runtime = _Runtime()
        self.bars = self.runtime.bars_settings

    def _error(self, document, capabilities=None) -> StructuralValidationError:
        with self.assertRaises(StructuralValidationError) as caught:
            structure_document_to_definition(
                self.runtime.definition,
                document,
                capabilities or self.runtime.capabilities,
            )
        return caught.exception

    def test_mixed_types_in_any_order_up_to_the_limit(self) -> None:
        layers = []
        for index in range(MAX_RUNTIME_LAYERS):
            if index % 3 == 0:
                layers.append(test_dots_layer(f"dots-{index}", count=index))
            else:
                layers.append(_bars_layer(self.bars, f"bars-{index}"))
        candidate = self.runtime.candidate(_document(layers))
        self.assertEqual(
            [layer.layer_type for layer in candidate.layers],
            [layer["layer_type"] for layer in layers],
        )
        self.assertEqual(dict(candidate.layers[3].settings), {"color": "red", "count": 3})
        # Bars settings come out exactly as they would alone.
        alone = self.runtime.candidate(_document([_bars_layer(self.bars, "bars-1")]))
        self.assertEqual(candidate.layers[1].settings, alone.layers[0].settings)

        error = self._error(_document(layers + [test_dots_layer("one-too-many")]))
        self.assertEqual((error.code, error.path), ("limit_exceeded", "structure.layers"))

    def test_each_layer_is_checked_by_its_own_type(self) -> None:
        bad_count = test_dots_layer("dots", count=99)
        error = self._error(_document([_bars_layer(self.bars), bad_count]))
        self.assertEqual(error.code, "invalid_value")
        self.assertEqual(error.path, "structure.layers[1].settings.count")

        bars_fields = test_dots_layer("dots")
        bars_fields["settings"] = dict(self.bars)
        error = self._error(_document([bars_fields]))
        self.assertEqual(error.path, "structure.layers[0].settings")

        dots_fields = _bars_layer({"color": "red", "count": 2})
        error = self._error(_document([test_dots_layer("dots"), dots_fields]))
        self.assertEqual(error.path, "structure.layers[1].settings")

        bad_gain = _bars_layer({**self.bars, "gain": 0.0})
        error = self._error(_document([test_dots_layer("dots"), bad_gain]))
        self.assertEqual(error.path, "structure.layers[1].settings.gain")

    def test_a_type_without_the_backend_is_refused_at_its_layer_type(self) -> None:
        pillow = _Runtime(backend=PILLOW_BULK_OUTPUT_PATH)
        with self.assertRaises(StructuralValidationError) as caught:
            pillow.candidate(_document(
                [_bars_layer(pillow.bars_settings), test_dots_layer("dots")],
                backend=PILLOW_BULK_OUTPUT_PATH,
            ))
        self.assertEqual(caught.exception.code, "invalid_value")
        self.assertEqual(caught.exception.path, "structure.layers[1].layer_type")
        self.assertIn("does not support output backend", str(caught.exception))

    def test_production_still_refuses_the_test_type(self) -> None:
        error = self._error(
            _document([test_dots_layer("dots")]), current_bars_runtime_capabilities()
        )
        self.assertEqual(error.code, "invalid_reference")
        self.assertEqual(error.path, "structure.layers[0].layer_type")


class CompiledPlanTests(unittest.TestCase):
    def setUp(self) -> None:
        self.runtime = _Runtime()
        self.bars = self.runtime.bars_settings

    def test_layers_draw_in_document_order(self) -> None:
        plan = self.runtime.plan_for(_document([
            test_dots_layer("under", color="green", count=WIDTH),
            _bars_layer(self.bars),
            test_dots_layer("over", color="red", count=2),
        ]))
        self.assertEqual(
            [layer.layer_id for layer in plan.visible_layers], ["under", "bars", "over"]
        )
        self.assertIsNotNone(plan.prepare_frame())
        canvas = _OrderCanvas()
        plan.draw_frame(canvas)
        self.assertEqual(canvas.clear_calls, 1)
        top_row = [color for x, y, color in canvas.writes if y == 0 and x < 2]
        # Green first (bottom), red last (top): red owns the first two pixels.
        self.assertEqual(top_row[:2], [(0, 255, 0), (0, 255, 0)])
        self.assertEqual(top_row[-2:], [(255, 0, 0), (255, 0, 0)])

    def test_layers_sharing_the_analyzer_take_one_lease_per_frame(self) -> None:
        plan = self.runtime.plan_for(_document([
            test_dots_layer("a"), _bars_layer(self.bars), test_dots_layer("b"),
        ]))
        analyzer = self.runtime.analyzer
        before = (analyzer.get_calls, analyzer.release_calls)
        plan.prepare_frame()
        self.assertEqual(
            (analyzer.get_calls - before[0], analyzer.release_calls - before[1]), (1, 1)
        )
        dots = [layer for layer in plan.layers if layer.definition.layer_type == TEST_DOTS_LAYER_TYPE]
        self.assertTrue(all(layer.analyzer is analyzer for layer in dots))
        self.assertTrue(all(layer.presentation_state.last_result is analyzer.result for layer in dots))
        self.assertEqual(analyzer.projections, [])

    def test_telemetry_reads_the_first_visible_layer_with_bars(self) -> None:
        plan = self.runtime.plan_for(_document([
            test_dots_layer("dots"),
            _bars_layer(self.bars, "hidden-bars", visible=False),
            _bars_layer(self.bars, "bars"),
        ]))
        bars_layer = plan.layers[2]
        self.assertIs(plan.prepare_frame(), bars_layer.smoothed_bars())

        only_dots = self.runtime.plan_for(_document([test_dots_layer("dots")]))
        smoothed = only_dots.prepare_frame()
        self.assertEqual(smoothed.shape, (0,))
        self.assertIs(only_dots.prepare_frame(), smoothed)

    def test_a_surviving_layer_keeps_its_state(self) -> None:
        owner = ActiveLayerPlan(self.runtime.plan_for(_document([test_dots_layer("dots")])))
        owner.active.prepare_frame()
        old = owner.active.layers[0].presentation_state
        owner.stage(self.runtime.plan_for(_document([
            _bars_layer(self.bars), test_dots_layer("dots", count=9),
        ])))
        new = owner.begin_frame().layers[1].presentation_state
        self.assertIsInstance(new, TestDotsPresentation)
        self.assertIs(new.adopted_from, old)
        self.assertEqual((new.prepare_calls, new.count), (1, 9))

    def test_compiler_refuses_a_type_missing_from_its_table(self) -> None:
        graph = compile_runtime_graph(
            self.runtime.candidate(_document([test_dots_layer("dots")])),
            self.runtime.capabilities,
        )
        with self.assertRaises(LayerPlanCompilationError) as caught:
            compile_layer_plan(
                graph, self.runtime.registry, PRODUCTION_LAYER_TYPES,
                settings=self.runtime.settings, width=WIDTH, height=WIDTH,
            )
        self.assertEqual(caught.exception.layer_id, "dots")

    def test_pillow_bulk_keeps_its_shared_output_with_the_wider_table(self) -> None:
        pillow = _Runtime(backend=PILLOW_BULK_OUTPUT_PATH)
        for layers in ([], [_bars_layer(pillow.bars_settings)]):
            plan = pillow.plan_for(_document(layers, backend=PILLOW_BULK_OUTPUT_PATH))
            images = []
            canvas = type("Bulk", (), {"SetImage": lambda _self, image: images.append(image)})()
            plan.prepare_frame()
            plan.draw_frame(canvas)
            self.assertEqual(len(images), 1)


class TransactionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.runtime = _Runtime()
        self.controller = FftRuntimeController(run_id="layer-types-test")
        self.owner = ActiveLayerPlan(self.runtime.plan)
        self.bridge = FrameBoundaryRuntimeBridge(response_timeout=1.0)
        self.coordinator = StructuralRuntimeCoordinator(
            controller=self.controller,
            active_plan=self.owner,
            initial_definition=self.runtime.definition,
            capabilities=self.runtime.capabilities,
            compile_definition=self.runtime.compile,
            bridge=self.bridge,
            deadline_seconds=0.9,
        )

    def tearDown(self) -> None:
        self.coordinator.close()

    def _mixed(self):
        return _document([
            test_dots_layer("dots", color="green"),
            _bars_layer(self.runtime.bars_settings),
        ])

    def test_structure_set_activates_a_mixed_document(self) -> None:
        payload = {
            "command": {"operation": "action", "action": "structure.set", "args": self._mixed()},
            "expected_revision": 0,
        }
        result = {}

        def request():
            try:
                result["value"] = self.coordinator.handle_runtime_operation("command", payload)
            except Exception as exc:  # pragma: no cover - reported below
                result["error"] = exc

        thread = threading.Thread(target=request)
        thread.start()
        deadline = time.monotonic() + 1.5
        while thread.is_alive() and time.monotonic() < deadline:
            self.coordinator.process_pending(max_items=4)
            time.sleep(0.001)
        thread.join(1)
        self.assertNotIn("error", result)
        self.assertEqual(self.controller.revision, 1)
        self.assertEqual(
            [layer.layer_id for layer in self.owner.active.layers], ["dots", "bars"]
        )
        snapshot = self.coordinator.structure_snapshot()
        # Published in structure.set shape, so the page can send it back unchanged.
        self.assertEqual(snapshot["layers"], self._mixed()["layers"])
        self.assertEqual(
            [item["layer_type"] for item in snapshot["capabilities"]["layer_types"]],
            ["current-bars", TEST_DOTS_LAYER_TYPE],
        )

    def test_launch_structure_activates_a_mixed_document(self) -> None:
        self.assertTrue(self.coordinator.apply_launch_structure(json.dumps(self._mixed())))
        self.assertEqual(
            [layer.layer_id for layer in self.owner.active.layers], ["dots", "bars"]
        )
        self.assertNotIn("launch_error", self.coordinator.structure_snapshot())

    def test_launch_structure_error_names_the_field(self) -> None:
        document = _document([test_dots_layer("dots", color="blue")])
        self.assertFalse(self.coordinator.apply_launch_structure(json.dumps(document)))
        error = self.coordinator.structure_snapshot()["launch_error"]
        self.assertEqual(error["path"], "structure.layers[0].settings.color")
        self.assertIs(self.owner.active, self.runtime.plan)


class PresetStoreTests(unittest.TestCase):
    """The controller's scenes and saved layers carry any layer type unchanged."""

    def test_scene_and_saved_layer_round_trip(self) -> None:
        runtime = _Runtime()
        scene = _document([test_dots_layer("dots"), _bars_layer(runtime.bars_settings)])
        saved_layer = _document([test_dots_layer("dots", color="green", count=7)])
        with tempfile.TemporaryDirectory() as directory:
            ids = iter(f"{index:016x}" for index in range(1, 100))
            store = PresetStore(
                Path(directory) / "fft-presets.json",
                validate_structure=validate_launch_structure,
                id_factory=lambda: next(ids),
            )
            created_scene = store.create({"name": "Mixed", "structure": scene})
            created_layer = store.create(
                {"name": "Dots", "structure": saved_layer, "kind": "layer"}
            )
            self.assertEqual(store.get(created_scene["preset_id"])["structure"], scene)
            self.assertEqual(store.get(created_layer["preset_id"])["structure"], saved_layer)
        # What was stored is still a valid structure for the run.
        candidate = runtime.candidate(scene)
        self.assertEqual(candidate.layers[0].layer_type, TEST_DOTS_LAYER_TYPE)


if __name__ == "__main__":
    unittest.main()
