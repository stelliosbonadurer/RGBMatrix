"""The controller and the program that runs, for a screen instead of the panel.

``tools/browser_demo/browser_controller.py`` already runs the phone's pages and the FFT
program without a Pi. This adds what a screen needs: any grid size, the fast canvas, and,
where the host can start processes (the desktop), the other programs.
"""

from __future__ import annotations

import sys
import threading
from pathlib import Path
from typing import Any, Callable, Mapping

ROOT = Path(__file__).resolve().parents[2]
for _path in (str(ROOT / "tools" / "browser_demo"), str(ROOT)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from studio.engine import compat  # noqa: E402

compat.install()  # before the controller is imported

import browser_controller as demo  # noqa: E402  (stubs sounddevice, swaps the runtime channel)
import numpy as np  # noqa: E402
from matrix_controller import supervisor as supervisor_module  # noqa: E402
from matrix_controller.moods import MoodStore  # noqa: E402
from matrix_controller.room_noise import RoomNoiseStore  # noqa: E402
from matrix_controller.runtime_transport import RuntimeControlServer  # noqa: E402
from matrix_controller.web_service import validate_mood_colors  # noqa: E402

from .canvas import install_canvas  # noqa: E402

MIN_CELLS = 16
MAX_CELLS = 512  # across or down; see the README for what sizes cost
FFT_SCRIPT = "fft_program/main.py"

# (argv, environment, (columns, rows)) -> a started process
Spawn = Callable[[list, Mapping[str, str], tuple], Any]


class StudioChannel(demo.BrowserRuntimeChannel):
    """The in-process FFT's channel, or a separate program's real socket."""

    lock = threading.RLock()  # held for a frame, a block, and a command
    allow_sockets = False

    def __init__(self, run_id: int | str, *, runtime_dir: Any = None) -> None:
        super().__init__(run_id, runtime_dir=runtime_dir)
        self.socket: RuntimeControlServer | None = None
        if self.allow_sockets:
            try:
                self.socket = RuntimeControlServer(run_id, runtime_dir=runtime_dir)
            except (OSError, AttributeError):  # Windows has no Unix sockets
                self.socket = None

    def _uses_socket(self) -> bool:
        return self.runtime is None and self.socket is not None

    @property
    def endpoint(self) -> Any:
        return super().endpoint if self.socket is None else self.socket.endpoint

    @property
    def connected(self) -> bool:
        return self.socket.connected if self._uses_socket() else super().connected

    def ready(self) -> bool:
        return self.socket.ready() if self._uses_socket() else super().ready()

    def request(self, operation: str, payload: Any = None, *, timeout: float | None = None) -> Any:
        if self._uses_socket():
            return self.socket.request(operation, payload, timeout=timeout)
        with self.lock:
            return super().request(operation, payload, timeout=timeout)

    def close(self) -> None:
        super().close()
        if self.socket is not None:
            self.socket.close()


supervisor_module.RuntimeControlServer = StudioChannel  # type: ignore[assignment]


def checked_size(columns: Any, rows: Any) -> tuple[int, int]:
    size = (int(columns), int(rows))
    if not all(MIN_CELLS <= each <= MAX_CELLS for each in size):
        raise ValueError(f"columns and rows must be from {MIN_CELLS} to {MAX_CELLS}")
    return size


class StudioHost(demo.BrowserDemoHost):
    """The demo's host with a screen of any size and, given ``spawn``, more programs."""

    def __init__(
        self,
        *,
        state_dir: str,
        sample_rate: int,
        columns: int = 64,
        rows: int = 64,
        programs: tuple[str, ...] = ("fft",),
        spawn: Spawn | None = None,
        signal_process: Callable[[Any, int], None] | None = None,
    ) -> None:
        self.lock = StudioChannel.lock
        self.size = checked_size(columns, rows)
        self._spawn = spawn
        self._signal_process = signal_process
        self._child: Any = None
        StudioChannel.allow_sockets = spawn is not None
        # The demo reads both while it builds its registry and request handler.
        demo.DEMO_PROGRAMS = programs
        moods = MoodStore(Path(state_dir) / "moods.json", validate_colors=validate_mood_colors)
        room = RoomNoiseStore(Path(state_dir) / "room-noise.json")
        build = demo.build_handler
        demo.build_handler = lambda *args, **options: build(*args, moods=moods, room_noise=room, **options)
        try:
            super().__init__(state_dir=state_dir, sample_rate=sample_rate)
        finally:
            demo.build_handler = build

    # -- the program -------------------------------------------------------------
    def _launch(self, argv: list[str], *, env: Mapping[str, str], **options: Any) -> Any:
        if not argv[1].replace("\\", "/").endswith(FFT_SCRIPT):
            self._child = self._spawn(argv, env, self.size)  # type: ignore[misc]
            return self._child
        columns, rows = self.size
        with self.lock:
            # The last of a repeated flag counts, so these replace the panel's own size.
            process = super()._launch(
                [*argv, f"--led-cols={columns}", "--led-chain=1", f"--led-rows={rows}", "--led-parallel=1"],
                env=env, **options,
            )
            if process.runtime is not None:
                install_canvas(process.runtime)
        return process

    def _signal(self, pid: int, signum: int) -> None:
        if self._child is not None and self._child.pid == pid:
            self._signal_process(self._child, signum)  # type: ignore[misc]
            return
        with self.lock:
            super()._signal(pid, signum)

    def resize(self, columns: Any, rows: Any) -> None:
        """Another grid: the program starts again with the same settings and layers."""

        size = checked_size(columns, rows)
        if size == self.size:
            return
        self.size = size
        status = self.supervisor.status()
        if status.get("state") != "running":
            return
        structure = None
        runtime = self._running()
        if runtime is not None and status["visualization_id"] == "fft":
            with self.lock:
                current = runtime.coordinator.handle_runtime_operation("snapshot", {})["structure"]
            structure = {
                name: current[name] for name in ("output_backend", "layers", "colors") if current.get(name)
            }
        self.supervisor.start(status["visualization_id"], status["parameters"], structure=structure)

    # -- sound in, picture out -----------------------------------------------------
    def feed(self, chunk: Any) -> int:
        with self.lock:
            return super().feed(chunk)

    def feed_silence(self, count: int) -> int:
        return self.feed(np.zeros(int(count), dtype=np.float32).tobytes())

    def tick(self) -> bool:
        with self.lock:
            return super().tick()

    def picture(self) -> tuple[int, int, bytes] | None:
        """The FFT's current picture as RGBA."""
        with self.lock:
            runtime = self._running()
            if runtime is None:
                return None
            return runtime.width, runtime.height, runtime.canvas.rgba.tobytes()


def create(state_dir: str, sample_rate: int, columns: int = 64, rows: int = 64) -> StudioHost:
    """What the website's worker makes."""
    return StudioHost(state_dir=state_dir, sample_rate=sample_rate, columns=columns, rows=rows)
