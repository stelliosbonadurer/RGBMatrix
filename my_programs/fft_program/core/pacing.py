"""When the render loop pauses, and for how long.

``SwapOnVSync`` holds the GIL until the panel's next refresh, so the pause after each
swap is the audio threads' one sure window. ``fixed`` pauses the same 5 ms every frame,
and a frame that then just misses a refresh waits a whole one more. ``adaptive`` pauses
as long as it can while the frame still makes its refresh.

Runs on the render thread only; a frame sorts a list of 32 floats.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable
import math
import time


PACING_ENVIRONMENT = "RGBMATRIX_FFT_PACING"
FIXED_PACING = "fixed"
ADAPTIVE_PACING = "adaptive"
PACINGS = (FIXED_PACING, ADAPTIVE_PACING)

MARGIN_SECONDS = 0.001  # aim to be ready this long before the refresh
MIN_PAUSE_SECONDS = 0.001  # what the audio threads always get
# The pause leaves room for the third longest of the last 32 frames, so one or two long
# ones don't shorten it. How many refreshes a frame takes goes by the middle one: a
# handful of long frames miss their own refresh, and don't slow the seconds after them.
RECENT_FRAMES, IGNORED_FRAMES = 32, 2
# Taking fewer refreshes a frame again needs this much room, for this many frames in a
# row: a scene on the edge would otherwise flip between two speeds.
FASTER_ROOM_SECONDS = 0.0015
FASTER_FRAMES = 60
# A panel refreshes between about 40 and 1,000 times a second. Outside that the swap
# isn't waiting for a refresh, and there is nothing to aim at.
REFRESH_SECONDS_MIN, REFRESH_SECONDS_MAX = 0.001, 0.025
MEASURE_SWAPS = 16
REFRESH_DRIFT = 0.05  # share of each new reading that goes into the refresh time


class PacingError(ValueError):
    """An unknown pacing name."""


def resolve_pacing(value: str | None) -> str:
    """The pacing ``RGBMATRIX_FFT_PACING`` asks for; unset or empty is ``adaptive``."""
    if not value:
        return ADAPTIVE_PACING
    if value not in PACINGS:
        raise PacingError(f"{PACING_ENVIRONMENT} must be one of {', '.join(PACINGS)}")
    return value


class AdaptivePacer:
    """Call ``drawn`` before each swap, ``swapped`` right after it, then ``pause``."""

    def __init__(
        self,
        fixed_pause: float,
        *,
        clock: Callable[[], float] = time.perf_counter,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.fixed_pause = fixed_pause
        self.refresh = 0.0  # seconds; 0 while there is none to aim at
        self.work = 0.0  # what the pause leaves room for
        self.usual_work = 0.0  # the middle recent frame
        self.refreshes = 1  # how many each frame takes
        self._clock = clock
        self._sleep = sleep
        self._tick = 0.0  # when the last swap returned: at a refresh
        self._ready: float | None = None  # when the last pause was due to end
        self._roomy = 0
        self._recent: deque[float] = deque(maxlen=RECENT_FRAMES)

    def measure(self, swap: Callable[[], None]) -> None:
        """Time a few swaps with nothing between them: each waits for one refresh."""
        swap()
        last = self._clock()
        gaps = []
        for _ in range(MEASURE_SWAPS):
            swap()
            now = self._clock()
            gaps.append(now - last)
            last = now
        middle = sorted(gaps)[MEASURE_SWAPS // 2]
        if REFRESH_SECONDS_MIN <= middle <= REFRESH_SECONDS_MAX:
            self.refresh = middle
        self._tick = last

    def drawn(self) -> None:
        """The frame is ready to swap."""
        if self._ready is None:
            return
        # From when the pause was due to end, so a late wake-up counts as work.
        self._recent.append(self._clock() - self._ready)
        longest = sorted(self._recent, reverse=True)
        self.work = longest[min(IGNORED_FRAMES, len(longest) - 1)]
        self.usual_work = longest[len(longest) // 2]

    def swapped(self) -> None:
        """The swap returned, so this is a refresh."""
        now = self._clock()
        gap, self._tick = now - self._tick, now
        if self.refresh <= 0.0:
            return
        count = round(gap / self.refresh)
        if count >= 1:
            error = gap / count - self.refresh
            if abs(error) < 0.1 * self.refresh:
                self.refresh += error * REFRESH_DRIFT

    def pause(self) -> None:
        seconds = self._next_pause()
        self._ready = self._clock() + seconds
        self._sleep(seconds)

    def _next_pause(self) -> float:
        if self.refresh <= 0.0:
            return self.fixed_pause
        spent = self._clock() - self._tick  # by the swap's bookkeeping
        # The soonest the usual frame can be ready.
        ready = spent + MIN_PAUSE_SECONDS + self.usual_work
        least = max(1, math.ceil(ready / self.refresh))
        if least >= self.refreshes:
            self.refreshes = least
            self._roomy = 0
        elif ready + FASTER_ROOM_SECONDS <= least * self.refresh:
            self._roomy += 1
            if self._roomy >= FASTER_FRAMES:
                self.refreshes = least
                self._roomy = 0
        else:
            self._roomy = 0
        room = self.refreshes * self.refresh - spent - self.work - MARGIN_SECONDS
        return max(MIN_PAUSE_SECONDS, room)


__all__ = [
    "ADAPTIVE_PACING",
    "AdaptivePacer",
    "FIXED_PACING",
    "PACINGS",
    "PACING_ENVIRONMENT",
    "PacingError",
    "resolve_pacing",
]
