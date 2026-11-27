"""Supervisor-side sampler for the FFT child's runtime ``stats`` counters.

fft-live-fps M2 (D-003, D-010 to D-013). One background thread asks the running
child for ``stats`` about every 2 s through ``supervisor.runtime_stats()``, the only
path that may send it, and keeps a ~10 s rolling window. ``/api/v1/status`` reports
the window as its ``frame_rate`` field (D-011).

The counters are cumulative (D-002), so an average is the counter difference
between the oldest and newest replies in the window divided by their span on the
child's own monotonic clock. A missed sample therefore costs nothing but resolution.

Slowest-frame reports arrive one sample late (D-009): the reply to the k-th request
carries the window that request k-1 closed. A repeated window id means the render
thread has not swapped since the last request (a stall) and is ignored. After a
launch or revision change, a 4 s settle period (D-012) is excluded: rate pairs count
only once both ends are at or after settle end, and a slowest report counts only if
its window started at or after the first reply past settle end. Window ids are the
child's request count, so a safe lower bound for that window is "requests this run
sent before that reply, plus one". The bound can only be high, never low, because
the sampler is the only ``stats`` caller and counts every request that may have
reached the child.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Any, Callable, Mapping, Optional, Protocol

from .runtime_transport import (
    RuntimeNotReady,
    RuntimeRemoteError,
    RuntimeTransportError,
)

SAMPLE_INTERVAL_SECONDS = 2.0
WINDOW_SECONDS = 10.0
SETTLE_SECONDS = 4.0
STATS_TIMEOUT_SECONDS = 0.5

_COUNTER_FIELDS = ("swap_frames", "unique_content_frames", "published_content_frames")


class StatsSource(Protocol):
    """The supervisor surface the sampler uses."""

    def status(self) -> Mapping[str, Any]: ...

    def runtime_stats(
        self, *, run_id: int | str | None = None, timeout: float | None = None
    ) -> Any: ...


@dataclass(frozen=True)
class _Sample:
    at_ns: int
    swap: int
    unique: int
    published: int


def _plain_int(value: Any) -> bool:
    return type(value) is int


def _parse(reply: Any) -> tuple[_Sample, Any, Optional[int], Optional[int]]:
    """Return the sample, revision, slowest window id, and slowest interval."""

    if not isinstance(reply, Mapping):
        raise ValueError("stats reply is not an object")
    at_ns = reply.get("monotonic_ns")
    if not _plain_int(at_ns):
        raise ValueError("stats reply has no monotonic_ns")
    counters = []
    for name in _COUNTER_FIELDS:
        value = reply.get(name)
        if not _plain_int(value) or value < 0:
            raise ValueError(f"stats reply has no {name}")
        counters.append(value)
    window = reply.get("slowest_frame_window")
    slowest = reply.get("slowest_frame_interval_ns")
    if window is not None and not _plain_int(window):
        raise ValueError("stats reply has a malformed slowest_frame_window")
    if slowest is not None and (not _plain_int(slowest) or slowest <= 0):
        raise ValueError("stats reply has a malformed slowest_frame_interval_ns")
    return _Sample(at_ns, *counters), reply.get("revision"), window, slowest


def _rate(count: int, span_ns: int) -> float:
    return count * 1e9 / span_ns


class FrameRateWindow:
    """The rolling window for one settings period. Not thread-safe."""

    def __init__(
        self,
        *,
        window_seconds: float = WINDOW_SECONDS,
        settle_seconds: float = SETTLE_SECONDS,
    ) -> None:
        self._window_ns = int(window_seconds * 1e9)
        self._settle_ns = int(settle_seconds * 1e9)
        self.reset()

    def reset(self) -> None:
        self._key: Optional[tuple[Any, Any]] = None
        self._settle_end_ns = 0
        # Smallest slowest-frame window id known to start after settle (None until
        # the first reply past settle end).
        self._first_window: Optional[int] = None
        self._last_window: Optional[int] = None
        self._last: Optional[_Sample] = None
        self._received_at: Optional[float] = None
        self._samples: deque[_Sample] = deque()
        # (reply monotonic_ns, slowest interval ns) for accepted reports.
        self._slowest: deque[tuple[int, int]] = deque()

    def add(
        self,
        reply: Any,
        *,
        run_id: Any,
        requests_before: int,
        received_at: float,
    ) -> None:
        """Account for one ``stats`` reply.

        ``requests_before`` is the number of ``stats`` requests this run sent
        before this one that may have reached the child. Raises ``ValueError`` for
        a malformed reply, which leaves the window unchanged.
        """

        sample, revision, window, slowest = _parse(reply)
        key = (run_id, revision)
        last = self._last
        moved_back = last is not None and (
            sample.at_ns <= last.at_ns
            or sample.swap < last.swap
            or sample.unique < last.unique
            or sample.published < last.published
        )
        if key != self._key or moved_back:
            # A new settings period (or counters that can't be differenced).
            self.reset()
            self._key = key
            self._settle_end_ns = sample.at_ns + self._settle_ns
        self._last = sample
        self._received_at = received_at

        if sample.at_ns >= self._settle_end_ns and self._first_window is None:
            self._first_window = requests_before + 1

        if window is not None and (self._last_window is None or window > self._last_window):
            self._last_window = window
            if (
                slowest is not None
                and self._first_window is not None
                and window >= self._first_window
            ):
                self._slowest.append((sample.at_ns, slowest))

        if sample.at_ns >= self._settle_end_ns:
            self._samples.append(sample)
        # Keep the newest sample at or before the horizon as the old end: real
        # spacing is a little over 2 s, so cutting at the horizon would leave ~8 s,
        # and a gap longer than the window would leave one sample (review R1/R3).
        # Across a gap the cumulative counters still give a correct average.
        horizon = sample.at_ns - self._window_ns
        while len(self._samples) > 1 and self._samples[1].at_ns <= horizon:
            self._samples.popleft()
        oldest_ns = self._samples[0].at_ns if self._samples else horizon
        while self._slowest and self._slowest[0][0] < oldest_ns:
            self._slowest.popleft()

    def public(self, now: float) -> Optional[dict[str, Any]]:
        """The ``/status`` ``frame_rate`` value (D-011), or None before any reply."""

        if self._key is None or self._received_at is None:
            return None
        run_id, revision = self._key
        result: dict[str, Any] = {
            "state": "measuring",
            "run_id": run_id,
            "revision": revision,
            "age_seconds": round(max(0.0, now - self._received_at), 2),
            "window_seconds": None,
            "swap_fps": None,
            "unique_content_fps": None,
            "published_content_fps": None,
            "fresh_share": None,
            "latest_swap_fps": None,
            "window_min_swap_fps": None,
            "window_max_swap_fps": None,
            "slowest_frame_ms": None,
            "latest_slowest_frame_ms": None,
        }
        samples = self._samples
        if len(samples) < 2:
            return result
        oldest, newest = samples[0], samples[-1]
        span = newest.at_ns - oldest.at_ns
        swap = _rate(newest.swap - oldest.swap, span)
        pair_rates = [
            _rate(b.swap - a.swap, b.at_ns - a.at_ns)
            for a, b in zip(samples, list(samples)[1:])
        ]
        result.update(
            state="live",
            window_seconds=round(span / 1e9, 2),
            swap_fps=round(swap, 2),
            unique_content_fps=round(_rate(newest.unique - oldest.unique, span), 2),
            published_content_fps=round(
                _rate(newest.published - oldest.published, span), 2
            ),
            fresh_share=(
                round((newest.unique - oldest.unique) / (newest.swap - oldest.swap), 4)
                if newest.swap > oldest.swap
                else None
            ),
            latest_swap_fps=round(pair_rates[-1], 2),
            window_min_swap_fps=round(min(pair_rates), 2),
            window_max_swap_fps=round(max(pair_rates), 2),
        )
        if self._slowest:
            result["slowest_frame_ms"] = round(
                max(value for _, value in self._slowest) / 1e6, 2
            )
            result["latest_slowest_frame_ms"] = round(self._slowest[-1][1] / 1e6, 2)
        return result


class FrameRateSampler:
    """The single ``stats`` caller: one thread, one window, one run at a time."""

    def __init__(
        self,
        supervisor: StatsSource,
        *,
        interval: float = SAMPLE_INTERVAL_SECONDS,
        timeout: float = STATS_TIMEOUT_SECONDS,
        window_seconds: float = WINDOW_SECONDS,
        settle_seconds: float = SETTLE_SECONDS,
        clock: Callable[[], float] = time.monotonic,
        log: Callable[[str], None] = print,
    ) -> None:
        self._supervisor = supervisor
        self._interval = interval
        self._timeout = timeout
        self._clock = clock
        self._log = log
        # Guards the fields below; never held across a supervisor call.
        self._lock = threading.Lock()
        self._window = FrameRateWindow(
            window_seconds=window_seconds, settle_seconds=settle_seconds
        )
        self._run_id: Any = None
        self._requests = 0
        self._unsupported = False
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._last_logged: Optional[str] = None

    def sample_once(self) -> None:
        """Take one sample. Called by the thread every interval; tests call it."""

        status = self._supervisor.status()
        runtime = status.get("runtime_control")
        available = isinstance(runtime, Mapping) and runtime.get("available") is True
        run_id = status.get("run_id")
        with self._lock:
            if status.get("state") != "running" or not available:
                self._forget_locked(None)
                return
            if run_id != self._run_id:
                self._forget_locked(run_id)
            if self._unsupported:
                return
            requests_before = self._requests

        try:
            reply = self._supervisor.runtime_stats(run_id=run_id, timeout=self._timeout)
        except RuntimeNotReady:
            return  # nothing was sent; the child hasn't connected yet
        except RuntimeRemoteError as exc:
            with self._lock:
                if run_id == self._run_id:
                    self._requests += 1
                    if exc.code == "invalid_operation":
                        # A child without ``stats``: stop asking for this run.
                        self._unsupported = True
                        self._window.reset()
            self._note(f"frame-rate stats rejected: {exc.code}")
            return
        except RuntimeTransportError as exc:
            # Timeout, dropped connection, or a run switch: the request may have
            # reached the child, so count it (an over-count is safe) and skip.
            with self._lock:
                if run_id == self._run_id:
                    self._requests += 1
            self._note(f"frame-rate stats failed: {type(exc).__name__}")
            return

        received_at = self._clock()
        with self._lock:
            if run_id != self._run_id:
                return
            self._requests += 1
            if not isinstance(reply, Mapping) or str(reply.get("run_id")) != str(run_id):
                self._note("frame-rate stats reply is for another run")
                return
            try:
                self._window.add(
                    reply,
                    run_id=run_id,
                    requests_before=requests_before,
                    received_at=received_at,
                )
            except ValueError as exc:
                self._note(f"frame-rate stats reply ignored: {exc}")
                return
        self._last_logged = None

    def frame_rate(self, status: Mapping[str, Any]) -> Optional[dict[str, Any]]:
        """The ``frame_rate`` value for one ``/status`` reply (D-011)."""

        if status.get("state") != "running":
            return None
        with self._lock:
            if self._unsupported or self._run_id is None or self._run_id != status.get("run_id"):
                return None
            return self._window.public(self._clock())

    def start(self) -> None:
        if self._thread is not None:
            return
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._run, name="frame-rate-sampler", daemon=True
        )
        self._thread.start()

    def stop(self, timeout: float = 2.0) -> None:
        self._stop.set()
        thread = self._thread
        self._thread = None
        if thread is not None:
            thread.join(timeout=timeout)

    def _run(self) -> None:
        while not self._stop.wait(self._interval):
            try:
                self.sample_once()
            except Exception as exc:  # never let the sampler stop the service
                self._note(f"frame-rate sampler error: {type(exc).__name__}: {exc}")

    def _forget_locked(self, run_id: Any) -> None:
        if run_id == self._run_id and run_id is None:
            return
        self._run_id = run_id
        self._requests = 0
        self._unsupported = False
        self._window.reset()

    def _note(self, message: str) -> None:
        # Log each distinct problem once until a good sample clears it, so a
        # stopped child can't flood the journal every 2 s.
        if message != self._last_logged:
            self._last_logged = message
            try:
                self._log(message[:300])
            except Exception:
                pass


__all__ = [
    "FrameRateSampler",
    "FrameRateWindow",
    "SAMPLE_INTERVAL_SECONDS",
    "SETTLE_SECONDS",
    "STATS_TIMEOUT_SECONDS",
    "WINDOW_SECONDS",
]
