"""Compiled in-process ordered layers for the current FFT scene.

This module turns the immutable Step 1 graph into concrete Step 3 execution once at
startup.  Frame execution retains direct analyzer and drawing callables; it does not
resolve IDs, select a backend, or build commands while a frame is running.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
import copy
from dataclasses import dataclass
import math
import time
from typing import Any, TypeAlias

import numpy as np  # type: ignore

from core.analysis_plan import (
    AGGREGATIONS,
    AGGREGATION_DEFAULT,
    DEFAULT_FLOOR_POINTS,
    DEFAULT_WEIGHT_POINTS,
    FLOOR_OFFSET_DB_MAX,
    FLOOR_OFFSET_DB_MIN,
    FREQUENCY_SCALES,
    FREQUENCY_SCALE_DEFAULT,
    NOISE_FLOOR_DBFS_DEFAULT,
    NOISE_FLOOR_DBFS_MAX,
    NOISE_FLOOR_DBFS_MIN,
    MAX_FLOOR_POINTS,
    MAX_WEIGHT_POINTS,
    MIN_FLOOR_POINTS,
    MIN_WEIGHT_POINTS,
    WEIGHT_MAX,
    WEIGHT_MIN,
    WEIGHT_POSITION_MAX,
    WEIGHT_POSITION_MIN,
    FloorPointsError,
    WeightPointsError,
    floor_points_document,
    weight_points_document,
)
from core.analyzer_registry import (
    AnalyzerRegistry,
    STANDARD_ANALYZER_ID,
    STANDARD_ANALYZER_TYPE,
    music_signals_analyzer_capability,
    music_signals_analyzer_definition,
    standard_analyzer_capabilities,
    standard_analyzer_definition,
)
from core.layer_analysis import (
    LAYER_ANALYSIS_FIELDS,
    LAYER_ANALYSIS_SETTING_NAMES,
    layer_analysis,
)
from core.output import (
    DIRECT_OUTPUT_PATH,
    PILLOW_BULK_OUTPUT_PATH,
    compile_pillow_bulk_bars_output,
)
from core.runtime_graph import (
    CompiledLayerDefinition,
    CompiledRuntimePlan,
    LayerCapability,
    LayerDefinition,
    RuntimeCapabilities,
    RuntimeDefinition,
    compile_runtime_graph,
    thaw_settings,
)
from core.particles import PARTICLE_FIELDS, ParticleField, ParticlePool, particle_field
from core.scaling import (
    MAX_BOOST_DB_DEFAULT,
    MAX_BOOST_DB_MAX,
    MAX_BOOST_DB_MIN,
    RESPONSE_CURVE_DEFAULT,
    RESPONSE_CURVE_MAX,
    RESPONSE_CURVE_MIN,
    SPREAD_FALLOFF_DEFAULT,
    SPREAD_FALLOFF_MAX,
    SPREAD_FALLOFF_MIN,
    SPREAD_RADIUS_DEFAULT,
    SPREAD_RADIUS_MAX,
    SPREAD_RADIUS_MIN,
    ScalingProcessor,
)
from core.note_colors import NoteColors, note_colors_for
from core.song_finder import finder_for
from themes import get_theme, get_theme_metadata, list_themes
from themes.album import ALBUM_THEMES, AlbumTheme
from themes.notes import LIVE_NOTE_THEMES, NotesTheme
from themes.rotation import BY_TIME, ROTATION_CHANGES, RotatingTheme, Rotation
from visualizers.bars_unified import BarsUnifiedVisualizer
from visualizers.peaks import draw_peaks


CURRENT_BARS_LAYER_ID = "current-bars"
CURRENT_BARS_LAYER_TYPE = "current-bars"
_ORDERED_PLAN_CONSTRUCTION_TOKEN = object()
_ALBUM_THEME_NAMES = frozenset(theme.name for theme in ALBUM_THEMES)
_NOTE_THEME_NAMES = frozenset(theme.name for theme in LIVE_NOTE_THEMES)
# Gain bounds and default (fft-level-controls D-001, D-021, D-022). The default
# matches the retired overflow multiplier 1.5 over sensitivity scalar 1.0.
GAIN_MIN = 0.1
GAIN_MAX = 10.0
GAIN_DEFAULT = 1.5
# Auto level and motion bounds and defaults (fft-level-controls M2, D-023, D-025).
HEADROOM_MIN, HEADROOM_MAX, HEADROOM_DEFAULT = 1.0, 10.0, 2.0
AUTO_LEVEL_SECONDS_MIN, AUTO_LEVEL_SECONDS_MAX = 0.01, 30.0
ATTACK_SECONDS_DEFAULT = 20.0
RELEASE_SECONDS_DEFAULT = 10.0
SMOOTHING_SECONDS_MAX = 5.0
RISE_SECONDS_DEFAULT = 0.2
FALL_SECONDS_DEFAULT = 0.2
PEAK_HOLD_SECONDS_MAX, PEAK_HOLD_SECONDS_DEFAULT = 10.0, 0.09
PEAK_FALL_RATE_MAX, PEAK_FALL_RATE_DEFAULT = 50.0, 7.0
# Per-layer brightness scales the theme's colors, peaks included; dim only
# (fft-frequency-projection D-009, D-017).
BRIGHTNESS_MIN, BRIGHTNESS_MAX, BRIGHTNESS_DEFAULT = 0.1, 1.0, 1.0
# Theme rotation: the Theme first, then up to this many others, and again.
MAX_ROTATION_THEMES = 8
ROTATION_SECONDS_MIN, ROTATION_SECONDS_MAX, ROTATION_SECONDS_DEFAULT = 5.0, 3600.0, 60.0
ROTATION_FADE_SECONDS_MAX, ROTATION_FADE_SECONDS_DEFAULT = 10.0, 2.0
CURRENT_BARS_SETTING_NAMES = frozenset({
    "theme",
    "rotation_enabled",
    "rotation_themes",
    "rotation_change",
    "rotation_seconds",
    "rotation_fade_seconds",
    "gradient",
    "overflow",
    "bars",
    "full",
    "shadow_enabled",
    "peak_enabled",
    "peak_color_mode",
    "peak_hold_seconds",
    "peak_fall_rate",
    "gain",
    "auto_level",
    "auto_level_headroom",
    "auto_level_attack_seconds",
    "auto_level_release_seconds",
    "auto_level_max_boost_db",
    "response_curve",
    "spread_radius",
    "spread_falloff",
    "smoothing_rise_seconds",
    "smoothing_fall_seconds",
    "dynamic_cycle_speed",
    "dynamic_frozen",
    "min_freq",
    "max_freq",
    "noise_floor_dbfs",
    "aggregation",
    "weight_points",
    "frequency_scale",
    "floor_points",
    "brightness",
    *(field["name"] for field in PARTICLE_FIELDS),
    *LAYER_ANALYSIS_SETTING_NAMES,
})
# The settings that pick a layer's projection (D-012, D-017;
# fft-frequency-projection D-019), with its analysis (LAYER_ANALYSIS_SETTING_NAMES,
# ADR-0012); every other setting is presentation and never splits a shared projection.
CURRENT_BARS_PROJECTION_SETTING_NAMES = (
    "min_freq",
    "max_freq",
    "noise_floor_dbfs",
    "aggregation",
    "weight_points",
    "frequency_scale",
    "floor_points",
)


class LayerPlanCompilationError(ValueError):
    """Raised before an incomplete executable plan can be staged.

    ``layer_id`` names the layer whose compilation failed, when one did.
    """

    def __init__(self, message: str, *, layer_id: str | None = None) -> None:
        super().__init__(message)
        self.layer_id = layer_id


class LayerSettingsError(ValueError):
    """One invalid layer setting; ``field`` is None for whole-object errors."""

    def __init__(self, message: str, *, field: str | None = None) -> None:
        super().__init__(message)
        self.field = field


PrepareLayer: TypeAlias = Callable[[Any], None]
DrawLayer: TypeAlias = Callable[[Any], None]
SmoothedBars: TypeAlias = Callable[[], np.ndarray]
LayerRuntimeFactory: TypeAlias = Callable[
    [CompiledLayerDefinition, Any, str],
    "LayerRuntimeComponents",
]


@dataclass(frozen=True, slots=True)
class LayerRuntimeComponents:
    """Factory result containing one layer's precompiled execution callables.

    ``smoothed_bars`` is None for a layer type that has no bars; telemetry then
    reads the next visible layer that has them (music-automata D-010).
    """

    presentation_state: object
    prepare: PrepareLayer
    draw: DrawLayer
    smoothed_bars: SmoothedBars | None


@dataclass(frozen=True, slots=True)
class CompiledLayerRuntime:
    """One stable layer identity with direct analyzer and execution references."""

    definition: CompiledLayerDefinition
    analyzer: Any
    presentation_state: object
    prepare: PrepareLayer
    draw: DrawLayer
    smoothed_bars: SmoothedBars | None

    @property
    def layer_id(self) -> str:
        return self.definition.layer_id

    @property
    def visible(self) -> bool:
        return self.definition.visible


@dataclass(frozen=True, slots=True)
class _AnalyzerLayerGroup:
    """Precompiled consumers for one physical analyzer result lease."""

    analyzer: Any
    layers: tuple[CompiledLayerRuntime, ...]


class OrderedLayerPlan:
    """Immutable ordered layer structure with mutable layer-owned state.

    The structural tuples never change during a frame.  Each physical analyzer is
    leased once, every visible consumer updates its own presentation state, and the
    lease is released before drawing starts.
    """

    __slots__ = (
        "_analyzer_groups",
        "_begin_draw",
        "_blank_smoothed",
        "_end_draw",
        "_layers",
        "_output_backend",
        "_shown_analyzer",
        "_telemetry_bars",
        "_visible_layers",
    )

    def __init__(
        self,
        *,
        output_backend: str,
        layers: tuple[CompiledLayerRuntime, ...],
        visible_layers: tuple[CompiledLayerRuntime, ...],
        analyzer_groups: tuple[_AnalyzerLayerGroup, ...],
        begin_draw: Callable[[Any], None],
        end_draw: Callable[[Any], None],
        _construction_token: object,
    ) -> None:
        if _construction_token is not _ORDERED_PLAN_CONSTRUCTION_TOKEN:
            raise TypeError("OrderedLayerPlan values must be created by the compiler")
        self._output_backend = output_backend
        self._layers = layers
        self._visible_layers = visible_layers
        self._analyzer_groups = analyzer_groups
        self._begin_draw = begin_draw
        self._end_draw = end_draw
        self._blank_smoothed = np.zeros(0, dtype=np.float32)
        # The first visible layer with bars, chosen once (D-010).
        self._telemetry_bars: SmoothedBars | None = next(
            (
                layer.smoothed_bars
                for layer in visible_layers
                if layer.smoothed_bars is not None
            ),
            None,
        )
        # Whose results the frame counters and telemetry follow: that layer's, or
        # without bars the first one leased. Every projection numbers its own.
        self._shown_analyzer: Any = next(
            (
                group.analyzer
                for group in analyzer_groups
                if any(layer.smoothed_bars == self._telemetry_bars for layer in group.layers)
            ),
            None,
        )

    @property
    def output_backend(self) -> str:
        return self._output_backend

    @property
    def layers(self) -> tuple[CompiledLayerRuntime, ...]:
        return self._layers

    @property
    def visible_layers(self) -> tuple[CompiledLayerRuntime, ...]:
        return self._visible_layers

    @property
    def primary_analyzer(self) -> Any:
        if not self._analyzer_groups:
            raise RuntimeError("ordered layer plan has no visible analyzer")
        return self._analyzer_groups[0].analyzer

    @property
    def shown_analysis_sequence(self) -> int:
        """Number of the result this frame shows; 0 when no layer reads audio."""

        shown = self._shown_analyzer
        return 0 if shown is None else shown.last_acquired_analysis_sequence

    @property
    def shown_analysis_publish_time_ns(self) -> int:
        """When that result was published (``time.monotonic_ns``); 0 without one."""

        shown = self._shown_analyzer
        return 0 if shown is None else shown.last_acquired_analysis_publish_time_ns

    def prepare_frame(self) -> np.ndarray | None:
        """Update visible layer state from each newest complete analyzer result."""

        if not self._visible_layers:
            return self._blank_smoothed

        for group in self._analyzer_groups:
            result = group.analyzer.get_fft_magnitudes()
            if result is None:
                return None
            try:
                for layer in group.layers:
                    layer.prepare(result)
            finally:
                group.analyzer.release_fft_magnitudes()

        telemetry_bars = self._telemetry_bars
        if telemetry_bars is None:
            return self._blank_smoothed
        return telemetry_bars()

    def draw_frame(self, canvas: Any) -> None:
        """Clear the selected backend once and execute visible layers in order."""

        self._begin_draw(canvas)
        for layer in self._visible_layers:
            layer.draw(canvas)
        self._end_draw(canvas)

    def adopt_state_from(self, previous: "OrderedLayerPlan") -> None:
        """Copy each surviving layer ID's presentation state from ``previous``.

        Runs on the render thread between frames, when nothing else reads either
        plan (D-007, D-028). A layer ID new to this plan keeps its fresh state.
        """

        if previous is self:
            return
        old_by_id = {layer.layer_id: layer for layer in previous._layers}
        for layer in self._layers:
            old = old_by_id.get(layer.layer_id)
            adopt = getattr(layer.presentation_state, "adopt_state", None)
            if old is not None and adopt is not None:
                adopt(old.presentation_state)


class ActiveLayerPlan:
    """Render-thread owner for complete plan replacement at a frame boundary."""

    __slots__ = ("_active", "_pending")

    def __init__(self, initial_plan: OrderedLayerPlan) -> None:
        if not isinstance(initial_plan, OrderedLayerPlan):
            raise TypeError("initial plan must be an OrderedLayerPlan")
        self._active = initial_plan
        self._pending: OrderedLayerPlan | None = None

    @property
    def active(self) -> OrderedLayerPlan:
        return self._active

    @property
    def pending(self) -> OrderedLayerPlan | None:
        return self._pending

    def stage(self, candidate: OrderedLayerPlan) -> None:
        """Stage one already complete candidate without changing the active frame."""

        if not isinstance(candidate, OrderedLayerPlan):
            raise TypeError("candidate must be a complete OrderedLayerPlan")
        self._pending = candidate

    def begin_frame(self) -> OrderedLayerPlan:
        """Promote a staged candidate only as the render thread starts a frame.

        The candidate takes over the state of the layers that survive (D-007).
        """

        pending = self._pending
        if pending is not None:
            pending.adopt_state_from(self._active)
            self._active = pending
            self._pending = None
        return self._active


def _validate_components(
    definition: CompiledLayerDefinition,
    components: object,
) -> LayerRuntimeComponents:
    if not isinstance(components, LayerRuntimeComponents):
        raise LayerPlanCompilationError(
            f"factory for layer {definition.layer_id!r} did not return "
            "LayerRuntimeComponents"
        )
    for name in ("prepare", "draw", "smoothed_bars"):
        value = getattr(components, name)
        if name == "smoothed_bars" and value is None:
            continue
        if not callable(value):
            raise LayerPlanCompilationError(
                f"factory for layer {definition.layer_id!r} returned invalid {name}"
            )
    return components


def compile_ordered_layer_plan(
    plan: CompiledRuntimePlan,
    analyzer_registry: AnalyzerRegistry,
    factories: Mapping[str, LayerRuntimeFactory],
    *,
    begin_draw: Callable[[Any], None],
    end_draw: Callable[[Any], None] = lambda _canvas: None,
    analyzer_resolver: Callable[[CompiledLayerDefinition], Any] | None = None,
) -> OrderedLayerPlan:
    """Compile direct references, visible order, and analyzer sharing once."""

    if not isinstance(plan, CompiledRuntimePlan):
        raise LayerPlanCompilationError("plan must be a CompiledRuntimePlan")
    if not callable(begin_draw):
        raise LayerPlanCompilationError("begin_draw must be callable")
    if not callable(end_draw):
        raise LayerPlanCompilationError("end_draw must be callable")

    layers: list[CompiledLayerRuntime] = []
    visible_layers: list[CompiledLayerRuntime] = []
    for definition in plan.layers:
        factory = factories.get(definition.layer_type)
        if factory is None:
            raise LayerPlanCompilationError(
                f"no runtime factory for layer type {definition.layer_type!r}"
            )
        analyzer = (
            analyzer_resolver(definition)
            if analyzer_resolver is not None
            else analyzer_registry.resolve(definition.analyzer)
        )
        components = _validate_components(
            definition,
            factory(definition, analyzer, plan.output_backend),
        )
        runtime = CompiledLayerRuntime(
            definition=definition,
            analyzer=analyzer,
            presentation_state=components.presentation_state,
            prepare=components.prepare,
            draw=components.draw,
            smoothed_bars=components.smoothed_bars,
        )
        layers.append(runtime)
        if runtime.visible:
            visible_layers.append(runtime)

    # Group by physical runtime identity during compilation.  Frame execution keeps
    # only direct analyzer references and immutable consumer tuples.
    grouped: list[tuple[Any, list[CompiledLayerRuntime]]] = []
    group_indexes: dict[int, int] = {}
    for layer in visible_layers:
        identity = id(layer.analyzer)
        group_index = group_indexes.get(identity)
        if group_index is None:
            group_indexes[identity] = len(grouped)
            grouped.append((layer.analyzer, [layer]))
        else:
            grouped[group_index][1].append(layer)
    analyzer_groups = tuple(
        _AnalyzerLayerGroup(analyzer=analyzer, layers=tuple(consumers))
        for analyzer, consumers in grouped
    )

    return OrderedLayerPlan(
        output_backend=plan.output_backend,
        layers=tuple(layers),
        visible_layers=tuple(visible_layers),
        analyzer_groups=analyzer_groups,
        begin_draw=begin_draw,
        end_draw=end_draw,
        _construction_token=_ORDERED_PLAN_CONSTRUCTION_TOKEN,
    )


class _CurrentBarsPresentation:
    """Mutable scaling, peak, particle, and visual state owned by a bars layer."""

    __slots__ = (
        "album_themes",
        "clock",
        "note_colors",
        "note_themes",
        "particle_color",
        "particle_theme",
        "particles",
        "peaks",
        "rotation",
        "scaler",
        "settings",
        "smoothed",
        "song_finder",
        "visualizer",
    )

    def __init__(
        self,
        scaler: ScalingProcessor,
        visualizer: Any,
        settings: Any,
        clock: Callable[[], float] = time.monotonic,
        particles: ParticleField | None = None,
        particle_color: str = "white",
        particle_theme: Any | None = None,
        song_finder: Any | None = None,
        note_colors: NoteColors | None = None,
    ) -> None:
        self.scaler = scaler
        self.visualizer = visualizer
        self.settings = settings
        self.clock = clock
        self.particles = particles
        self.particle_color = particle_color
        # The particles' own theme, or the layer's.
        self.particle_theme = particle_theme or visualizer.theme
        shown = visualizer.theme
        self.rotation = shown if isinstance(shown, RotatingTheme) else None
        used = (*(shown.themes if self.rotation is not None else (shown,)), particle_theme)
        # Themes that follow the playing song, and what finds it: both empty without one.
        self.album_themes = tuple(theme for theme in used if isinstance(theme, AlbumTheme))
        self.song_finder = song_finder
        # The same for the notes; a hidden layer has the themes but not their colors.
        self.note_themes = tuple(theme for theme in used if isinstance(theme, NotesTheme))
        self.note_colors = note_colors
        # The scaler's own arrays: stable identities for every frame (D-028).
        self.smoothed = scaler.smoothed_bars
        self.peaks = scaler.peak_heights

    def prepare(self, magnitudes: np.ndarray) -> None:
        now = self.clock()
        self.scaler.process(magnitudes, now)
        if self.particles is not None:
            self.particles.step(self.smoothed, now)
        finder = self.song_finder
        if finder is not None:
            finder.want()
            for theme in self.album_themes:
                theme.update(finder.colors, now)
        if self.note_colors is not None:
            colors = self.note_colors.update(now)
            for theme in self.note_themes:
                theme.update(colors, now)
        if self.rotation is not None:
            self.rotation.update(now, None if finder is None else finder.cover)

    def adopt_state(self, previous: object) -> None:
        """Keep a surviving layer's level, bars, peaks, particles, and rotation (D-007)."""
        if isinstance(previous, _CurrentBarsPresentation):
            self.scaler.adopt_state(previous.scaler)
            if self.particles is not None and previous.particles is not None:
                self.particles.adopt(previous.particles)
            if self.note_colors is not None and previous.note_colors is not None:
                self.note_colors.adopt(previous.note_colors)
            if self.rotation is not None and previous.rotation is not None:
                self.rotation.adopt(previous.rotation)

    def smoothed_bars(self) -> np.ndarray:
        return self.smoothed


