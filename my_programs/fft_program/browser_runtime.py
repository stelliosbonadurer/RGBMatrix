"""Single-threaded FFT runtime for a browser (Pyodide) demo.

Spike (browser-demo-spike branch). ``main.py`` owns a PortAudio stream, an analysis
worker thread, a control-listener thread and the native matrix. Pyodide has none of
those, so this driver builds the same objects ``main.py`` builds (definition, graph,
analyzer registry, layer plan, runtime controller, structural coordinator) and lets
the page drive them:

- ``push_block(samples)`` stands in for the PortAudio callback plus one analysis
  worker pass, run inline for each block;
- ``render_frame()`` is one iteration of ``main.py``'s render loop, drawing into a
  NumPy canvas instead of the panel;
- ``handle(operation, payload)`` is what the per-run control socket would deliver,
  answered between frames.

Nothing in the production runtime changes. The seams used here (``_audio_callback``
and ``_process_latest_samples_once``) are private; a real version should give
``AudioProcessor`` a public feed method instead.
"""

from __future__ import annotations

import json
import os
import sys
import types
from dataclasses import replace
from typing import Any, Callable, cast

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(_HERE))
for _path in (_HERE, _ROOT):
    if _path not in sys.path:
        sys.path.insert(0, _path)

BROWSER_DEVICE = "browser-audio"


class _BrowserSoundDevice(types.ModuleType):
    """The only ``sounddevice`` call setup makes: report the page's sample rate."""

    def __init__(self) -> None:
        super().__init__("sounddevice")
        self.sample_rate = 48000

    def query_devices(self, device: Any = None, kind: Any = None) -> dict[str, Any]:
        return {"name": BROWSER_DEVICE, "default_samplerate": float(self.sample_rate)}

    def InputStream(self, *_args: Any, **_kwargs: Any) -> Any:  # noqa: N802
        raise RuntimeError("the browser runtime has no PortAudio stream")


# core.audio imports sounddevice at module import, so the stub goes in first.
_SOUND_DEVICE = sys.modules.setdefault("sounddevice", _BrowserSoundDevice())

import numpy as np  # noqa: E402  # type: ignore

from config import load_settings  # noqa: E402
from core import (  # noqa: E402
    ActiveLayerPlan,
    AnalyzerRegistry,
    AudioProcessor,
    DIRECT_OUTPUT_PATH,
    PRODUCTION_LAYER_TYPES,
    compile_layer_plan,
    compile_runtime_graph,
    current_bars_runtime_definition,
    current_bars_settings_from_runtime,
    runtime_capabilities,
)
from core.analyzer_registry import STANDARD_ANALYZER_TYPE  # noqa: E402
from core.frame_rate import FrameRateCounter  # noqa: E402
from core.frequency_windows import LONGEST_WINDOW  # noqa: E402
from matrix_controller.runtime_transport import RuntimeControlError  # noqa: E402
from runtime_control import FftRuntimeController  # noqa: E402
from structural_control import (  # noqa: E402
    PreparedStructuralPlan,
    StructuralRuntimeCoordinator,
)

ANALYSIS_WINDOWS = (512, 1024, 2048, 4096, 8192)
ANALYSIS_METHODS = ("overlapping", "separate", "per_frequency")
ANALYSIS_STEPS = (256, 512)


class ArrayCanvas:
    """The native canvas calls the direct renderer makes, into one RGB array.

    ``pixels`` is allocated once, shape ``(height, width, 3)`` uint8; the page reads
    it after each frame. ``SetImage`` (the ``pillow-bulk`` path) is not offered.
    """

    def __init__(self, width: int, height: int) -> None:
        self.width = width
        self.height = height
        self.pixels = np.zeros((height, width, 3), dtype=np.uint8)

    def SetPixel(self, x: int, y: int, r: int, g: int, b: int) -> None:  # noqa: N802
        if 0 <= x < self.width and 0 <= y < self.height:
            row = self.pixels[y, x]
            row[0] = r
            row[1] = g
            row[2] = b

    def Clear(self) -> None:  # noqa: N802
        self.pixels.fill(0)

    def SetImage(self, *_args: Any, **_kwargs: Any) -> None:  # noqa: N802
        raise RuntimeError("the browser demo draws only the direct backend")


