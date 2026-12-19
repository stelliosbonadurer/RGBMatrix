"""The join alerts waiting for the panel: a card whose border breathes, then rests (D-012)."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import time
from typing import Callable

MAX_QUEUED = 8


@dataclass
class Alert:
    device: dict  # Device.as_dict() at the join, plus "test" for Test alert
    joined_at: float  # wall time
    started: float | None = None  # monotonic, once on the panel


@dataclass(frozen=True)
class Phase:
    name: str  # "pulse" or "card"
    alert: Alert
    elapsed: float  # in this phase
    remaining: float  # in this phase


class Alerts:
    def __init__(self, pulse_seconds: float, hold_seconds: float,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.pulse_seconds = max(0.0, float(pulse_seconds))
        self.hold_seconds = max(0.0, float(hold_seconds))
        self._clock = clock
        self._queue: deque[Alert] = deque(maxlen=MAX_QUEUED)
        self._current: Alert | None = None

    def push(self, device: dict, joined_at: float) -> None:
        self._queue.append(Alert(dict(device), joined_at))

    @property
    def waiting(self) -> int:
        return len(self._queue)

    def phase(self) -> Phase | None:
        """The alert on the panel now, moving to the next one when it ends."""

        now = self._clock()
        while True:
            if self._current is None:
                if not self._queue:
                    return None
                self._current = self._queue.popleft()
                self._current.started = now
            elapsed = now - (self._current.started or now)
            if elapsed < self.pulse_seconds:
                return Phase("pulse", self._current, elapsed, self.pulse_seconds - elapsed)
            card_elapsed = elapsed - self.pulse_seconds
            if card_elapsed < self.hold_seconds:
                return Phase("card", self._current, card_elapsed, self.hold_seconds - card_elapsed)
            self._current = None
