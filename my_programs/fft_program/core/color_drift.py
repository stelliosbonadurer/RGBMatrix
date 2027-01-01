"""The colors change by themselves: they wander round the wheel, or jump (ADR-0022).

Either is an angle on top of the colors that were picked. All of them turn by it, so the scheme
and the shades hold. It needs no sound.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
import math
from typing import Any

from themes.color_map import turn_between

OFF, WANDER, JUMP = "off", "wander", "jump"
DRIFTS = (OFF, WANDER, JUMP)
SPEED_MIN, SPEED_MAX, SPEED_DEFAULT = 1.0, 60.0, 6.0  # degrees a second
WAIT_MIN, WAIT_MAX, WAIT_DEFAULT = 1.0, 300.0, 10.0  # seconds from one jump to the next
LEG_MIN, LEG_MAX = 30.0, 180.0  # degrees until it may turn back
TURN_BACK_SECONDS = 0.5  # it slows down and speeds up again in about this time
JUMP_MIN, JUMP_MAX = 60.0, 180.0  # degrees, either way
WHOLE = 360.0  # it turns back before it is further than this from where it began
LEAVE_SECONDS = 1.5  # back to the colors that were picked


class ColorDrift:
    """Render thread only. ``hue`` is the angle now."""

    def __init__(self, settings: Mapping[str, Any], pick: Callable[[float, float], float]) -> None:
        self.kind = settings["drift"] if settings["source"] == "map" else OFF
        self._speed = float(settings["drift_speed"])
        self._most = float(settings["drift_jump_seconds"])
        self._random = settings["drift_jump_random"]
        self._pick = pick
        self._angle = 0.0
        self._pace, self._leg = 0.0, 0.0  # degrees a second, and how many are left this way; below 0 the other way
        self._wait = self._next_wait() if self.kind == JUMP else 0.0
        self._rest, self._left = 0.0, 0.0  # an angle that is going away, and how much of its time is left

    @property
    def moves(self) -> bool:
        return self.kind != OFF or self._left > 0.0

    @property
    def hue(self) -> float:
        return self._angle + self._rest * self._left * self._left * (3.0 - 2.0 * self._left)

    def step(self, elapsed: float) -> float:
        """The angle, ``elapsed`` seconds later."""
        self._left = max(0.0, self._left - elapsed / LEAVE_SECONDS)
        if self.kind == WANDER:
            if not self._leg:
                self._leg = self._far(LEG_MIN, LEG_MAX)
            way = math.copysign(1.0, self._leg)
            self._pace += (way * self._speed - self._pace) * (1.0 - math.exp(-elapsed / TURN_BACK_SECONDS))
            self._angle += self._pace * elapsed
            left = self._leg - self._pace * elapsed
            self._leg = left if left * way > 0.0 else 0.0
        elif self.kind == JUMP:
            self._wait -= elapsed
            if self._wait <= 0.0:
                self._angle += self._far(JUMP_MIN, JUMP_MAX)
                self._wait = self._next_wait()
        return self.hue

    def _far(self, least: float, most: float) -> float:
        far = self._pick(least, most)
        way = 1.0 if self._pick(-1.0, 1.0) >= 0.0 else -1.0
        return way * far if abs(self._angle + way * far) <= WHOLE else -way * far

    def _next_wait(self) -> float:
        return self._pick(WAIT_MIN, self._most) if self._random else self._most

    def start_over(self, *, at_once: bool) -> None:
        """Go on from the colors that were picked, which it goes back to, or is at once."""
        self._rest, self._left = (0.0, 0.0) if at_once else (turn_between(0.0, self.hue), 1.0)
        self._angle = self._pace = self._leg = 0.0
        if self.kind == JUMP:
            self._wait = self._next_wait()

    def adopt(self, previous: "ColorDrift") -> None:
        self._angle, self._pace, self._leg = previous._angle, previous._pace, previous._leg
        self._rest, self._left = previous._rest, previous._left
        if self.kind == JUMP and previous.kind == JUMP:
            if (self._most, self._random) == (previous._most, previous._random):
                self._wait = previous._wait  # else the new time counts from now
        elif self.kind == OFF and previous.kind != OFF:
            self.start_over(at_once=False)


__all__ = [
    "DRIFTS", "JUMP", "JUMP_MAX", "JUMP_MIN", "LEAVE_SECONDS", "OFF", "SPEED_DEFAULT", "SPEED_MAX", "SPEED_MIN",
    "WAIT_DEFAULT", "WAIT_MAX", "WAIT_MIN", "WANDER", "WHOLE", "ColorDrift",
]
