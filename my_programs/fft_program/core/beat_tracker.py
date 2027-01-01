"""The beat and the tempo of the captured sound, as it plays (ADR-0021).

The analysis worker gives it the spectrum of the newest 512 samples after every 256 or 512 of
them, the one the layers' own analyses share (ADR-0012). From it come three numbers, 86 a second
at 44100 Hz: how much the bass, the middle, and the treble rose against the last seconds
(``Onsets``). ``BeatModel`` weighs them against every tempo from 55 to 215 BPM at every place in
the beat, about 4200 states, and carries the chances on from one time to the next. What the three
do at each place in a beat was learned from marked recordings by ``tools/beats.py``.

It only runs while someone asks for the beat (``want``), as a level meter does. The buffers are
fixed; each new result is one small tuple, which a reader on another thread takes whole.
"""

from __future__ import annotations

from collections.abc import Callable
import math
import time
from typing import NamedTuple

import numpy as np  # type: ignore

from core.beat_table import COVARIANCE, MEAN

WINDOW = 512  # samples of each spectrum
STEP = 256  # samples; two are one time of the model
ARM_SECONDS = 2.0  # it runs on for this long after the last question

# What rose: third octaves, in three groups.
EDGES_HZ = (30.0, 200.0, 2000.0, 11000.0)
BANDS_PER_OCTAVE = 3
LEVEL_RISE_SECONDS, LEVEL_FALL_SECONDS = 0.5, 4.0  # of the loudness that the sound is measured by
SILENCE = 5e-4  # of full scale, about -66 dB
USUAL_SECONDS = 3.0  # each group counts against its own average
COMPRESSION = 30.0

SLOWEST, FASTEST = 55.0, 215.0  # BPM
STIFFNESS = 150.0  # how unlikely another tempo is from one beat to the next
USUAL_BPM, USUAL_OCTAVES = 115.0, 1.0  # what is likely before anything is heard
TEMPER = 0.3  # the three numbers of two times near each other say much the same
AROUND = 2  # how many lengths of a beat on either side count as the same tempo
SURE_SECONDS = 1.5  # of the average confidence
SURE = 0.7  # with this much, nine in ten beats were right
STALE_SECONDS = 1.0  # after the last result, when no sound comes any more
REST_SECONDS = 2.0  # a longer silence, or time without an answer, starts over


class Beat(NamedTuple):
    """What is known at ``at``, by the tracker's clock."""

    place: float  # in beats: a whole number on each beat, going up
    seconds: float  # from one beat to the next
    confidence: float  # 0 to 1
    at: float
    song: int  # goes up when it starts over