class _DirectBarsExecutor:
    """Existing native canvas bars and peaks, selected once at compilation."""

    __slots__ = ("_height", "_presentation")

    def __init__(self, presentation: _CurrentBarsPresentation, height: int) -> None:
        self._presentation = presentation
        self._height = height

    def draw(self, canvas: Any) -> None:
        presentation = self._presentation
        visualizer = presentation.visualizer
        visualizer.draw_layer(canvas, presentation.smoothed, None)
        if presentation.settings.peak.enabled:
            draw_peaks(
                canvas,
                presentation.peaks,
                visualizer.theme,
                presentation.settings,
                self._height,
            )
        if presentation.particles is not None:
            presentation.particles.draw(
                canvas, presentation.particle_theme, presentation.particle_color
            )


class _PillowBulkBarsExecutor:
    """Existing reusable Pillow image and one SetImage upload per frame."""

    __slots__ = ("_output", "_presentation")

    def __init__(self, presentation: _CurrentBarsPresentation, output: Any) -> None:
        self._presentation = presentation
        self._output = output

    def draw(self, canvas: Any) -> None:
        del canvas
        self._output.paint_bars(self._presentation.smoothed, None)


def current_bars_settings_from_runtime(
    settings: Any,
    visualizer: Any | None = None,
) -> dict[str, object]:
    """Capture the complete normalized presentation configuration."""

    theme = getattr(visualizer, "theme", None)
    theme_name = str(
        getattr(theme, "name", getattr(settings.color, "theme", "ocean"))
    )
    return {
        "theme": theme_name,
        "gradient": bool(getattr(visualizer, "gradient_mode", False)),
        "overflow": bool(
            getattr(visualizer, "overflow_mode", settings.overflow.enabled)
        ),
        "bars": bool(getattr(visualizer, "bars_enabled", True)),
        "full": bool(getattr(visualizer, "full_mode", False)),
        "shadow_enabled": bool(settings.shadow.enabled),
        "peak_enabled": bool(settings.peak.enabled),
        "peak_color_mode": str(settings.peak.color_mode),
        "peak_hold_seconds": float(settings.peak.hold_seconds),
        "peak_fall_rate": float(settings.peak.fall_rate),
        "gain": float(settings.scaling.gain),
        "auto_level": bool(settings.scaling.auto_level),
        "auto_level_headroom": float(settings.scaling.headroom),
        "auto_level_attack_seconds": float(settings.scaling.attack_seconds),
        "auto_level_release_seconds": float(settings.scaling.release_seconds),
        "auto_level_max_boost_db": float(settings.scaling.max_boost_db),
        "response_curve": float(settings.scaling.response_curve),
        # Not cast: a settings file's 1.5 or true must fail validation, not
        # truncate to 1.
        "spread_radius": settings.smoothing.spread_radius,
        "spread_falloff": float(settings.smoothing.spread_falloff),
        "smoothing_rise_seconds": float(settings.smoothing.rise_seconds),
        "smoothing_fall_seconds": float(settings.smoothing.fall_seconds),
        "dynamic_cycle_speed": float(getattr(theme, "cycle_speed", 0.06)),
        "dynamic_frozen": bool(getattr(theme, "frozen", False)),
        "min_freq": float(settings.frequency.active_min_freq),
        "max_freq": float(settings.frequency.active_max_freq),
        "noise_floor_dbfs": float(settings.sensitivity.noise_floor_dbfs),
        "aggregation": str(settings.sensitivity.aggregation),
        "weight_points": weight_points_document(settings.sensitivity.weight_points),
        # Not cast: a settings file's non-string scale must fail validation.
        "frequency_scale": settings.frequency.frequency_scale,
        "floor_points": floor_points_document(settings.sensitivity.floor_points),
        # Not cast: a settings file's brightness_boost above 1 must fail
        # validation, not clamp (fft-frequency-projection D-037).
        "brightness": settings.color.brightness_boost,
        # Layer settings only: a settings file has no rotation, particle, or
        # own-analysis fields.
        "rotation_enabled": False,
        "rotation_themes": [],
        "rotation_change": BY_TIME,
        "rotation_seconds": ROTATION_SECONDS_DEFAULT,
        "rotation_fade_seconds": ROTATION_FADE_SECONDS_DEFAULT,
        **{field["name"]: field["default"] for field in PARTICLE_FIELDS},
        **{field["name"]: field["default"] for field in LAYER_ANALYSIS_FIELDS},
    }


