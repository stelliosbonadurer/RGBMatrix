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

M3 adds one JSON-lines record when each observed settings period ends (D-004,
D-005, D-014 to D-018). The sampler fetches the full structure exactly once when
the period is first observed; ordinary 2 s samples remain lightweight. Period
state is bounded to endpoint counters, extrema, and the one structure document.
"""

from __future__ import annotations

import json
import math
import os
import re
import subprocess
import threading
import time
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Optional, Protocol

from .boot_code import DEFAULT_STATE_DIRECTORY
from .runtime_transport import (
    RuntimeNotReady,
    RuntimeRemoteError,
    RuntimeTransportError,
)
from .state_files import write_bytes_atomically

SAMPLE_INTERVAL_SECONDS = 2.0
WINDOW_SECONDS = 10.0
SETTLE_SECONDS = 4.0
STATS_TIMEOUT_SECONDS = 0.5
SHORT_PERIOD_SECONDS = 30.0
LOG_CAP_BYTES = 1024 * 1024
DEFAULT_FRAME_RATE_LOG_FILE = DEFAULT_STATE_DIRECTORY / "fft-frame-rate.jsonl"
DEFAULT_FRAME_RATE_HISTORY_LIMIT = 50
MAX_FRAME_RATE_HISTORY_RECORDS = 100
_MAX_PUBLIC_HISTORY_NUMBER = 1_000_000_000_000

_COUNTER_FIELDS = ("swap_frames", "unique_content_frames", "published_content_frames")
_MATRIX_SUMMARY_FIELDS = (
    "led_rows",
    "led_cols",
    "led_chain",
    "led_parallel",
    "led_pwm_bits",
    "led_pwm_lsb_nanoseconds",
    "led_slowdown_gpio",
    "led_brightness",
    "led_scan_mode",
)
_PROJECTION_FIELDS = (
    "min_freq",
    "max_freq",
    "noise_floor_dbfs",
    "aggregation",
    "weight_points",
    "frequency_scale",
    "floor_points",
)
# A layer's own analysis: the setting its method uses besides itself.
_ANALYSIS_FIELDS = {
    "overlapping": "analysis_window",
    "separate": "analysis_window",
    "per_frequency": "window_cycles",
}
_TEMPERATURE_PATTERN = re.compile(r"temp=([-+]?[0-9]+(?:\.[0-9]+)?)")


class StatsSource(Protocol):
    """The supervisor surface the sampler uses."""

    def status(self) -> Mapping[str, Any]: ...

    def runtime_stats(
        self, *, run_id: int | str | None = None, timeout: float | None = None
    ) -> Any: ...

    def runtime_snapshot(
        self, *, run_id: int | str | None = None, timeout: float | None = None
    ) -> Any: ...


@dataclass(frozen=True)
class _Sample:
    at_ns: int
    swap: int
    unique: int
    published: int


@dataclass(frozen=True)
class _WindowUpdate:
    reset: bool
    measured: bool
    accepted_slowest_ns: Optional[int]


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


def _utc_timestamp(value: float) -> str:
    return (
        datetime.fromtimestamp(value, timezone.utc)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


def _bounded_error(exc: BaseException, limit: int = 300) -> str:
    message = f"{type(exc).__name__}: {exc}"
    return message if len(message) <= limit else f"{message[: limit - 3]}..."


def _json_copy(value: Any) -> Any:
    return json.loads(json.dumps(value, allow_nan=False, separators=(",", ":")))


def _structure_document(snapshot: Any, *, run_id: Any, revision: Any) -> dict[str, Any]:
    if not isinstance(snapshot, Mapping):
        raise ValueError("runtime snapshot is not an object")
    if str(snapshot.get("run_id")) != str(run_id):
        raise ValueError("runtime snapshot is for another run")
    if snapshot.get("revision") != revision:
        raise ValueError("runtime snapshot is for another revision")
    structure = snapshot.get("structure")
    if not isinstance(structure, Mapping):
        raise ValueError("runtime snapshot has no structure")
    backend = structure.get("output_backend")
    layers = structure.get("layers")
    if not isinstance(backend, str) or not isinstance(layers, list):
        raise ValueError("runtime snapshot structure is malformed")
    document = {"output_backend": backend, "layers": layers}
    if "colors" in structure:  # the display's shared colors
        document["colors"] = structure["colors"]
    document = _json_copy(document)
    if not isinstance(document, dict):  # pragma: no cover - json round trip guarantees it
        raise ValueError("runtime snapshot structure is malformed")
    return document


def _distinct_projection_count(structure: Optional[Mapping[str, Any]]) -> Optional[int]:
    if structure is None:
        return None
    layers = structure.get("layers")
    if not isinstance(layers, list):
        return None
    keys: set[str] = set()
    for layer in layers:
        if not isinstance(layer, Mapping):
            continue
        settings = layer.get("settings")
        if not isinstance(settings, Mapping):
            continue
        key = {
            "analyzer_id": layer.get("analyzer_id"),
            "settings": {name: settings.get(name) for name in _PROJECTION_FIELDS},
        }
        method = settings.get("analysis_method")
        if isinstance(method, str) and method in _ANALYSIS_FIELDS:
            key["analysis"] = [method, settings.get(_ANALYSIS_FIELDS[method])]
        keys.add(json.dumps(key, sort_keys=True, separators=(",", ":"), allow_nan=False))
    return len(keys)


def read_pi_environment(
    *,
    run: Callable[..., Any] = subprocess.run,
) -> dict[str, Any]:
    """Read Pi temperature and throttle flags; unavailable values stay null."""

    temperature_c: Optional[float] = None
    throttle_flags: Optional[int] = None
    try:
        result = run(
            ["vcgencmd", "measure_temp"],
            capture_output=True,
            text=True,
            timeout=0.5,
            check=False,
        )
        match = _TEMPERATURE_PATTERN.search(result.stdout) if result.returncode == 0 else None
        if match is not None:
            temperature_c = float(match.group(1))
    except (OSError, subprocess.SubprocessError, ValueError):
        pass
    try:
        result = run(
            ["vcgencmd", "get_throttled"],
            capture_output=True,
            text=True,
            timeout=0.5,
            check=False,
        )
        raw = result.stdout.strip().rpartition("=")[2] if result.returncode == 0 else ""
        if raw:
            throttle_flags = int(raw, 0)
    except (OSError, subprocess.SubprocessError, ValueError):
        pass
    return {"temperature_c": temperature_c, "throttle_flags": throttle_flags}


class FrameRateLog:
    """Append private JSON records and retain the newest complete ~1 MiB."""

    def __init__(
        self,
        path: str | os.PathLike[str],
        *,
        cap_bytes: int = LOG_CAP_BYTES,
    ) -> None:
        self.path = Path(path)
        self.cap_bytes = int(cap_bytes)
        if self.cap_bytes <= 0:
            raise ValueError("frame-rate log cap must be positive")

    def append(self, record: Mapping[str, Any]) -> None:
        encoded = (
            json.dumps(record, sort_keys=True, separators=(",", ":"), allow_nan=False)
            + "\n"
        ).encode("utf-8")
        if len(encoded) > self.cap_bytes:
            raise ValueError("frame-rate record exceeds the log cap")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            size = self.path.stat().st_size
        except FileNotFoundError:
            size = 0
        clean_tail = size == 0 or self._ends_with_newline()
        if clean_tail and size + len(encoded) <= self.cap_bytes:
            descriptor = os.open(
                self.path,
                os.O_WRONLY | os.O_CREAT | os.O_APPEND,
                0o600,
            )
            try:
                os.fchmod(descriptor, 0o600)
                view = memoryview(encoded)
                while view:
                    view = view[os.write(descriptor, view) :]
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
            return

        try:
            existing = self.path.read_bytes()
        except FileNotFoundError:
            existing = b""
        complete_end = existing.rfind(b"\n") + 1
        lines = existing[:complete_end].splitlines(keepends=True)
        total = len(encoded)
        kept: deque[bytes] = deque()
        for line in reversed(lines):
            if total + len(line) > self.cap_bytes:
                break
            kept.appendleft(line)
            total += len(line)
        write_bytes_atomically(self.path, b"".join(kept) + encoded)

    def _ends_with_newline(self) -> bool:
        try:
            with self.path.open("rb") as handle:
                handle.seek(-1, os.SEEK_END)
                return handle.read(1) == b"\n"
        except (FileNotFoundError, OSError):
            return False


class FrameRateHistoryError(RuntimeError):
    """The private period log could not be read."""


def _history_number(value: Any) -> int | float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("history number is invalid")
    try:
        number = float(value)
    except OverflowError as exc:
        raise ValueError("history number is invalid") from exc
    if not math.isfinite(number) or not 0 <= number <= _MAX_PUBLIC_HISTORY_NUMBER:
        raise ValueError("history number is invalid")
    return value


def _history_count(value: Any) -> int | None:
    if value is None:
        return None
    if not _plain_int(value) or not 0 <= value <= _MAX_PUBLIC_HISTORY_NUMBER:
        raise ValueError("history count is invalid")
    return value


def _history_text(value: Any, *, limit: int, nullable: bool = False) -> str | None:
    if value is None and nullable:
        return None
    if not isinstance(value, str) or not value or len(value) > limit:
        raise ValueError("history text is invalid")
    return value


def _public_period(record: Any) -> dict[str, Any]:
    """Construct the version-1 public projection without copying private fields."""

    if not isinstance(record, Mapping):
        raise ValueError("history record is not an object")
    if type(record.get("version")) is not int or record.get("version") != 1:
        raise ValueError("history record schema is unsupported")
    if record.get("kind") != "fft_frame_rate_period":
        raise ValueError("history record schema is unsupported")
    short = record.get("short")
    summary = record.get("summary")
    metrics = record.get("metrics")
    if type(short) is not bool or not isinstance(summary, Mapping) or not isinstance(
        metrics, Mapping
    ):
        raise ValueError("history record schema is invalid")
    matrix = summary.get("matrix_settings")
    if not isinstance(matrix, Mapping):
        raise ValueError("history matrix summary is invalid")

    source_commit = _history_text(
        summary.get("source_commit"), limit=64, nullable=True
    )
    if source_commit is not None and (
        len(source_commit) not in (40, 64)
        or any(character not in "0123456789abcdefABCDEF" for character in source_commit)
    ):
        raise ValueError("history source commit is invalid")

    duration = _history_number(record.get("observed_duration_seconds"))
    if duration is None:
        raise ValueError("history duration is invalid")
    return {
        "observed_started_at": _history_text(
            record.get("observed_started_at"), limit=64
        ),
        "observed_ended_at": _history_text(record.get("observed_ended_at"), limit=64),
        "observed_duration_seconds": duration,
        "short": short,
        "configuration": {
            "output_backend": _history_text(
                summary.get("output_backend"), limit=64, nullable=True
            ),
            "audio_source": _history_text(
                summary.get("audio_source"), limit=64, nullable=True
            ),
            "visible_layer_count": _history_count(
                summary.get("visible_layer_count")
            ),
            "distinct_projection_count": _history_count(
                summary.get("distinct_projection_count")
            ),
            "matrix_settings": {
                name: _history_count(matrix.get(name)) for name in _MATRIX_SUMMARY_FIELDS
            },
            "source_commit": source_commit,
        },
        "metrics": {
            name: _history_number(metrics.get(name))
            for name in (
                "measured_seconds",
                "mean_swap_fps",
                "mean_unique_content_fps",
                "mean_published_content_fps",
                "rolling_swap_fps_min",
                "rolling_swap_fps_max",
                "slowest_frame_ms",
            )
        },
    }


class FrameRateHistory:
    """Read a bounded tail of the private log into a curated public response."""

    def __init__(
        self,
        path: str | os.PathLike[str],
        *,
        cap_bytes: int = LOG_CAP_BYTES,
    ) -> None:
        self.path = Path(path)
        self.cap_bytes = int(cap_bytes)
        if self.cap_bytes <= 0:
            raise ValueError("frame-rate history cap must be positive")

    def read(self, limit: int = DEFAULT_FRAME_RATE_HISTORY_LIMIT) -> dict[str, Any]:
        if not _plain_int(limit) or not 1 <= limit <= MAX_FRAME_RATE_HISTORY_RECORDS:
            raise ValueError("frame-rate history limit is out of range")
        try:
            with self.path.open("rb") as handle:
                size = os.fstat(handle.fileno()).st_size
                start = max(0, size - self.cap_bytes)
                handle.seek(start)
                encoded = handle.read(self.cap_bytes)
        except FileNotFoundError:
            return {"version": 1, "periods": [], "ignored_records": 0}
        except OSError as exc:
            raise FrameRateHistoryError("frame-rate history is unavailable") from exc

        ignored = 0
        if start:
            boundary = encoded.find(b"\n")
            if boundary < 0:
                return {"version": 1, "periods": [], "ignored_records": 1}
            encoded = encoded[boundary + 1 :]
            ignored += 1

        lines = encoded.split(b"\n")
        if lines and lines[-1]:
            ignored += 1
        complete_lines = lines[:-1]
        periods: deque[dict[str, Any]] = deque(maxlen=limit)
        for line in complete_lines:
            if not line:
                ignored += 1
                continue
            try:
                private = json.loads(line)
                periods.append(_public_period(private))
            except (
                UnicodeDecodeError,
                json.JSONDecodeError,
                ValueError,
                TypeError,
                OverflowError,
                RecursionError,
            ):
                ignored += 1
        return {
            "version": 1,
            "periods": list(reversed(periods)),
            "ignored_records": ignored,
        }


@dataclass
class _Period:
    run_id: Any
    revision: Any
    parameters: dict[str, Any]
    matrix_settings: dict[str, Any]
    source_commit: Optional[str]
    first: _Sample
    last: _Sample
    first_wall: float
    last_wall: float
    start_environment: Optional[dict[str, Any]] = None
    structure: Optional[dict[str, Any]] = None
    snapshot_error: Optional[str] = None
    measured_first: Optional[_Sample] = None
    measured_last: Optional[_Sample] = None
    rolling_min: Optional[float] = None
    rolling_max: Optional[float] = None
    slowest_ns: Optional[int] = None

    def observe(
        self,
        sample: _Sample,
        *,
        wall_time: float,
        measured: bool,
        rolling_swap_fps: Optional[float],
        accepted_slowest_ns: Optional[int],
        reset: bool,
    ) -> None:
        if reset:
            # The child clock/counters moved backwards without a new run identity.
            # Keep the one settings snapshot, but start a fresh uncontaminated span.
            self.first = sample
            self.first_wall = wall_time
            self.measured_first = None
            self.measured_last = None
            self.rolling_min = None
            self.rolling_max = None
            self.slowest_ns = None
        self.last = sample
        self.last_wall = wall_time
        if measured:
            if self.measured_first is None:
                self.measured_first = sample
            self.measured_last = sample
        if rolling_swap_fps is not None:
            self.rolling_min = (
                rolling_swap_fps
                if self.rolling_min is None
                else min(self.rolling_min, rolling_swap_fps)
            )
            self.rolling_max = (
                rolling_swap_fps
                if self.rolling_max is None
                else max(self.rolling_max, rolling_swap_fps)
            )
        if accepted_slowest_ns is not None:
            self.slowest_ns = (
                accepted_slowest_ns
                if self.slowest_ns is None
                else max(self.slowest_ns, accepted_slowest_ns)
            )

    def record(self, end_environment: Mapping[str, Any]) -> dict[str, Any]:
        observed_ns = max(0, self.last.at_ns - self.first.at_ns)
        measured_ns: Optional[int] = None
        means = {name: None for name in _COUNTER_FIELDS}
        if self.measured_first is not None and self.measured_last is not None:
            measured_ns = self.measured_last.at_ns - self.measured_first.at_ns
            if measured_ns > 0:
                means = {
                    "swap_frames": round(
                        _rate(self.measured_last.swap - self.measured_first.swap, measured_ns),
                        2,
                    ),
                    "unique_content_frames": round(
                        _rate(
                            self.measured_last.unique - self.measured_first.unique,
                            measured_ns,
                        ),
                        2,
                    ),
                    "published_content_frames": round(
                        _rate(
                            self.measured_last.published - self.measured_first.published,
                            measured_ns,
                        ),
                        2,
                    ),
                }
        structure = self.structure
        layers = structure.get("layers") if isinstance(structure, Mapping) else None
        visible_layers = (
            sum(
                1
                for layer in layers
                if isinstance(layer, Mapping) and layer.get("visible") is True
            )
            if isinstance(layers, list)
            else None
        )
        return {
            "version": 1,
            "kind": "fft_frame_rate_period",
            "run_id": self.run_id,
            "revision": self.revision,
            "observed_started_at": _utc_timestamp(self.first_wall),
            "observed_ended_at": _utc_timestamp(self.last_wall),
            "observed_duration_seconds": round(observed_ns / 1e9, 3),
            "short": observed_ns < int(SHORT_PERIOD_SECONDS * 1e9),
            "settings": {
                "parameters": _json_copy(self.parameters),
                "structure": _json_copy(structure) if structure is not None else None,
            },
            "summary": {
                "visible_layer_count": visible_layers,
                "distinct_projection_count": _distinct_projection_count(structure),
                "output_backend": (
                    structure.get("output_backend")
                    if isinstance(structure, Mapping)
                    else None
                ),
                "audio_source": self.parameters.get("audio_source"),
                "matrix_settings": {
                    name: self.matrix_settings.get(name) for name in _MATRIX_SUMMARY_FIELDS
                },
                "source_commit": self.source_commit,
            },
            "metrics": {
                "measured_seconds": (
                    round(measured_ns / 1e9, 3)
                    if measured_ns is not None and measured_ns > 0
                    else None
                ),
                "mean_swap_fps": means["swap_frames"],
                "mean_unique_content_fps": means["unique_content_frames"],
                "mean_published_content_fps": means["published_content_frames"],
                "rolling_swap_fps_min": self.rolling_min,
                "rolling_swap_fps_max": self.rolling_max,
                "slowest_frame_ms": (
                    round(self.slowest_ns / 1e6, 2)
                    if self.slowest_ns is not None
                    else None
                ),
            },
            "environment": {
                "start": _json_copy(self.start_environment),
                "end": _json_copy(dict(end_environment)),
            },
            "snapshot_error": self.snapshot_error,
        }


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
    ) -> _WindowUpdate:
        """Account for one ``stats`` reply.

        ``requests_before`` is the number of ``stats`` requests this run sent
        before this one that may have reached the child. Raises ``ValueError`` for
        a malformed reply, which leaves the window unchanged.
        """

        return self.add_parsed(
            _parse(reply),
            run_id=run_id,
            requests_before=requests_before,
            received_at=received_at,
        )

    def add_parsed(
        self,
        parsed: tuple[_Sample, Any, Optional[int], Optional[int]],
        *,
        run_id: Any,
        requests_before: int,
        received_at: float,
    ) -> _WindowUpdate:
        """Add one already-validated reply and describe its period contribution."""

        sample, revision, window, slowest = parsed
        key = (run_id, revision)
        last = self._last
        moved_back = last is not None and (
            sample.at_ns <= last.at_ns
            or sample.swap < last.swap
            or sample.unique < last.unique
            or sample.published < last.published
        )
        reset = key != self._key or moved_back
        if key != self._key or moved_back:
            # A new settings period (or counters that can't be differenced).
            self.reset()
            self._key = key
            self._settle_end_ns = sample.at_ns + self._settle_ns
        self._last = sample
        self._received_at = received_at

        if sample.at_ns >= self._settle_end_ns and self._first_window is None:
            self._first_window = requests_before + 1

        accepted_slowest: Optional[int] = None
        if window is not None and (self._last_window is None or window > self._last_window):
            self._last_window = window
            if (
                slowest is not None
                and self._first_window is not None
                and window >= self._first_window
            ):
                self._slowest.append((sample.at_ns, slowest))
                accepted_slowest = slowest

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
        return _WindowUpdate(
            reset=reset,
            measured=sample.at_ns >= self._settle_end_ns,
            accepted_slowest_ns=accepted_slowest,
        )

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
        wall_clock: Callable[[], float] = time.time,
        log: Callable[[str], None] = print,
        log_path: str | os.PathLike[str] | None = None,
        log_cap_bytes: int = LOG_CAP_BYTES,
        source_commit: Optional[str] = None,
        environment_probe: Callable[[], Mapping[str, Any]] = read_pi_environment,
        period_sink: Optional[Callable[[Mapping[str, Any]], None]] = None,
    ) -> None:
        self._supervisor = supervisor
        self._interval = interval
        self._timeout = timeout
        self._clock = clock
        self._wall_clock = wall_clock
        self._log = log
        self._source_commit = source_commit
        self._environment_probe = environment_probe
        if period_sink is not None and log_path is not None:
            raise ValueError("pass period_sink or log_path, not both")
        self._period_sink = period_sink
        if self._period_sink is None and log_path is not None:
            self._period_sink = FrameRateLog(
                log_path,
                cap_bytes=log_cap_bytes,
            ).append
        # Guards the fields below; never held across a supervisor call.
        self._lock = threading.Lock()
        self._window = FrameRateWindow(
            window_seconds=window_seconds, settle_seconds=settle_seconds
        )
        self._period: Optional[_Period] = None
        self._run_id: Any = None
        self._requests = 0
        self._unsupported = False
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._last_logged: Optional[str] = None
        self._last_period_write_error: Optional[str] = None

    def sample_once(self) -> None:
        """Take one sample. Called by the thread every interval; tests call it."""

        status = self._supervisor.status()
        runtime = status.get("runtime_control")
        available = isinstance(runtime, Mapping) and runtime.get("available") is True
        run_id = status.get("run_id")
        finished: Optional[_Period] = None
        should_sample = status.get("state") == "running" and available
        with self._lock:
            if not should_sample:
                finished = self._take_period_locked()
                self._forget_locked(None)
            elif run_id != self._run_id:
                finished = self._take_period_locked()
                self._forget_locked(run_id)
            unsupported = self._unsupported
            requests_before = self._requests

        if finished is not None:
            self._finish_period(finished)
        if not should_sample or unsupported:
            return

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
        wall_time = self._wall_clock()
        try:
            parsed = _parse(reply)
        except ValueError as exc:
            with self._lock:
                if run_id == self._run_id:
                    self._requests += 1
            self._note(f"frame-rate stats reply ignored: {exc}")
            return

        sample, revision, _slowest_window, _slowest = parsed
        previous: Optional[_Period] = None
        period: Optional[_Period] = None
        foreign_reply = False
        new_period = False
        with self._lock:
            if run_id != self._run_id:
                return
            self._requests += 1
            if not isinstance(reply, Mapping) or str(reply.get("run_id")) != str(run_id):
                foreign_reply = True
            else:
                if self._period_sink is not None:
                    if self._period is None or (
                        self._period.run_id,
                        self._period.revision,
                    ) != (run_id, revision):
                        previous = self._take_period_locked()
                        new_period = True
                        parameters = status.get("parameters")
                        matrix_settings = status.get("matrix_settings")
                        self._period = _Period(
                            run_id=run_id,
                            revision=revision,
                            parameters=(
                                dict(parameters)
                                if isinstance(parameters, Mapping)
                                else {}
                            ),
                            matrix_settings=(
                                dict(matrix_settings)
                                if isinstance(matrix_settings, Mapping)
                                else {}
                            ),
                            source_commit=self._source_commit,
                            first=sample,
                            last=sample,
                            first_wall=wall_time,
                            last_wall=wall_time,
                        )
                    period = self._period
                update = self._window.add_parsed(
                    parsed,
                    run_id=run_id,
                    requests_before=requests_before,
                    received_at=received_at,
                )
                public = self._window.public(received_at)
                rolling_swap_fps = (
                    public.get("swap_fps")
                    if public is not None and public.get("state") == "live"
                    else None
                )
                if period is not None:
                    period.observe(
                        sample,
                        wall_time=wall_time,
                        measured=update.measured,
                        rolling_swap_fps=rolling_swap_fps,
                        accepted_slowest_ns=update.accepted_slowest_ns,
                        reset=update.reset and previous is None,
                    )

        if foreign_reply:
            self._note("frame-rate stats reply is for another run")
            return
        self._last_logged = None

        if new_period and period is not None:
            structure: Optional[dict[str, Any]] = None
            snapshot_error: Optional[str] = None
            try:
                snapshot = self._supervisor.runtime_snapshot(
                    run_id=run_id,
                    timeout=self._timeout,
                )
                structure = _structure_document(
                    snapshot,
                    run_id=run_id,
                    revision=revision,
                )
            except Exception as exc:
                snapshot_error = _bounded_error(exc)
                self._note(f"frame-rate snapshot failed: {snapshot_error}")
            environment = self._probe_environment()
            with self._lock:
                if self._period is period:
                    period.structure = structure
                    period.snapshot_error = snapshot_error
                    period.start_environment = environment
            if previous is not None:
                self._write_period(previous, environment)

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
        with self._lock:
            finished = self._take_period_locked()
            self._forget_locked(None)
        if finished is not None:
            self._finish_period(finished)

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

    def _take_period_locked(self) -> Optional[_Period]:
        period = self._period
        self._period = None
        return period

    def _probe_environment(self) -> dict[str, Any]:
        try:
            result = self._environment_probe()
            if not isinstance(result, Mapping):
                raise ValueError("environment probe returned a non-object")
            return {
                "temperature_c": result.get("temperature_c"),
                "throttle_flags": result.get("throttle_flags"),
            }
        except Exception as exc:
            self._note(f"frame-rate environment probe failed: {_bounded_error(exc)}")
            return {"temperature_c": None, "throttle_flags": None}

    def _finish_period(self, period: _Period) -> None:
        self._write_period(period, self._probe_environment())

    def _write_period(
        self,
        period: _Period,
        end_environment: Mapping[str, Any],
    ) -> None:
        sink = self._period_sink
        if sink is None:
            return
        if period.start_environment is None:
            period.start_environment = {
                "temperature_c": None,
                "throttle_flags": None,
            }
            if period.snapshot_error is None:
                period.snapshot_error = "period ended before settings capture completed"
        try:
            sink(period.record(end_environment))
        except Exception as exc:
            message = f"frame-rate log write failed: {_bounded_error(exc)}"
            with self._lock:
                should_log = message != self._last_period_write_error
                self._last_period_write_error = message
            if should_log:
                self._note(message)
        else:
            with self._lock:
                self._last_period_write_error = None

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
    "DEFAULT_FRAME_RATE_LOG_FILE",
    "FrameRateLog",
    "FrameRateSampler",
    "FrameRateWindow",
    "LOG_CAP_BYTES",
    "SAMPLE_INTERVAL_SECONDS",
    "SETTLE_SECONDS",
    "SHORT_PERIOD_SECONDS",
    "STATS_TIMEOUT_SECONDS",
    "WINDOW_SECONDS",
    "read_pi_environment",
]
