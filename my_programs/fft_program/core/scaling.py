"""
Per-layer level and motion for the FFT visualizer (fft-level-controls M2).

Auto level is one asymmetric envelope on the frame peak's square: it rises with
``attack_seconds`` and falls with ``release_seconds``, and the scale is
``sqrt(envelope) × headroom`` (D-014). With auto level off the divisor is the
constant ``FIXED_SCALE`` (D-015). Auto level never divides by less than
``10^(−max_boost_db/20)`` (D-006, D-035). Gain multiplies afterwards (D-001). Bars
arrive in full-scale units: a full-scale sine reads 1.0 (D-017).

First of all comes the rolling average across the columns (ADR-0023): each bar becomes the
weighted mean of the columns in a window around it, mixed with the bar itself by
``average_strength``. Auto level reads the averaged bars, so they still fill the panel.
The response curve raises the result to ``response_curve`` (D-013), before rise/fall
smoothing, so bars and peaks follow it; it doesn't touch the frame peak that auto level
reads.

A layer that shows a part of the sound (ADR-0024) gets the whole sound's bars behind its own.
Their envelope keeps auto level from raising a part that isn't playing: it gets at most
``PART_BOOST`` times what the whole sound would.

Every time constant is in seconds. Each call measures the interval since the
previous call (clamped to ``MAX_STEP_SECONDS`` after stalls) and turns each
constant into ``1 − exp(−dt/τ)``, so the response is the same at any call rate
(D-008, D-026). All arrays are preallocated; ``process`` allocates none.
"""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np  # type: ignore

from config.settings import PeakSettings, ScalingSettings, SmoothingSettings


# The retired raw-unit constants, converted exactly at the default block size 512,
# where a raw magnitude times 1/127.75 is full-scale units (D-032).
_RAW_TO_FULL_SCALE_AT_BLOCK_512 = 1.0 / 127.75
# Auto level off divides by this constant reference (D-015): the retired 0.3,
# about -52.6 dBFS.
FIXED_SCALE = 0.3 * _RAW_TO_FULL_SCALE_AT_BLOCK_512
# Bounds and default of max auto boost, in dB re full scale (D-035). The default
# rounds the retired min_scale 0.05 (68.1 dB at block 512).
MAX_BOOST_DB_MIN = 0.0
MAX_BOOST_DB_MAX = 120.0
MAX_BOOST_DB_DEFAULT = 68.0
# Response curve exponent (D-013, D-040): 1 is linear and skipped.
RESPONSE_CURVE_MIN, RESPONSE_CURVE_MAX, RESPONSE_CURVE_DEFAULT = 0.25, 4.0, 1.0
# Rolling average across the columns (ADR-0023): how many columns are in the window. They
# are odd, so a bar is in the middle of its own.
AVERAGE_OFF = "off"
AVERAGE_WINDOWS = (AVERAGE_OFF, "3", "5", "7", "9", "11", "13", "17", "21", "25", "33")
AVERAGE_STRENGTH_MIN, AVERAGE_STRENGTH_MAX, AVERAGE_STRENGTH_DEFAULT = 0.0, 1.0, 1.0


# How much more auto level may raise a part of the sound than the whole of it: 6 dB.
PART_BOOST = 2.0


def rolling_average(num_bins: int, window: str, strength: float) -> np.ndarray | None:
    """The matrix that averages the bars, or None when that changes nothing.

    The weights are a Hann window: most in the middle, and next to nothing at the ends. At
    the panel's edges the columns that are there share the weight, so bars don't sink there.
    """
    if window == AVERAGE_OFF or strength <= 0.0:
        return None
    half = (int(window) + 1) / 2
    far = np.abs(np.subtract.outer(np.arange(num_bins), np.arange(num_bins)))
    weights = np.where(far < half, 0.5 + 0.5 * np.cos(np.pi * far / half), 0.0)
    weights /= weights.sum(axis=1, keepdims=True)
    return (strength * weights + (1.0 - strength) * np.eye(num_bins)).astype(np.float32)