# Page presentation for the descriptor (web-control-refactor D-053): ordered
# setting groups, and the conditions that show a field. A hidden field keeps its
# value and is still sent; the page only draws what these say.
CURRENT_BARS_SETTING_GROUPS = (
    {"id": "analysis", "label": "Analysis"},
    {"id": "range", "label": "Range & weighting"},
    {"id": "level", "label": "Level"},
    {"id": "look", "label": "Look"},
    {"id": "peaks", "label": "Peaks"},
    {"id": "motion", "label": "Motion"},
    {"id": "dynamic", "label": "Dynamic theme"},
    {"id": "particles", "label": "Particles"},
)
_WHEN_PEAKS = {"field": "peak_enabled", "values": [True]}
_WHEN_FREQUENCIES = {"field": "frequency_scale", "values": ["log", "linear"]}
_WHEN_AUTO_LEVEL = {"field": "auto_level", "values": [True]}
_WHEN_SPREAD = {
    "field": "spread_radius",
    "values": list(range(SPREAD_RADIUS_MIN + 1, SPREAD_RADIUS_MAX + 1)),
}
_DYNAMIC_THEMES = ["dynamic", "dynamic_lateral_gradient"]
# ``or`` is a second condition that will do; a list field holds a value when it lists it.
_WHEN_DYNAMIC_THEME = {"field": "theme", "values": _DYNAMIC_THEMES,
                       "or": {"field": "rotation_themes", "values": _DYNAMIC_THEMES}}