class Onsets:
    """How much three parts of the sound rose, against what they usually do."""

    def __init__(self, sample_rate: int, fft_size: int) -> None:
        self._step = STEP / sample_rate
        frequencies = np.fft.rfftfreq(fft_size, 1.0 / sample_rate)
        count = round(math.log2(EDGES_HZ[-1] / EDGES_HZ[0]) * BANDS_PER_OCTAVE)
        edges = EDGES_HZ[0] * (EDGES_HZ[-1] / EDGES_HZ[0]) ** (np.arange(count + 1) / count)
        cuts = np.searchsorted(frequencies, edges)
        if np.any(np.diff(cuts) < 1):
            raise ValueError("the FFT is too small for the beat's bands")
        self._bins, self._cuts = slice(int(cuts[0]), int(cuts[-1])), cuts[:-1] - cuts[0]
        groups = np.searchsorted(EDGES_HZ[1:-1], np.sqrt(edges[1:] * edges[:-1]), side="right")
        self._groups = np.flatnonzero(np.diff(groups, prepend=-1))
        self._sizes = np.diff(np.append(self._groups, count))
        # A full-scale sine is about 1 at any FFT size: a longer one only has more bins for it.
        self._scale = (2.0 / np.hanning(WINDOW).sum()) ** 2 * 2048.0 / fft_size
        self._power = np.zeros(cuts[-1] - cuts[0])
        self._square = np.zeros_like(self._power)
        # The bands' loudness for even and odd steps: each is compared with the one two before.
        self._loud = np.zeros((2, count))
        self._band = np.zeros(count)
        self._rise = np.zeros(count)
        self._sum, self._parts = np.zeros(3), 0
        self._usual = np.zeros(3)
        self._level = 1e-4
        self.power = 0.0  # of the last spectrum
        self.restart()

    def restart(self) -> None:
        """What comes next is the start of something. That it begins is no rise: it would be by far
        the largest, and nothing would seem to rise for seconds after it."""
        self._began: int | None = None
        self._usual[:], self._times = 0.02, 0

    def hear(self, spectrum: np.ndarray, step: int, steps: int) -> None:
        """Take the complex spectrum that ends with ``step``, ``steps`` after the last one."""
        part = spectrum[self._bins]
        np.multiply(part.real, part.real, out=self._power)
        np.multiply(part.imag, part.imag, out=self._square)
        np.add(self._power, self._square, out=self._power)
        band = self._band
        np.add.reduceat(self._power, self._cuts, out=band)
        np.multiply(band, self._scale, out=band)
        self.power = float(band.sum())
        whole = math.sqrt(self.power)
        seconds = LEVEL_RISE_SECONDS if whole > self._level else LEVEL_FALL_SECONDS
        self._level += (whole - self._level) * (1.0 - math.exp(-steps * self._step / seconds))
        np.sqrt(band, out=band)
        np.multiply(band, COMPRESSION / max(self._level, SILENCE), out=band)
        np.log1p(band, out=band)
        before = self._loud[step & 1]
        if self._began is None:
            self._began = step
        if step - self._began > 2:  # both are all of the new sound
            np.subtract(band, before, out=self._rise)
            np.maximum(self._rise, 0.0, out=self._rise)
        else:
            self._rise[:] = 0.0
        before[:] = band
        self._sum += np.add.reduceat(self._rise, self._groups) / self._sizes
        self._parts += 1

    def take(self) -> np.ndarray:
        """What was heard since the last time, as the three numbers."""
        rose = self._sum / max(1, self._parts)
        self._sum[:], self._parts = 0.0, 0
        self._times += 1
        part = max(1.0 - math.exp(-2.0 * self._step / USUAL_SECONDS), 1.0 / (self._times + 19))
        self._usual += (rose - self._usual) * part
        return np.log1p(2.0 * rose / (self._usual + 0.003))


