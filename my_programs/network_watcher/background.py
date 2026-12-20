"""Scan behind another program, popping the results up now and then (D-016, D-019).

The host program opens this before matrix init (the device history needs root), then
asks :meth:`BackgroundWatch.frame` each time round its loop: None means the panel is
the host's, anything else is the pop-up to draw. The host draws :meth:`badge` over its
own frames. Scans run on their own thread.
"""

from __future__ import annotations

import threading
import time
from typing import Any, Callable
from zoneinfo import ZoneInfo

from . import render
from .alerts import Alerts
from .discovery import Scanner
from .history import open_history
from .tracker import Tracker
from .watcher import Watcher, log

FRAME_SECONDS = 0.05  # between pop-up frames, so an arrival's border breathes evenly
QUIET_SECONDS = 300.0  # at least this between pop-ups, unless a device arrives (D-019)


class BackgroundWatch:
    def __init__(self, *, interval: float, popup_seconds: float, forget_minutes: float,
                 time_zone: str = "system", scanner: Any = None,
                 clock: Callable[[], float] = time.monotonic, **options: Any) -> None:
        self.popup_seconds = float(popup_seconds)
        self._clock = clock
        self._scanned = threading.Event()
        self._until = 0.0
        self._next = 0.0  # when results with no arrival may pop up again
        history = options.pop("history", None) or open_history(log)
        tracker = Tracker(forget_seconds=forget_minutes * 60.0)
        tracker.restore(history.load())
        self.watcher = Watcher(
            tracker,
            # An arrival's card comes first, for one pop-up's time, its border breathing.
            Alerts(popup_seconds, 0.0, clock=clock),
            scanner or Scanner(),
            interval=interval,
            history=history,
            zone=None if time_zone == "system" else ZoneInfo(time_zone),
            clock=clock,
            on_scan=self._scanned.set,
            **options,
        )
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self.watcher.run, args=(self._stop,), name="nw-scan", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self.watcher.save()

    def badge(self, width: int, height: int) -> list[render.Op]:
        """For the corner of the host's own frames."""

        tracker = self.watcher.tracker
        return render.badge(tracker.count if tracker.scans else None, width, height)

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