_WHEN_ROTATION = {"field": "rotation_enabled", "values": [True]}


def current_bars_settings_descriptor() -> dict[str, object]:
    """Return the project-owned descriptor the page draws a layer's settings from.

    Each field has a ``group`` (an id from ``groups``), a short ``label``, and
    optionally ``shown_when`` ({"field", "values"}, maybe with a second one as "or"):
    the field is shown while that other field holds one of the values (D-053).
    """

    return {
        "groups": [dict(group) for group in CURRENT_BARS_SETTING_GROUPS],
        "fields": [
            *(dict(field) for field in LAYER_ANALYSIS_FIELDS),
            {"name": "theme", "label": "Theme", "group": "look",
             "type": "choice", "choices": list_themes(), "default": "ocean",
             "choice_metadata": get_theme_metadata(),
             "help": "Color theme for this layer: it sets the bar, overflow, and peak colors."},
            {"name": "brightness", "label": "Layer brightness", "group": "look",
             "type": "number", "min": BRIGHTNESS_MIN, "max": BRIGHTNESS_MAX,
             "default": BRIGHTNESS_DEFAULT,
             # The page shows and takes a percent in 5 % steps
             # (fft-frequency-projection D-036); the runtime checks the range only.
             "display": {"scale": 100, "unit": "%", "step": 5},
             "help": "Scales this layer's colors, peaks included. It doesn't change bar height. 100 % is the theme's own colors; the panel's LED brightness still applies on top."},
            {"name": "rotation_enabled", "label": "Rotate themes", "group": "look",
             "type": "boolean", "default": False,
             "help": "Move through several themes: the Theme above first, then the list in order, then again. A theme of the particles' own doesn't rotate."},
            # Its choices are the Theme field's, not sent twice, as for particle_theme.
            {"name": "rotation_themes", "label": "Then these themes", "group": "look",
             "shown_when": dict(_WHEN_ROTATION),
             "type": "themes", "max_items": MAX_ROTATION_THEMES, "default": [],
             "help": f"Up to {MAX_ROTATION_THEMES} themes that follow, in this order. With none, the Theme stays."},
            {"name": "rotation_change", "label": "Change", "group": "look",
             "shown_when": dict(_WHEN_ROTATION),
             "type": "choice", "choices": list(ROTATION_CHANGES), "default": BY_TIME,
             "choice_labels": {
                 "time": "After a time", "song": "At a new song",
                 "time_or_song": "After a time, or at a new song",
             },
             "help": "What moves to the next theme. New songs need Song recognition, a switch under Analyzer, and are noticed several seconds after they start."},
            {"name": "rotation_seconds", "label": "Each theme for (s)", "group": "look",
             "shown_when": {"field": "rotation_change", "values": ["time", "time_or_song"]},
             "type": "number", "min": ROTATION_SECONDS_MIN, "max": ROTATION_SECONDS_MAX,
             "default": ROTATION_SECONDS_DEFAULT,
             "help": "Seconds from one change to the next, the fade included."},
            {"name": "rotation_fade_seconds", "label": "Theme fade (s)", "group": "look",
             "shown_when": dict(_WHEN_ROTATION),
             "type": "number", "min": 0.0, "max": ROTATION_FADE_SECONDS_MAX,
             "default": ROTATION_FADE_SECONDS_DEFAULT,
             "help": "Seconds a change takes; 0 changes at once. Themes whose colors run the same way, up the bars or across them, blend. Others dim to dark and back."},
            {"name": "gradient", "label": "Gradient", "group": "look",
             "type": "boolean", "default": False,
             "help": "On: each pixel gets its own color along the bar. Off: one color per bar."},
            {"name": "overflow", "label": "Overflow", "group": "look",
             "type": "boolean", "default": True,
             "help": "On: loud bars wrap past the top in layered colors. Off: bars stop at the top."},
            {"name": "bars", "label": "Bars", "group": "look",
             "type": "boolean", "default": True,
             "help": "Draw the bars. Turn off to show only the peak markers."},
            {"name": "full", "label": "Full columns", "group": "look",
             "type": "boolean", "default": False,
             "help": "Light the whole column, crossfading at the bar height."},
            {"name": "spread_radius", "label": "Spread (columns)", "group": "look",
             "type": "integer", "min": SPREAD_RADIUS_MIN, "max": SPREAD_RADIUS_MAX,
             "default": SPREAD_RADIUS_DEFAULT,
             "help": "How many columns to each side a bar lifts its neighbors toward its height. Higher spreads wider; 0 is off."},
            {"name": "spread_falloff", "label": "Spread falloff", "group": "look",
             "shown_when": dict(_WHEN_SPREAD),
             "type": "number", "min": SPREAD_FALLOFF_MIN, "max": SPREAD_FALLOFF_MAX,
             "default": SPREAD_FALLOFF_DEFAULT,
             "help": "Fraction of a bar's visible height kept per column of distance, 0 to 1. Higher gives broader, flatter shoulders; 0 lifts nothing."},
            {"name": "shadow_enabled", "label": "Shadows", "group": "motion",
             "type": "boolean", "default": False,
             "help": "Let pixels fade out over a few frames instead of switching off."},
            {"name": "peak_enabled", "label": "Peaks", "group": "peaks",
             "type": "boolean", "default": False,
             "help": "Show a marker that holds at each bar's recent peak."},
            {"name": "peak_color_mode", "label": "Peak color", "group": "peaks",
             "shown_when": dict(_WHEN_PEAKS),
             "type": "choice", "choices": ["white", "bar", "contrast", "peak"], "default": "contrast",
             "help": "Peak marker color: white, the bar's color, a contrasting color, or the theme's peak color."},
            {"name": "peak_hold_seconds", "label": "Peak hold (s)", "group": "peaks",
             "shown_when": dict(_WHEN_PEAKS),
             "type": "number", "min": 0.0, "max": PEAK_HOLD_SECONDS_MAX,
             "default": PEAK_HOLD_SECONDS_DEFAULT,
             "help": "Seconds a peak marker stays put before falling. Higher holds longer."},
            {"name": "peak_fall_rate", "label": "Peak fall (heights/s)", "group": "peaks",
             "shown_when": dict(_WHEN_PEAKS),
             "type": "number", "min": 0.0, "max": PEAK_FALL_RATE_MAX,
             "default": PEAK_FALL_RATE_DEFAULT,
             "help": "How fast a peak marker drops after its hold, in panel heights per second. Higher falls faster; 0 never falls."},
            {"name": "smoothing_rise_seconds", "label": "Rise (s)", "group": "motion",
             "type": "number", "min": 0.0, "max": SMOOTHING_SECONDS_MAX,
             "default": RISE_SECONDS_DEFAULT,
             "help": "Time constant for bars rising toward a louder value, in seconds. Lower is snappier; 0 is instant."},
            {"name": "smoothing_fall_seconds", "label": "Fall (s)", "group": "motion",
             "type": "number", "min": 0.0, "max": SMOOTHING_SECONDS_MAX,
             "default": FALL_SECONDS_DEFAULT,
             "help": "Time constant for bars falling toward a quieter value, in seconds. Higher leaves a longer tail; 0 is instant."},
            {"name": "dynamic_cycle_speed", "label": "Cycle speed", "group": "dynamic",
             "shown_when": dict(_WHEN_DYNAMIC_THEME),
             "type": "number", "min": 0.0, "max": 5.0, "default": 0.06,
             "help": "Color cycling speed for the dynamic themes; ignored by other themes."},
            {"name": "dynamic_frozen", "label": "Frozen", "group": "dynamic",
             "shown_when": dict(_WHEN_DYNAMIC_THEME),
             "type": "boolean", "default": False,
             "help": "Pause color cycling for the dynamic themes."},
            {"name": "min_freq", "label": "Min Hz", "group": "range",
             "type": "number", "min": 1.0, "max": 24000.0, "default": 100.0,
             "help": "Lowest frequency in Hz shown by the leftmost bar."},
            {"name": "max_freq", "label": "Max Hz", "group": "range",
             "type": "number", "min": 1.0, "max": 24000.0, "default": 6300.0,
             "help": "Highest frequency in Hz shown by the rightmost bar. It must be above Min Hz and at most half the sample rate."},
            {"name": "frequency_scale", "label": "Bars show", "group": "range",
             "type": "choice", "choices": list(FREQUENCY_SCALES),
             "default": FREQUENCY_SCALE_DEFAULT,
             "choice_labels": {
                 "log": "Frequencies (log)", "linear": "Frequencies (linear)", "notes": "Notes (C to B)",
             },
             "choice_help": {
                 "log": "each bar covers the same musical interval, so bass bars are narrow and treble bars wide.",
                 "linear": "each bar covers the same number of Hz.",
                 "notes": "12 bars, C to B, each adding up its note in every octave of the range. A note's overtones light other notes a little.",
             },
             "help": "How the bars divide the range. Weighting and floor points are placed along the log or linear scale; Notes uses neither."},
            {"name": "noise_floor_dbfs", "label": "Base floor (dBFS)", "group": "range",
             "type": "number", "min": NOISE_FLOOR_DBFS_MIN, "max": NOISE_FLOOR_DBFS_MAX,
             "default": NOISE_FLOOR_DBFS_DEFAULT,
             "help": "Level subtracted from every bar before weighting, in dB below full scale. Raise it (toward -20) if bars move with no audio; lower it (toward -120) to show quieter sound. The floor points shape it per bar; Calibrate noise floor sets both from the room."},
            {"name": "floor_points", "label": "Floor points", "group": "range",
             "shown_when": dict(_WHEN_FREQUENCIES),
             "type": "points",
             "min_items": MIN_FLOOR_POINTS, "max_items": MAX_FLOOR_POINTS,
             "item_fields": [
                 {"name": "position", "label": "Position", "type": "number",
                  "min": WEIGHT_POSITION_MIN, "max": WEIGHT_POSITION_MAX,
                  "help": "Place along the layer's range: 0 is min_freq, 1 is max_freq, spaced as the bars are."},
                 {"name": "offset_db", "label": "Offset (dB)", "type": "number",
                  "min": FLOOR_OFFSET_DB_MIN, "max": FLOOR_OFFSET_DB_MAX,
                  "help": "Added to the noise floor for the bars at this position, in dB."},
             ],
             "default": [
                 {"position": position, "offset_db": offset}
                 for position, offset in DEFAULT_FLOOR_POINTS
             ],
             "help": "Noise floor curve: each bar's floor is the base floor plus the offset at its position, linear between points and flat beyond the first and last, kept between -120 and -20 dBFS. One point at 0 dB is a flat floor. Points are sorted by position, and two points can't share one."},
            {"name": "aggregation", "label": "Bar aggregation", "group": "range",
             "shown_when": dict(_WHEN_FREQUENCIES),
             "type": "choice", "choices": list(AGGREGATIONS), "default": AGGREGATION_DEFAULT,
             "help": "How the FFT bins in one bar combine: mean (their average), band_energy (their total energy, so wide treble bars read higher), or max (the loudest bin). Each reads a full-scale tone as 0 dBFS in a bar that holds the tone."},
            {"name": "weight_points", "label": "Weighting points", "group": "range",
             "shown_when": dict(_WHEN_FREQUENCIES),
             "type": "points",
             "min_items": MIN_WEIGHT_POINTS, "max_items": MAX_WEIGHT_POINTS,
             "item_fields": [
                 {"name": "position", "label": "Position", "type": "number",
                  "min": WEIGHT_POSITION_MIN, "max": WEIGHT_POSITION_MAX,
                  "help": "Place along the layer's range: 0 is min_freq, 1 is max_freq, spaced as the bars are."},
                 {"name": "weight", "label": "Weight", "type": "number", "min": WEIGHT_MIN, "max": WEIGHT_MAX,
                  "help": "Multiplier for the bars at this position."},
             ],
             "default": [
                 {"position": position, "weight": weight}
                 for position, weight in DEFAULT_WEIGHT_POINTS
             ],
             "help": "Frequency weighting curve: linear between points, flat beyond the first and last. Points are sorted by position, and two points can't share one."},
            {"name": "auto_level", "label": "Auto level", "group": "level",
             "type": "boolean", "default": True,
             "help": "On: bar height follows the music's recent loudness. Off: a fixed reference, so quiet music stays short and loud music tall; set the size with Gain."},
            {"name": "auto_level_headroom", "label": "Headroom", "group": "level",
             "shown_when": dict(_WHEN_AUTO_LEVEL),
             "type": "number", "min": HEADROOM_MIN, "max": HEADROOM_MAX,
             "default": HEADROOM_DEFAULT,
             "help": "Room above the recent loudness before a bar reaches full height. Higher gives shorter bars and fewer that fill the panel."},
            {"name": "auto_level_attack_seconds", "label": "Attack (s)", "group": "level",
             "shown_when": dict(_WHEN_AUTO_LEVEL),
             "type": "number", "min": AUTO_LEVEL_SECONDS_MIN, "max": AUTO_LEVEL_SECONDS_MAX,
             "default": ATTACK_SECONDS_DEFAULT,
             "help": "Time constant for adapting to louder music, in seconds. Lower reins in a sudden loud passage sooner; higher lets it fill the panel longer."},
            {"name": "auto_level_release_seconds", "label": "Release (s)", "group": "level",
             "shown_when": dict(_WHEN_AUTO_LEVEL),
             "type": "number", "min": AUTO_LEVEL_SECONDS_MIN, "max": AUTO_LEVEL_SECONDS_MAX,
             "default": RELEASE_SECONDS_DEFAULT,
             "help": "Time constant for adapting to quieter music, in seconds. Lower brings a quiet passage back up sooner; higher keeps it short longer."},
            {"name": "auto_level_max_boost_db", "label": "Max auto boost (dB)", "group": "level",
             "shown_when": dict(_WHEN_AUTO_LEVEL),
             "type": "number", "min": MAX_BOOST_DB_MIN, "max": MAX_BOOST_DB_MAX,
             "default": MAX_BOOST_DB_DEFAULT,
             "help": "Most auto level may raise quiet music, in dB. Higher keeps quiet passages tall; lower lets them stay short."},
            {"name": "gain", "label": "Gain", "group": "level",
             "type": "number", "min": GAIN_MIN, "max": GAIN_MAX, "default": GAIN_DEFAULT,
             "help": "Multiplies bar height after auto level: 2 is twice as tall, 0.5 half. With overflow on, taller bars wrap into the next color."},
            {"name": "response_curve", "label": "Response curve", "group": "level",
             "type": "number", "min": RESPONSE_CURVE_MIN, "max": RESPONSE_CURVE_MAX,
             "default": RESPONSE_CURVE_DEFAULT,
             "help": "Shapes bar height after auto level and gain (height = level ^ curve). Below 1 lifts quiet bars toward loud ones; above 1 makes loud bars stand out more. 1 is linear."},
            *(
                # No choice_metadata: the page reads the Theme field's, and the
                # snapshot has no room for it twice (docs/known-issues.md).
                {**field, "group": "particles", "choices": list_themes()}
                if field["name"] == "particle_theme"
                else dict(field, group="particles")
                for field in PARTICLE_FIELDS
            ),
        ],
        "backend_constraints": {
            PILLOW_BULK_OUTPUT_PATH: {
                "theme": "ocean",
                "rotation_enabled": False,
                "gradient": False,
                "overflow": True,
                "bars": True,
                "full": False,
                "shadow_enabled": False,
                "peak_enabled": False,
                "dynamic_cycle_speed": 0.06,
                "dynamic_frozen": False,
                # One shared color table is compiled from the first layer's theme,
                # so per-layer brightness can't apply (fft-frequency-projection D-038).
                "brightness": BRIGHTNESS_DEFAULT,
                "particles_enabled": False,
            }
        },
    }


