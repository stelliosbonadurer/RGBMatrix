"""Opt-in panel pop-ups from the persistent network service.

Only the snapshot thread reads files. Host frames use cached observations;
this consumer never scans or opens the device history.
"""

from __future__ import annotations

import threading
import time
from typing import Any, Callable
from zoneinfo import ZoneInfo

from . import render
from .alerts import Alerts
from .snapshot import SnapshotWatch

FRAME_SECONDS = 0.05  # between pop-up frames, so an arrival's border breathes evenly
QUIET_SECONDS = 300.0  # at least this between pop-ups, unless a device arrives (D-019)


class BackgroundWatch:
    def __init__(self, *, popup_seconds: float, time_zone: str = "system",
                 clock: Callable[[], float] = time.monotonic, **options: Any) -> None:
        self.popup_seconds = float(popup_seconds)
        self._clock = clock
        self._scanned = threading.Event()
        self._until = 0.0
        self._next = 0.0  # when results with no arrival may pop up again
        self.watcher = SnapshotWatch(
            Alerts(popup_seconds, 0.0, clock=clock),
            zone=None if time_zone == "system" else ZoneInfo(time_zone),
            clock=clock,
            on_scan=self._scanned.set,
            **options,
        )

    def start(self) -> None:
        self.watcher.start()

    def stop(self) -> None:
        self.watcher.stop()

    def badge(self, width: int, height: int) -> list[render.Op]:
        """For the corner of the host's own frames."""

        return render.badge(self.watcher.count(), width, height)

    def frame(self, width: int, height: int) -> list[render.Op] | None:
        """The pop-up now: each arrival's card, then the network screen; None between them.

        Results that come too soon after the last pop-up wait, and the latest show.
        """

        now = self._clock()
        if self.watcher.alerting() or (self._scanned.is_set() and now >= self._next):
            self._scanned.clear()
            self._until = now + self.popup_seconds
            self._next = now + QUIET_SECONDS
        return self.watcher.frame(width, height) if now < self._until else None
