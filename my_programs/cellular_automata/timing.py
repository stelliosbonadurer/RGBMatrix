"""Per-generation timing for the Pi measurement (``--timing-out``), kept for M10.

Samples go into arrays preallocated at start; ``finish`` writes one JSON document
with the raw samples and a summary. The caller opens the output file before the
matrix drops root, so the open descriptor stays writable afterward.
"""

from __future__ import annotations

import json
from typing import Any, TextIO

import numpy as np

DEFAULT_CAPACITY = 100_000
DEFAULT_SETTLE_SECONDS = 2.0


class TimingRecorder:
    def __init__(
        self,
        stream: TextIO,
        capacity: int = DEFAULT_CAPACITY,
        settle_seconds: float = DEFAULT_SETTLE_SECONDS,
    ) -> None:
        self._stream = stream
        self._settle = settle_seconds
        self._stamp = np.zeros(capacity, dtype=np.float64)
        self._update = np.zeros(capacity, dtype=np.float64)
        self._draw = np.zeros(capacity, dtype=np.float64)
        self._swap = np.zeros(capacity, dtype=np.float64)
        self._live = np.zeros(capacity, dtype=np.int32)
        self._count = 0
        self._dropped = 0

    def __len__(self) -> int:
        return self._count

    def record(self, stamp: float, update: float, draw: float, swap: float, live: int) -> None:
        """One generation; times in seconds, ``stamp`` from ``time.perf_counter``."""
        index = self._count
        if index >= self._stamp.shape[0]:
            self._dropped += 1
            return
        self._stamp[index] = stamp
        self._update[index] = update
        self._draw[index] = draw
        self._swap[index] = swap
        self._live[index] = live
        self._count = index + 1

    def summary(self) -> dict[str, Any]:
        n = self._count
        update = self._update[:n]
        draw = self._draw[:n]
        swap = self._swap[:n]
        total = update + draw + swap
        result: dict[str, Any] = {"generations": n, "dropped": self._dropped}
        for name, values in (("update", update), ("draw", draw), ("swap", swap), ("total", total)):
            result[f"{name}_ms"] = _percentiles(values)
        live = self._live[:n]
        result["live_cells"] = {
            "min": int(live.min()) if n else 0,
            "max": int(live.max()) if n else 0,
        }
        stamps = self._stamp[:n]
        settled = stamps[stamps >= stamps[0] + self._settle] if n else stamps
        rate = None
        if settled.shape[0] >= 2 and settled[-1] > settled[0]:
            rate = (settled.shape[0] - 1) / float(settled[-1] - settled[0])
        result["settle_seconds"] = self._settle
        result["generations_per_second"] = rate
        return result

    def finish(self, meta: dict[str, Any]) -> dict[str, Any]:
        n = self._count
        summary = self.summary()
        document = {
            "meta": meta,
            "summary": summary,
            "samples": {
                "stamp": self._stamp[:n].tolist(),
                "update": self._update[:n].tolist(),
                "draw": self._draw[:n].tolist(),
                "swap": self._swap[:n].tolist(),
                "live": self._live[:n].tolist(),
            },
        }
        json.dump(document, self._stream)
        self._stream.write("\n")
        self._stream.flush()
        return summary


def _percentiles(values: np.ndarray) -> dict[str, float | None]:
    if values.shape[0] == 0:
        return {"p50": None, "p95": None, "max": None}
    p50, p95 = np.percentile(values, [50, 95])
    return {
        "p50": float(p50) * 1000.0,
        "p95": float(p95) * 1000.0,
        "max": float(values.max()) * 1000.0,
    }