def min_scale(max_boost_db: float) -> float:
    """The smallest divisor auto level may use for a max auto boost in dB."""
    return 10.0 ** (-float(max_boost_db) / 20.0)


# The longest interval one call advances state by; a longer stall counts as this.
MAX_STEP_SECONDS = 0.25
# A fresh processor's first call advances this much: one call at the assumed
# ~86 calls/s, so a new layer's first frame matches the retired per-call constants.
FIRST_STEP_SECONDS = 1.0 / 86.0


def step_fraction(dt: float, seconds: float) -> float:
    """Fraction of the remaining distance covered in ``dt`` with time constant ``seconds``."""
    if seconds <= 0.0:
        return 1.0
    return 1.0 - math.exp(-dt / seconds)


class ScalingProcessor:
    """One layer's auto level, gain, rise/fall smoothing, and peak markers."""

    def __init__(
        self,
        scaling_settings: ScalingSettings,
        smoothing_settings: SmoothingSettings,
        peak_settings: PeakSettings,
        num_bins: int,
    ):
        self.scaling = scaling_settings
        self.smoothing = smoothing_settings
        self.peak = peak_settings
        self.num_bins = num_bins

        # State carried across structure updates (adopt_state, D-007).
        self.envelope = 0.0  # smoothed square of the frame peak
        self.whole_envelope = 0.0  # the same of the whole sound, for a layer that shows a part
        self.started = False  # the envelope has seen a first frame
        self.last_time: float | None = None
        self.smoothed_bars = np.zeros(num_bins, dtype=np.float32)
        self.peak_heights = np.zeros(num_bins, dtype=np.float32)
        self.peak_hold_remaining = np.zeros(num_bins, dtype=np.float32)

        # Per-call scratch, reused so process() allocates nothing.
        self._normalized = np.zeros(num_bins, dtype=np.float32)
        self._delta = np.zeros(num_bins, dtype=np.float32)
        self._rates = np.zeros(num_bins, dtype=np.float32)
        self._mask = np.zeros(num_bins, dtype=bool)
        self._mask_2 = np.zeros(num_bins, dtype=bool)

        # Settings are fixed for a processor's life; a structure update builds a new one.
        self._average = rolling_average(
            num_bins, smoothing_settings.average_window, float(smoothing_settings.average_strength),
        )
        self._bars = np.zeros(num_bins, dtype=np.float32)
        self._averaged = np.zeros(num_bins, dtype=np.float32)
        self._averaged_whole = np.zeros(num_bins, dtype=np.float32)

    @property
    def scale(self) -> float:
        """The divisor the next frame uses before gain."""
        if not self.scaling.auto_level:
            return FIXED_SCALE
        return max(
            math.sqrt(self.envelope) * self.scaling.headroom,
            math.sqrt(self.whole_envelope) / PART_BOOST * self.scaling.headroom,
            min_scale(self.scaling.max_boost_db),
        )

    def process(self, bars: np.ndarray, now: float) -> tuple:
        """Advance one call at monotonic time ``now`` (seconds).

        Returns ``(presented, smoothed_bars, peak_heights)``: the bars after gain
        and curve but before smoothing, then the smoothed bars and the peak
        markers. All three are this processor's own arrays, the same objects on
        every call.
        """
        if self.last_time is None:
            dt = FIRST_STEP_SECONDS
        else:
            dt = min(max(now - self.last_time, 0.0), MAX_STEP_SECONDS)
        self.last_time = now

        whole = None
        if len(bars) > self.num_bins:  # a part of the sound: two views are made
            bars, whole = bars[:self.num_bins], bars[self.num_bins:]
        if self._average is not None:
            np.copyto(self._bars, bars)  # dot needs the matrix's own type
            bars = np.dot(self._average, self._bars, out=self._averaged)

        # The envelope always tracks the input, even with auto level off (D-027).
        started, self.started = self.started, True
        self.envelope = self._follow(self.envelope if started else None, float(np.max(bars)) ** 2, dt)
        if whole is None:
            self.whole_envelope = 0.0
        else:
            if self._average is not None:
                np.copyto(self._bars, whole)
                whole = np.dot(self._average, self._bars, out=self._averaged_whole)
            self.whole_envelope = self._follow(
                self.whole_envelope or None, float(np.max(whole)) ** 2, dt
            )

        # Normalize, then apply gain: higher is taller (D-001).
        normalized = self._normalized
        np.multiply(bars, self.scaling.gain / self.scale, out=normalized)

        # Response curve (D-013). Bars are never negative after the floor.
        curve = self.scaling.response_curve
        if curve != 1.0:
            np.power(normalized, curve, out=normalized)

        # Asymmetric smoothing toward the new value.
        rise = step_fraction(dt, self.smoothing.rise_seconds)
        fall = step_fraction(dt, self.smoothing.fall_seconds)
        delta = self._delta
        np.subtract(normalized, self.smoothed_bars, out=delta)
        np.greater(delta, 0.0, out=self._mask)
        self._rates.fill(fall)
        np.copyto(self._rates, np.float32(rise), where=self._mask)
        np.multiply(delta, self._rates, out=delta)
        np.add(self.smoothed_bars, delta, out=self.smoothed_bars)

        self._update_peaks(dt)
        return normalized, self.smoothed_bars, self.peak_heights

    def _follow(self, envelope: float | None, level: float, dt: float) -> float:
        """The envelope's next value; the first one is the level itself."""
        if envelope is None:
            return level
        up = level > envelope
        seconds = self.scaling.attack_seconds if up else self.scaling.release_seconds
        return envelope + (level - envelope) * step_fraction(dt, seconds)

    def _update_peaks(self, dt: float) -> None:
        """Hold each peak for ``hold_seconds``, then fall at ``fall_rate`` heights/s."""
        heights = self.peak_heights
        hold = self.peak_hold_remaining
        new_peaks = self._mask
        np.greater_equal(self.smoothed_bars, heights, out=new_peaks)

        # Columns with no new peak: spend hold time, then fall by the leftover.
        # The time past the end of a hold falls in the same call, so a column falls
        # the same distance whatever the call rate.
        np.subtract(hold, dt, out=self._delta)  # remaining hold after this call
        falling = self._mask_2
        np.less(self._delta, 0.0, out=falling)
        np.maximum(self._delta, 0.0, out=hold)
        # Fall distance = rate × time past the hold (−remaining where it went below 0).
        np.multiply(self._delta, self.peak.fall_rate, out=self._delta)
        np.add(heights, self._delta, out=self._rates)
        np.maximum(self._rates, 0.0, out=self._rates)
        np.copyto(heights, self._rates, where=falling)

        # New peaks reset their height and hold.
        np.copyto(heights, self.smoothed_bars, where=new_peaks)
        np.copyto(hold, np.float32(self.peak.hold_seconds), where=new_peaks)

    def adopt_state(self, other: "ScalingProcessor") -> None:
        """Take another processor's level, bars, and peaks (D-007, D-028)."""
        if other.num_bins != self.num_bins:
            return
        self.envelope = other.envelope
        self.whole_envelope = other.whole_envelope
        self.started = other.started
        self.last_time = other.last_time
        np.copyto(self.smoothed_bars, other.smoothed_bars)
        np.copyto(self.peak_heights, other.peak_heights)
        np.copyto(self.peak_hold_remaining, other.peak_hold_remaining)

    def reset(self) -> None:
        """Forget all state; the next call starts like a fresh launch."""
        self.envelope = self.whole_envelope = 0.0
        self.started = False
        self.last_time = None
        self.smoothed_bars.fill(0)
        self.peak_heights.fill(0)
        self.peak_hold_remaining.fill(0)
