"""Music signals from the shared FFT spectrum (music-automata D-005 to D-007).

The ``music-signals`` analyzer publishes named signals instead of bars. It reads the
magnitude spectrum the bars already use (one capture, one FFT per block), so it adds
no transform. Two signal kinds:

- ``level``: 0-1, relative to the recent loudest moment (auto level, D-003), and 0
  below an absolute gate so silence reads as silence.
- ``event``: a running ``(count, strength_sum)`` pair. A reader of only the latest
  result still recovers every event since its last read (D-005).

The result is one fixed float64 vector in :data:`SIGNAL_LAYOUT` order. The detector's
clock is the sample-block count, so blocks the worker skipped still count as time
(D-014). Ported from the M0 prototype's ``signals.py``; the parameters are the ones
its sweep chose on the synthetic track.
"""

from __future__ import annotations

import math

import numpy as np  # type: ignore


MUSIC_SIGNALS_ANALYZER_TYPE = "music-signals"
MUSIC_SIGNALS_ANALYZER_ID = "music-signals"

LEVEL = "level"
EVENT = "event"

# D-006. A 512-sample window smears a tone by about ±170 Hz, so mid starts well
# above the kick to keep kicks out of mid onsets.
BANDS: tuple[tuple[str, float, float], ...] = (
    ("bass", 40.0, 200.0),
    ("mid", 400.0, 2500.0),
    ("treble", 2500.0, 12000.0),
)
LOUDNESS_RANGE_HZ = (40.0, 16000.0)
# Minimum seconds between two onsets in one band (D-007).
REFRACTORY_SECONDS = {"bass": 0.10, "mid": 0.08, "treble": 0.05}

# Level: auto level over a 30 dB range above a -65 dBFS gate.
LEVEL_RANGE_DB = 30.0
LEVEL_GATE_DBFS = -65.0
PEAK_RELEASE_DB_PER_SECOND = 1.0
PEAK_ATTACK_SECONDS = 0.6  # counted only while above the peak
LEVEL_RISE_SECONDS = 0.03
LEVEL_FALL_SECONDS = 0.25
# Onsets: spectral flux against max(median + k·MAD, rel × recent peak flux) (D-007).
ONSET_K = 6.0
ONSET_MIN_FLUX = 0.01
ONSET_RELATIVE = 0.1
ONSET_HISTORY_SECONDS = 0.5
FLUX_PEAK_DECAY_SECONDS = 8.0
FLUX_PEAK_CLIMB = 0.25
LOG_COMPRESSION = 100.0


def _layout() -> dict[str, tuple[int, ...]]:
    layout: dict[str, tuple[int, ...]] = {}
    index = 0
    for band, _low, _high in BANDS:
        layout[f"{band}.level"] = (index,)
        layout[f"{band}.onset"] = (index + 1, index + 2)
        index += 3
    layout["loudness"] = (index,)
    return layout


# Signal name -> its indices in the result vector: one for a level, (count,
# strength_sum) for an event. Readers (layers) index the leased vector with these.
SIGNAL_LAYOUT: dict[str, tuple[int, ...]] = _layout()
SIGNAL_COUNT = 1 + max(index for indices in SIGNAL_LAYOUT.values() for index in indices)


def signal_catalog() -> tuple[dict[str, str], ...]:
    """The published signals: name, kind, and help, in result order."""

    entries: list[dict[str, str]] = []
    for band, low, high in BANDS:
        span = f"{low:g}-{high:g} Hz"
        entries.append({
            "name": f"{band}.level",
            "kind": LEVEL,
            "help": f"{span} energy, 0-1 of its recent peak; 0 in silence.",
        })
        entries.append({
            "name": f"{band}.onset",
            "kind": EVENT,
            "help": f"A hit in {span}: a running count and strength sum (each 0-1).",
        })
    low, high = LOUDNESS_RANGE_HZ
    entries.append({
        "name": "loudness",
        "kind": LEVEL,
        "help": f"Whole-spectrum ({low:g}-{high:g} Hz) energy, 0-1 of its recent peak.",
    })
    return tuple(entries)


