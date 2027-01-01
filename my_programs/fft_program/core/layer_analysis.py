"""A layer's own analysis: another window or method on the one capture (ADR-0012).

The Analyzer section's analysis is the launch's and every layer's default. A bars layer
can choose its own instead, live. ``AudioProcessor`` runs each distinct choice once in its
one worker, from the newest captured blocks it already keeps. Analyses of the same samples
share their FFTs by window size (``SharedSpectra``), so all the layers' choices together
add at most one FFT for each size in ``WINDOW_SIZES``.

A layer that listens to only the drums, or only the held sounds, has an analysis of its own
too, which cuts the other part out of the spectrum (core/sound_parts.py, ADR-0024).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Any

import numpy as np  # type: ignore

from core.analysis_plan import FREQUENCY_SCALE_NOTES
from core.frequency_windows import LONGEST_WINDOW, WINDOW_SIZES, FrequencyWindows
from core.sound_parts import CUT, DRUMS, EVERYTHING, HELD, SOUND_PARTS, STRENGTH_DEFAULT

SHARED = "shared"  # the Analyzer section's analysis
PER_FREQUENCY = "per_frequency"
LAYER_ANALYSIS_METHODS = (SHARED, "overlapping", "separate", PER_FREQUENCY)
LAYER_ANALYSIS_WINDOWS = tuple(str(size) for size in WINDOW_SIZES)
LAYER_ANALYSIS_CYCLES = ("8", "16", "32")

# The layer settings, in the page's order. Descriptor choices are strings.
LAYER_ANALYSIS_FIELDS: tuple[dict[str, Any], ...] = (
    {"name": "sound_part", "label": "Listen to", "group": "analysis",
     "type": "choice", "choices": list(SOUND_PARTS), "default": EVERYTHING,
     "choice_labels": {EVERYTHING: "Everything", DRUMS: "Drums", HELD: "Held sounds"},
     "choice_help": {
         EVERYTHING: "the whole sound.",
         DRUMS: "kick, snare, cymbals, and other short hits. Without drums the bars stay low.",
         HELD: "voices, bass, chords, and melodies.",
     },
     "help": "Which part of the music this layer shows. The split is a good guess: some of the other part always gets through. It works best with a window of 2048."},
    {"name": "sound_part_strength", "label": "Split strength", "group": "analysis",
     "type": "number", "min": 0.0, "max": 1.0, "default": STRENGTH_DEFAULT,
     "display": {"scale": 100, "unit": "%", "step": 5},
     "shown_when": {"field": "sound_part", "except": [EVERYTHING]},
     "help": "More keeps the other part out better, but also takes more from the part you want. 0 % is the whole sound."},
    {"name": "analysis_method", "label": "Analysis", "group": "analysis",
     "type": "choice", "choices": list(LAYER_ANALYSIS_METHODS), "default": SHARED,
     "choice_labels": {
         SHARED: "Same as Analyzer", "overlapping": "Overlapping windows",
         "separate": "Separate windows", PER_FREQUENCY: "Window per frequency",
     },
     "choice_help": {
         SHARED: "uses the Analyzer section's method and window. Notes are the exception: they always use overlapping 8192 windows, which they need to tell neighbors apart.",
         "overlapping": "this layer's own window length, analyzed after every step.",
         "separate": "its own window length, each window all new sound. Long ones move in visible steps.",
         PER_FREQUENCY: "long windows for bass and short ones for treble, with its own detail against speed.",
     },
     "help": "How this layer listens. It changes live, without a relaunch. The source and step stay the Analyzer section's."},
    {"name": "analysis_window", "label": "Window (samples)", "group": "analysis",
     "type": "choice", "choices": list(LAYER_ANALYSIS_WINDOWS), "default": "1024",
     "shown_when": {"field": "analysis_method", "values": ["overlapping", "separate"]},
     "help": "Shorter reacts faster; longer tells nearby notes apart better. Background noise reads differently between windows, so the noise floor may need adjusting. For a layer that snaps to hits, lower Rise too: it usually slows the bars more than the window does."},
    {"name": "window_cycles", "label": "Detail against speed", "group": "analysis",
     "type": "choice", "choices": list(LAYER_ANALYSIS_CYCLES), "default": "16",
     "choice_labels": {"8": "Faster (8 cycles)", "16": "Balanced (16 cycles)", "32": "More detail (32 cycles)"},
     "shown_when": {"field": "analysis_method", "values": [PER_FREQUENCY]},
     "help": "How many periods of a frequency its window holds. More tells nearby notes apart better but reacts later."},
)
# Who sets a layer's noise floor. The program takes the numbers as they are; the page works
# them out from the room's noise, or leaves them alone (ADR-0031).
NOISE_FLOOR_FROM_FIELD: dict[str, Any] = {
    "name": "noise_floor_from", "label": "Floor", "type": "choice",
    "choices": ["room", "own"], "default": "room",
    "choice_labels": {"room": "From the room", "own": "My own"},
    "choice_help": {
        "room": "Calibrate noise floor sets it, and it follows this layer's range and window.",
        "own": "it stays as you set it here, in every room.",
    },
    "help": "Changing the floor by hand makes it My own.",
}
LAYER_ANALYSIS_SETTING_NAMES = tuple(field["name"] for field in LAYER_ANALYSIS_FIELDS)


@dataclass(frozen=True, slots=True)
class LayerAnalysis:
    """What one analysis computes. Equal values are one analysis, whatever chose them."""

    block_size: int  # samples per window; the longest one's for a window per frequency
    hop_size: int  # new samples between analyses
    cycles: int = 0  # periods per window for a window per frequency, else 0
    part: str = ""  # DRUMS or HELD, when it leaves only that
    cut: float = 0.0  # how strongly


def launch_analysis(audio: Any) -> LayerAnalysis:
    """The Analyzer section's analysis, from the launch's ``AudioSettings``."""

    cycles = audio.window_cycles if audio.analysis_method == PER_FREQUENCY else 0
    return LayerAnalysis(audio.block_size, audio.hop_size, cycles)


def layer_analysis(settings: Mapping[str, Any], audio: Any) -> LayerAnalysis | None:
    """A layer's validated choice on this launch's capture, or None for the shared one.

    Notes never share a window that is too short for them: without a choice of their own
    they get the longest, overlapping (ADR-0013). A part of the sound is always an analysis
    of its own, also when its windows are the shared ones.
    """

    chosen = _own_windows(settings, audio)
    part, strength = settings["sound_part"], float(settings["sound_part_strength"])
    if part == EVERYTHING or strength <= 0.0:
        return chosen
    chosen = launch_analysis(audio) if chosen is None else chosen
    if chosen.block_size not in WINDOW_SIZES:
        raise ValueError(f"Listen to needs a window of {WINDOW_SIZES} samples")
    return replace(chosen, part=part, cut=round(CUT * strength, 4))


def _own_windows(settings: Mapping[str, Any], audio: Any) -> LayerAnalysis | None:
    method = settings["analysis_method"]
    notes = method == SHARED and settings.get("frequency_scale") == FREQUENCY_SCALE_NOTES
    if method == SHARED and not notes:
        return None
    per_frequency = method == PER_FREQUENCY
    longest = per_frequency or notes
    size = LONGEST_WINDOW if longest else int(settings["analysis_window"])
    # A step can't be shorter than a capture block.
    hop = size if method == "separate" else max(
        audio.callback_size, min(size, audio.max_hop_size)
    )
    chosen = LayerAnalysis(size, hop, int(settings["window_cycles"]) if per_frequency else 0)
    return None if chosen == launch_analysis(audio) else chosen


class SharedSpectra:
    """The FFT of the newest samples at each window size, made once while they last.

    Only the analysis worker uses it. Each FFT allocates its result, as the launch
    analysis's own does; the windowed samples are fixed buffers.
    """

    def __init__(self, fft_size: int) -> None:
        self._fft_size = fft_size
        self._windows = {size: np.hanning(size) for size in WINDOW_SIZES}
        self._windowed = {size: np.zeros(size) for size in WINDOW_SIZES}
        self._spectra: dict[int, np.ndarray] = {}
        self._samples: np.ndarray | None = None
        self._count = -1

    def load(self, samples: np.ndarray, count: int) -> None:
        """Take the newest samples; ``count`` numbers the capture block they end with."""

        if count != self._count:
            self._spectra.clear()
            self._count = count
        self._samples = samples

    def has(self, size: int, count: int) -> bool:
        """Whether this size was made of the sound that ends with capture block ``count``."""

        return count == self._count and size in self._spectra

    def spectrum(self, size: int) -> np.ndarray:
        """The complex spectrum of the newest ``size`` samples, zero-padded."""

        spectrum = self._spectra.get(size)
        if spectrum is None:
            spectrum = self._spectra[size] = np.fft.rfft(self._windowed_samples(size), n=self._fft_size)
        return spectrum

    def own_bins(self, size: int) -> np.ndarray:
        """The same without the padding: taken from the padded one if that is made already,
        else from a shorter FFT, which isn't kept."""

        spectrum = self._spectra.get(size)
        if spectrum is not None:
            return spectrum[:: self._fft_size // size]
        return np.fft.rfft(self._windowed_samples(size))

    def _windowed_samples(self, size: int) -> np.ndarray:
        assert self._samples is not None
        return np.multiply(self._samples[-size:], self._windows[size], out=self._windowed[size])


class LayerAnalysisRunner:
    """One analysis's compiled windows and its place in the captured sound."""

    __slots__ = ("analysis", "_blocks_per_hop", "_frequency_windows", "_hop")

    def __init__(
        self, analysis: LayerAnalysis, sample_rate: int, fft_size: int, callback_size: int
    ) -> None:
        if analysis.hop_size % callback_size:
            raise ValueError("a layer's step must be a multiple of the callback size")
        self.analysis = analysis
        self._blocks_per_hop = analysis.hop_size // callback_size
        self._frequency_windows = (
            FrequencyWindows(sample_rate, fft_size, analysis.cycles) if analysis.cycles else None
        )
        self._hop = -1

    def due(self, count: int) -> bool:
        """Whether a hop ended since the last analysis; ``count`` is captured blocks."""

        return count // self._blocks_per_hop > self._hop

    def analyze(
        self, spectra: SharedSpectra, count: int, energy: bool
    ) -> tuple[np.ndarray, np.ndarray]:
        """The spectrum for mean and max bars, and the one for band energy bars."""

        self._hop = count // self._blocks_per_hop
        if self._frequency_windows is not None:
            return self._frequency_windows.analyze(None, energy, spectra)
        magnitudes = np.abs(spectra.spectrum(self.analysis.block_size))
        return magnitudes, magnitudes


__all__ = [
    "LAYER_ANALYSIS_FIELDS",
    "LAYER_ANALYSIS_SETTING_NAMES",
    "LayerAnalysis",
    "LayerAnalysisRunner",
    "NOISE_FLOOR_FROM_FIELD",
    "SHARED",
    "SharedSpectra",
    "launch_analysis",
    "layer_analysis",
]
