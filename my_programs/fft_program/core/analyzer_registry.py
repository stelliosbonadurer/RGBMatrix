"""In-process ownership and reuse for compiled FFT analyzers.

The registry is a control/lifecycle seam around the existing analyzer runtime.  It
uses the canonical slots produced by :mod:`core.runtime_graph` to construct one
runtime per equivalent definition, then hands callers a direct runtime reference.
It is deliberately not consulted by the per-frame analysis or render paths.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Protocol, TypeAlias

from core.analysis_plan import (
    StandardAnalysisCandidate,
    canonical_floor_points,
    canonical_weight_points,
    floor_points_document,
    weight_points_document,
)
from core.bands import Band
from core.layer_analysis import LayerAnalysis
from core.music_signals import (
    MUSIC_SIGNALS_ANALYZER_ID,
    MUSIC_SIGNALS_ANALYZER_TYPE,
    SIGNAL_COUNT,
    signal_catalog,
)
from core.runtime_graph import (
    AnalyzerCapability,
    AnalyzerDefinition,
    CompiledAnalyzerDefinition,
    CompiledRuntimePlan,
    RuntimeCapabilities,
    RuntimeDefinition,
    compile_runtime_graph,
    thaw_settings,
)


STANDARD_ANALYZER_TYPE = "standard-fft-magnitudes"
STANDARD_ANALYZER_ID = "main-audio"


class AnalyzerRegistryError(ValueError):
    """Raised before an unsupported compiled analyzer plan can start."""


class _AnalyzerRuntime(Protocol):
    """Lifecycle plus direct result-lease surface required by this registry."""

    def setup(self) -> int: ...

    def start(self) -> None: ...

    def stop(self) -> None: ...

    def get_fft_magnitudes(self) -> Any: ...

    def release_fft_magnitudes(self) -> None: ...


AnalyzerFactory: TypeAlias = Callable[[CompiledAnalyzerDefinition], _AnalyzerRuntime]


_CAPTURE_SETTING_NAMES = (
    "source",
    "device",
    "resolved_device",
    "sample_rate",
    "capture_channels",
    "capture_dtype",
    "channel",
    "block_size",
)
_TRANSFORM_SETTING_NAMES = ("block_size", "fft_size")
_PROJECTION_SETTING_NAMES = (
    "min_freq",
    "max_freq",
    "noise_floor_dbfs",
    "aggregation",
    "weight_points",
    "frequency_scale",
    "floor_points",
)


# The signals analyzer owns no projection: only what picks the capture and the
# transform it shares with the standard analyzer (music-automata D-013).
_SIGNALS_SETTING_NAMES = (*_CAPTURE_SETTING_NAMES, "fft_size")


def _signals_settings_for(definition: CompiledAnalyzerDefinition) -> dict[str, object]:
    settings = thaw_settings(definition.settings)
    if set(settings) != set(_SIGNALS_SETTING_NAMES):
        raise AnalyzerRegistryError(
            f"analyzer {definition.analyzer_id!r} has incomplete music-signals settings"
        )
    return settings


def _settings_for(definition: CompiledAnalyzerDefinition) -> dict[str, object]:
    settings = thaw_settings(definition.settings)
    required = set(_CAPTURE_SETTING_NAMES) | {"fft_size"} | set(
        _PROJECTION_SETTING_NAMES
    )
    if set(settings) != required:
        raise AnalyzerRegistryError(
            f"analyzer {definition.analyzer_id!r} has incomplete standard settings"
        )
    return settings


def _capture_key(settings: Mapping[str, object]) -> tuple[object, ...]:
    return tuple(settings[name] for name in _CAPTURE_SETTING_NAMES)


def _transform_key(settings: Mapping[str, object]) -> tuple[object, ...]:
    # Window type is fixed to Hann in schema version 1. Keeping the transform key
    # distinct makes another window/size/cadence an explicit future runtime choice.
    return ("hann", *(settings[name] for name in _TRANSFORM_SETTING_NAMES))


def _projection_candidate(
    definition: CompiledAnalyzerDefinition,
    settings: Mapping[str, object],
    analysis: LayerAnalysis | None = None,
    columns: int | None = None,
    bands: tuple[Band, ...] = (),
) -> StandardAnalysisCandidate:
    return StandardAnalysisCandidate(
        schema_version=1,
        block_size=(
            settings["block_size"]  # type: ignore[arg-type]
            if analysis is None
            else analysis.block_size
        ),
        fft_size=settings["fft_size"],  # type: ignore[arg-type]
        num_bins=definition.result_shape[0] if columns is None else columns,
        min_freq=settings["min_freq"],  # type: ignore[arg-type]
        max_freq=settings["max_freq"],  # type: ignore[arg-type]
        weight_points=canonical_weight_points(settings["weight_points"]),
        aggregation=settings["aggregation"],  # type: ignore[arg-type]
        frequency_scale=settings["frequency_scale"],  # type: ignore[arg-type]
        # The floor is compiled into the plan (fft-frequency-projection D-030).
        noise_floor_dbfs=float(settings["noise_floor_dbfs"]),  # type: ignore[arg-type]
        floor_points=canonical_floor_points(settings["floor_points"]),
        bands=bands,
    )


@dataclass(slots=True)
class PreparedProjectionPlan:
    """Per-layer projection views staged until a frame-boundary swap.

    It also stages whether music signals run (D-012): a layer that resolves the
    signals analyzer turns them on at once; commit turns them off when no layer of
    the new plan used them; rollback restores what was there before. The primary
    projection is filled in the same way only while a visible layer reads it.
    """

    _registry: "AnalyzerRegistry"
    _used_keys: set[object]
    _created_keys: list[object]
    _signals_were_active: bool = False
    _signals_used: bool = False
    _primary_was_idle: bool = False
    _primary_shown: bool = True
    _finished: bool = False

    def commit(self) -> None:
        if self._finished:
            return
        self._registry._commit_projection_prepare(self)
        self._finished = True

    def rollback(self) -> None:
        if self._finished:
            return
        self._registry._rollback_projection_prepare(self)
        self._finished = True


def standard_analyzer_definition(
    analyzer_id: str,
    *,
    audio_settings: Any,
    frequency_settings: Any,
    sensitivity_settings: Any,
    num_bins: int,
) -> AnalyzerDefinition:
    """Snapshot every source/projection input that determines standard results."""

    return AnalyzerDefinition(
        analyzer_id=analyzer_id,
        analyzer_type=STANDARD_ANALYZER_TYPE,
        result_shape=(num_bins,),
        result_dtype="float32",
        settings={
            "source": audio_settings.source_id,
            "device": audio_settings.device,
            "resolved_device": audio_settings.resolved_device,
            "sample_rate": audio_settings.resolved_sample_rate,
            "capture_channels": audio_settings.capture_channels,
            "capture_dtype": audio_settings.capture_dtype,
            "channel": audio_settings.channel,
            "block_size": audio_settings.block_size,
            "fft_size": audio_settings.fft_size,
            "min_freq": frequency_settings.active_min_freq,
            "max_freq": frequency_settings.active_max_freq,
            "noise_floor_dbfs": sensitivity_settings.noise_floor_dbfs,
            "aggregation": sensitivity_settings.aggregation,
            "weight_points": weight_points_document(
                sensitivity_settings.weight_points
            ),
            "frequency_scale": frequency_settings.frequency_scale,
            "floor_points": floor_points_document(sensitivity_settings.floor_points),
        },
    )


def music_signals_analyzer_definition(
    analyzer_id: str = MUSIC_SIGNALS_ANALYZER_ID,
    *,
    audio_settings: Any,
) -> AnalyzerDefinition:
    """The music-signals analyzer on the standard analyzer's capture and FFT."""

    return AnalyzerDefinition(
        analyzer_id=analyzer_id,
        analyzer_type=MUSIC_SIGNALS_ANALYZER_TYPE,
        result_shape=(SIGNAL_COUNT,),
        result_dtype="float64",
        settings={
            "source": audio_settings.source_id,
            "device": audio_settings.device,
            "resolved_device": audio_settings.resolved_device,
            "sample_rate": audio_settings.resolved_sample_rate,
            "capture_channels": audio_settings.capture_channels,
            "capture_dtype": audio_settings.capture_dtype,
            "channel": audio_settings.channel,
            "block_size": audio_settings.block_size,
            "fft_size": audio_settings.fft_size,
        },
    )


