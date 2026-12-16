"""Live controls for a managed run: pause, play, and step (cellular-automata M3).

The supervisor relays the page's actions over the per-run control transport. The
listener thread hands every operation, snapshots included, to a
``FrameBoundaryRuntimeBridge``; the render loop applies them between generations
through :meth:`LiveControl.apply`, so only that loop ever touches the engine.

Protocol (D-018 to D-020): ``snapshot``, and ``command`` carrying an ``action`` of
``pause``, ``play``, ``step_forward``, or ``step_back``. Each action replies with
the snapshot. Steps are refused while playing. ``expected_revision`` is not
enforced, because the generation moves up to 30 times a second while playing; the
supervisor's run id guards against a stale run. ``stats`` is refused, so the FFT
frame-rate sampler stops asking this run.
"""

from __future__ import annotations

import threading
from typing import Any, Callable, Protocol

from matrix_controller.runtime_transport import RuntimeControlError

PROTOCOL_VERSION = 1
VISUALIZATION_ID = "cellular_automata"
ACTIONS = ("pause", "play", "step_forward", "step_back")
LISTENER_RETRY_SECONDS = 0.25


class LiveRunner(Protocol):
    """What :class:`LiveControl` needs from ``main.Runner``."""

    held: bool
    reason: str | None

    @property
    def generation(self) -> int: ...

    @property
    def steps_back(self) -> int: ...

    def pause(self) -> None: ...

    def play(self) -> None: ...

    def step_forward(self) -> None: ...

    def step_back(self) -> bool: ...


class LiveControl:
    """Applies runtime operations to a runner; call only from the render loop."""

    def __init__(self, runner: LiveRunner, *, run_id: str) -> None:
        self.runner = runner
        self.run_id = str(run_id)
        self.revision = 0

    def snapshot(self) -> dict[str, Any]:
        runner = self.runner
        return {
            "protocol_version": PROTOCOL_VERSION,
            "run_id": self.run_id,
            "visualization_id": VISUALIZATION_ID,
            "revision": self.revision,
            "connected": True,
            "state": {
                "generation": runner.generation,
                "paused": runner.held,
                "reason": runner.reason,
                "steps_back": runner.steps_back,
            },
        }

    def apply(self, operation: str, payload: Any) -> dict[str, Any]:
        if operation == "snapshot":
            return self.snapshot()
        if operation != "command":
            raise RuntimeControlError("invalid_operation", "runtime operation is unsupported")
        command = payload.get("command") if isinstance(payload, dict) else None
        if not isinstance(command, dict):
            raise RuntimeControlError("invalid_command", "runtime command must be an object")
        if command.get("operation") != "action":
            raise RuntimeControlError(
                "invalid_operation", "runtime command operation is unsupported"
            )
        action = command.get("action")
        if action not in ACTIONS:
            raise RuntimeControlError(
                "invalid_path",
                "action is not supported",
                path=action if isinstance(action, str) else None,
            )
        runner = self.runner
        if action == "pause":
            runner.pause()
        elif action == "play":
            runner.play()
        else:
            if not runner.held:
                raise RuntimeControlError("invalid_value", "pause before stepping", path=action)
            if action == "step_forward":
                runner.step_forward()
            elif not runner.step_back():
                raise RuntimeControlError(
                    "invalid_value", "no older generation is kept", path=action
                )
        self.revision += 1
        return self.snapshot()


def start_listener(
    serve: Callable[..., None],
    handler: Callable[[str, Any], Any],
    stop_event: threading.Event,
    log: Callable[[str], None] = print,
) -> threading.Thread:
    """Serve the control connection on a daemon thread, reconnecting until stopped.

    ``serve`` is ``RuntimeControlClient.serve``. A failure there never reaches the
    render loop; the panel keeps running without phone control.
    """

    def run() -> None:
        while not stop_event.is_set():
            try:
                serve(handler, stop_event=stop_event)
            except Exception as exc:  # the optional phone channel must not stop the run
                if not stop_event.is_set():
                    log(f"Runtime control disconnected: {exc}")
            stop_event.wait(LISTENER_RETRY_SECONDS)

    thread = threading.Thread(target=run, name="ca-runtime-control", daemon=True)
    thread.start()
    return thread
