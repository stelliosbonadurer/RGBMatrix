"""Finds the moments when a note gets suddenly louder, each of the 12 notes by itself.

A note is compared with its own last seconds, not with the other notes: a quiet note that
comes in counts, and a loud one that is held doesn't keep counting. Its usual level rises
slowly toward what sounds and falls quickly, so the same note can count again soon after it
stops. A drum is every note at once, and so a hit of most of them.
"""

from __future__ import annotations

from collections.abc import Sequence
import math

from core.notes import NOTE_COUNT

RISE_SECONDS, FALL_SECONDS = 1.0, 0.15  # of a note's usual level, in time constants
FORGET_DB = 6.0  # a second: how fast the loudest sound so far fades from memory
# A note further below the loudest than this is mostly an overtone, or a neighbor heard by
# mistake. On made-up music with known notes 30 dB made every second hit a wrong one.
NEAR_LOUDEST_DB = 8.0
SMOOTH_SECONDS = 0.03  # over the drop-outs of a note between two analyses
STRONG_DB = 12.0  # past the jump that is needed: the strongest hit
# A hit's sound fills the analysis window little by little. Until it has, its level goes on
# rising, which is no second hit.
SETTLE_PART = 0.75  # of the window
SETTLE_MIN_SECONDS = 0.08


class NoteHits:
    """The hits among 12 levels (amplitudes, full scale 1), heard once a frame.

    ``jump_db`` is how far above its usual level a note must get. ``floor_dbfs`` is the noise
    floor already taken from the levels; what is under it is silence.
    """

    __slots__ = ("_floor", "_floor_db", "_jump", "_loudest", "_settle", "_settling", "_squares", "usual")

    def __init__(self, jump_db: float, floor_dbfs: float, window_seconds: float) -> None:
        self._jump = jump_db
        self._floor_db = floor_dbfs
        self._floor = 10.0 ** (floor_dbfs / 20.0)
        self._settle = max(SETTLE_MIN_SECONDS, SETTLE_PART * window_seconds)
        self._loudest = floor_dbfs
        self._settling = [0.0] * NOTE_COUNT  # seconds left
        self._squares = [0.0] * NOTE_COUNT  # of the levels, smoothed
        self.usual = [floor_dbfs] * NOTE_COUNT  # dBFS

    def hear(self, levels: Sequence[float], elapsed: float) -> list[tuple[int, float]]:
        """The notes that hit now, each with its strength from 0 to 1."""
        usual, settling = self.usual, self._settling
        part = 1.0 - math.exp(-elapsed / SMOOTH_SECONDS)
        now = self._take(levels, part)
        loudest = self._loudest = max(self._floor_db, max(now), self._loudest - FORGET_DB * elapsed)
        rise = 1.0 - math.exp(-elapsed / RISE_SECONDS)
        fall = 1.0 - math.exp(-elapsed / FALL_SECONDS)
        hits: list[tuple[int, float]] = []
        for note, level in enumerate(now):
            over = level - usual[note]
            if settling[note] > 0.0:
                settling[note] -= elapsed
                if over > 0.0:
                    usual[note] = level
                continue
            if over >= self._jump and level > loudest - NEAR_LOUDEST_DB:
                hits.append((note, min(1.0, (over - self._jump) / STRONG_DB)))
                usual[note] = level
                settling[note] = self._settle
                continue
            usual[note] += over * (rise if over > 0.0 else fall)
        return hits

    def _take(self, levels: Sequence[float], part: float) -> list[float]:
        """The smoothed levels in dBFS, each ``part`` of the way to the new one."""
        squares = self._squares
        for note, level in enumerate(levels):
            heard = level * level if 0.0 < level < math.inf else 0.0
            squares[note] += (heard - squares[note]) * part
        return [20.0 * math.log10(math.sqrt(square) + self._floor) for square in squares]

    def settle(self, levels: Sequence[float]) -> None:
        """Take what sounds now as usual: after a pause nothing of it is new."""
        self.usual = self._take(levels, 1.0)
        self._settling = [0.0] * NOTE_COUNT
        self._loudest = max(self._loudest, max(self.usual))

    def adopt(self, previous: "NoteHits") -> None:
        """Keep what is usual over an edit, so it doesn't make every note a hit."""
        self.usual = [max(level, self._floor_db) for level in previous.usual]
        self._settling, self._squares = list(previous._settling), list(previous._squares)
        self._loudest = max(previous._loudest, self._floor_db)


__all__ = ["NoteHits"]