def music_signals_analyzer_capability() -> AnalyzerCapability:
    """The music-signals analyzer type and its signal catalog (D-005)."""

    return AnalyzerCapability(
        analyzer_type=MUSIC_SIGNALS_ANALYZER_TYPE,
        result_dtypes=frozenset({"float64"}),
        result_ranks=frozenset({1}),
        signal_catalog=signal_catalog(),
    )


def standard_analyzer_capabilities() -> RuntimeCapabilities:
    """Return the trusted Step 2 catalog for the one real analyzer type."""

    return RuntimeCapabilities(
        analyzers=(
            AnalyzerCapability(
                analyzer_type=STANDARD_ANALYZER_TYPE,
                result_dtypes=frozenset({"float32"}),
                result_ranks=frozenset({1}),
            ),
        ),
        layers=(),
    )


def compile_standard_analyzer_plan(
    *,
    audio_settings: Any,
    frequency_settings: Any,
    sensitivity_settings: Any,
    num_bins: int,
    output_backend: str,
) -> CompiledRuntimePlan:
    """Compile the current single-analyzer graph without introducing layers."""

    definition = standard_analyzer_definition(
        STANDARD_ANALYZER_ID,
        audio_settings=audio_settings,
        frequency_settings=frequency_settings,
        sensitivity_settings=sensitivity_settings,
        num_bins=num_bins,
    )
    return compile_runtime_graph(
        RuntimeDefinition(
            analyzers=(definition,),
            layers=(),
            output_backend=output_backend,
        ),
        standard_analyzer_capabilities(),
    )