class BeatModel:
    """The chances of each tempo at each place in the beat."""

    def __init__(
        self, times_a_second: float, mean: np.ndarray | None = None, covariance: np.ndarray | None = None,
    ) -> None:
        mean = np.array(MEAN if mean is None else mean, dtype=np.float64)
        covariance = np.array(COVARIANCE if covariance is None else covariance, dtype=np.float64)
        # The length of a beat in times, and where each one's states are.
        self.lengths = np.arange(math.floor(60 * times_a_second / FASTEST), math.ceil(60 * times_a_second / SLOWEST) + 1)
        self._first = np.append(0, np.cumsum(self.lengths)[:-1])
        self._last = self._first + self.lengths - 1
        place = (np.arange(self.lengths.sum()) - np.repeat(self._first, self.lengths)) / np.repeat(self.lengths, self.lengths)
        self._part = np.floor(place * len(mean) + 0.5).astype(np.intp) % len(mean)
        self._turn = np.exp(2j * np.pi * place).astype(np.complex64)
        change = np.exp(-STIFFNESS * np.abs(self.lengths[:, None] / self.lengths[None] - 1.0))
        self._change = (change / change.sum(1, keepdims=True)).astype(np.float32)
        usual = np.exp(-0.5 * (np.log2(60 * times_a_second / self.lengths / USUAL_BPM) / USUAL_OCTAVES) ** 2)
        start = np.repeat(usual / self.lengths, self.lengths)
        self._start = (start / start.sum()).astype(np.float32)
        # How well three numbers fit each part of a beat, as the log of a normal density: a sum of
        # their squares, products, and themselves, so one small product works out all the parts.
        inverse = np.linalg.inv(covariance)
        toward = np.einsum("pij,pj->pi", inverse, mean)
        rows, columns = np.triu_indices(3)
        squares = inverse[:, rows, columns] * np.where(rows == columns, 1.0, 2.0)
        rest = np.einsum("pi,pi->p", toward, mean) + np.linalg.slogdet(covariance)[1]
        self._fit = -0.5 * TEMPER * np.column_stack([squares, -2.0 * toward, rest])
        self._chances, self._next = self._start.copy(), np.zeros_like(self._start)
        self._likely = np.zeros_like(self._start)

    def restart(self) -> None:
        self._chances[:] = self._start

    def pass_time(self, heard: np.ndarray | None) -> None:
        """One time further; ``heard`` has the three numbers, or is None when they were missed."""
        chances, after = self._chances, self._next
        after[1:] = chances[:-1]
        after[self._first] = chances[self._last] @ self._change
        if heard is not None:
            a, b, c = heard.tolist()
            likely = self._fit @ (a * a, a * b, a * c, b * b, b * c, c * c, a, b, c, 1.0)
            likely = np.exp(likely - likely.max()).astype(np.float32)
            np.take(likely, self._part, out=self._likely, mode="clip")
            np.multiply(after, self._likely, out=after)
        after /= after.sum()
        self._chances, self._next = after, chances

    def best(self) -> tuple[float, float, float]:
        """The likeliest tempo's place in the beat, 0 to 1, its length in times, and how sure both are."""
        each = np.add.reduceat(self._chances, self._first)
        top = int(each.argmax())
        low, high = max(top - AROUND, 0), min(top + AROUND, len(each) - 1)
        states = slice(self._first[low], self._last[high] + 1)
        near = each[low:high + 1]
        weight = float(near.sum())
        middle = complex(self._chances[states] @ self._turn[states])
        return (math.atan2(middle.imag, middle.real) / math.tau) % 1.0, float(near @ self.lengths[low:high + 1]) / weight, abs(middle)