class InlineRuntimeBridge:
    """``FrameBoundaryRuntimeBridge`` for one thread.

    The coordinator hands its frame-boundary handler to ``process_pending`` every
    frame. With one thread, every ``handle`` call already happens between frames,
    so it runs that handler at once instead of queueing for another thread.
    """

    def __init__(self) -> None:
        self._handler: Callable[[str, Any], Any] | None = None
        self._closed = False

    def handle(self, operation: str, payload: Any, *, timeout: float | None = None) -> Any:
        if self._closed:
            raise RuntimeControlError("unavailable", "runtime command bridge is closed")
        if self._handler is None:
            raise RuntimeControlError("unavailable", "the render loop has not started")
        try:
            return self._handler(operation, payload)
        except RuntimeControlError:
            raise
        except Exception as exc:  # same policy as FrameBoundaryRuntimeBridge
            raise RuntimeControlError("handler_error", str(exc)[:500]) from exc

    def __call__(self, operation: str, payload: Any) -> Any:
        return self.handle(operation, payload)

    def process_pending(self, handler: Callable[[str, Any], Any], *, max_items: int = 1) -> int:
        self._handler = handler
        return 0

    def close(self) -> None:
        self._closed = True


class BrowserFftRuntime:
    """One FFT run, driven by the page: blocks in, frames out, control between."""

    def __init__(
        self,
        *,
        sample_rate: int,
        analysis_window: int = 512,
        analysis_method: str = "overlapping",
        analysis_step: int = 256,
        window_cycles: int = 16,
        width: int = 64,
        height: int = 64,
        launch_structure: str | None = None,
        run_id: str = "browser",
    ) -> None:
        if analysis_window not in ANALYSIS_WINDOWS:
            raise ValueError(f"analysis_window must be one of {ANALYSIS_WINDOWS}")
        if analysis_method not in ANALYSIS_METHODS:
            raise ValueError(f"analysis_method must be one of {ANALYSIS_METHODS}")
        if analysis_step not in ANALYSIS_STEPS:
            raise ValueError(f"analysis_step must be one of {ANALYSIS_STEPS}")
        if not isinstance(_SOUND_DEVICE, _BrowserSoundDevice):
            raise RuntimeError("a real sounddevice module is loaded; use main.py instead")
        _SOUND_DEVICE.sample_rate = int(sample_rate)

        settings = load_settings(None)
        settings.audio = replace(
            settings.audio,
            device=BROWSER_DEVICE,
            block_size=(
                LONGEST_WINDOW if analysis_method == "per_frequency" else analysis_window
            ),
            analysis_method=analysis_method,
            max_hop_size=analysis_step,
            window_cycles=window_cycles,
            source_id="usb-mic",
            resolved_device=BROWSER_DEVICE,
            resolved_sample_rate=int(sample_rate),
            capture_channels=1,
            capture_dtype="float32",
        )
        self.settings = settings
        self.width = width
        self.height = height
        self.block_size = settings.audio.callback_size  # samples per push_block
        self.canvas = ArrayCanvas(width, height)

        # From here to the coordinator, the same construction as main.py.
        initial_definition = current_bars_runtime_definition(
            audio_settings=settings.audio,
            frequency_settings=settings.frequency,
            sensitivity_settings=settings.sensitivity,
            num_bins=width,
            output_backend=DIRECT_OUTPUT_PATH,
            layer_settings=current_bars_settings_from_runtime(settings),
        )
        capabilities = runtime_capabilities(PRODUCTION_LAYER_TYPES)
        compiled_graph = compile_runtime_graph(initial_definition, capabilities)
        analyzer_registry = AnalyzerRegistry(
            compiled_graph,
            {
                STANDARD_ANALYZER_TYPE: lambda _definition: AudioProcessor(
                    audio_settings=settings.audio,
                    freq_settings=settings.frequency,
                    sensitivity_settings=settings.sensitivity,
                    num_bins=width,
                )
            },
        )
        initial_layer_plan = compile_layer_plan(
            compiled_graph,
            analyzer_registry,
            PRODUCTION_LAYER_TYPES,
            settings=settings,
            width=width,
            height=height,
        )
        self._active_plan = ActiveLayerPlan(initial_layer_plan)
        self.audio = cast(AudioProcessor, initial_layer_plan.primary_analyzer)
        self.controller = FftRuntimeController(run_id=run_id)
        self.frame_counter = FrameRateCounter()

        def frame_stats() -> dict:
            stats = self.frame_counter.sample()
            stats["published_content_frames"] = int(self.audio.analysis_sequence)
            return stats

        self.controller.bind_stats(frame_stats)

        def compile_structural_definition(definition: Any) -> PreparedStructuralPlan:
            graph = compile_runtime_graph(definition, capabilities)
            prepared = analyzer_registry.begin_projection_prepare()
            try:
                plan = compile_layer_plan(
                    graph,
                    analyzer_registry,
                    PRODUCTION_LAYER_TYPES,
                    settings=settings,
                    width=width,
                    height=height,
                )
            except BaseException:
                prepared.rollback()
                raise
            return PreparedStructuralPlan(
                plan=plan, commit=prepared.commit, rollback=prepared.rollback
            )

        self._bridge = InlineRuntimeBridge()
        self.coordinator = StructuralRuntimeCoordinator(
            controller=self.controller,
            active_plan=self._active_plan,
            initial_definition=initial_definition,
            capabilities=capabilities,
            compile_definition=compile_structural_definition,
            bridge=cast(Any, self._bridge),
            audio=self.audio,
        )
        self._registry = analyzer_registry

        # setup() compiles the projections for the page's sample rate; start() would
        # open PortAudio and the worker thread, which this driver replaces.
        analyzer_registry.setup()
        self.coordinator.process_pending()  # gives the bridge its handler
        self.launch_error: dict | None = None
        if launch_structure is not None:
            if not self.coordinator.apply_launch_structure(launch_structure):
                self.launch_error = self.coordinator.structure_snapshot().get("launch_error")

    # -- audio ---------------------------------------------------------------
    def push_block(self, samples: Any) -> bool:
        """One capture block (exactly ``block_size`` mono float32 samples)."""

        block = np.asarray(samples, dtype=np.float32)
        if block.shape != (self.block_size,):
            raise ValueError(f"expected {self.block_size} samples, got {block.shape}")
        self.audio._audio_callback(block.reshape(-1, 1), self.block_size, None, None)
        return self.audio._process_latest_samples_once()

    # -- render --------------------------------------------------------------
    def render_frame(self) -> bool:
        """One render-loop iteration; True when the canvas holds a new frame."""

        self.coordinator.process_pending(max_items=4)
        frame_plan = self._active_plan.begin_frame()
        smoothed = frame_plan.prepare_frame()
        if smoothed is None:
            return False
        frame_plan.draw_frame(self.canvas)
        self.frame_counter.record_swap(frame_plan.shown_analysis_sequence)
        return True

    def frame_bytes(self) -> bytes:
        return self.canvas.pixels.tobytes()

    # -- control -------------------------------------------------------------
    def handle(self, operation: str, payload_json: str = "null") -> str:
        """A runtime-protocol request in, ``{"ok": ...}`` or ``{"error": ...}`` out."""

        payload = json.loads(payload_json)
        try:
            result = self.coordinator.handle_runtime_operation(operation, payload)
        except RuntimeControlError as exc:
            return json.dumps(
                {"error": {"code": exc.code, "message": str(exc), "path": exc.path}}
            )
        return json.dumps({"ok": result})

    def snapshot(self) -> str:
        return self.handle("snapshot")

    def close(self) -> None:
        self.coordinator.close()
        self._registry.stop()


__all__ = ["ArrayCanvas", "BrowserFftRuntime", "InlineRuntimeBridge"]