def _number(
    settings: Mapping[str, object],
    name: str,
    minimum: float,
    maximum: float,
    *,
    integer: bool = False,
) -> int | float:
    value = settings[name]
    valid_type = isinstance(value, int) if integer else isinstance(value, (int, float))
    number = math.nan
    if valid_type and not isinstance(value, bool):
        try:
            number = float(value)
        except OverflowError:
            # A JSON integer too large for a float is out of range, not a
            # handler failure.
            number = math.nan
    if not math.isfinite(number) or not minimum <= number <= maximum:
        kind = "an integer" if integer else "a number"
        raise LayerSettingsError(
            f"{name} must be {kind} between {minimum:g} and {maximum:g}",
            field=name,
        )
    return int(value) if integer else number


def normalize_current_bars_settings(
    value: Mapping[str, object],
    output_backend: str,
) -> dict[str, object]:
    """Validate one complete current-bars settings object."""

    if not isinstance(value, Mapping):
        raise LayerSettingsError("settings must be an object")
    fields = set(value)
    missing = CURRENT_BARS_SETTING_NAMES - fields
    extra = fields - CURRENT_BARS_SETTING_NAMES
    if missing or extra:
        detail = []
        if missing:
            detail.append(f"missing {sorted(missing)!r}")
        if extra:
            detail.append(f"unknown {sorted(extra)!r}")
        raise LayerSettingsError(
            "settings fields are invalid: " + "; ".join(detail)
        )

    normalized = dict(value)
    if not isinstance(normalized["theme"], str) or normalized["theme"] not in list_themes():
        raise LayerSettingsError("theme is not registered", field="theme")
    rotation_themes = normalized["rotation_themes"]
    if (
        not isinstance(rotation_themes, list)
        or len(rotation_themes) > MAX_ROTATION_THEMES
        or not all(isinstance(name, str) for name in rotation_themes)
        or len(set(rotation_themes)) != len(rotation_themes)
    ):
        raise LayerSettingsError(
            f"rotation_themes must be a list of at most {MAX_ROTATION_THEMES} different themes",
            field="rotation_themes",
        )
    if not set(rotation_themes) <= set(list_themes()):
        raise LayerSettingsError("rotation_themes has a theme that is not registered",
                                 field="rotation_themes")
    if (
        not isinstance(normalized["rotation_change"], str)
        or normalized["rotation_change"] not in ROTATION_CHANGES
    ):
        raise LayerSettingsError(
            "rotation_change must be one of " + ", ".join(ROTATION_CHANGES),
            field="rotation_change",
        )
    normalized["rotation_seconds"] = _number(
        normalized, "rotation_seconds", ROTATION_SECONDS_MIN, ROTATION_SECONDS_MAX
    )
    normalized["rotation_fade_seconds"] = _number(
        normalized, "rotation_fade_seconds", 0.0, ROTATION_FADE_SECONDS_MAX
    )
    for name in (
        "gradient", "overflow", "bars", "full", "shadow_enabled",
        "peak_enabled", "dynamic_frozen", "auto_level", "particles_enabled",
        "particle_interact", "rotation_enabled",
    ):
        if not isinstance(normalized[name], bool):
            raise LayerSettingsError(f"{name} must be a boolean", field=name)
    if (
        not isinstance(normalized["peak_color_mode"], str)
        or normalized["peak_color_mode"] not in {"white", "bar", "contrast", "peak"}
    ):
        raise LayerSettingsError(
            "peak_color_mode is unsupported", field="peak_color_mode"
        )
    normalized["peak_hold_seconds"] = _number(
        normalized, "peak_hold_seconds", 0.0, PEAK_HOLD_SECONDS_MAX
    )
    normalized["peak_fall_rate"] = _number(
        normalized, "peak_fall_rate", 0.0, PEAK_FALL_RATE_MAX
    )
    normalized["gain"] = _number(normalized, "gain", GAIN_MIN, GAIN_MAX)
    normalized["response_curve"] = _number(
        normalized, "response_curve", RESPONSE_CURVE_MIN, RESPONSE_CURVE_MAX
    )
    normalized["spread_radius"] = _number(
        normalized, "spread_radius", SPREAD_RADIUS_MIN, SPREAD_RADIUS_MAX,
        integer=True,
    )
    normalized["spread_falloff"] = _number(
        normalized, "spread_falloff", SPREAD_FALLOFF_MIN, SPREAD_FALLOFF_MAX
    )
    normalized["auto_level_max_boost_db"] = _number(
        normalized, "auto_level_max_boost_db", MAX_BOOST_DB_MIN, MAX_BOOST_DB_MAX
    )
    normalized["auto_level_headroom"] = _number(
        normalized, "auto_level_headroom", HEADROOM_MIN, HEADROOM_MAX
    )
    for name in ("auto_level_attack_seconds", "auto_level_release_seconds"):
        normalized[name] = _number(
            normalized, name, AUTO_LEVEL_SECONDS_MIN, AUTO_LEVEL_SECONDS_MAX
        )
    for name in ("smoothing_rise_seconds", "smoothing_fall_seconds"):
        normalized[name] = _number(normalized, name, 0.0, SMOOTHING_SECONDS_MAX)
    normalized["dynamic_cycle_speed"] = _number(normalized, "dynamic_cycle_speed", 0.0, 5.0)
    normalized["brightness"] = _number(
        normalized, "brightness", BRIGHTNESS_MIN, BRIGHTNESS_MAX
    )
    for field in PARTICLE_FIELDS:
        name = field["name"]
        if name == "particle_theme":
            if not isinstance(normalized[name], str) or normalized[name] not in list_themes():
                raise LayerSettingsError("particle_theme is not registered", field=name)
        elif field["type"] == "choice":
            if not isinstance(normalized[name], str) or normalized[name] not in field["choices"]:
                raise LayerSettingsError(
                    f"{name} must be one of " + ", ".join(field["choices"]), field=name
                )
        elif field["type"] != "boolean":  # checked with the other booleans above
            normalized[name] = _number(
                normalized, name, field["min"], field["max"],
                integer=field["type"] == "integer",
            )
    for field in LAYER_ANALYSIS_FIELDS:
        name = field["name"]
        if not isinstance(normalized[name], str) or normalized[name] not in field["choices"]:
            raise LayerSettingsError(
                f"{name} must be one of " + ", ".join(field["choices"]), field=name
            )
    normalized["min_freq"] = _number(normalized, "min_freq", 1.0, 24000.0)
    normalized["max_freq"] = _number(normalized, "max_freq", 1.0, 24000.0)
    if normalized["max_freq"] <= normalized["min_freq"]:
        raise LayerSettingsError(
            "max_freq must be greater than min_freq", field="max_freq"
        )
    normalized["noise_floor_dbfs"] = _number(
        normalized, "noise_floor_dbfs", NOISE_FLOOR_DBFS_MIN, NOISE_FLOOR_DBFS_MAX
    )
    if (
        not isinstance(normalized["aggregation"], str)
        or normalized["aggregation"] not in AGGREGATIONS
    ):
        raise LayerSettingsError(
            "aggregation must be one of " + ", ".join(AGGREGATIONS),
            field="aggregation",
        )
    if (
        not isinstance(normalized["frequency_scale"], str)
        or normalized["frequency_scale"] not in FREQUENCY_SCALES
    ):
        raise LayerSettingsError(
            "frequency_scale must be one of " + ", ".join(FREQUENCY_SCALES),
            field="frequency_scale",
        )
    try:
        normalized["weight_points"] = weight_points_document(
            normalized["weight_points"]
        )
    except WeightPointsError as exc:
        raise LayerSettingsError(str(exc), field=exc.field) from exc
    try:
        normalized["floor_points"] = floor_points_document(normalized["floor_points"])
    except FloorPointsError as exc:
        raise LayerSettingsError(str(exc), field=exc.field) from exc

    if output_backend == PILLOW_BULK_OUTPUT_PATH:
        fixed = current_bars_settings_descriptor()["backend_constraints"][PILLOW_BULK_OUTPUT_PATH]  # type: ignore[index]
        for name, expected in fixed.items():  # type: ignore[union-attr]
            if normalized[name] != expected:
                raise LayerSettingsError(
                    f"{name} must be {expected!r} for pillow-bulk",
                    field=name,
                )
    return normalized


