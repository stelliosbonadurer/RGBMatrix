"""Exclusive subprocess ownership for RGB matrix visualizations."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable, Mapping, Protocol

from .registry import Registry
from .runtime_transport import (
    LAUNCH_STRUCTURE_ENVIRONMENT,
    MAX_LAUNCH_STRUCTURE_BYTES,
    PROGRAM_CONFIG_ENVIRONMENT,
    SONG_RECOGNITION_ENVIRONMENT,
    RuntimeControlServer,
    RuntimeNotReady,
    RuntimeRunMismatch,
    RuntimeUnavailable,
)
from .schema import ValidationError


class ManagedProcess(Protocol):
    """Small Popen surface used by the supervisor and injected test doubles."""

    pid: int

    def poll(self) -> int | None: ...

    def wait(self, timeout: float | None = None) -> int: ...


ProcessFactory = Callable[..., ManagedProcess]
GroupSignaler = Callable[[int, int], None]
ProcessGroupLookup = Callable[[int], int]
Clock = Callable[[], float]
# The runtime operation only the frame-rate sampler may send (fft-live-fps D-010).
STATS_OPERATION = "stats"
# One layer's live level window for the FFT page's meter (fft-frequency-projection
# D-016). Each read starts a new window in the child.
LEVELS_OPERATION = "levels"
LEVELS_TIMEOUT_SECONDS = 0.5
# The room's level and every layer's, in one reading (ADR-0030).
NOISE_OPERATION = "noise"
# The saved Song recognition switch, given to a running FFT (ADR-0011).
SONG_RECOGNITION_OPERATION = "song_recognition"
# Steers a running FFT's color map, or only reads where its points are (ADR-0016).
COLORS_OPERATION = "colors"
# A whole FFT structure can compile up to 16 distinct projection plans before
# the child replies. Calibrate noise floor commonly makes those projections distinct by
# giving every layer its own floor curve, so it needs more than the generic 1 s
# runtime budget on the Pi. Keep the exception semantic and bounded; other runtime
# actions still use the normal fast-failure timeout.
STRUCTURE_SET_ACTION = "structure.set"
STRUCTURE_SET_TIMEOUT_SECONDS = 5.0
# ``{file name: (revision, document)}`` for one program's launch; document None
# means the tracked default (web-control-refactor D-043, D-047).
ProgramFilesProvider = Callable[[str], Mapping[str, tuple[Any, Any]]]


@dataclass(frozen=True)
class LaunchResult:
    """Normalized values and argv for a successfully launched child."""

    visualization_id: str
    parameters: dict[str, Any]
    argv: tuple[str, ...]
    pid: int
    run_id: int


class VisualizationSupervisor:
    """Serialize lifecycle operations and guarantee one matrix owner at a time.

    The class contains no HTTP or hardware imports. This separation makes process
    policy testable with fake children and ensures request parsing can never bypass
    the registry's allowlist. ``RLock`` is used because ``start`` performs a complete
    stop while holding the same ownership lock; no second request can start another
    child in the gap between those operations.
    """

    VALID_STATES = {"idle", "starting", "running", "stopping", "failed"}

    def __init__(
        self,
        registry: Registry,
        *,
        python_executable: str = sys.executable,
        command_prefix: tuple[str, ...] = (),
        stop_timeout: float = 5.0,
        process_factory: ProcessFactory = subprocess.Popen,
        group_signaler: GroupSignaler = os.killpg,
        process_group_lookup: ProcessGroupLookup = os.getpgid,
        clock: Clock = time.time,
        runtime_dir: str | os.PathLike[str] | None = None,
        runtime_request_timeout: float = 1.0,
        matrix_settings: Callable[[], Mapping[str, Any]] | None = None,
        program_files: ProgramFilesProvider | None = None,
        song_recognition: Callable[[], bool] | None = None,
    ):
        """``matrix_settings`` returns the shared panel values for each launch
        (web-control-refactor D-035); without it, launches use the code defaults.
        ``program_files`` returns a program's saved config overrides for each
        launch (D-043); without it, every program reads its tracked file.
        ``song_recognition`` returns the saved switch for each launch (ADR-0011);
        without it, the switch is off.
        """

        self.registry = registry
        self.python_executable = python_executable
        self.command_prefix = tuple(command_prefix)
        self.stop_timeout = stop_timeout
        self._process_factory = process_factory
        self._group_signaler = group_signaler
        self._process_group_lookup = process_group_lookup
        self._clock = clock
        self._runtime_dir = runtime_dir
        self._runtime_request_timeout = runtime_request_timeout
        self._matrix_settings = matrix_settings
        self._program_files = program_files
        self._song_recognition = song_recognition
        self._lock = threading.RLock()

        self._state = "idle"
        self._process: ManagedProcess | None = None
        self._visualization_id: str | None = None
        self._parameters: dict[str, Any] = {}
        self._matrix_values: dict[str, Any] = {}
        # The revision of each program file this run started with (0: the tracked
        # default; None: a saved file that couldn't be used).
        self._program_file_revisions: dict[str, int | None] = {}
        # The program most recently launched, kept after it stops or fails so a
        # page can tell whose failure ``last_error`` describes.
        self._last_visualization_id: str | None = None
        self._argv: tuple[str, ...] = ()
        self._started_at: float | None = None
        self._last_exit_code: int | None = None
        self._last_error: str | None = None
        self._run_id = 0
        self._runtime_control: RuntimeControlServer | None = None

    def list_visualizations(self) -> list[dict[str, Any]]:
        return [item.as_public_dict() for item in self.registry.list()]

    def start(
        self,
        visualization_id: str,
        parameters: Mapping[str, Any] | None = None,
        *,
        structure: Mapping[str, Any] | None = None,
        only_if: Callable[[dict[str, Any]], bool] | None = None,
    ) -> LaunchResult:
        """Stop the current child, validate the new request, and launch it.

        Validation occurs before stopping the active visualization. A malformed
        switch request therefore cannot blank a working display. Once validation
        succeeds, teardown and launch remain inside one lock-protected transaction.

        ``structure`` is an optional initial layer structure for a visualization
        with live control (web-control-refactor D-016). Only its size and JSON
        shape are checked here; the child validates its contents and reports a
        rejection in its runtime snapshot.

        ``only_if`` sees the status under the launch's lock; when it returns false
        nothing changes and RuntimeRunMismatch is raised.
        """

        spec = self.registry.get(visualization_id)
        normalized = spec.validate_parameters(parameters)
        encoded_structure: str | None = None
        if structure is not None:
            if not spec.accepts_launch_structure:
                raise ValidationError(
                    f"{visualization_id} does not accept a launch structure"
                )
            if not isinstance(structure, Mapping):
                raise ValidationError("structure must be a JSON object")
            try:
                encoded_structure = json.dumps(
                    structure, separators=(",", ":"), allow_nan=False
                )
            except (TypeError, ValueError) as exc:
                raise ValidationError("structure must be plain JSON") from exc
            if len(encoded_structure.encode("utf-8")) > MAX_LAUNCH_STRUCTURE_BYTES:
                raise ValidationError(
                    f"structure must be at most {MAX_LAUNCH_STRUCTURE_BYTES} bytes"
                )
        matrix_values = spec.validate_matrix_values(
            self._matrix_settings() if self._matrix_settings is not None else None
        )
        argv = spec.build_argv(
            self.python_executable,
            normalized,
            command_prefix=self.command_prefix,
            matrix_values=matrix_values,
        )
        program_file_revisions, encoded_program_config = self._launch_program_files(spec)

        if not spec.script_path.is_file():
            raise ValidationError(
                f"visualization program is not installed: {spec.script_path.name}"
            )

        with self._lock:
            self._reconcile_locked()
            if only_if is not None and not only_if(self._status_locked()):
                raise RuntimeRunMismatch("the panel program changed")
            self._stop_locked()
            self._state = "starting"
            self._last_error = None
            self._last_exit_code = None
            self._run_id += 1
            # Set before spawning, so a launch that fails in the process factory
            # is reported against this program, not the one it replaced.
            self._last_visualization_id = visualization_id
            runtime_control: RuntimeControlServer | None = None
            if spec.supports_live_control:
                try:
                    runtime_control = RuntimeControlServer(
                        self._run_id,
                        runtime_dir=self._runtime_dir,
                    )
                except OSError:
                    # A display must remain launchable if the host policy cannot
                    # create Unix sockets (for example, a restricted development
                    # sandbox). The status surface reports runtime control as
                    # unavailable; normal Pi deployments use the private endpoint.
                    runtime_control = None

            try:
                child_environment = os.environ.copy()
                # Never inherit a launch structure from the service's own
                # environment; only this request may supply one.
                child_environment.pop(LAUNCH_STRUCTURE_ENVIRONMENT, None)
                if encoded_structure is not None:
                    child_environment[LAUNCH_STRUCTURE_ENVIRONMENT] = encoded_structure
                # Likewise a program config override comes only from the store.
                child_environment.pop(PROGRAM_CONFIG_ENVIRONMENT, None)
                if encoded_program_config is not None:
                    child_environment[PROGRAM_CONFIG_ENVIRONMENT] = encoded_program_config
                child_environment.pop(SONG_RECOGNITION_ENVIRONMENT, None)
                if self._song_recognition is not None and self._song_recognition():
                    child_environment[SONG_RECOGNITION_ENVIRONMENT] = "1"
                if runtime_control is not None:
                    child_environment.update(runtime_control.endpoint.environment())
                # stdin is closed so a missed non-interactive adapter fails instead of
                # hanging. Inheriting stdout/stderr lets systemd/journald apply its
                # existing bounded logging policy without an unread pipe deadlock.
                process = self._process_factory(
                    argv,
                    cwd=str(spec.working_directory),
                    stdin=subprocess.DEVNULL,
                    stdout=None,
                    stderr=subprocess.STDOUT,
                    start_new_session=True,
                    env=child_environment,
                )
            except Exception as exc:
                if runtime_control is not None:
                    runtime_control.close()
                self._state = "failed"
                self._last_error = self._bounded_error(f"launch failed: {exc}")
                raise RuntimeError(self._last_error) from exc

            self._process = process
            self._runtime_control = runtime_control
            self._visualization_id = visualization_id
            self._parameters = dict(normalized)
            self._matrix_values = dict(matrix_values)
            self._program_file_revisions = program_file_revisions
            self._argv = tuple(argv)
            self._started_at = self._clock()

            immediate_exit = process.poll()
            if immediate_exit is not None:
                process.wait(timeout=0)
                self._last_exit_code = immediate_exit
                self._last_error = self._bounded_error(
                    f"process exited during startup with code {immediate_exit}"
                )
                self._process = None
                self._close_runtime_control_locked()
                self._state = "failed"
                raise RuntimeError(self._last_error)

            self._state = "running"
            return LaunchResult(
                visualization_id=visualization_id,
                parameters=dict(normalized),
                argv=tuple(argv),
                pid=process.pid,
                run_id=self._run_id,
            )

    def _launch_program_files(
        self, spec: Any
    ) -> tuple[dict[str, int | None], str | None]:
        """Return this launch's file revisions and the encoded override, if any.

        A program registers at most one file, so the variable holds that file's
        document. Without a usable override the variable stays unset.
        """

        if not spec.program_files or self._program_files is None:
            return {program_file.name: 0 for program_file in spec.program_files}, None
        files = self._program_files(spec.visualization_id)
        revisions: dict[str, int | None] = {}
        encoded: str | None = None
        for program_file in spec.program_files:
            revision, document = files.get(program_file.name, (0, None))
            revisions[program_file.name] = revision
            if document is not None:
                encoded = json.dumps(document, separators=(",", ":"), allow_nan=False)
        return revisions, encoded

    def stop(self) -> dict[str, Any]:
        """Idempotently stop and reap the active process group."""

        with self._lock:
            self._reconcile_locked()
            self._stop_locked()
            return self._status_locked()

    def stop_run(self, visualization_id: str, run_id: int | str) -> dict[str, Any]:
        """Stop only the named run, checked under the same lock as the stop, so a
        stale page can't stop the program that replaced it."""

        with self._lock:
            self._reconcile_locked()
            if (
                self._process is None
                or self._visualization_id != visualization_id
                or str(run_id) != str(self._run_id)
            ):
                raise RuntimeRunMismatch(f"{visualization_id} run {run_id!r} is not active")
            self._stop_locked()
            return self._status_locked()

    def status(self) -> dict[str, Any]:
        with self._lock:
            self._reconcile_locked()
            return self._status_locked()

    def runtime_request(
        self,
        operation: str,
        payload: Any = None,
        *,
        run_id: int | str | None = None,
        timeout: float | None = None,
    ) -> Any:
        """Send one typed operation to the active visualization.

        ``run_id`` is checked before touching the socket.  Callers should capture
        it from :meth:`status`/the :class:`LaunchResult` and include it on every
        request so a delayed phone request cannot mutate a replacement process.

        ``stats`` is refused here: each ``stats`` call starts a new slowest-frame
        window in the child, so only :meth:`runtime_stats` may send it
        (fft-live-fps D-003/D-010).
        """

        if operation == STATS_OPERATION:
            raise ValueError("use runtime_stats() for the stats operation")
        return self._runtime_request(operation, payload, run_id=run_id, timeout=timeout)

    def runtime_stats(
        self,
        *,
        run_id: int | str | None = None,
        timeout: float | None = None,
    ) -> Any:
        """Request the child's frame counters; for the frame-rate sampler only.

        Raises :class:`RuntimeNotReady` at once, without waiting to accept a
        client, when the child has not connected yet (fft-live-fps D-013), so a
        periodic caller never holds the supervisor lock through a child's startup.
        """

        # One lock hold (the lock is reentrant) so no other request can drop the
        # connection between the readiness check and the send.
        with self._lock:
            self._reconcile_locked()
            self._require_runtime_run_locked(run_id)
            runtime_control = self._runtime_control
            if runtime_control is None or not runtime_control.ready():
                raise RuntimeNotReady("visualization runtime control is not ready")
            return self._runtime_request(
                STATS_OPERATION, {}, run_id=run_id, timeout=timeout
            )

    def runtime_levels(
        self,
        layer_id: str,
        *,
        run_id: int | str | None = None,
        timeout: float | None = None,
    ) -> Any:
        """Request one running layer's level window (fft-frequency-projection D-016).

        Like :meth:`runtime_stats`, raises :class:`RuntimeNotReady` at once while
        the child hasn't connected, so a page polling at 4 Hz never holds the
        supervisor lock through a child's startup.
        """

        with self._lock:
            self._reconcile_locked()
            self._require_runtime_run_locked(run_id)
            runtime_control = self._runtime_control
            if runtime_control is None or not runtime_control.ready():
                raise RuntimeNotReady("visualization runtime control is not ready")
            return self._runtime_request(
                LEVELS_OPERATION,
                {"layer_id": layer_id},
                run_id=run_id,
                timeout=LEVELS_TIMEOUT_SECONDS if timeout is None else timeout,
            )

    def runtime_noise(self, *, run_id: int | str | None = None) -> Any:
        """Request what the room and every layer hear now, for calibrating (ADR-0030).

        Raises :class:`RuntimeNotReady` at once while the child hasn't connected, like
        :meth:`runtime_levels`: the page polls this too.
        """

        with self._lock:
            self._reconcile_locked()
            self._require_runtime_run_locked(run_id)
            runtime_control = self._runtime_control
            if runtime_control is None or not runtime_control.ready():
                raise RuntimeNotReady("visualization runtime control is not ready")
            return self._runtime_request(
                NOISE_OPERATION, {}, run_id=run_id, timeout=LEVELS_TIMEOUT_SECONDS,
            )

    def runtime_song_recognition(
        self,
        enabled: bool,
        *,
        run_id: int | str | None = None,
    ) -> Any:
        """Give a running FFT the saved switch and read what its song finder is doing.

        Raises :class:`RuntimeNotReady` at once while the child hasn't connected, like
        :meth:`runtime_levels`: the page polls this too.
        """

        with self._lock:
            self._reconcile_locked()
            self._require_runtime_run_locked(run_id)
            runtime_control = self._runtime_control
            if runtime_control is None or not runtime_control.ready():
                raise RuntimeNotReady("visualization runtime control is not ready")
            return self._runtime_request(
                SONG_RECOGNITION_OPERATION, {"enabled": enabled}, run_id=run_id,
                timeout=LEVELS_TIMEOUT_SECONDS,
            )

    def runtime_colors(
        self, command: Any = None, *, run_id: int | str | None = None
    ) -> Any:
        """Send one steering command for the color map, or None, and read its points.

        Raises :class:`RuntimeNotReady` at once while the child hasn't connected, like
        :meth:`runtime_levels`: the Color Driver page polls this.
        """

        with self._lock:
            self._reconcile_locked()
            self._require_runtime_run_locked(run_id)
            runtime_control = self._runtime_control
            if runtime_control is None or not runtime_control.ready():
                raise RuntimeNotReady("visualization runtime control is not ready")
            return self._runtime_request(
                COLORS_OPERATION, {"command": command}, run_id=run_id,
                timeout=LEVELS_TIMEOUT_SECONDS,
            )

    def _runtime_request(
        self,
        operation: str,
        payload: Any,
        *,
        run_id: int | str | None,
        timeout: float | None,
    ) -> Any:
        with self._lock:
            self._reconcile_locked()
            self._require_runtime_run_locked(run_id)
            runtime_control = self._runtime_control
            if runtime_control is None:
                raise RuntimeUnavailable("active visualization does not provide runtime control")
            request_timeout = (
                self._runtime_request_timeout if timeout is None else timeout
            )
            return runtime_control.request(operation, payload, timeout=request_timeout)

    def runtime_snapshot(
        self,
        *,
        run_id: int | str | None = None,
        timeout: float | None = None,
    ) -> Any:
        """Request the child-owned current state snapshot."""

        return self.runtime_request("snapshot", {}, run_id=run_id, timeout=timeout)

    def runtime_command(
        self,
        command: Mapping[str, Any],
        *,
        run_id: int | str | None = None,
        expected_revision: int | None = None,
        timeout: float | None = None,
    ) -> Any:
        """Send a semantic runtime command without emulating keyboard input."""

        if not isinstance(command, Mapping):
            raise TypeError("runtime command must be a mapping")
        payload: dict[str, Any] = {"command": dict(command)}
        if expected_revision is not None:
            payload["expected_revision"] = expected_revision
        if (
            timeout is None
            and command.get("operation") == "action"
            and command.get("action") == STRUCTURE_SET_ACTION
        ):
            timeout = STRUCTURE_SET_TIMEOUT_SECONDS
        return self.runtime_request("command", payload, run_id=run_id, timeout=timeout)

    def _require_runtime_run_locked(self, run_id: int | str | None) -> None:
        if self._process is None or self._state != "running":
            raise RuntimeUnavailable("no visualization is currently running")
        if run_id is not None and str(run_id) != str(self._run_id):
            raise RuntimeRunMismatch(
                f"runtime request targets run {run_id!r}, active run is {self._run_id!r}"
            )

    def _stop_locked(self) -> None:
        process = self._process
        if process is None:
            # An explicit stop also acknowledges a previously observed failure. Keep
            # last_error/last_exit_code for diagnosis, but return lifecycle to idle.
            self._close_runtime_control_locked()
            self._state = "idle"
            return

        self._state = "stopping"
        exit_code = process.poll()
        try:
            if exit_code is None:
                process_group = self._process_group_lookup(process.pid)
                self._group_signaler(process_group, signal.SIGTERM)
                try:
                    exit_code = process.wait(timeout=self.stop_timeout)
                except subprocess.TimeoutExpired:
                    # A process group can include helper children. Escalating the
                    # entire group prevents an orphan from continuing to own GPIO or
                    # audio after the supervisor believes the panel is free.
                    self._group_signaler(process_group, signal.SIGKILL)
                    exit_code = process.wait(timeout=self.stop_timeout)
            else:
                process.wait(timeout=0)
        except subprocess.TimeoutExpired as exc:
            # Do not forget a child that could not be reaped. Retaining ownership in
            # failed state prevents a subsequent start from creating two potential
            # matrix owners. The child control endpoint is closed immediately so a
            # stuck process cannot keep accepting live mutations. A later stop/status
            # call can reconcile if it finally exits; systemd KillMode=control-group
            # is the outer safety net.
            self._close_runtime_control_locked()
            self._state = "failed"
            self._last_error = self._bounded_error(
                f"process {process.pid} did not exit after SIGKILL"
            )
            raise RuntimeError(self._last_error) from exc
        except ProcessLookupError:
            # The child disappeared between poll/getpgid/kill. poll() reaps it when
            # possible; the ownership record is then safe to clear.
            exit_code = process.poll()

        self._last_exit_code = exit_code
        self._process = None
        self._close_runtime_control_locked()
        self._visualization_id = None
        self._parameters = {}
        self._matrix_values = {}
        self._program_file_revisions = {}
        self._argv = ()
        self._started_at = None
        self._state = "idle"

    def _reconcile_locked(self) -> None:
        """Notice a natural child exit before reporting or mutating state."""

        if self._process is None:
            return
        exit_code = self._process.poll()
        if exit_code is None:
            return

        self._last_exit_code = exit_code
        finished_id = self._visualization_id
        self._process = None
        self._close_runtime_control_locked()
        self._visualization_id = None
        self._parameters = {}
        self._matrix_values = {}
        self._program_file_revisions = {}
        self._argv = ()
        self._started_at = None

        # A finite visualization exiting successfully is normal. Nonzero exit is kept
        # as a failed state so an operator can distinguish a crash from an explicit
        # stop without storing unbounded child output in memory.
        if exit_code == 0:
            self._state = "idle"
            self._last_error = None
        else:
            self._state = "failed"
            self._last_error = self._bounded_error(
                f"visualization {finished_id!r} exited with code {exit_code}"
            )

    def _status_locked(self) -> dict[str, Any]:
        process = self._process
        return {
            "state": self._state,
            "visualization_id": self._visualization_id,
            "parameters": dict(self._parameters),
            "matrix_settings": dict(self._matrix_values),
            "program_files": dict(self._program_file_revisions),
            "last_visualization_id": self._last_visualization_id,
            "pid": process.pid if process is not None else None,
            "started_at": self._started_at,
            "run_id": self._run_id,
            "last_exit_code": self._last_exit_code,
            "last_error": self._last_error,
            "runtime_control": {
                "available": self._runtime_control is not None,
                "connected": (
                    self._runtime_control.connected
                    if self._runtime_control is not None
                    else False
                ),
            },
        }

    def _close_runtime_control_locked(self) -> None:
        runtime_control = self._runtime_control
        self._runtime_control = None
        if runtime_control is not None:
            runtime_control.close()

    @staticmethod
    def _bounded_error(message: str, limit: int = 500) -> str:
        return message if len(message) <= limit else f"{message[: limit - 3]}..."