class BeatTracker:
    """Follows the beat on the analysis worker; any thread may ask for ``beat``."""

    def __init__(
        self, sample_rate: int, callback_size: int, fft_size: int, clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if STEP % callback_size and callback_size != WINDOW:
            raise ValueError("the beat needs capture blocks that divide 256 samples, or of 512")
        self.clock = clock
        self._rate = sample_rate
        self._callback_size = callback_size
        self._onsets = Onsets(sample_rate, fft_size)
        self._model = BeatModel(sample_rate / (2 * STEP))
        # The model's places are those of its times, the first samples of what is heard for each.
        self._behind = (WINDOW + (STEP if callback_size < WINDOW else 0)) / sample_rate
        self._until = -math.inf
        self._step = self._time = -1
        self._silent = 0.0
        self._confidence = 0.0
        self._place = 0.0
        self._song = 0
        self.beat: Beat | None = None

    def want(self) -> Beat | None:
        """What is known, which also keeps it running."""
        now = self.clock()
        self._until = now + ARM_SECONDS
        beat = self.beat
        return beat if beat is not None and now - beat.at < STALE_SECONDS else None

    def due(self, count: int) -> bool:
        """Whether someone wants it and another step of sound is there, after ``count`` blocks."""
        return self._until > 0.0 and count * self._callback_size // STEP > self._step and self.clock() < self._until

    def hear(self, spectrum: np.ndarray, count: int) -> None:
        """The complex spectrum of the newest 512 samples."""
        step = count * self._callback_size // STEP
        steps = step - self._step
        if self._step < 0 or steps * STEP > REST_SECONDS * self._rate:
            self._start_over()
            steps, self._time = 1, (step >> 1) - 1
        self._step = step
        self._onsets.hear(spectrum, step, steps)
        self._silent = 0.0 if self._onsets.power >= SILENCE**2 else self._silent + steps * STEP / self._rate
        times = (step >> 1) - self._time
        if times < 1 or not (step & 1 or steps > 1):
            return  # the other half comes next
        self._time = step >> 1
        heard = self._onsets.take()
        if self._silent >= REST_SECONDS:
            if self._confidence:
                self._start_over()
            self._onsets.restart()  # until something plays
            self.beat = None
            return
        for _ in range(times - 1):  # the worker was late: nothing is known of these
            self._model.pass_time(None)
        self._model.pass_time(heard)
        place, length, sure = self._model.best()
        part = 1.0 - math.exp(-times * 2 * STEP / self._rate / SURE_SECONDS)
        self._confidence += (sure - self._confidence) * part
        # On from the last place to the nearest one that fits, so that beats can be counted.
        ahead = self._place + times / length
        self._place = ahead + (place - ahead + 0.5) % 1.0 - 0.5
        seconds = length * 2 * STEP / self._rate
        self.beat = Beat(self._place + self._behind / seconds, seconds, self._confidence, self.clock(), self._song)

    def _start_over(self) -> None:
        self._onsets.restart()
        self._model.restart()
        self._confidence = self._place = 0.0
        self._song += 1
        self.beat = None


class BeatClock:
    """Counts the beats for the colors, between two results too. The render thread's own."""

    LEAST_SECONDS = 0.4  # between two pulses, so that they never flash
    OTHER_TEMPO = 0.12  # a part: then it isn't the song whose tempo was halved or doubled

    def __init__(self, tracker: BeatTracker, early: float = 0.0) -> None:
        self.tracker = tracker
        self.early = early  # seconds
        self.rate = 1.0  # as the user says: a half, 1, or 2
        self._rated: Beat | None = None  # the song and tempo that was said of
        self.heard: Beat | None = None
        self._number = 0
        self._last = -math.inf

    @property
    def sure(self) -> bool:
        return self.heard is not None and self.heard.confidence >= SURE

    @property
    def seconds(self) -> float:
        """From one beat to the next, as it counts them."""
        return self.heard.seconds / self.rate if self.heard is not None else 0.0

    def set_rate(self, rate: float, now: float) -> None:
        self.rate, self._rated = rate, self.heard
        self._number = math.floor(self.place(now) or 0.0)

    def place(self, now: float) -> float | None:
        """In beats, a whole number on each."""
        heard = self.heard
        if heard is None:
            return None
        return (heard.place + (now - heard.at + self.early) / heard.seconds) * self.rate

    def update(self, now: float) -> bool:
        """True when a beat comes. One that it isn't sure of doesn't."""
        heard = self.heard = self.tracker.want()
        if heard is None:
            return False
        said = self._rated
        if said is not None and self.rate != 1.0 and heard.confidence >= SURE and (
            said.song != heard.song or abs(heard.seconds / said.seconds - 1.0) > self.OTHER_TEMPO
        ):
            self.rate = 1.0
        number = math.floor(self.place(now))  # type: ignore[arg-type]
        if number == self._number:
            return False
        # A place that was corrected may pass the same beat twice.
        came = now - self._last >= 0.5 * self.seconds
        self._number = number
        if came:
            self._last = now
        return came and heard.confidence >= SURE

    def adopt(self, previous: "BeatClock") -> None:
        self.rate, self._rated, self.heard = previous.rate, previous._rated, previous.heard
        self._number, self._last = previous._number, previous._last

    @property
    def every(self) -> int:
        """Every how many beats there may be a pulse."""
        every = 1
        while self.seconds * every < self.LEAST_SECONDS:
            every *= 2
        return every

    @property
    def pulses(self) -> bool:
        """Whether the beat that came gets one."""
        return self._number % self.every == 0

    def report(self, now: float) -> dict[str, object]:
        """For a page, from any thread. ``next`` is the seconds until the next beat."""
        heard, rate = self.heard, self.rate
        if heard is None:
            return {"bpm": None, "confidence": 0.0, "rate": rate, "next": None}
        place = (heard.place + (now - heard.at + self.early) / heard.seconds) * rate
        seconds = heard.seconds / rate
        return {"bpm": round(60.0 / seconds, 1) if heard.confidence >= SURE else None,
                "confidence": round(heard.confidence, 2), "rate": rate,
                "next": round((math.floor(place) + 1 - place) * seconds, 3)}


__all__ = ["SURE", "Beat", "BeatClock", "BeatModel", "BeatTracker", "Onsets"]