@dataclass(frozen=True, slots=True)
class LayerBuildContext:
    """What one plan compilation gives each layer type's ``build``."""

    graph: CompiledRuntimePlan
    analyzer_registry: AnalyzerRegistry
    settings: Any
    width: int
    height: int
    clock: Callable[[], float]


@dataclass(frozen=True, slots=True)
class LayerTypeRuntime:
    """One layer type's callables for one plan compilation.

    ``frame_hooks`` is the (begin_draw, end_draw) pair of a backend this type owns
    beyond ``direct``; pillow-bulk's shared image belongs to ``current-bars``.
    """

    factory: LayerRuntimeFactory
    resolve_analyzer: Callable[[CompiledLayerDefinition], Any]
    frame_hooks: tuple[Callable[[Any], None], Callable[[Any], None]] | None = None


@dataclass(frozen=True, slots=True)
class LayerType:
    """One entry of the layer-type table (music-automata D-009).

    The compiler, structural validation, and the snapshot's capabilities all read
    a type from here: its descriptor, its settings normalizer, the analyzer types
    and backends it supports, and ``build``, which makes its runtime factory and
    analyzer resolver once per plan compilation.
    """

    layer_type: str
    analyzer_types: frozenset[str]
    output_backends: frozenset[str]
    descriptor: Callable[[], dict[str, object]]
    normalize: Callable[[Mapping[str, object], str], dict[str, object]]
    build: Callable[[LayerBuildContext], LayerTypeRuntime]

    def capability(self) -> LayerCapability:
        normalize = self.normalize

        def validate(settings: Any, output_backend: str) -> None:
            normalize(thaw_settings(settings), output_backend)

        return LayerCapability(
            layer_type=self.layer_type,
            analyzer_types=self.analyzer_types,
            output_backends=self.output_backends,
            settings_validator=validate,
            settings_descriptor=self.descriptor(),
            settings_normalizer=normalize,
        )


