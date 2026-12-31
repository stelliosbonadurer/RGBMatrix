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
# Long pauses can themselves make the work look longer, so a scene can stay slow that would
# fit. When it is this close to fitting, a few frames with the short pause settle it: three
# quarters must fit, or a scene on the edge would switch back and forth. A trial that fails,
# or whose speed doesn't last, doubles the wait to the next.
TRIAL_NEAR_SECONDS = 0.0015
TRIAL_FRAMES, TRIAL_FITS = 24, 18
TRIAL_WAIT_SECONDS_MIN, TRIAL_WAIT_SECONDS_MAX = 3.0, 24.0
HELD_SECONDS = 10.0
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
        self._since = 0.0  # when this speed began, or the last trial of a faster one ended
        self._wait = TRIAL_WAIT_SECONDS_MIN  # from then to the next trial
        self._faster = False  # the last change was to a faster speed
        self._trying = False
        self._fit = self._missed = 0  # the trial's frames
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
        if self._trying:
            self._judge(spent)
        elif least > self.refreshes:
            self._slow_down(least)
        elif least < self.refreshes and ready + FASTER_ROOM_SECONDS <= least * self.refresh:
            self._roomy += 1
            if self._roomy >= FASTER_FRAMES:
                self._speed_up(least)
        else:
            self._roomy = 0
            if (
                self.refreshes > 1
                and self._tick - self._since >= self._wait
                and ready <= (self.refreshes - 1) * self.refresh + TRIAL_NEAR_SECONDS
            ):
                self._try_faster()
        room = self.refreshes * self.refresh - spent - self.work - MARGIN_SECONDS
        return max(MIN_PAUSE_SECONDS, room)

    def _speed_up(self, refreshes: int) -> None:
        self.refreshes, self._roomy = refreshes, 0
        self._since, self._faster = self._tick, True

    def _slow_down(self, refreshes: int) -> None:
        brief = self._faster and self._tick - self._since < HELD_SECONDS
        self._wait = min(2.0 * self._wait, TRIAL_WAIT_SECONDS_MAX) if brief else TRIAL_WAIT_SECONDS_MIN
        self.refreshes, self._roomy = refreshes, 0
        self._since, self._faster = self._tick, False

    def _try_faster(self) -> None:
        self.refreshes -= 1
        self._trying, self._fit, self._missed = True, 0, 0
        self._recent.clear()  # what the frames took after long pauses doesn't count

    def _judge(self, spent: float) -> None:
        """Count the trial's last frame; end the trial once enough have fit, or can't."""
        if spent + MIN_PAUSE_SECONDS + self._recent[-1] <= self.refreshes * self.refresh:
            self._fit += 1
        else:
            self._missed += 1
        if self._fit >= TRIAL_FITS:
            self._trying = False
            self._speed_up(self.refreshes)
        elif self._missed > TRIAL_FRAMES - TRIAL_FITS:
            self._trying = False
            self.refreshes += 1
            self._since, self._wait = self._tick, min(2.0 * self._wait, TRIAL_WAIT_SECONDS_MAX)


__all__ = [
    "ADAPTIVE_PACING",
    "AdaptivePacer",
    "FIXED_PACING",
    "PACINGS",
    "PACING_ENVIRONMENT",
    "PacingError",
    "resolve_pacing",
]
