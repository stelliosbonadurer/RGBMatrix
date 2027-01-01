"""Says when the generations of Music automata come, in time with the beat (ADR-0028).

Each beat has the same number of them, and the first comes with the beat itself. They are
spread evenly, or come in a rush and leave the board still until the next beat. Between two
results of the beat tracker its ``BeatClock`` counts on, so they stay even.
"""

from __future__ import annotations

import math

from core.beat_tracker import SURE, BeatClock

LOST = 0.5  # followed once it is sure, until it is less sure than this: it would flicker at one limit
RUSH_PART = 0.35  # of a beat, in which all of its generations come


class BeatSteps:
    """Counts the generations that are due. The render thread's own; asked every frame."""

    __slots__ = ("_per_beat", "_part", "_place", "_song", "clock", "follows")

    def __init__(self, clock: BeatClock, per_beat: int, rush: bool) -> None:
        self.clock = clock
        self._per_beat = per_beat
        self._part = RUSH_PART if rush else 1.0
        self._place = 0.0  # up to where in the music they have come, in beats
        self._song = -1
        self.follows = False  # whether there is a beat to follow

    @property
    def rate(self) -> float:
        """Generations a second, on average."""
        return self._per_beat / self.clock.seconds

    def _until(self, place: float) -> int:
        """How many there are from the start of the count to this place."""
        beat = math.floor(place)
        since = math.floor((place - beat) * self._per_beat / self._part)
        return beat * self._per_beat + min(self._per_beat, 1 + since)

    def take(self, now: float) -> int:
        """The generations due since the last call; none while no beat is known (``follows``)."""
        clock = self.clock
        clock.update(now)
        heard = clock.heard
        if heard is None or heard.confidence < (LOST if self.follows else SURE):
            self.follows = False
            return 0
        place = clock.place(now)
        ahead = place - self._place  # type: ignore[operator]
        if not self.follows or heard.song != self._song or abs(ahead) > 1.0:
            # Another count, or a gap: on from here.
            self.follows, self._song, self._place = True, heard.song, place  # type: ignore[assignment]
            return 0
        if ahead <= 0.0:  # the place was corrected: wait until it is back here
            return 0
        due = self._until(place) - self._until(self._place)  # type: ignore[arg-type]
        self._place = place  # type: ignore[assignment]
        return due

    def adopt(self, previous: "BeatSteps") -> None:
        """Go on from another plan's, also with another number for each beat."""
        self.clock.adopt(previous.clock)
        self._place, self._song, self.follows = previous._place, previous._song, previous.follows


__all__ = ["BeatSteps"]
