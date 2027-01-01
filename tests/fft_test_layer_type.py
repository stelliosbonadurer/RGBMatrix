"""Test-only FFT layer types (music-automata M1 D-009, M2 D-015).

``test-dots`` lights ``count`` pixels along the top row in one color. It reads the
standard analyzer, supports only the ``direct`` backend, and has no bars, so it
exercises every place a layer type plugs in without any production change. It is
never registered in ``PRODUCTION_LAYER_TYPES``.

``test-signals`` reads the ``music-signals`` analyzer instead: each frame it keeps
one named signal's value from the leased vector and lights pixel (0, 0) while it is
above zero. Also direct-only and never in production.

Import it after ``my_programs/fft_program`` is on ``sys.path`` (the FFT tests do).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from core.analyzer_registry import STANDARD_ANALYZER_TYPE
from core.music_signals import (
    MUSIC_SIGNALS_ANALYZER_ID,
    MUSIC_SIGNALS_ANALYZER_TYPE,
    SIGNAL_LAYOUT,
)
from core.layer_plan import (
    LayerBuildContext,
    LayerRuntimeComponents,
    LayerSettingsError,
    LayerType,
    LayerTypeRuntime,
)
from core.output import DIRECT_OUTPUT_PATH
from core.runtime_graph import thaw_settings


TEST_DOTS_LAYER_TYPE = "test-dots"
TEST_DOTS_COLORS = {"red": (255, 0, 0), "green": (0, 255, 0)}
TEST_DOTS_MAX_COUNT = 64
TEST_DOTS_SETTING_NAMES = frozenset({"color", "count"})


def test_dots_settings_descriptor() -> dict[str, object]:
    return {
        "groups": [{"id": "look", "label": "Look"}],
        "fields": [
            {"name": "color", "label": "Dot color", "group": "look",
             "type": "choice", "choices": sorted(TEST_DOTS_COLORS), "default": "red",
             "help": "Color of the dots."},
            {"name": "count", "label": "Dots", "group": "look",
             "type": "integer", "min": 0, "max": TEST_DOTS_MAX_COUNT, "default": 4,
             "help": "How many pixels of the top row to light."},
        ],
    }


def normalize_test_dots_settings(
    value: Mapping[str, object],
    output_backend: str,
) -> dict[str, object]:
    del output_backend
    if not isinstance(value, Mapping):
        raise LayerSettingsError("settings must be an object")
    if set(value) != TEST_DOTS_SETTING_NAMES:
        raise LayerSettingsError("settings fields are invalid")
    color = value["color"]
    if not isinstance(color, str) or color not in TEST_DOTS_COLORS:
        raise LayerSettingsError("color is unsupported", field="color")
    count = value["count"]
    if (
        isinstance(count, bool)
        or not isinstance(count, int)
        or not 0 <= count <= TEST_DOTS_MAX_COUNT
    ):
        raise LayerSettingsError(
            f"count must be an integer between 0 and {TEST_DOTS_MAX_COUNT}",
            field="count",
        )
    return {"color": color, "count": count}


class TestDotsPresentation:
    """Counts prepares and keeps the last result's reference (no copy)."""

    __slots__ = ("color", "count", "prepare_calls", "last_result", "adopted_from")

    def __init__(self, color: tuple[int, int, int], count: int) -> None:
        self.color = color
        self.count = count
        self.prepare_calls = 0
        self.last_result: Any = None
        self.adopted_from: object = None

    def prepare(self, result: Any) -> None:
        self.prepare_calls += 1
        self.last_result = result

    def adopt_state(self, previous: object) -> None:
        if isinstance(previous, TestDotsPresentation):
            self.prepare_calls = previous.prepare_calls
            self.adopted_from = previous

    def draw(self, canvas: Any) -> None:
        red, green, blue = self.color
        for x in range(self.count):
            canvas.SetPixel(x, 0, red, green, blue)


def _build_test_dots(context: LayerBuildContext) -> LayerTypeRuntime:
    registry = context.analyzer_registry

    def factory(definition, _analyzer, output_backend):
        normalized = normalize_test_dots_settings(
            thaw_settings(definition.settings), output_backend
        )
        presentation = TestDotsPresentation(
            TEST_DOTS_COLORS[normalized["color"]],  # type: ignore[index]
            normalized["count"],  # type: ignore[arg-type]
        )
        return LayerRuntimeComponents(
            presentation_state=presentation,
            prepare=presentation.prepare,
            draw=presentation.draw,
            smoothed_bars=None,
        )

    return LayerTypeRuntime(
        factory=factory,
        # The standard analyzer's own result: the primary projection.
        resolve_analyzer=lambda definition: registry.resolve(definition.analyzer),
    )


