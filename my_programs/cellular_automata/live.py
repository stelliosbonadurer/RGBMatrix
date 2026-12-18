"""Live controls for a managed run: pause, play, and step (cellular-automata M3).

The supervisor relays the page's actions over the per-run control transport. The
listener thread hands every operation, snapshots included, to a
``FrameBoundaryRuntimeBridge``; the render loop applies them between generations
through :meth:`LiveControl.apply`, so only that loop ever touches the engine.

Protocol (D-018 to D-020): ``snapshot``, and ``command`` carrying an ``action`` of
``pause``, ``play``, ``step_forward``, or ``step_back``. Each action replies with
the snapshot. Steps are refused while playing. ``expected_revision`` is not
enforced for these, because the generation moves up to 30 times a second while
playing; the supervisor's run id guards against a stale run. ``stats`` is refused,
so the FFT frame-rate sampler stops asking this run.

Frame editing (M4, D-022, D-023): ``get_frame`` adds the current board to the
reply as ``frame`` (``frame_codec``); ``set_frame`` with ``args.rows`` makes an
edited board the present. Both are refused while playing (D-008: no live board on
the page). ``set_frame`` alone enforces ``expected_revision`` (the revision of the
frame the page edited; revisions move only on actions), so an edit of a board
another device has since stepped is refused rather than applied over it. Any other
action adds the frame too when ``args.frame`` is true and the run is paused
afterward, so a step needs one request; a board too large to encode is then left
out rather than failing an action that already happened.

Colors (M5, D-028): ``set_palette`` with ``args.palette``, ``args.age_mode``, and
for ``custom`` optionally ``args.colors`` (the five roles) changes colors at once,
playing or paused, without moving the revision (the board is unchanged, so an
edit in progress can still be sent). The snapshot reports ``palette`` and
``age_mode``.

Automata (M6, D-035): the snapshot also reports the run's ``automaton`` and its
number of ``states``, so the page edits a paused frame with the run's states.

Langton's Ant (M8, D-042): its frames add ``ants`` (``frame_codec``), and
``set_frame`` takes ``args.ants`` with the rows (omitted keeps the current ants).

The 1-D elementary rules (M9, D-049): ``set_frame`` may change only the newest
(bottom) row; a frame whose older rows differ is refused.
"""

from __future__ import annotations

import threading
from typing import Any, Callable, Protocol

import numpy as np

from matrix_controller.runtime_transport import RuntimeControlError

from .frame_codec import can_encode, decode_ants, decode_frame, encode_ants, encode_frame
from .rule_notation import LANGTONS_ANT

PROTOCOL_VERSION = 1
VISUALIZATION_ID = "cellular_automata"
ACTIONS = ("pause", "play", "step_forward", "step_back", "get_frame", "set_frame", "set_palette")
_PAUSED_ONLY = frozenset({"step_forward", "step_back", "get_frame", "set_frame"})
LISTENER_RETRY_SECONDS = 0.25


class LiveRunner(Protocol):
    """What :class:`LiveControl` needs from ``main.Runner``."""

    held: bool
    reason: str | None
    # A random start's current seed and its restarts after loops (cycles.py).
    seed: int | None
    restarts: int

    @property
    def generation(self) -> int: ...

    @property
    def steps_back(self) -> int: ...

    @property
    def edited(self) -> bool: ...

    @property
    def board(self) -> np.ndarray: ...

    @property
    def rule_notation(self) -> str: ...

    @property
    def ants(self) -> list[tuple[int, int, int]]: ...

    states: int
    automaton: str
    palette: str
    age_mode: bool

    def edit(self, board: np.ndarray, ants: list[tuple[int, int, int]] | None = None) -> None: ...

    def set_palette(self, name: str, age_mode: bool, custom: Any = None) -> None: ...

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
                "edited": runner.edited,
                "rule": runner.rule_notation,
                "palette": runner.palette,
                "age_mode": runner.age_mode,
                "automaton": runner.automaton,
                "states": runner.states,
                "seed": runner.seed,
                "restarts": runner.restarts,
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
        args = command.get("args")
        if not isinstance(args, dict):
            args = {}
        runner = self.runner
        if action in _PAUSED_ONLY and not runner.held:
            verb = "stepping" if action.startswith("step") else "editing"
            raise RuntimeControlError("invalid_value", f"pause before {verb}", path=action)
        if action == "get_frame":
            return self._with_frame(self.snapshot())
        if action == "pause":
            runner.pause()
        elif action == "play":
            runner.play()
        elif action == "step_forward":
            runner.step_forward()
        elif action == "set_palette":
            name = args.get("palette")
            age_mode = args.get("age_mode")
            colors = args.get("colors")
            if not isinstance(name, str) or type(age_mode) is not bool:
                raise RuntimeControlError(
                    "invalid_value", "palette must be a name and age_mode a boolean", path="palette"
                )
            if colors is not None and name != "custom":
                raise RuntimeControlError("invalid_value", "colors go with the custom palette", path="colors")
            try:
                runner.set_palette(name, age_mode, colors)
            except ValueError as exc:
                raise RuntimeControlError("invalid_value", str(exc), path="palette") from None
            # The board is unchanged, so a frame being edited stays current.
            return self.snapshot()
        elif action == "step_back":
            if not runner.step_back():
                raise RuntimeControlError(
                    "invalid_value", "no older generation is kept", path=action
                )
        else:
            expected = command.get("expected_revision")
            if type(expected) is int and expected != self.revision:
                raise RuntimeControlError(
                    "revision_conflict",
                    "the run changed on another device; load its board again",
                    path=action,
                )
            height, width = runner.board.shape
            try:
                board = decode_frame(args, height, width, runner.states)
            except ValueError as exc:
                raise RuntimeControlError("invalid_value", str(exc), path="rows") from None
            ants = None
            if "ants" in args:
                if runner.automaton != LANGTONS_ANT:
                    raise RuntimeControlError("invalid_value", "only Langton's Ant has ants", path="ants")
                try:
                    ants = decode_ants(args["ants"], height, width)
                except ValueError as exc:
                    raise RuntimeControlError("invalid_value", str(exc), path="ants") from None
            try:
                runner.edit(board, ants)
            except ValueError as exc:
                raise RuntimeControlError("invalid_value", str(exc), path="rows") from None
        self.revision += 1
        reply = self.snapshot()
        if runner.held and action == "set_frame":
            return self._with_frame(reply)
        if runner.held and args.get("frame") is True:
            height, width = runner.board.shape
            if can_encode(height, width):
                return self._with_frame(reply)
        return reply

    def _with_frame(self, reply: dict[str, Any]) -> dict[str, Any]:
        try:
            reply["frame"] = encode_frame(self.runner.board)
        except ValueError as exc:
            raise RuntimeControlError("invalid_value", str(exc), path="frame") from None
        if self.runner.automaton == LANGTONS_ANT:
            reply["frame"]["ants"] = encode_ants(self.runner.ants)
        return reply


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
