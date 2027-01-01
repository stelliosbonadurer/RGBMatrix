"""Saves up how loud each faction's part of the music is, and hands it out in bursts (ADR-0027).

Loud is measured against the loudest of the last minutes, each faction against itself.
So a quiet stretch empties a bank, whatever the volume, and high sounds, which are always
quieter than bass, fill theirs as well as bass does. What fills a bank is the loudness over
half a second: a beat is only at its loudest for moments.

``DrumHits`` says when a drum is hit, for all factions together. It hears the kick and the
snare in the drums part of the sound (ADR-0024).
"""

from __future__ import annotations

from collections.abc import Sequence
import math
from typing import Any

from core.analysis_plan import AGGREGATION_BAND_ENERGY, FREQUENCY_SCALE_DEFAULT
from core.layer_analysis import layer_analysis
from core.level_hits import RANGE_STRONG_DB, LevelHits
from core.sound_parts import DRUMS, STRENGTH_DEFAULT

QUIET_DB = 18.0  # this far under the loudest, a sound counts as none
FORGET_DB = 0.1  # a second: how fast the loudest fades, so a long quiet part stays quiet
AVERAGE_SECONDS = 0.5  # of the loudness that fills a bank
QUIET = 0.4  # of the loudness, from 0 to 1: a bank fills above this, and empties below

# On 32 songs with separate tracks these, with the jump, find 80 % of the real drums' kicks and
# snares, and 78 % of what they find is one.
DRUM_BANDS = ((40.0, 150.0), (800.0, 5000.0))  # the kick, and the snare
DRUM_JUMP_DB = 9.0
DRUM_WINDOW = 2048
_DRUM_READING = {
    "min_freq": DRUM_BANDS[0][0], "max_freq": DRUM_BANDS[-1][1],
    "aggregation": AGGREGATION_BAND_ENERGY, "frequency_scale": FREQUENCY_SCALE_DEFAULT,
    "weight_points": [{"position": 0.0, "weight": 1.0}],
    "floor_points": [{"position": 0.0, "offset_db": 0.0}],
}


class BurstBank:
    """How full each faction's bank is, from 0 to 1.

    ``fill_seconds`` is how long the loudest sound takes to fill one.
    """

    __slots__ = ("_average", "_floor", "_lowest", "_speed", "_squares", "full", "loudest", "loudness")

    def __init__(self, count: int, fill_seconds: float, floor_dbfs: float) -> None:
        self._speed = 1.0 / fill_seconds
        self._floor = 10.0 ** (floor_dbfs / 20.0)
        self._lowest = floor_dbfs + QUIET_DB  # so that silence is never the loudest
        self.full = [0.0] * count
        self._squares = [0.0] * count  # of the levels, averaged
        self.loudest = [self._lowest] * count  # dBFS, of a moment
        self._average = [self._lowest] * count  # and of the average
        self.loudness = [0.0] * count  # of the sound now: 1 is the loudest lately

    def hear(self, levels: Sequence[float], elapsed: float) -> None:
        """Take each faction's level (an amplitude, full scale 1)."""
        part = 1.0 - math.exp(-elapsed / AVERAGE_SECONDS)
        for at, level in enumerate(levels):
            heard = level if 0.0 < level < math.inf else 0.0
            self._squares[at] += (heard * heard - self._squares[at]) * part
            self.loudness[at] = self._share(heard, self.loudest, at, elapsed)
            share = self._share(math.sqrt(self._squares[at]), self._average, at, elapsed)
            change = (share - QUIET) / (1.0 - QUIET) * self._speed * elapsed
            self.full[at] = min(1.0, max(0.0, self.full[at] + change))

    def _share(self, level: float, loudest: list[float], at: int, elapsed: float) -> float:
        """How loud a level is, from 0 to 1 for the loudest lately, which it may become."""
        now = 20.0 * math.log10(level + self._floor)
        top = loudest[at] = max(self._lowest, now, loudest[at] - FORGET_DB * elapsed)
        return max(0.0, 1.0 - (top - now) / QUIET_DB)

    def take(self, at: int) -> float:
        """Empty one bank; returns what was in it."""
        full, self.full[at] = self.full[at], 0.0
        return full

    def adopt(self, previous: "BurstBank") -> None:
        """Keep what is saved up over an edit."""
        self.full, self.loudness = list(previous.full), list(previous.loudness)
        self.loudest = [max(level, self._lowest) for level in previous.loudest]
        self._average = [max(level, self._lowest) for level in previous._average]
        self._squares = list(previous._squares)


class DrumHits:
    """Hears the drums in a reading of its own; the render thread calls it once a frame."""

    __slots__ = ("_hits", "_view")

    def __init__(
        self, view: Any, floor_dbfs: float, sample_rate: int, jump_db: float = DRUM_JUMP_DB
    ) -> None:
        self._view = view
        self._hits = LevelHits(
            len(DRUM_BANDS), jump_db, floor_dbfs, DRUM_WINDOW / sample_rate,
            strong_db=RANGE_STRONG_DB)

    def hear(self, elapsed: float | None) -> bool:
        """Whether a drum is hit now. Without ``elapsed``, after a pause, nothing is."""
        levels = self._view.get_fft_magnitudes()
        if levels is None:
            return False
        try:
            # Behind the drums comes the whole sound.
            drums = levels[:len(DRUM_BANDS)].tolist()
        finally:
            self._view.release_fft_magnitudes()
        if elapsed is None:
            self._hits.settle(drums)
            return False
        return bool(self._hits.hear(drums, elapsed))

    def adopt(self, previous: "DrumHits") -> None:
        self._hits.adopt(previous._hits)


def drum_hits_for(
    registry: Any, definition: Any, audio: Any, floor_dbfs: float, reader: str,
    jump_db: float = DRUM_JUMP_DB,
) -> DrumHits:
    """The drums for the layer called ``reader``; raises ValueError without them."""
    analysis = layer_analysis({
        "analysis_method": "overlapping", "analysis_window": str(DRUM_WINDOW),
        "sound_part": DRUMS, "sound_part_strength": STRENGTH_DEFAULT,
    }, audio)
    view = registry.resolve_projection(
        definition, {**_DRUM_READING, "noise_floor_dbfs": floor_dbfs}, analysis,
        columns=len(DRUM_BANDS), bands=DRUM_BANDS, reader=f"drums of {reader}")
    return DrumHits(view, floor_dbfs, registry.resolve(definition).sample_rate, jump_db)


__all__ = ["DRUM_JUMP_DB", "BurstBank", "DrumHits", "drum_hits_for"]
