"""Validated standard-analysis configuration and compiled runtime plan.

The candidate is a control-plane value.  Validation and NumPy array construction
happen only when a candidate is compiled; steady-state FFT analysis consumes the
compact plan directly.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

import numpy as np  # type: ignore

from config.weighting import (
    DEFAULT_FLOOR_POINTS,
    DEFAULT_HIGH_FREQ_WEIGHT,
    DEFAULT_LOW_FREQ_WEIGHT,
    DEFAULT_WEIGHT_POINTS,
    FLOOR_OFFSET_DB_MAX,
    FLOOR_OFFSET_DB_MIN,
    MAX_FLOOR_POINTS,
    MIN_FLOOR_POINTS,
    FloorPoints,
    FloorPointsError,
    MAX_WEIGHT_POINTS,
    MIN_WEIGHT_POINTS,
    WEIGHT_MAX,
    WEIGHT_MIN,
    WEIGHT_POSITION_MAX,
    WEIGHT_POSITION_MIN,
    WeightPoints,
    WeightPointsError,
    canonical_floor_points,
    canonical_weight_points,
    floor_points_document,
    legacy_weight_points,
    weight_points_document,
)
from core.bands import Band, BandMap
from core.notes import KeyMap, NoteMap


STANDARD_ANALYSIS_SCHEMA_VERSION = 1

# How the FFT bins inside one bar combine into its reading (D-012). Each method has
# its own full-scale constant, so a full-scale sine reads 1.0 (D-017, D-037, D-038).
AGGREGATION_MEAN = "mean"
AGGREGATION_BAND_ENERGY = "band_energy"
AGGREGATION_MAX = "max"
AGGREGATIONS = (AGGREGATION_MEAN, AGGREGATION_BAND_ENERGY, AGGREGATION_MAX)
AGGREGATION_DEFAULT = AGGREGATION_MEAN

# How a layer's range is divided into bars (fft-frequency-projection D-019). The
# user picks one; nothing chooses or switches it automatically (D-001).
FREQUENCY_SCALE_LOG = "log"
FREQUENCY_SCALE_LINEAR = "linear"
FREQUENCY_SCALES = (FREQUENCY_SCALE_LOG, FREQUENCY_SCALE_LINEAR)
# Not divisions of the range, and no choice of a bars layer: the 12 notes, all octaves of
# the range together (ADR-0013), and every key from C2 up by itself (ADR-0032).
FREQUENCY_SCALE_NOTES = "notes"
FREQUENCY_SCALE_KEYS = "keys"
NOTE_SCALES = (FREQUENCY_SCALE_NOTES, FREQUENCY_SCALE_KEYS)
FREQUENCY_SCALE_DEFAULT = FREQUENCY_SCALE_LOG

# The noise floor's bounds and default, in dBFS (D-017, D-030, D-033). -65 was kept
# after the fft-level-controls M5 in-room check (D-048), not measured. Each bar's
# floor, base plus its floor-curve offset, is clamped to the same bounds
# (fft-frequency-projection D-015).
NOISE_FLOOR_DBFS_MIN = -120.0
NOISE_FLOOR_DBFS_MAX = -20.0
NOISE_FLOOR_DBFS_DEFAULT = -65.0


class AnalysisPlanValidationError(ValueError):
    """Raised before an invalid standard-analysis candidate can be activated."""


def _require_integer(name: str, value: Any, *, minimum: int = 1) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise AnalysisPlanValidationError(
            f"{name} must be an integer greater than or equal to {minimum}"
        )


def _require_finite_number(
    name: str,
    value: Any,
    *,
    minimum: float | None = None,
    maximum: float | None = None,
) -> None:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(float(value))
    ):
        raise AnalysisPlanValidationError(f"{name} must be a finite number")
    if minimum is not None and value < minimum:
        raise AnalysisPlanValidationError(
            f"{name} must be greater than or equal to {minimum:g}"
        )
    if maximum is not None and value > maximum:
        raise AnalysisPlanValidationError(
            f"{name} must be less than or equal to {maximum:g}"
        )


@dataclass(frozen=True, slots=True)
class StandardAnalysisCandidate:
    """Versioned inputs that determine the standard one-analyzer projection."""

    schema_version: int
    block_size: int
    fft_size: int
    num_bins: int
    min_freq: float
    max_freq: float
    weight_points: WeightPoints
    aggregation: str = AGGREGATION_DEFAULT
    frequency_scale: str = FREQUENCY_SCALE_DEFAULT
    # The floor is part of the projection (fft-frequency-projection D-030).
    noise_floor_dbfs: float = NOISE_FLOOR_DBFS_DEFAULT
    floor_points: FloorPoints = DEFAULT_FLOOR_POINTS
    # Ranges of their own in place of bars, one for each of ``num_bins`` (ADR-0026).
    bands: tuple[Band, ...] = ()

    def __post_init__(self) -> None:
        _require_integer("schema_version", self.schema_version)
        if self.schema_version != STANDARD_ANALYSIS_SCHEMA_VERSION:
            raise AnalysisPlanValidationError(
                f"unsupported standard-analysis schema version: {self.schema_version!r}"
            )
        _require_integer("block_size", self.block_size)
        _require_integer("fft_size", self.fft_size)
        _require_integer("num_bins", self.num_bins)
        if self.fft_size < self.block_size:
            raise AnalysisPlanValidationError(
                "fft_size must be greater than or equal to block_size"
            )
        _require_finite_number("min_freq", self.min_freq, minimum=1.0)
        _require_finite_number("max_freq", self.max_freq, minimum=1.0)
        if self.max_freq <= self.min_freq:
            raise AnalysisPlanValidationError("max_freq must be greater than min_freq")
        if self.bands and (
            len(self.bands) != self.num_bins
            or self.aggregation != AGGREGATION_BAND_ENERGY
            or any(
                not self.min_freq <= low < high <= self.max_freq for low, high in self.bands)
        ):
            raise AnalysisPlanValidationError(
                "bands must be one increasing range for each bin, between min_freq and "
                "max_freq, read as band energy"
            )
        try:
            canonical = canonical_weight_points(self.weight_points)
        except WeightPointsError as exc:
            raise AnalysisPlanValidationError(str(exc)) from exc
        if canonical != self.weight_points:
            raise AnalysisPlanValidationError(
                "weight_points must be canonical (position, weight) tuples "
                "sorted by position"
            )
        if not isinstance(self.aggregation, str) or self.aggregation not in AGGREGATIONS:
            raise AnalysisPlanValidationError(
                f"aggregation must be one of {', '.join(AGGREGATIONS)}"
            )
        if (
            not isinstance(self.frequency_scale, str)
            or self.frequency_scale not in (*FREQUENCY_SCALES, *NOTE_SCALES)
        ):
            raise AnalysisPlanValidationError(
                f"frequency_scale must be one of {', '.join(FREQUENCY_SCALES)}"
            )
        _require_finite_number(
            "noise_floor_dbfs",
            self.noise_floor_dbfs,
            minimum=NOISE_FLOOR_DBFS_MIN,
            maximum=NOISE_FLOOR_DBFS_MAX,
        )
        try:
            canonical_floor = canonical_floor_points(self.floor_points)
        except FloorPointsError as exc:
            raise AnalysisPlanValidationError(str(exc)) from exc
        if canonical_floor != self.floor_points:
            raise AnalysisPlanValidationError(
                "floor_points must be canonical (position, offset_db) tuples "
                "sorted by position"
            )

    @classmethod
    def from_settings(
        cls,
        audio_settings: Any,
        frequency_settings: Any,
        sensitivity_settings: Any,
        num_bins: int,
    ) -> "StandardAnalysisCandidate":
        """Capture the current projection inputs without retaining mutable settings."""
        return cls(
            schema_version=STANDARD_ANALYSIS_SCHEMA_VERSION,
            block_size=audio_settings.block_size,
            fft_size=audio_settings.fft_size,
            num_bins=num_bins,
            min_freq=frequency_settings.active_min_freq,
            max_freq=frequency_settings.active_max_freq,
            weight_points=canonical_weight_points(sensitivity_settings.weight_points),
            aggregation=sensitivity_settings.aggregation,
            frequency_scale=frequency_settings.frequency_scale,
            noise_floor_dbfs=float(sensitivity_settings.noise_floor_dbfs),
            floor_points=canonical_floor_points(sensitivity_settings.floor_points),
        )


@dataclass(frozen=True, slots=True)
class StandardAnalysisPlan:
    """Array-oriented runtime inputs used by the standard FFT hot path.

    ``bin_weights`` is the weighting curve times ``spectrum_scale``, so one multiply
    both weights and normalizes a bar (D-017, D-031). ``spectrum_scale`` turns the
    ``aggregation`` method's raw reading of a bar into full-scale units, where a
    full-scale sine reads 1.0 (:func:`aggregation_scale`). ``bar_floor`` is each
    bar's noise floor in the same raw units, subtracted before the weights
    (fft-frequency-projection D-015, D-030).

    A bar's bins are one unbroken run, and each run begins where the last one with any
    ended. So the bars that have bins, ``lit``, cut the spectrum's ``span`` at
    ``cuts``, and one ``reduceat`` combines them all. ``counts`` are their bin counts.

    With ``reading`` set, it fills the bars instead, with the notes or with ranges of
    their own, and none of those are used; the weights are then only the scale, and the
    floor is the same for every bar.
    """

    fft_size: int
    window: np.ndarray
    bin_indices: tuple[np.ndarray, ...]
    bin_weights: np.ndarray
    bar_floor: np.ndarray
    lit: np.ndarray
    span: slice
    cuts: np.ndarray
    counts: np.ndarray
    spectrum_scale: float = 1.0
    aggregation: str = AGGREGATION_DEFAULT
    reading: NoteMap | KeyMap | BandMap | None = None


def spectrum_scale(window: np.ndarray) -> float:
    """What a raw magnitude is multiplied by so a full-scale sine reads 1.0 (D-031).

    A sine of amplitude A centred on an FFT bin has magnitude ``A × Σwindow / 2``
    there, whatever the zero padding.
    """
    return 2.0 / float(np.sum(window))


def band_energy_scale(window: np.ndarray, fft_size: int) -> float:
    """What a bar's raw ``sqrt(Σ|X|²)`` is multiplied by so a full-scale sine reads 1.0.

    By Parseval, a sine of amplitude A puts ``fft_size × A² × Σwindow² / 4`` of
    energy into the positive-frequency bins, whatever the zero padding, so a bar
    that holds all of it reads 1.0 (D-038). A narrower bar holds a share and reads
    less.
    """
    return 2.0 / math.sqrt(float(fft_size) * float(np.sum(window * window)))


def aggregation_scale(aggregation: str, window: np.ndarray, fft_size: int) -> float:
    """The full-scale constant for one aggregation method (D-017, D-037, D-038).

    Mean and max share :func:`spectrum_scale`: for max, a full-scale sine centred on
    any bin in a bar reads 1.0; for mean, in a bar that bin fills.
    """
    if aggregation == AGGREGATION_BAND_ENERGY:
        return band_energy_scale(window, fft_size)
    return spectrum_scale(window)


def raw_noise_floor(noise_floor_dbfs: float, scale: float) -> float:
    """The dBFS floor in raw magnitude units, subtracted before weighting (D-005)."""
    return 10.0 ** (float(noise_floor_dbfs) / 20.0) / scale


@dataclass(frozen=True, slots=True)
class ProjectionLayout:
    """One layer's bar layout: the single formula the compiler and the page share.

    ``edges`` has ``num_bars + 1`` frequencies spaced by the layer's frequency
    scale (D-019). Bar ``i`` covers the FFT bins with frequency in
    ``[edges[i], edges[i + 1])``; a bar with no bins is empty and always reads 0.
    ``weights[i]`` is the weighting curve evaluated at the bar's center: the
    arithmetic midpoint of its edges, mapped to the 0-1 position ``positions[i]``
    on the same scale. The floor curve is evaluated at the same positions.
    """

    edges: np.ndarray
    bin_indices: tuple[np.ndarray, ...]
    weights: np.ndarray
    positions: np.ndarray

    @property
    def bin_counts(self) -> tuple[int, ...]:
        return tuple(len(indices) for indices in self.bin_indices)


def weight_curve(
    positions: np.ndarray,
    weight_points: object,
) -> np.ndarray:
    """Evaluate the piecewise-linear weighting curve at 0-1 positions (D-020)."""

    points = canonical_weight_points(weight_points)
    point_positions = np.array([position for position, _weight in points])
    point_weights = np.array([weight for _position, weight in points])
    # np.interp is linear between points and holds the end values beyond them.
    return np.interp(positions, point_positions, point_weights)


def floor_curve_dbfs(
    positions: np.ndarray,
    noise_floor_dbfs: float,
    floor_points: object,
) -> np.ndarray:
    """Each position's noise floor in dBFS (fft-frequency-projection D-015).

    The base plus the offset curve (linear between points, flat beyond the ends),
    clamped to the noise floor's bounds.
    """

    points = canonical_floor_points(floor_points)
    point_positions = np.array([position for position, _offset in points])
    point_offsets = np.array([offset for _position, offset in points])
    offsets = np.interp(positions, point_positions, point_offsets)
    return np.clip(
        float(noise_floor_dbfs) + offsets, NOISE_FLOOR_DBFS_MIN, NOISE_FLOOR_DBFS_MAX
    )


def projection_layout(
    min_freq: float,
    max_freq: float,
    weight_points: object,
    sample_rate: int,
    fft_size: int,
    num_bars: int,
    frequency_scale: str = FREQUENCY_SCALE_DEFAULT,
) -> ProjectionLayout:
    """Compute bar edges, FFT-bin membership, and weights for one projection.

    This is the reference formula for ``structure.bin_layout`` (D-023). ``log``
    spaces edges by ``logspace`` and maps a center ``c`` to
    ``log10(c / min) / log10(max / min)``; ``linear`` uses ``linspace`` and
    ``(c - min) / (max - min)`` (fft-frequency-projection D-019). Bounds are the
    caller's responsibility; :func:`compile_standard_analysis_plan` validates them
    first.
    """

    frequencies = np.fft.rfftfreq(fft_size, 1 / sample_rate)
    if frequency_scale == FREQUENCY_SCALE_LINEAR:
        edges = np.linspace(min_freq, max_freq, num_bars + 1)
    elif frequency_scale == FREQUENCY_SCALE_LOG:
        edges = np.logspace(np.log10(min_freq), np.log10(max_freq), num_bars + 1)
    else:
        raise AnalysisPlanValidationError(
            f"frequency_scale must be one of {', '.join(FREQUENCY_SCALES)}"
        )
    indices: list[np.ndarray] = []
    for index in range(num_bars):
        mask = (frequencies >= edges[index]) & (frequencies < edges[index + 1])
        bin_indices = np.where(mask)[0]
        bin_indices.flags.writeable = False
        indices.append(bin_indices)
    centers = (edges[:-1] + edges[1:]) / 2
    if frequency_scale == FREQUENCY_SCALE_LINEAR:
        positions = (centers - min_freq) / (max_freq - min_freq)
    else:
        positions = np.log10(centers / min_freq) / np.log10(max_freq / min_freq)
    weights = weight_curve(positions, weight_points)
    edges.flags.writeable = False
    weights.flags.writeable = False
    positions.flags.writeable = False
    return ProjectionLayout(
        edges=edges,
        bin_indices=tuple(indices),
        weights=weights,
        positions=positions,
    )


def _compile_reading_plan(
    candidate: StandardAnalysisCandidate, sample_rate: int
) -> StandardAnalysisPlan:
    """The plan for the notes, or for ranges of their own.

    A note is a peak's level, so it has mean and max's full-scale constant; a range is band
    energy. The weight and floor curves place things along one range, which neither has, so
    only the base floor applies.
    """
    window = np.hanning(candidate.block_size)
    reading: NoteMap | KeyMap | BandMap
    if candidate.bands:
        reading = BandMap(sample_rate, candidate.fft_size, candidate.bands)
        aggregation = AGGREGATION_BAND_ENERGY
    else:
        kind = KeyMap if candidate.frequency_scale == FREQUENCY_SCALE_KEYS else NoteMap
        try:
            reading = kind(
                sample_rate, candidate.fft_size, candidate.min_freq, candidate.max_freq,
                candidate.num_bins,
            )
        except ValueError as exc:
            raise AnalysisPlanValidationError(str(exc)) from exc
        aggregation = AGGREGATION_DEFAULT
    scale = aggregation_scale(aggregation, window, candidate.fft_size)
    weights = np.full(candidate.num_bins, scale, dtype=np.float32)
    bar_floor = np.full(
        candidate.num_bins, raw_noise_floor(candidate.noise_floor_dbfs, scale), dtype=np.float32
    )
    unused = np.zeros(0, dtype=np.int64)
    # The level meter reads a bar with no bins as empty: the dark columns.
    some = np.zeros(1, dtype=np.int64)
    lit = set(reading.lit.tolist())
    for array in (window, weights, bar_floor, unused, some):
        array.flags.writeable = False
    return StandardAnalysisPlan(
        fft_size=candidate.fft_size,
        window=window,
        bin_indices=tuple(some if index in lit else unused for index in range(candidate.num_bins)),
        bin_weights=weights,
        bar_floor=bar_floor,
        lit=unused,
        span=slice(0, 0),
        cuts=unused,
        counts=unused,
        spectrum_scale=scale,
        aggregation=aggregation,
        reading=reading,
    )


def compile_standard_analysis_plan(
    candidate: StandardAnalysisCandidate,
    sample_rate: int,
) -> StandardAnalysisPlan:
    """Validate hardware-dependent bounds and compile one complete plan."""
    _require_integer("sample_rate", sample_rate)
    nyquist = sample_rate / 2.0
    if candidate.max_freq > nyquist:
        raise AnalysisPlanValidationError(
            f"max_freq must not exceed the {nyquist:g} Hz Nyquist frequency"
        )

    if candidate.bands or candidate.frequency_scale in NOTE_SCALES:
        return _compile_reading_plan(candidate, sample_rate)

    layout = projection_layout(
        candidate.min_freq,
        candidate.max_freq,
        candidate.weight_points,
        sample_rate,
        candidate.fft_size,
        candidate.num_bins,
        candidate.frequency_scale,
    )
    window = np.hanning(candidate.block_size)
    window.flags.writeable = False
    scale = aggregation_scale(candidate.aggregation, window, candidate.fft_size)
    # Normalization folds into the weights: no per-frame cost (D-017). float32
    # matches the transport slots, so the hot-path multiply needs no cast.
    weights = (layout.weights * scale).astype(np.float32)
    weights.flags.writeable = False
    # Built once here and read by every frame (D-030). Each bar goes through the
    # scalar raw_noise_floor, so a flat curve is exactly today's single floor.
    floor_dbfs = floor_curve_dbfs(
        layout.positions, candidate.noise_floor_dbfs, candidate.floor_points
    )
    bar_floor = np.array(
        [raw_noise_floor(value, scale) for value in floor_dbfs.tolist()],
        dtype=np.float32,
    )
    bar_floor.flags.writeable = False

    bin_counts = np.array(layout.bin_counts)
    lit = np.flatnonzero(bin_counts)
    counts = bin_counts[lit].astype(np.float64)
    ends = np.cumsum(bin_counts[lit])
    cuts = ends - bin_counts[lit]
    first = int(layout.bin_indices[lit[0]][0]) if len(lit) else 0
    span = slice(first, first + (int(ends[-1]) if len(lit) else 0))
    for array in (lit, cuts, counts):
        array.flags.writeable = False

    return StandardAnalysisPlan(
        fft_size=candidate.fft_size,
        window=window,
        bin_indices=layout.bin_indices,
        bin_weights=weights,
        bar_floor=bar_floor,
        lit=lit,
        span=span,
        cuts=cuts,
        counts=counts,
        spectrum_scale=scale,
        aggregation=candidate.aggregation,
    )


__all__ = [
    # Re-exported from config.weighting so FFT code has one import point.
    "DEFAULT_FLOOR_POINTS",
    "DEFAULT_HIGH_FREQ_WEIGHT",
    "DEFAULT_LOW_FREQ_WEIGHT",
    "DEFAULT_WEIGHT_POINTS",
    "FLOOR_OFFSET_DB_MAX",
    "FLOOR_OFFSET_DB_MIN",
    "FloorPoints",
    "FloorPointsError",
    "MAX_FLOOR_POINTS",
    "MAX_WEIGHT_POINTS",
    "MIN_FLOOR_POINTS",
    "MIN_WEIGHT_POINTS",
    "WEIGHT_MAX",
    "WEIGHT_MIN",
    "WEIGHT_POSITION_MAX",
    "WEIGHT_POSITION_MIN",
    "WeightPoints",
    "WeightPointsError",
    "canonical_floor_points",
    "canonical_weight_points",
    "floor_points_document",
    "legacy_weight_points",
    "weight_points_document",
    # Defined here.
    "AGGREGATIONS",
    "AGGREGATION_BAND_ENERGY",
    "AGGREGATION_DEFAULT",
    "AGGREGATION_MAX",
    "AGGREGATION_MEAN",
    "AnalysisPlanValidationError",
    "FREQUENCY_SCALES",
    "FREQUENCY_SCALE_DEFAULT",
    "FREQUENCY_SCALE_LINEAR",
    "FREQUENCY_SCALE_LOG",
    "FREQUENCY_SCALE_KEYS",
    "FREQUENCY_SCALE_NOTES",
    "NOISE_FLOOR_DBFS_DEFAULT",
    "NOISE_FLOOR_DBFS_MAX",
    "NOISE_FLOOR_DBFS_MIN",
    "ProjectionLayout",
    "STANDARD_ANALYSIS_SCHEMA_VERSION",
    "StandardAnalysisCandidate",
    "StandardAnalysisPlan",
    "aggregation_scale",
    "band_energy_scale",
    "compile_standard_analysis_plan",
    "floor_curve_dbfs",
    "projection_layout",
    "raw_noise_floor",
    "spectrum_scale",
    "weight_curve",
]