def runtime_capabilities(layer_types: tuple[LayerType, ...]) -> RuntimeCapabilities:
    """The standard and music-signals analyzers plus every type in ``layer_types``."""

    return RuntimeCapabilities(
        analyzers=(
            *standard_analyzer_capabilities().analyzers,
            music_signals_analyzer_capability(),
        ),
        layers=tuple(layer_type.capability() for layer_type in layer_types),
    )


def current_bars_runtime_capabilities() -> RuntimeCapabilities:
    """Trusted catalog for both analyzers and the bars type alone.

    The production catalog (every offered type) is
    ``core.layer_types.production_runtime_capabilities``.
    """

    return runtime_capabilities((CURRENT_BARS,))


def current_bars_runtime_definition(
    *,
    audio_settings: Any,
    frequency_settings: Any,
    sensitivity_settings: Any,
    num_bins: int,
    output_backend: str,
    layer_settings: Mapping[str, object],
) -> RuntimeDefinition:
    """Build the complete declarative default graph before compilation."""

    analyzer = standard_analyzer_definition(
        STANDARD_ANALYZER_ID,
        audio_settings=audio_settings,
        frequency_settings=frequency_settings,
        sensitivity_settings=sensitivity_settings,
        num_bins=num_bins,
    )
    normalized = normalize_current_bars_settings(layer_settings, output_backend)
    # Every launch offers the signals analyzer after main-audio, so readers of
    # analyzers[0] still see the standard one (music-automata D-013).
    signals = music_signals_analyzer_definition(audio_settings=audio_settings)
    return RuntimeDefinition(
        analyzers=(analyzer, signals),
        layers=(
            LayerDefinition(
                layer_id=CURRENT_BARS_LAYER_ID,
                layer_type=CURRENT_BARS_LAYER_TYPE,
                analyzer_id=STANDARD_ANALYZER_ID,
                settings=normalized,
            ),
        ),
        output_backend=output_backend,
    )


def compile_current_bars_graph(
    *,
    audio_settings: Any,
    frequency_settings: Any,
    sensitivity_settings: Any,
    num_bins: int,
    output_backend: str,
    layer_settings: Mapping[str, object] | None = None,
    settings: Any | None = None,
) -> CompiledRuntimePlan:
    """Compile the complete one-analyzer, one-bars-layer current scene."""

    if layer_settings is None:
        if settings is None:
            from config.settings import Settings

            settings = Settings()
        layer_settings = current_bars_settings_from_runtime(settings)
    return compile_runtime_graph(
        current_bars_runtime_definition(
            audio_settings=audio_settings,
            frequency_settings=frequency_settings,
            sensitivity_settings=sensitivity_settings,
            num_bins=num_bins,
            output_backend=output_backend,
            layer_settings=layer_settings,
        ),
        current_bars_runtime_capabilities(),
    )


def _settings_for_layer(
    base_settings: Any,
    normalized: Mapping[str, object],
) -> Any:
    settings = copy.deepcopy(base_settings)
    # Analyzer-owned launch settings are shared read-only; layer projections come
    # from the layer definition, never from these objects.
    settings.audio = base_settings.audio
    settings.frequency = base_settings.frequency
    settings.sensitivity = base_settings.sensitivity
    settings.color.theme = normalized["theme"]
    settings.overflow.enabled = normalized["overflow"]
    settings.shadow.enabled = normalized["shadow_enabled"]
    settings.peak.enabled = normalized["peak_enabled"]
    settings.peak.color_mode = normalized["peak_color_mode"]
    settings.peak.hold_seconds = normalized["peak_hold_seconds"]
    settings.peak.fall_rate = normalized["peak_fall_rate"]
    settings.scaling.gain = normalized["gain"]
    settings.scaling.auto_level = normalized["auto_level"]
    settings.scaling.headroom = normalized["auto_level_headroom"]
    settings.scaling.attack_seconds = normalized["auto_level_attack_seconds"]
    settings.scaling.release_seconds = normalized["auto_level_release_seconds"]
    settings.scaling.max_boost_db = normalized["auto_level_max_boost_db"]
    settings.scaling.response_curve = normalized["response_curve"]
    settings.smoothing.spread_radius = normalized["spread_radius"]
    settings.smoothing.spread_falloff = normalized["spread_falloff"]
    settings.smoothing.rise_seconds = normalized["smoothing_rise_seconds"]
    settings.smoothing.fall_seconds = normalized["smoothing_fall_seconds"]
    return settings


def _rotation_names(normalized: Mapping[str, object]) -> tuple[str, ...]:
    """The layer's themes in the order they show; one when it doesn't rotate."""

    names = [str(normalized["theme"])]
    if normalized["rotation_enabled"]:
        names += normalized["rotation_themes"]  # type: ignore[operator]
    return tuple(dict.fromkeys(names))  # its own Theme may be in the list too


def _layer_theme(normalized: Mapping[str, object]) -> Any:
    # The layer's brightness replaces the launch-wide boost
    # (fft-frequency-projection D-017).
    names = _rotation_names(normalized)
    themes = [get_theme(name, brightness_boost=normalized["brightness"]) for name in names]
    for theme in themes:
        if hasattr(theme, "cycle_speed"):
            theme.cycle_speed = normalized["dynamic_cycle_speed"]
            if bool(getattr(theme, "frozen", False)) != normalized["dynamic_frozen"]:
                theme.toggle_frozen()
    if len(themes) == 1:
        return themes[0]
    return RotatingTheme(
        themes,
        Rotation(names, normalized["rotation_change"], normalized["rotation_seconds"]),
        normalized["rotation_fade_seconds"],
    )


def _presentation_objects(
    normalized: Mapping[str, object],
    base_settings: Any,
    width: int,
    height: int,
) -> tuple[Any, Any]:
    settings = _settings_for_layer(base_settings, normalized)
    visualizer = BarsUnifiedVisualizer(width, height, settings)
    visualizer.gradient_mode = normalized["gradient"]
    visualizer.overflow_mode = normalized["overflow"]
    visualizer.bars_enabled = normalized["bars"]
    visualizer.full_mode = normalized["full"]
    visualizer.set_theme(_layer_theme(normalized))
    return settings, visualizer


