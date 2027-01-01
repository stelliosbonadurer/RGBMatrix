"""The Lab's clip and one worker process for each pipeline a page has open."""

from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

from .checkouts import Checkouts
from .websocket import WebSocket

MAX_CLIP_BYTES = 48000 * 4 * 60 * 30  # half an hour
_WORKER = Path(__file__).resolve().parent / "lab_worker.py"
_PAGE_REQUESTS = {"describe", "test-clip", "run", "contents"}


class Lab:
    def __init__(self, root: Path, state_dir: Path) -> None:
        self.checkouts = Checkouts(root, state_dir / "versions")
        self._clips = state_dir / "clips"
        self._clips.mkdir(parents=True, exist_ok=True)
        for old in self._clips.glob("*.f32"):
            old.unlink(missing_ok=True)
        self._lock = threading.Lock()
        self._clip: Path | None = None
        self._workers: set[subprocess.Popen] = set()

    def save_clip(self, stream: Any, length: int) -> None:
        """Take a page's clip: mono float32 samples."""

        if not 0 < length <= MAX_CLIP_BYTES or length % 4:
            raise ValueError("a clip is at most 30 minutes long")
        path = self._clips / f"{time.time_ns()}.f32"
        with open(path, "wb") as file:
            while length:
                chunk = stream.read(min(length, 1 << 20))
                if not chunk:
                    raise ValueError("the clip didn't arrive whole")
                file.write(chunk)
                length -= len(chunk)
        with self._lock:
            old, self._clip = self._clip, path
            if old is not None:
                old.unlink(missing_ok=True)

    def serve(self, socket: WebSocket, version: str) -> None:
        """One pipeline: its requests go to a new worker and the answers come back."""

        try:
            folder = self.checkouts.folder(version)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            self._fail(socket, str(exc))
            return
        worker = subprocess.Popen(
            [sys.executable, str(_WORKER), str(folder)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, cwd=str(folder),
        )
        with self._lock:
            self._workers.add(worker)
        pump = threading.Thread(target=self._pump, args=(worker, socket), daemon=True)
        pump.start()
        sent_clip: Path | None = None
        try:
            while (message := socket.receive()) is not None:
                request = json.loads(message)
                if request.get("type") not in _PAGE_REQUESTS:
                    continue
                with self._lock:  # so the clip isn't replaced before the worker reads it
                    if request["type"] == "run" and self._clip != sent_clip and self._clip is not None:
                        sent_clip = self._clip
                        self._tell(worker, {"type": "clip", "path": str(sent_clip)})
                self._tell(worker, request)
        except (OSError, ValueError):
            pass
        finally:
            worker.kill()
            worker.wait()
            with self._lock:
                self._workers.discard(worker)
            pump.join(timeout=2)

    @staticmethod
    def _tell(worker: subprocess.Popen, request: dict) -> None:
        worker.stdin.write(json.dumps(request).encode() + b"\n")  # type: ignore[union-attr]
        worker.stdin.flush()  # type: ignore[union-attr]

    def _pump(self, worker: subprocess.Popen, socket: WebSocket) -> None:
        output = worker.stdout
        try:
            while len(size := output.read(4)) == 4:  # type: ignore[union-attr]
                head = output.read(int.from_bytes(size, "little"))  # type: ignore[union-attr]
                payload = output.read(json.loads(head)["bytes"])  # type: ignore[union-attr]
                socket.send_bytes(size + head + payload)
            self._fail(socket, "The pipeline's process ended. The terminal has its last words.")
        except (OSError, ValueError):
            pass  # the page has gone

    @staticmethod
    def _fail(socket: WebSocket, message: str) -> None:
        head = json.dumps({"type": "error", "message": message, "ended": True}).encode()
        try:
            socket.send_bytes(len(head).to_bytes(4, "little") + head)
        except OSError:
            pass

    def close(self) -> None:
        with self._lock:
            for worker in self._workers:
                worker.kill()
