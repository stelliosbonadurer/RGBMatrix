"""The Pi's control plane and FFT child, together in one browser interpreter.

Spike (browser-demo-spike branch). The phone pages' requests reach the real request
handler from ``matrix_controller.web_service`` with the real stores, registry and
``VisualizationSupervisor``. Only three things are replaced:

- **the child process**: the supervisor's injected ``process_factory`` receives the
  exact argv and environment the Pi would launch, parses the argv with the FFT
  program's own parser, and builds a ``BrowserFftRuntime`` instead of a process;
- **the runtime socket**: ``BrowserRuntimeChannel`` stands in for
  ``RuntimeControlServer`` and calls the child's handler in the same interpreter,
  returning what the socket would (JSON-shaped results, ``RuntimeRemoteError``);
- **background threads**: the page calls ``tick``, ``feed`` and ``sample`` on timers
  in place of the render loop, the PortAudio callback and the frame-rate sampler.

The supervisor builds ``RuntimeControlServer`` by module name, so this module swaps
that name. A merged version should give the supervisor a constructor seam instead.
This module imports NumPy (through the FFT runtime), so it lives outside
``matrix_controller/``, which must stay NumPy-free.
"""

from __future__ import annotations

import http.client
import io
import json
import os
import signal
import sys
from pathlib import Path
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[2]
FFT_ROOT = ROOT / "my_programs" / "fft_program"
for _path in (str(FFT_ROOT), str(ROOT)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import numpy as np  # noqa: E402  # type: ignore

import browser_runtime  # noqa: E402  (installs the sounddevice stub first)
from browser_runtime import BrowserFftRuntime  # noqa: E402
from core.matrix_app import MatrixApp  # noqa: E402
from themes import registry as theme_registry  # noqa: E402
from themes.custom import load_custom_themes  # noqa: E402

from studio.engine import compat  # noqa: E402

compat.install()  # a browser lacks some Unix modules that the controller imports

from matrix_controller import supervisor as supervisor_module  # noqa: E402
from matrix_controller.controller_config import load_controller_config  # noqa: E402
from matrix_controller.definitions import application_parameters  # noqa: E402
from matrix_controller.frame_rate import (  # noqa: E402
    SAMPLE_INTERVAL_SECONDS,
    FrameRateHistory,
    FrameRateSampler,
)
from matrix_controller.library import LibraryStore  # noqa: E402
from matrix_controller.matrix_settings import (  # noqa: E402
    MatrixSettingsStore,
    config_matrix_values,
)
from matrix_controller.pairing import PairingManager  # noqa: E402
from matrix_controller.program_files import ProgramFileStore  # noqa: E402
from matrix_controller.registry import Registry  # noqa: E402
from matrix_controller.room_noise import RoomNoiseStore  # noqa: E402
from matrix_controller.runtime_transport import (  # noqa: E402
    LAUNCH_STRUCTURE_ENVIRONMENT,
    PROGRAM_CONFIG_ENVIRONMENT,
    RuntimeControlError,
    RuntimeNotReady,
    RuntimeRemoteError,
    RuntimeUnavailable,
)
from matrix_controller.supervisor import VisualizationSupervisor  # noqa: E402
from matrix_controller.web_service import (  # noqa: E402
    TEMPORARY_FALLBACK_PAIRING_CODE,
    build_handler,
    registry_for_config,
    validate_library_value,
)

# Programs this demo can run. The others need their own frame drivers.
DEMO_PROGRAMS = ("fft",)
HOST = "evolvi-rgb.local"
_BUILTIN_THEMES = frozenset(theme_registry.list_themes())
_RUN_ID_ENVIRONMENT = "RGB_MATRIX_RUN_ID"


class _Endpoint:
    def __init__(self, run_id: str) -> None:
        self.run_id = run_id

    def environment(self) -> dict[str, str]:
        # No socket or capability: the child is in this interpreter.
        return {_RUN_ID_ENVIRONMENT: self.run_id}


class BrowserRuntimeChannel:
    """``RuntimeControlServer``'s supervisor-facing surface, without a socket."""

    _open: dict[str, "BrowserRuntimeChannel"] = {}

    def __init__(self, run_id: int | str, *, runtime_dir: Any = None) -> None:
        self._run_id = str(run_id)
        self._closed = False
        self.runtime: BrowserFftRuntime | None = None
        BrowserRuntimeChannel._open[self._run_id] = self

    @property
    def endpoint(self) -> _Endpoint:
        return _Endpoint(self._run_id)

    @property
    def connected(self) -> bool:
        return self.runtime is not None and not self._closed

    def ready(self) -> bool:
        return self.connected

    def request(self, operation: str, payload: Any = None, *, timeout: float | None = None) -> Any:
        if self._closed:
            raise RuntimeUnavailable("runtime control endpoint is closed")
        if self.runtime is None:
            raise RuntimeNotReady("visualization runtime control is not ready")
        # What the child's RuntimeControlClient.serve does with a handler error.
        try:
            result = self.runtime.coordinator.handle_runtime_operation(operation, payload)
        except RuntimeControlError as exc:
            raise RuntimeRemoteError(exc.code, str(exc), path=exc.path) from exc
        except Exception as exc:
            raise RuntimeRemoteError("handler_error", str(exc)[:500]) from exc
        # Crossing the socket makes the result plain JSON.
        return json.loads(json.dumps(result))

    def close(self) -> None:
        self._closed = True
        BrowserRuntimeChannel._open.pop(self._run_id, None)


# The supervisor constructs its runtime server by this module-level name.
supervisor_module.RuntimeControlServer = BrowserRuntimeChannel  # type: ignore[assignment]


class BrowserProcess:
    """The ``ManagedProcess`` surface for one in-interpreter child."""

    def __init__(self, pid: int) -> None:
        self.pid = pid
        self.returncode: int | None = None
        self.runtime: BrowserFftRuntime | None = None
        self.led_brightness = 100
        self.error: str | None = None
        # A child that fails at startup is still alive when the supervisor first
        # polls it, as a real process would be; it has exited by the next poll.
        self._startup_exit: int | None = None

    def poll(self) -> int | None:
        if self._startup_exit is not None:
            self.returncode, self._startup_exit = self._startup_exit, None
            return None
        return self.returncode

    def wait(self, timeout: float | None = None) -> int:
        if self.returncode is None:
            raise supervisor_module.subprocess.TimeoutExpired("browser-child", timeout or 0)
        return self.returncode

    def exit(self, code: int) -> None:
        if self.returncode is not None:
            return
        self.returncode = code
        runtime, self.runtime = self.runtime, None
        if runtime is not None:
            runtime.close()


class BrowserDemoHost:
    """One controller and at most one child, driven by the page's timers."""

    def __init__(self, *, state_dir: str, sample_rate: int) -> None:
        self.sample_rate = int(sample_rate)
        state = Path(state_dir)
        state.mkdir(parents=True, exist_ok=True)
        config = load_controller_config(ROOT / "config" / "matrix-controller.json")
        full_registry = registry_for_config(config)
        self.registry = Registry(
            tuple(spec for spec in full_registry.list() if spec.visualization_id in DEMO_PROGRAMS)
        )
        self.matrix_settings = MatrixSettingsStore(
            state / "matrix_settings.json",
            config_values=config_matrix_values(config.matrix_defaults),
        )
        self.program_files = ProgramFileStore(self.registry, state / "program_files")
        self._next_pid = 1000
        self.process: BrowserProcess | None = None
        self.supervisor = VisualizationSupervisor(
            self.registry,
            python_executable="python3",
            process_factory=self._launch,
            group_signaler=self._signal,
            process_group_lookup=lambda pid: pid,
            matrix_settings=self.matrix_settings.effective_values,
            program_files=self.program_files.launch_files,
        )
        frame_log = state / "frame_rate.jsonl"
        self.frame_rate = FrameRateSampler(
            self.supervisor,
            log=lambda _message: None,
            log_path=frame_log,
            environment_probe=lambda: {},
        )
        handler = build_handler(
            self.supervisor,
            api_token=None,
            pairing_manager=PairingManager(
                TEMPORARY_FALLBACK_PAIRING_CODE,
                additional_codes=(),
            ),
            room_noise=RoomNoiseStore(state / "room-noise.json"),
            library=LibraryStore(state / "library.json", bounded=validate_library_value),
            matrix_settings=self.matrix_settings,
            program_files=self.program_files,
            frame_rate=self.frame_rate,
            frame_rate_history=FrameRateHistory(frame_log),
            require_pairing=config.require_pairing,
        )

        class QuietHandler(handler):  # type: ignore[misc, valid-type]
            def log_message(self, format: str, *args: Any) -> None:
                pass

        self._handler_class = QuietHandler
        self._pending = np.zeros(0, dtype=np.float32)
        self.sample_interval_seconds = SAMPLE_INTERVAL_SECONDS

    # -- the child ---------------------------------------------------------------
    def _launch(self, argv: list[str], *, env: Mapping[str, str], **_kwargs: Any) -> BrowserProcess:
        """What ``main.py`` would do with this argv and environment, minus hardware."""

        self._next_pid += 1
        process = BrowserProcess(self._next_pid)
        try:
            app = MatrixApp()
            for parameter in application_parameters("fft"):
                parameter.add_to_argparse(app.parser)
            args = app.parser.parse_args(argv[2:])
            if args.audio_source != "usb-mic":
                # main.py's resolve_audio_source failure path: parser.error, exit 2.
                app.parser.error(f"{args.audio_source} audio input is unavailable or ambiguous")
            self._reset_custom_themes(env.get(PROGRAM_CONFIG_ENVIRONMENT))
            process.runtime = BrowserFftRuntime(
                sample_rate=self.sample_rate,
                analysis_window=int(args.analysis_window),
                analysis_method=args.analysis_method,
                analysis_step=int(args.analysis_step),
                window_cycles=int(args.window_cycles),
                width=args.led_cols * args.led_chain,
                height=args.led_rows * args.led_parallel,
                launch_structure=env.get(LAUNCH_STRUCTURE_ENVIRONMENT),
                run_id=env.get(_RUN_ID_ENVIRONMENT, "local"),
            )
            process.led_brightness = int(args.led_brightness)
        except BaseException as exc:  # main.py exits nonzero before the first frame
            process.error = f"{type(exc).__name__}: {exc}"
            print(f"Initialization error: {process.error}")
            process._startup_exit = 2 if isinstance(exc, SystemExit) else 1
            return process
        channel = BrowserRuntimeChannel._open.get(env.get(_RUN_ID_ENVIRONMENT, ""))
        if channel is not None:
            channel.runtime = process.runtime
        self.process = process
        self._pending = np.zeros(0, dtype=np.float32)
        return process

    @staticmethod
    def _reset_custom_themes(program_config: str | None) -> None:
        """A fresh process starts with only the built-in themes registered."""

        registered = theme_registry._THEME_REGISTRY  # one process's global state
        for name in [name for name in registered if name not in _BUILTIN_THEMES]:
            del registered[name]
        load_custom_themes(program_config)

    def _signal(self, pid: int, signum: int) -> None:
        process = self.process
        if process is None or process.pid != pid:
            raise ProcessLookupError(pid)
        # main.py turns SIGTERM into its normal cleanup and exits 0.
        process.exit(0 if signum == signal.SIGTERM else -signum)

    def _running(self) -> BrowserFftRuntime | None:
        process = self.process
        return process.runtime if process is not None and process.returncode is None else None

    # -- page timers ---------------------------------------------------------------
    def feed(self, chunk: Any) -> int:
        """Capture-worklet audio in; returns how many analysis blocks ran."""

        runtime = self._running()
        if runtime is None:
            return 0
        samples = np.frombuffer(chunk.to_py() if hasattr(chunk, "to_py") else chunk, dtype=np.float32)
        pending = np.concatenate((self._pending, samples))
        size = runtime.block_size
        ran = 0
        try:
            while pending.size >= size:
                runtime.push_block(pending[:size])
                pending = pending[size:]
                ran += 1
        except Exception as exc:
            self._crash(exc)
            return ran
        self._pending = pending
        return ran

    def tick(self) -> bool:
        """One render-loop iteration; True when a new frame is ready."""

        runtime = self._running()
        if runtime is None:
            return False
        try:
            return runtime.render_frame()
        except Exception as exc:
            self._crash(exc)
            return False

    def _crash(self, exc: BaseException) -> None:
        print(f"Runtime error: {type(exc).__name__}: {exc}")
        if self.process is not None:
            self.process.error = str(exc)
            self.process.exit(1)

    def frame_source(self) -> str:
        """What the page needs to draw: the run, panel size and LED brightness."""

        runtime = self._running()
        if runtime is None:
            return json.dumps(None)
        assert self.process is not None
        return json.dumps(
            {
                "pid": self.process.pid,
                "width": runtime.width,
                "height": runtime.height,
                "led_brightness": self.process.led_brightness,
            }
        )

    def pixels(self) -> Any:
        runtime = self._running()
        return None if runtime is None else runtime.canvas.pixels

    def sample(self) -> None:
        """The frame-rate sampler's periodic call (its thread on the Pi)."""

        try:
            self.frame_rate.sample_once()
        except Exception as exc:
            print(f"frame-rate sampler error: {type(exc).__name__}: {exc}")

    # -- HTTP ----------------------------------------------------------------------
    def http(self, method: str, target: str, body: Any = None, origin: bool | str = False) -> str:
        """One request through the real handler; returns status, headers and body.

        ``origin`` True sends this host's own Origin, as a same-origin page does; a
        string sends that Origin instead.
        """

        raw_body = bytes(body.to_py() if hasattr(body, "to_py") else (body or b""))
        headers = http.client.HTTPMessage()
        headers["Host"] = HOST
        if origin:
            headers["Origin"] = origin if isinstance(origin, str) else f"http://{HOST}"
        if raw_body or method in {"POST", "PUT", "PATCH", "DELETE"}:
            headers["Content-Length"] = str(len(raw_body))
            headers["Content-Type"] = "application/json"
        handler = self._handler_class.__new__(self._handler_class)
        handler.command = method
        handler.path = target
        handler.request_version = "HTTP/1.1"
        handler.requestline = f"{method} {target} HTTP/1.1"
        handler.headers = headers
        handler.rfile = io.BytesIO(raw_body)
        handler.wfile = io.BytesIO()
        handler.client_address = ("127.0.0.1", 0)
        handler.server = None
        handler.close_connection = True
        method_handler = getattr(handler, f"do_{method}", None)
        if method_handler is None:
            return json.dumps({"status": 501, "headers": {}, "body": '{"error":"unsupported method"}'})
        method_handler()
        if hasattr(handler, "_headers_buffer") and handler._headers_buffer:
            handler.flush_headers()
        head, _, payload = handler.wfile.getvalue().partition(b"\r\n\r\n")
        lines = head.decode("iso-8859-1").split("\r\n")
        status = int(lines[0].split(" ", 2)[1])
        response_headers = {}
        for line in lines[1:]:
            name, _, value = line.partition(":")
            response_headers[name.strip()] = value.strip()
        return json.dumps(
            {"status": status, "headers": response_headers, "body": payload.decode("utf-8", "replace")}
        )


def create(state_dir: str, sample_rate: int) -> BrowserDemoHost:
    os.makedirs(state_dir, exist_ok=True)
    return BrowserDemoHost(state_dir=state_dir, sample_rate=sample_rate)


__all__ = ["BrowserDemoHost", "BrowserRuntimeChannel", "create"]