def _build_current_bars(context: LayerBuildContext) -> LayerTypeRuntime:
    """The bars factory, its projection resolver, and pillow-bulk's shared image."""

    graph = context.graph
    settings = context.settings
    width = context.width
    height = context.height
    clock = context.clock
    analyzer_registry = context.analyzer_registry

    particle_pool = ParticlePool()  # this plan's interacting particles
    note_colors: NoteColors | None = None  # one for all of this plan's layers

    shared_output = None
    if graph.output_backend == PILLOW_BULK_OUTPUT_PATH:
        bars_layers = [
            layer for layer in graph.layers
            if layer.layer_type == CURRENT_BARS_LAYER_TYPE
        ]
        if bars_layers:
            prototype_settings = normalize_current_bars_settings(
                thaw_settings(bars_layers[0].settings),
                graph.output_backend,
            )
        else:
            prototype_settings = current_bars_settings_from_runtime(settings)
            prototype_settings.update(
                current_bars_settings_descriptor()["backend_constraints"][  # type: ignore[index]
                    PILLOW_BULK_OUTPUT_PATH
                ]
            )
        _prototype_settings, prototype = _presentation_objects(
            prototype_settings,
            settings,
            width,
            height,
        )
        shared_output = compile_pillow_bulk_bars_output(prototype, width, height)

    def bars_factory(
        definition: CompiledLayerDefinition,
        _analyzer: Any,
        output_backend: str,
    ) -> LayerRuntimeComponents:
        nonlocal note_colors
        normalized = normalize_current_bars_settings(
            thaw_settings(definition.settings),
            output_backend,
        )
        layer_settings, layer_visualizer = _presentation_objects(
            normalized,
            settings,
            width,
            height,
        )
        particles = particle_field(normalized, width, height)
        # A hidden layer isn't prepared, so the pool would wait for it forever.
        if particles is not None and definition.visible and normalized["particle_interact"]:
            particle_pool.add(particles)
        shown_themes = set(_rotation_names(normalized))
        needs_song = len(shown_themes) > 1 and normalized["rotation_change"] != BY_TIME
        if particles is not None and normalized["particle_color"] == "theme":
            shown_themes.add(normalized["particle_theme"])
        # A hidden layer isn't prepared, so it doesn't make the notes be read.
        follows_notes = definition.visible and bool(shown_themes & _NOTE_THEME_NAMES)
        if follows_notes and note_colors is None:
            try:
                note_colors = note_colors_for(analyzer_registry, definition.analyzer, settings.audio)
            except ValueError as exc:
                raise LayerPlanCompilationError(str(exc), layer_id=definition.layer_id) from exc
        presentation = _CurrentBarsPresentation(
            ScalingProcessor(
                scaling_settings=layer_settings.scaling,
                smoothing_settings=layer_settings.smoothing,
                peak_settings=layer_settings.peak,
                num_bins=width,
            ),
            layer_visualizer,
            layer_settings,
            clock,
            particles,
            str(normalized["particle_color"]),
            get_theme(
                str(normalized["particle_theme"]),
                brightness_boost=normalized["brightness"],
            )
            if normalized["particle_color"] == "theme"
            else None,
            # The capture's owner, whatever projection this layer reads.
            finder_for(analyzer_registry.resolve(definition.analyzer))
            if needs_song or shown_themes & _ALBUM_THEME_NAMES
            else None,
            note_colors if follows_notes else None,
        )
        if output_backend == DIRECT_OUTPUT_PATH:
            executor = _DirectBarsExecutor(presentation, height)
        elif output_backend == PILLOW_BULK_OUTPUT_PATH:
            assert shared_output is not None
            executor = _PillowBulkBarsExecutor(
                presentation,
                shared_output,
            )
        else:
            raise LayerPlanCompilationError(
                f"unsupported current bars backend {output_backend!r}"
            )
        return LayerRuntimeComponents(
            presentation_state=presentation,
            prepare=presentation.prepare,
            draw=executor.draw,
            smoothed_bars=presentation.smoothed_bars,
        )

    def projection_analyzer(definition: CompiledLayerDefinition) -> Any:
        normalized = normalize_current_bars_settings(
            thaw_settings(definition.settings),
            graph.output_backend,
        )
        try:
            return analyzer_registry.resolve_projection(
                definition.analyzer,
                {
                    name: normalized[name]
                    for name in CURRENT_BARS_PROJECTION_SETTING_NAMES
                },
                layer_analysis(normalized, settings.audio),
                visible=definition.visible,
            )
        except ValueError as exc:
            # Sample-rate checks such as Nyquist only fail here; name the layer.
            raise LayerPlanCompilationError(
                str(exc), layer_id=definition.layer_id
            ) from exc

    frame_hooks = None
    if shared_output is not None:
        frame_hooks = (
            lambda _canvas: shared_output.begin_frame(),
            shared_output.end_frame,
        )
    return LayerTypeRuntime(
        factory=bars_factory,
        resolve_analyzer=projection_analyzer,
        frame_hooks=frame_hooks,
    )


CURRENT_BARS = LayerType(
    layer_type=CURRENT_BARS_LAYER_TYPE,
    analyzer_types=frozenset({STANDARD_ANALYZER_TYPE}),
    output_backends=frozenset({DIRECT_OUTPUT_PATH, PILLOW_BULK_OUTPUT_PATH}),
    descriptor=current_bars_settings_descriptor,
    normalize=normalize_current_bars_settings,
    build=_build_current_bars,
)
# The layer types this program offers are core.layer_types.PRODUCTION_LAYER_TYPES.


def compile_layer_plan(
    graph: CompiledRuntimePlan,
    analyzer_registry: AnalyzerRegistry,
    layer_types: tuple[LayerType, ...],
    *,
    settings: Any,
    width: int,
    height: int,
    clock: Callable[[], float] = time.monotonic,
) -> OrderedLayerPlan:
    """Compile every layer through its own type's entry in ``layer_types``.

    Every type that supports the graph's backend is built once, used or not, so a
    backend's shared output exists even with no layers. ``clock`` gives each layer
    its call times in seconds (D-026).
    """

    table: dict[str, LayerType] = {}
    for layer_type in layer_types:
        if layer_type.layer_type in table:
            raise LayerPlanCompilationError(
                f"duplicate layer type {layer_type.layer_type!r}"
            )
        table[layer_type.layer_type] = layer_type
    backend = graph.output_backend
    for layer in graph.layers:
        entry = table.get(layer.layer_type)
        if entry is None:
            raise LayerPlanCompilationError(
                f"no layer type {layer.layer_type!r}", layer_id=layer.layer_id
            )
        if backend not in entry.output_backends:
            raise LayerPlanCompilationError(
                f"layer type {layer.layer_type!r} does not support backend {backend!r}",
                layer_id=layer.layer_id,
            )

    context = LayerBuildContext(
        graph=graph,
        analyzer_registry=analyzer_registry,
        settings=settings,
        width=width,
        height=height,
        clock=clock,
    )
    runtimes = {
        name: entry.build(context)
        for name, entry in table.items()
        if backend in entry.output_backends
    }

    if backend == DIRECT_OUTPUT_PATH:
        begin_draw: Callable[[Any], None] = lambda canvas: canvas.Clear()
        end_draw: Callable[[Any], None] = lambda _canvas: None
    else:
        hooks = next(
            (runtime.frame_hooks for runtime in runtimes.values() if runtime.frame_hooks),
            None,
        )
        if hooks is None:
            raise LayerPlanCompilationError(
                f"no layer type provides the {backend!r} output"
            )
        begin_draw, end_draw = hooks

    return compile_ordered_layer_plan(
        graph,
        analyzer_registry,
        {name: runtime.factory for name, runtime in runtimes.items()},
        begin_draw=begin_draw,
        end_draw=end_draw,
        analyzer_resolver=lambda definition: runtimes[
            definition.layer_type
        ].resolve_analyzer(definition),
    )


def compile_current_bars_layer_plan(
    graph: CompiledRuntimePlan,
    analyzer_registry: AnalyzerRegistry,
    *,
    settings: Any,
    width: int,
    height: int,
    clock: Callable[[], float] = time.monotonic,
) -> OrderedLayerPlan:
    """Compile a bars-only plan with the bars type alone.

    ``clock`` gives each layer's scaler its call times in seconds (D-026).
    """

    if any(layer.layer_type != CURRENT_BARS_LAYER_TYPE for layer in graph.layers):
        raise LayerPlanCompilationError("current bars compiler received another layer type")
    return compile_layer_plan(
        graph,
        analyzer_registry,
        (CURRENT_BARS,),
        settings=settings,
        width=width,
        height=height,
        clock=clock,
    )


__all__ = [
    "ActiveLayerPlan",
    "CURRENT_BARS",
    "CURRENT_BARS_LAYER_ID",
    "CURRENT_BARS_LAYER_TYPE",
    "CURRENT_BARS_PROJECTION_SETTING_NAMES",
    "CURRENT_BARS_SETTING_NAMES",
    "CompiledLayerRuntime",
    "LayerPlanCompilationError",
    "LayerRuntimeComponents",
    "LayerBuildContext",
    "LayerSettingsError",
    "LayerType",
    "LayerTypeRuntime",
    "OrderedLayerPlan",
    "compile_current_bars_graph",
    "compile_current_bars_layer_plan",
    "compile_layer_plan",
    "compile_ordered_layer_plan",
    "current_bars_runtime_definition",
    "current_bars_runtime_capabilities",
    "current_bars_settings_descriptor",
    "current_bars_settings_from_runtime",
    "normalize_current_bars_settings",
    "runtime_capabilities",
]