def _bin_range(frequencies: np.ndarray, low: float, high: float) -> slice:
    """The contiguous FFT bins with ``low <= f < high``."""

    start = int(np.searchsorted(frequencies, low, side="left"))
    stop = int(np.searchsorted(frequencies, high, side="left"))
    return slice(start, max(start, stop))


class MusicSignalsDetector:
    """Per-block signal state for one activation (worker thread only).

    ``process`` reads one raw magnitude spectrum (``|rfft|`` of the Hann-windowed
    block, before any bar projection) and updates :attr:`values`. Running event
    totals start from ``initial_values`` so a new activation never moves a count
    backwards.
    """

    def __init__(
        self,
        *,
        sample_rate: int,
        block_size: int,
        fft_size: int,
        window: np.ndarray,
        initial_values: np.ndarray | None = None,
    ) -> None:
        # ``block_size`` is the new samples per call; ``window`` may be longer.
        self.block_seconds = block_size / float(sample_rate)
        # Raw magnitude -> full-scale amplitude (a full-scale sine reads 1.0).
        self._scale = 2.0 / float(np.sum(window))
        frequencies = np.fft.rfftfreq(fft_size, 1.0 / sample_rate)
        self._band_ranges = tuple(
            _bin_range(frequencies, low, high) for _band, low, high in BANDS
        )
        self._loudness_range = _bin_range(frequencies, *LOUDNESS_RANGE_HZ)
        self._log = np.zeros(len(frequencies), dtype=np.float64)
        self._previous_log = np.zeros(len(frequencies), dtype=np.float64)
        self._have_previous = False
        self._difference = np.zeros(len(frequencies), dtype=np.float64)
        bands = len(BANDS)
        level_slots = bands + 1  # the bands, then loudness
        self._peak_db = np.full(level_slots, LEVEL_GATE_DBFS + LEVEL_RANGE_DB)
        self._level = np.zeros(level_slots)
        history = max(5, round(ONSET_HISTORY_SECONDS / self.block_seconds))
        self._flux_history = np.zeros((bands, history))
        self._flux_history_count = [0] * bands
        self._flux_history_next = [0] * bands
        self._flux_peak = [1e-6] * bands
        self._previous_flux = [0.0] * bands
        self._last_onset_seconds = [-math.inf] * bands
        self._refractory = tuple(REFRACTORY_SECONDS[band] for band, _l, _h in BANDS)
        self._level_index = tuple(
            SIGNAL_LAYOUT[f"{band}.level"][0] for band, _l, _h in BANDS
        ) + (SIGNAL_LAYOUT["loudness"][0],)
        self._onset_index = tuple(SIGNAL_LAYOUT[f"{band}.onset"] for band, _l, _h in BANDS)
        self.values = np.zeros(SIGNAL_COUNT, dtype=np.float64)
        if initial_values is not None:
            for count_index, strength_index in self._onset_index:
                self.values[count_index] = initial_values[count_index]
                self.values[strength_index] = initial_values[strength_index]
        self._last_generation: int | None = None

    def process(self, spectrum: np.ndarray, generation: int) -> np.ndarray:
        """Update :attr:`values` from one block's raw magnitude spectrum.

        ``generation`` is the block's sample-generation number; its gap from the
        previous call is the elapsed time (D-014).
        """

        previous = self._last_generation
        blocks = 1 if previous is None else max(1, generation - previous)
        self._last_generation = generation
        dt = blocks * self.block_seconds
        now = generation * self.block_seconds
        attack = 1.0 - math.exp(-dt / PEAK_ATTACK_SECONDS)
        release = PEAK_RELEASE_DB_PER_SECOND * dt
        rise = 1.0 - math.exp(-dt / LEVEL_RISE_SECONDS)
        fall = 1.0 - math.exp(-dt / LEVEL_FALL_SECONDS)
        flux_decay = math.exp(-dt / FLUX_PEAK_DECAY_SECONDS)
        floor_db = LEVEL_GATE_DBFS + LEVEL_RANGE_DB

        scale = self._scale
        log = self._log
        np.multiply(spectrum, LOG_COMPRESSION * scale, out=log)
        np.log1p(log, out=log)
        scale_squared = scale * scale

        values = self.values
        ranges = self._band_ranges + (self._loudness_range,)
        band_db = [0.0] * len(BANDS)
        for slot, bins in enumerate(ranges):
            band = spectrum[bins]
            power = float(np.dot(band, band)) * scale_squared
            db = 10.0 * math.log10(power + 1e-12)
            # The peak climbs only during blocks above it, at PEAK_ATTACK_SECONDS,
            # so a louder passage reads louder for a few seconds; it falls 1 dB/s
            # and never below gate + range.
            peak = float(self._peak_db[slot])
            peak = peak + (db - peak) * attack if db > peak else peak - release
            peak = max(peak, floor_db)
            self._peak_db[slot] = peak
            if db < LEVEL_GATE_DBFS:
                target = 0.0
            else:
                target = min(max((db - (peak - LEVEL_RANGE_DB)) / LEVEL_RANGE_DB, 0.0), 1.0)
            level = float(self._level[slot])
            level += (target - level) * (rise if target > level else fall)
            self._level[slot] = level
            values[self._level_index[slot]] = level
            if slot < len(BANDS):
                band_db[slot] = db

        difference = self._difference
        for band_index, bins in enumerate(self._band_ranges):
            if self._have_previous and bins.stop > bins.start:
                segment = difference[bins]
                np.subtract(log[bins], self._previous_log[bins], out=segment)
                np.maximum(segment, 0.0, out=segment)
                flux = float(np.mean(segment))
            else:
                flux = 0.0
            self._detect(band_index, flux, band_db[band_index], now, flux_decay)

        np.copyto(self._previous_log, log)
        self._have_previous = True
        return values

    def _detect(
        self,
        band_index: int,
        flux: float,
        db: float,
        now: float,
        flux_decay: float,
    ) -> None:
        history = self._flux_history[band_index]
        count = self._flux_history_count[band_index]
        # Median + k·MAD: regular hits fill few blocks, so they don't raise their
        # own threshold the way mean + k·std does.
        if count > 4:
            filled = history[:count]
            median = float(np.median(filled))
            mad = float(np.median(np.abs(filled - median)))
            threshold = max(
                median + ONSET_K * mad,
                ONSET_RELATIVE * self._flux_peak[band_index],
            )
        else:
            threshold = math.inf
        # Strength is flux against a peak that climbs a quarter of the way to each
        # stronger flux and decays over FLUX_PEAK_DECAY_SECONDS.
        peak = self._flux_peak[band_index]
        if flux > peak:
            peak = peak + FLUX_PEAK_CLIMB * (flux - peak)
        else:
            peak = peak * flux_decay
        self._flux_peak[band_index] = peak
        if (
            flux > threshold
            and flux >= ONSET_MIN_FLUX
            and flux > self._previous_flux[band_index]
            and db >= LEVEL_GATE_DBFS
            and now - self._last_onset_seconds[band_index] >= self._refractory[band_index]
        ):
            self._last_onset_seconds[band_index] = now
            count_index, strength_index = self._onset_index[band_index]
            self.values[count_index] += 1.0
            self.values[strength_index] += min(flux / peak, 1.0)
        position = self._flux_history_next[band_index]
        history[position] = flux
        self._flux_history_next[band_index] = (position + 1) % len(history)
        self._flux_history_count[band_index] = min(count + 1, len(history))
        self._previous_flux[band_index] = flux


__all__ = [
    "BANDS",
    "EVENT",
    "LEVEL",
    "LOUDNESS_RANGE_HZ",
    "MUSIC_SIGNALS_ANALYZER_ID",
    "MUSIC_SIGNALS_ANALYZER_TYPE",
    "MusicSignalsDetector",
    "REFRACTORY_SECONDS",
    "SIGNAL_COUNT",
    "SIGNAL_LAYOUT",
    "signal_catalog",
]
