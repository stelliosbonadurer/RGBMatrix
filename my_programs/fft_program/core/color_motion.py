"""The music moves the color map: louder is bolder, brighter sound is warmer (ADR-0017).

One ``ColorMotion`` serves all the layers of a plan. At most every ``STEP_SECONDS`` it reads
a small bar view of the launch's spectrum, compares how loud and how bright the sound is now
with its last seconds, and shifts the map's colors round the place where they were put. The
frames between only compare a time.
"""

from __future__ import annotations

from collections.abc import Mapping
import math
from typing import Any

from core.analysis_plan import AGGREGATION_BAND_ENERGY, FREQUENCY_SCALE_LOG
from themes.color_map import COOL_HUE, WARM_HUE, ColorMap, turn_between

STEP_SECONDS = 1 / 60  # at 30 a second, the shortest window would miss most of a beat
NOW_SECONDS = 0.4  # each of the two stages of "now": two, so that single beats don't show
USUAL_SECONDS = 10.0  # "the last seconds"
SILENCE_POWER = 10.0 ** (-65.0 / 10.0)  # of full scale; the bars' own floor
START_SECONDS = 1.5  # until "now" has forgotten how the sound began
REST_SECONDS = 0.5  # a shorter gap in the music isn't silence
SETTLE_SECONDS = 0.4  # of the shift, toward what is heard

LOUD_DB, BRIGHT_OCTAVES = 6.0, 0.5  # changes this large have the whole effect
STRENGTH_SHIFT, HUE_SHIFT = 0.4, 40.0  # with the influence at 1: a part of the strength, degrees
# Smaller steps than these can't be seen, and new colors cost new tables.
STRENGTH_STEP, HUE_STEP = 0.01, 1.0

COLUMNS = 16
MIN_HZ, MAX_HZ = 40.0, 16000.0
_READING = {
    "min_freq": MIN_HZ, "noise_floor_dbfs": -80.0,
    "aggregation": AGGREGATION_BAND_ENERGY,
    "weight_points": [{"position": 0.0, "weight": 1.0}],
    "frequency_scale": FREQUENCY_SCALE_LOG,
    "floor_points": [{"position": 0.0, "offset_db": 0.0}],
}


class Hearing:
    """How loud and how bright the sound is, against its last seconds.

    Loudness is the energy in dB. Brightness is where the middle of the sound lies, in
    octaves, each octave counting by its level. Both are differences, so neither the
    volume nor the microphone matters.
    """

    def __init__(self, octaves: float = math.log2(MAX_HZ / MIN_HZ)) -> None:
        self._octaves_apart = octaves / COLUMNS
        self._stages = [[0.0, 0.0, 0.0], [0.0, 0.0, 0.0]]  # power, level, level times place
        self._usual = [0.0, 0.0]
        self._heard = 0.0  # seconds of sound so far
        self._silent = 0.0
        self.change = (0.0, 0.0)  # dB and octaves above or below the last seconds

    def hear(self, levels: list[float], elapsed: float) -> tuple[float, float]:
        power = level = placed = 0.0
        for place, one in enumerate(levels):
            power += one * one
            level += one
            placed += one * place
        if power < SILENCE_POWER:  # the averages wait for the music
            self._silent += elapsed
            if self._silent >= REST_SECONDS:
                self.change = (0.0, 0.0)
            return self.change
        self._silent = 0.0
        new = [power, level, placed]
        first = self._heard == 0.0
        self._heard += elapsed
        part = 1.0 if first else 1.0 - math.exp(-elapsed / NOW_SECONDS)
        for stage in self._stages:
            for index, value in enumerate(new):
                stage[index] += (value - stage[index]) * part
            new = list(stage)
        now = (10.0 * math.log10(new[0]), new[2] / new[1] * self._octaves_apart)
        # First whatever it is now, then a plain mean until there are enough seconds for a running one.
        known = self._heard - START_SECONDS
        part = 1.0 if known <= elapsed else 1.0 - math.exp(-elapsed / min(known, USUAL_SECONDS))
        for index, value in enumerate(now):
            self._usual[index] += (value - self._usual[index]) * part
        self.change = (now[0] - self._usual[0], now[1] - self._usual[1])
        return self.change


def _limited(value: float) -> float:
    return min(1.0, max(-1.0, value))


class ColorMotion:
    """Shifts ``shown`` with the music. The render thread calls it, when a layer shows a color."""

    def __init__(self, settings: Mapping[str, Any], shown: ColorMap) -> None:
        self._influence = float(settings["music_influence"])
        self._loudness, self._tone = settings["music_loudness"], settings["music_tone"]
        self.wanted = self._influence > 0.0 and bool(self._loudness or self._tone)
        self.view: Any = None  # none: nothing is read
        self._map = shown
        self._hearing = Hearing()
        self._next = -math.inf
        self._last = 0.0
        self._strength = self._turn = 0.0

    def listen(self, registry: Any, definition: Any) -> None:
        """Ask for the reading, once for all layers. It lasts as long as the plan."""
        if self.view is None:
            highest = min(MAX_HZ, registry.resolve(definition).sample_rate / 2.0)
            self.view = registry.resolve_projection(
                definition, {**_READING, "max_freq": highest}, columns=COLUMNS)
            self._hearing = Hearing(math.log2(highest / MIN_HZ))

    def adopt(self, previous: "ColorMotion") -> None:
        """Go on from the previous plan's, so an edit doesn't move the colors."""
        if previous.view is not None:
            self._hearing = previous._hearing
        self._next, self._last = previous._next, previous._last
        self._strength, self._turn = previous._strength, previous._turn
        self._map.shift = previous._map.shift

    @property
    def change(self) -> tuple[float, float] | None:
        """What is heard now, for a report; None when nothing listens."""
        return None if self.view is None else self._hearing.change

    def update(self, now: float) -> None:
        if now < self._next or (self.view is None and not self._strength and not self._turn):
            return
        elapsed = min(0.25, now - self._last)
        self._last, self._next = now, now + STEP_SECONDS
        if self.view is not None:
            levels = self.view.get_fft_magnitudes()
            if levels is not None:
                try:
                    heard = levels.tolist()
                finally:
                    self.view.release_fft_magnitudes()
                self._hearing.hear(heard, elapsed)
        state = self._map.state
        if state.frozen:
            return
        strength = turn = 0.0
        if self.view is not None:
            louder, brighter = self._hearing.change
            if self._loudness:
                strength = STRENGTH_SHIFT * self._influence * _limited(louder / LOUD_DB)
            if self._tone:
                most = HUE_SHIFT * self._influence * _limited(brighter / BRIGHT_OCTAVES)
                left = turn_between(state.bottom.at(now)[0][0], WARM_HUE if most > 0.0 else COOL_HUE)
                turn = math.copysign(min(abs(left), abs(most)), left)
        part = 1.0 - math.exp(-elapsed / SETTLE_SECONDS)
        self._strength += (strength - self._strength) * part
        self._turn += (turn - self._turn) * part
        if not strength and not turn and abs(self._strength) < STRENGTH_STEP / 2 and abs(self._turn) < HUE_STEP / 2:
            self._strength = self._turn = 0.0
            if self._map.shift != (0.0, 0.0):
                self._map.shift = (0.0, 0.0)
            return
        shown_turn, shown_strength = self._map.shift
        if abs(self._turn - shown_turn) >= HUE_STEP or abs(self._strength - shown_strength) >= STRENGTH_STEP:
            self._map.shift = (self._turn, self._strength)


__all__ = ["ColorMotion", "Hearing"]
