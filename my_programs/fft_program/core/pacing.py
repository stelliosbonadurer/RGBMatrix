"""When the render loop pauses, and for how long.

``SwapOnVSync`` holds the GIL until the panel's next refresh, so the pause after each
swap is the audio threads' one sure window. ``fixed`` pauses the same 5 ms every frame,
and a frame that then just misses a refresh waits a whole one more. ``adaptive`` pauses
as long as it can while the frame still makes its refresh.

A scene can need more than it has for a moment, as loud music draws more. A frame that
misses a refresh then costs only itself, but a slower speed costs every frame. So the
speed changes only when most of the last frames say so, and comes back as soon as they do.

Runs on the render thread only; a frame sorts a list of 32 floats and one of 24.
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
# ones don't shorten it.
RECENT_FRAMES, IGNORED_FRAMES = 32, 2
# How many refreshes a frame takes goes by the last 24 at that speed. When 18 of them missed,
# it takes one more. When 18 would have fit one fewer, it tries that. The gap between the two
# keeps a scene on the edge at one speed.
JUDGED_FRAMES, MOST_FRAMES = 24, 18
FASTER_ROOM_SECONDS = 0.0003
# A faster speed is a trial until 18 of its first 24 frames fit. If they don't, the frames
# looked shorter than they are, and the next trial waits: twice as long each time.
RETRY_SECONDS_MIN, RETRY_SECONDS_MAX = 1.0, 24.0
# Or they look longer: a long pause can end late, which counts as work. So a scene this
# close to fitting is tried as well, but seldom.
NEAR_SECONDS, NEAR_WAIT_SECONDS = 0.0015, 3.0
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
        self.refreshes = 1  # how many each frame takes
        self._clock = clock
        self._sleep = sleep
        self._tick = 0.0  # when the last swap returned: at a refresh
        self._ready: float | None = None  # when the last pause was due to end
        self._since = 0.0  # when this speed began
        self._trying: str | None = None  # this speed is a trial, and why: "fits" or "near"
        self._waits = {"fits": 0.0, "near": NEAR_WAIT_SECONDS}  # from ``_since`` to the next one
        self._needs: deque[float] = deque(maxlen=JUDGED_FRAMES)  # refresh to ready, at least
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
        self._tick = self._since = last

    def drawn(self) -> None:
        """The frame is ready to swap."""
        if self._ready is None:
            return
        # From when the pause was due to end, so a late wake-up counts as work.
        self._recent.append(self._clock() - self._ready)
        longest = sorted(self._recent, reverse=True)
        self.work = longest[min(IGNORED_FRAMES, len(longest) - 1)]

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
        if self._recent:
            # The soonest the last frame could have been ready.
            self._needs.append(spent + MIN_PAUSE_SECONDS + self._recent[-1])
            if len(self._needs) == JUDGED_FRAMES:
                self._judge(sorted(self._needs))
        room = self.refreshes * self.refresh - spent - self.work - MARGIN_SECONDS
        return max(MIN_PAUSE_SECONDS, room)

    def _judge(self, needs: list[float]) -> None:
        """Keep the speed, or change it by what most frames needed, shortest first."""
        time_left = self.refreshes * self.refresh
        most, middle = needs[MOST_FRAMES - 1], needs[JUDGED_FRAMES // 2]
        if most <= time_left:
            if self._trying is not None:
                self._trying = None
                self._waits.update(fits=0.0, near=NEAR_WAIT_SECONDS)
            if self.refreshes > 1:
                fewer, held = time_left - self.refresh, self._tick - self._since
                if most + FASTER_ROOM_SECONDS <= fewer and held >= self._waits["fits"]:
                    self._change(self.refreshes - 1, "fits")
                elif middle <= fewer + NEAR_SECONDS and held >= self._waits["near"]:
                    self._change(self.refreshes - 1, "near")
        elif self._trying is not None:
            wait = max(RETRY_SECONDS_MIN, 2.0 * self._waits[self._trying])
            self._waits[self._trying] = min(wait, RETRY_SECONDS_MAX)
            self._change(self.refreshes + 1)
        elif needs[JUDGED_FRAMES - MOST_FRAMES] > time_left:
            self._change(max(self.refreshes + 1, math.ceil(middle / self.refresh)))

    def _change(self, refreshes: int, trying: str | None = None) -> None:
        self.refreshes, self._trying, self._since = refreshes, trying, self._tick
        self._needs.clear()


__all__ = [
    "ADAPTIVE_PACING",
    "AdaptivePacer",
    "FIXED_PACING",
    "PACINGS",
    "PACING_ENVIRONMENT",
    "PacingError",
    "resolve_pacing",
]