TEST_DOTS = LayerType(
    layer_type=TEST_DOTS_LAYER_TYPE,
    label="Test dots",
    analyzer_types=frozenset({STANDARD_ANALYZER_TYPE}),
    output_backends=frozenset({DIRECT_OUTPUT_PATH}),
    descriptor=test_dots_settings_descriptor,
    normalize=normalize_test_dots_settings,
    build=_build_test_dots,
)


def test_dots_layer(
    layer_id: str = "dots",
    *,
    color: str = "red",
    count: int = 4,
    visible: bool = True,
    analyzer_id: str = "main-audio",
) -> dict[str, object]:
    """One ``structure.set`` layer document of the test type."""

    return {
        "layer_id": layer_id,
        "layer_type": TEST_DOTS_LAYER_TYPE,
        "analyzer_id": analyzer_id,
        "visible": visible,
        "settings": {"color": color, "count": count},
    }


TEST_SIGNALS_LAYER_TYPE = "test-signals"


def test_signals_settings_descriptor() -> dict[str, object]:
    return {
        "groups": [{"id": "signal", "label": "Signal"}],
        "fields": [
            {"name": "signal", "label": "Signal", "group": "signal",
             "type": "choice", "choices": sorted(SIGNAL_LAYOUT), "default": "bass.level",
             "help": "Which signal lights the pixel."},
        ],
    }


def normalize_test_signals_settings(
    value: Mapping[str, object],
    output_backend: str,
) -> dict[str, object]:
    del output_backend
    if not isinstance(value, Mapping):
        raise LayerSettingsError("settings must be an object")
    if set(value) != {"signal"}:
        raise LayerSettingsError("settings fields are invalid")
    signal = value["signal"]
    if not isinstance(signal, str) or signal not in SIGNAL_LAYOUT:
        raise LayerSettingsError("signal is unsupported", field="signal")
    return {"signal": signal}


class TestSignalsPresentation:
    """Keeps the chosen signal's first value (a level, or an event's count)."""

    __slots__ = ("index", "prepare_calls", "value", "result_length")

    def __init__(self, signal: str) -> None:
        self.index = SIGNAL_LAYOUT[signal][0]
        self.prepare_calls = 0
        self.value = 0.0
        self.result_length = 0

    def prepare(self, result: Any) -> None:
        self.prepare_calls += 1
        self.result_length = len(result)
        self.value = float(result[self.index])

    def draw(self, canvas: Any) -> None:
        if self.value > 0:
            canvas.SetPixel(0, 0, 255, 255, 255)


def _build_test_signals(context: LayerBuildContext) -> LayerTypeRuntime:
    registry = context.analyzer_registry

    def factory(definition, _analyzer, output_backend):
        normalized = normalize_test_signals_settings(
            thaw_settings(definition.settings), output_backend
        )
        presentation = TestSignalsPresentation(normalized["signal"])  # type: ignore[arg-type]
        return LayerRuntimeComponents(
            presentation_state=presentation,
            prepare=presentation.prepare,
            draw=presentation.draw,
            smoothed_bars=None,
        )

    return LayerTypeRuntime(
        factory=factory,
        resolve_analyzer=lambda definition: registry.resolve(definition.analyzer),
    )


TEST_SIGNALS = LayerType(
    layer_type=TEST_SIGNALS_LAYER_TYPE,
    label="Test signals",
    analyzer_types=frozenset({MUSIC_SIGNALS_ANALYZER_TYPE}),
    output_backends=frozenset({DIRECT_OUTPUT_PATH}),
    descriptor=test_signals_settings_descriptor,
    normalize=normalize_test_signals_settings,
    build=_build_test_signals,
)


def test_signals_layer(
    layer_id: str = "signals",
    *,
    signal: str = "bass.level",
    visible: bool = True,
    analyzer_id: str = MUSIC_SIGNALS_ANALYZER_ID,
) -> dict[str, object]:
    """One ``structure.set`` layer document of the signals test type."""

    return {
        "layer_id": layer_id,
        "layer_type": TEST_SIGNALS_LAYER_TYPE,
        "analyzer_id": analyzer_id,
        "visible": visible,
        "settings": {"signal": signal},
    }