class AnalyzerRegistry:
    """Own one capture/FFT runtime and its canonical projection views."""

    def __init__(
        self,
        plan: CompiledRuntimePlan,
        factories: Mapping[str, AnalyzerFactory],
    ) -> None:
        if not isinstance(plan, CompiledRuntimePlan):
            raise AnalyzerRegistryError("plan must be a CompiledRuntimePlan")
        if not plan.analyzers:
            raise AnalyzerRegistryError("analyzer registry requires one analyzer")
        # The signals analyzer shares the standard one's capture and transform
        # (D-013); every other analyzer is the standard FFT owner.
        signals = tuple(
            definition for definition in plan.analyzers
            if definition.analyzer_type == MUSIC_SIGNALS_ANALYZER_TYPE
        )
        standard = tuple(
            definition for definition in plan.analyzers
            if definition.analyzer_type != MUSIC_SIGNALS_ANALYZER_TYPE
        )
        if not standard:
            raise AnalyzerRegistryError(
                "music signals need a standard analyzer to share its capture and FFT"
            )
        if len({definition.canonical_key for definition in standard}) != 1:
            raise AnalyzerRegistryError(
                "runtime supports exactly one canonical FFT transform"
            )
        if len({definition.canonical_key for definition in signals}) > 1:
            raise AnalyzerRegistryError(
                "runtime supports exactly one music-signals analyzer"
            )
        first = standard[0]
        factory = factories.get(first.analyzer_type)
        if factory is None:
            raise AnalyzerRegistryError(
                f"no runtime factory for analyzer type {first.analyzer_type!r}"
            )
        first_settings = _settings_for(first)
        self._capture_key = _capture_key(first_settings)
        self._transform_key = _transform_key(first_settings)
        self._signals_key = signals[0].canonical_key if signals else None
        for definition in signals:
            self._validate_signals_pipeline(definition)
        owner = factory(first)
        self._validate_runtime(owner, first)
        self._owner = owner
        self._primary_key = first.canonical_key
        self._primary_projection_key = self._layer_projection_key(
            first, first_settings
        )
        self._projection_runtimes: dict[object, _AnalyzerRuntime] = {
            self._primary_projection_key: owner
        }
        self._projection_prepared: PreparedProjectionPlan | None = None
        self._state = "created"

    @staticmethod
    def _layer_projection_key(
        definition: CompiledAnalyzerDefinition,
        settings: Mapping[str, object],
    ) -> tuple[object, ...]:
        return (
            definition.analyzer_type,
            definition.result_shape,
            definition.result_dtype,
            settings["block_size"],
            settings["fft_size"],
            settings["min_freq"],
            settings["max_freq"],
            settings["noise_floor_dbfs"],
            # How bins combine is a projection setting (D-012); curve and spread
            # are presentation and never reach this key.
            settings["aggregation"],
            # Lists are unhashable; the canonical tuple also makes key equality
            # independent of the order points arrived in.
            canonical_weight_points(settings["weight_points"]),
            # The scale moves every bar edge and weight (fft-frequency-projection
            # D-019), so layers on different scales never share a projection.
            settings["frequency_scale"],
            # The floor curve changes each bar's floor (D-015), canonical like the
            # weight points.
            canonical_floor_points(settings["floor_points"]),
        )

    def _validate_signals_pipeline(
        self,
        definition: CompiledAnalyzerDefinition,
    ) -> None:
        settings = _signals_settings_for(definition)
        if _capture_key(settings) != self._capture_key:
            raise AnalyzerRegistryError(
                "music signals must share the standard analyzer's capture source"
            )
        if _transform_key(settings) != self._transform_key:
            raise AnalyzerRegistryError(
                "music signals must share the standard analyzer's block_size, "
                "fft_size, and Hann window"
            )

    def _validate_shared_pipeline(
        self,
        definition: CompiledAnalyzerDefinition,
    ) -> dict[str, object]:
        if definition.canonical_key != self._primary_key:
            raise AnalyzerRegistryError(
                f"analyzer {definition.analyzer_id!r} is not owned by this registry"
            )
        settings = _settings_for(definition)
        if _capture_key(settings) != self._capture_key:
            raise AnalyzerRegistryError(
                "all standard analyzers must share one physical capture source"
            )
        if _transform_key(settings) != self._transform_key:
            raise AnalyzerRegistryError(
                "separate FFT transforms are not active yet; analyzers must share "
                "block_size, fft_size, and Hann window"
            )
        return settings

    @staticmethod
    def _validate_runtime(
        runtime: object,
        definition: CompiledAnalyzerDefinition,
    ) -> None:
        for method_name in (
            "setup",
            "start",
            "stop",
            "get_fft_magnitudes",
            "release_fft_magnitudes",
        ):
            if not callable(getattr(runtime, method_name, None)):
                raise AnalyzerRegistryError(
                    f"factory for analyzer {definition.analyzer_id!r} returned a "
                    f"runtime without callable {method_name}()"
                )

    @property
    def state(self) -> str:
        """Expose the small lifecycle state for control-plane diagnostics/tests."""

        return self._state

    @property
    def runtime_count(self) -> int:
        """Number of active FFT transform runtimes."""

        return 1

    @property
    def projection_count(self) -> int:
        """Number of retained layer projection result views."""

        return len(self._projection_runtimes)

    @property
    def capture_count(self) -> int:
        """The number of physical capture/FFT owners (currently exactly one)."""

        return 1

    def begin_projection_prepare(self) -> PreparedProjectionPlan:
        """Begin one bounded layer-plan projection transaction."""
        if self._projection_prepared is not None:
            raise RuntimeError("a layer projection plan is already prepared")
        prepared = PreparedProjectionPlan(
            self, set(), [], _signals_were_active=self._signals_active(),
            _primary_was_idle=bool(getattr(self._owner, "primary_idle", False)),
        )
        self._projection_prepared = prepared
        return prepared

    def _signals_active(self) -> bool:
        return bool(getattr(self._owner, "signals_active", False))

    def _set_signals_active(self, active: bool) -> None:
        setter = getattr(self._owner, "set_signals_active", None)
        if callable(setter):
            setter(active)
        elif active:
            raise AnalyzerRegistryError("analyzer runtime does not support music signals")

    def is_owner(self, runtime: object) -> bool:
        """Whether this is the capture's owner, which is the primary projection's view too."""
        return runtime is self._owner

    def show_primary(self, shown: bool) -> None:
        """Say whether a visible layer of the plan being prepared reads the primary projection."""
        if self._projection_prepared is not None:
            self._projection_prepared._primary_shown = shown
            if shown:
                self._set_primary_idle(False)  # at once, so it has a result at the swap

    def _set_primary_idle(self, idle: bool) -> None:
        setter = getattr(self._owner, "set_primary_idle", None)
        if callable(setter):
            setter(idle)

    def _resolve_signals(self, definition: CompiledAnalyzerDefinition) -> Any:
        if self._signals_key is None or definition.canonical_key != self._signals_key:
            raise AnalyzerRegistryError(
                f"analyzer {definition.analyzer_id!r} is not owned by this registry"
            )
        view_of = getattr(self._owner, "signals_view", None)
        if not callable(view_of):
            raise AnalyzerRegistryError("analyzer runtime does not support music signals")
        view = view_of()
        self._validate_runtime(view, definition)
        self._set_signals_active(True)
        prepared = self._projection_prepared
        if prepared is not None:
            prepared._signals_used = True
        return view

    def resolve_projection(
        self,
        definition: CompiledAnalyzerDefinition,
        projection_settings: Mapping[str, object],
        analysis: LayerAnalysis | None = None,
        *,
        visible: bool = True,
        columns: int | None = None,
        bands: tuple[Band, ...] = (),
        reader: str = "",
    ) -> _AnalyzerRuntime:
        """Resolve one layer range onto the shared capture owner.

        ``analysis`` is the layer's own, or None for the launch's (ADR-0012). A hidden
        layer gets an idle projection of its own, so showing it makes another.
        ``columns`` is for a reading that isn't drawn: how many values it has. With
        ``bands`` each of them is the level of one range (ADR-0026). Only one reader at a
        time can hold a result, so one that reads while a layer holds its own gives a
        ``reader`` name, which keeps its projection apart from an equal one.
        """
        base = self._validate_shared_pipeline(definition)
        settings = dict(base)
        if set(projection_settings) != set(_PROJECTION_SETTING_NAMES):
            raise AnalyzerRegistryError("layer projection settings are incomplete")
        settings.update(projection_settings)
        key = self._layer_projection_key(definition, settings)
        if analysis is not None:
            key = (*key, analysis)
        if not visible:
            key = (*key, "hidden")
        if columns is not None:
            key = (*key, "columns", columns)
        if bands:
            key = (*key, "bands", bands)
        if reader:
            key = (*key, "reader", reader)
        runtime = self._projection_runtimes.get(key)
        prepared = self._projection_prepared
        if runtime is None:
            candidate = _projection_candidate(definition, settings, analysis, columns, bands)
            creator = getattr(self._owner, "create_projection", None)
            if not callable(creator):
                raise AnalyzerRegistryError(
                    "analyzer runtime does not support per-layer projections"
                )
            runtime = (
                creator(candidate)
                if analysis is None and visible
                else creator(candidate, analysis, idle=not visible)
            )
            self._validate_runtime(runtime, definition)
            self._projection_runtimes[key] = runtime
            if prepared is not None:
                prepared._created_keys.append(key)
        if prepared is not None:
            prepared._used_keys.add(key)
        return runtime

    def _remove_projection_runtime(self, key: object) -> None:
        if key == self._primary_projection_key:
            return
        runtime = self._projection_runtimes.pop(key, None)
        if runtime is None:
            return
        remover = getattr(self._owner, "remove_projection", None)
        if callable(remover):
            remover(runtime)

    def _commit_projection_prepare(
        self,
        prepared: PreparedProjectionPlan,
    ) -> None:
        if self._projection_prepared is not prepared:
            raise RuntimeError("prepared layer projection plan is not active")
        keep = frozenset(prepared._used_keys)
        for key in tuple(self._projection_runtimes):
            if key not in keep and key != self._primary_projection_key:
                self._remove_projection_runtime(key)
        if not prepared._signals_used and self._signals_active():
            self._set_signals_active(False)
        self._set_primary_idle(not prepared._primary_shown)
        self._projection_prepared = None

    def _rollback_projection_prepare(
        self,
        prepared: PreparedProjectionPlan,
    ) -> None:
        if self._projection_prepared is not prepared:
            return
        for key in reversed(prepared._created_keys):
            self._remove_projection_runtime(key)
        if self._signals_active() != prepared._signals_were_active:
            self._set_signals_active(prepared._signals_were_active)
        self._set_primary_idle(prepared._primary_was_idle)
        self._projection_prepared = None

    def resolve(self, definition: CompiledAnalyzerDefinition) -> _AnalyzerRuntime:
        """Resolve once during assembly; callers retain the returned direct object."""

        if not isinstance(definition, CompiledAnalyzerDefinition):
            raise AnalyzerRegistryError(
                "analyzer reference must be a CompiledAnalyzerDefinition"
            )
        if definition.analyzer_type == MUSIC_SIGNALS_ANALYZER_TYPE:
            return self._resolve_signals(definition)
        if definition.canonical_key != self._primary_key:
            raise AnalyzerRegistryError(
                f"analyzer {definition.analyzer_id!r} is not owned by this registry"
            )
        return self._owner

    def setup(self) -> int:
        """Set up the one physical analyzer exactly once."""

        if self._state != "created":
            raise RuntimeError(f"cannot set up analyzer registry from {self._state!r}")
        try:
            sample_rate = self._owner.setup()
        except BaseException:
            self._state = "failed"
            raise
        self._state = "setup"
        return sample_rate

    def start(self) -> None:
        """Start the one physical capture/analysis runtime exactly once."""

        if self._state != "setup":
            raise RuntimeError(f"cannot start analyzer registry from {self._state!r}")
        try:
            self._owner.start()
        except BaseException:
            self._state = "failed"
            try:
                self._owner.stop()
            except BaseException as cleanup_error:
                raise RuntimeError(
                    "analyzer startup and cleanup both failed"
                ) from cleanup_error
            raise
        self._state = "running"

    def stop(self) -> None:
        """Stop the owned analyzer once; repeated shutdown remains harmless."""

        if self._state == "stopped":
            return
        if self._state == "created":
            self._state = "stopped"
            return
        try:
            self._owner.stop()
        finally:
            self._state = "stopped"

    def __enter__(self) -> "AnalyzerRegistry":
        self.setup()
        self.start()
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> bool:
        self.stop()
        return False


__all__ = [
    "AnalyzerFactory",
    "AnalyzerRegistry",
    "AnalyzerRegistryError",
    "STANDARD_ANALYZER_ID",
    "MUSIC_SIGNALS_ANALYZER_ID",
    "MUSIC_SIGNALS_ANALYZER_TYPE",
    "STANDARD_ANALYZER_TYPE",
    "compile_standard_analyzer_plan",
    "music_signals_analyzer_capability",
    "music_signals_analyzer_definition",
    "standard_analyzer_capabilities",
    "standard_analyzer_definition",
]
