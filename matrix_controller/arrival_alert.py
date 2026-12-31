"""Show a joining device on the panel over whatever is running, then put that back.

One program owns the panel, so an alert is a short Network Watcher run in place of the
current program, which is then relaunched with the same options (Evolvi Music with the
layers it had, unsaved edits included). Any launch or stop made meanwhile wins: nothing
is put back over it. Runs on its own thread, never on the scan thread.
"""

from __future__ import annotations

import json
import threading
import time
from typing import Any, Callable

from .runtime_transport import MAX_LAUNCH_STRUCTURE_BYTES, RuntimeRunMismatch

WATCHER = "network_watcher"
# Shorter than the display's own defaults: this interrupts something.
ALERT_PARAMETERS = {"pulse_seconds": 5.0, "alert_hold_seconds": 10, "alert_for": "all"}
START_SECONDS = 20.0  # for the display to start and show the card
MAX_SECONDS = 120.0  # however many devices arrive
SETTLE_SECONDS = 3.0  # for the display to read an arrival published meanwhile
POLL_SECONDS = 0.5
STRUCTURE_KEYS = ("output_backend", "layers", "colors")  # exactly what an FFT launch accepts


class ArrivalAlert:
    def __init__(self, supervisor: Any, watch: Any, *, out: Callable[[str], None] = print,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._supervisor = supervisor
        self._watch = watch
        self._out = out
        self._clock = clock
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._pending: float | None = None  # wall time of the first arrival not yet handled
        self._thread = threading.Thread(target=self._run, name="arrival-alert", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        """Before the supervisor's own stop, so nothing is relaunched after it."""

        self._stop.set()
        self._wake.set()
        if self._thread.is_alive():
            self._thread.join(timeout=5.0)

    def arrived(self, at: float) -> None:
        with self._lock:
            if self._pending is None:
                self._pending = at
        self._wake.set()

    def _take(self) -> float | None:
        with self._lock:
            at, self._pending = self._pending, None
            self._wake.clear()
            return at

    def _run(self) -> None:
        while not self._stop.is_set():
            self._wake.wait()
            at = self._take()
            if at is None or self._stop.is_set():
                continue
            try:
                self.show(at)
            except Exception as exc:  # an alert must not end later alerts
                self._out(f"Arrival alert failed: {exc}")

    def show(self, at: float) -> None:
        before = self._supervisor.status()
        program = before["visualization_id"]
        if program == WATCHER or (before.get("parameters") or {}).get("scan_network"):
            return  # it shows arrivals itself
        options: dict[str, Any] = {}
        if program == "fft":
            structure = self._fft_structure(before["run_id"])
            if structure is None:
                self._out("Arrival alert skipped: the running FFT layers could not be read")
                return
            options["structure"] = structure

        def unchanged(status: dict) -> bool:
            return not self._stop.is_set() and all(
                status[key] == before[key] for key in ("run_id", "visualization_id", "state"))

        self._watch.show_arrivals_since(at)
        try:
            ours: int | None = None
            try:
                ours = self._supervisor.start(WATCHER, ALERT_PARAMETERS, only_if=unchanged).run_id
                self._wait(ours)
            except RuntimeRunMismatch:
                return  # someone changed the program first
            except (OSError, RuntimeError) as exc:
                self._out(f"Arrival alert could not start: {exc}")
                ours = self._supervisor.status()["run_id"]
            self._put_back(program, before, options, ours)
        finally:
            self._watch.show_arrivals_since(None)

    def _snapshot(self, run_id: Any) -> dict:
        reply = self._supervisor.runtime_snapshot(run_id=run_id)
        inner = reply.get("snapshot")  # programs may answer with an ok/snapshot envelope
        return inner if isinstance(inner, dict) else reply

    def _fft_structure(self, run_id: Any) -> dict | None:
        for _attempt in range(3):
            try:
                snapshot = self._snapshot(run_id)
                structure = {
                    key: snapshot["structure"][key] for key in STRUCTURE_KEYS
                    if key != "colors" or key in snapshot["structure"]
                }
                size = len(json.dumps(structure, separators=(",", ":"), allow_nan=False).encode())
                return structure if size <= MAX_LAUNCH_STRUCTURE_BYTES else None
            except (OSError, RuntimeError, ValueError, KeyError, TypeError, AttributeError):
                if self._stop.wait(1.0):  # still starting, perhaps
                    return None
        return None

    def _wait(self, run_id: int) -> None:
        started = self._clock()
        shown = False
        settle = 0.0
        while not self._stop.wait(POLL_SECONDS):
            now = self._clock()
            if now - started > (MAX_SECONDS if shown else START_SECONDS):
                return
            status = self._supervisor.status()
            if status["state"] != "running" or status["run_id"] != run_id:
                return
            if self._take() is not None:  # this display shows it too
                settle = now + SETTLE_SECONDS
            try:
                state = self._snapshot(run_id)["state"]
            except (OSError, RuntimeError, ValueError, KeyError, TypeError, AttributeError):
                continue
            if state.get("alert") or state.get("alerts_waiting"):
                shown = True
            elif shown and now >= settle:
                return

    def _put_back(self, program: str | None, before: dict, options: dict, run_id: int) -> None:
        def still_ours(status: dict) -> bool:
            # "failed" is this display crashing; "idle" is someone stopping it.
            return (not self._stop.is_set() and status["run_id"] == run_id
                    and status["state"] in ("running", "failed"))

        try:
            if program is None:
                self._supervisor.stop_run(WATCHER, run_id)
            else:
                self._supervisor.start(program, before["parameters"], only_if=still_ours, **options)
        except RuntimeRunMismatch:
            pass
