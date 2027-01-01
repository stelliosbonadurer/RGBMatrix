"""One analyzer pipeline run over a whole clip, for the Lab.

It drives the checkout's own ``BrowserFftRuntime`` with the clip's samples, on a clock
that the sound moves, and hands out what the analyzer made at every step and the picture
the panel would show. The clip is the only input, so a run gives the same result every
time, and the page can seek anywhere in it.

The host (a child process on the desktop, a web worker on the website) puts the
checkout's FFT folder and root on ``sys.path`` and passes ``emit(header, payload)``.
Messages it sends:

- ``describe``: the settings this version of the code has;
- ``started``: the run's rates and the layout of a step row;
- ``steps``: rows of 32-bit cells: the last sample heard (uint32), then float32
  microseconds, signals, and bars;
- ``frames``: ``count`` RGB pictures from number ``first`` on, one zlib stream;
- ``progress``, ``done``, ``error``;
- ``contents``: what is in the analyzer at one step (:meth:`PipelineRun.contents`).
"""

from __future__ import annotations

import base64
import importlib.util
import inspect
import json
import math
import zlib
from pathlib import Path
from typing import Any, Callable, Mapping

from . import clock as sound_clock

CLOCK = sound_clock.install()  # before the panel code is imported

import numpy as np  # noqa: E402

from .canvas import install_canvas  # noqa: E402

Emit = Callable[[dict, bytes], None]
FRAMES_PER_CHUNK = 30
LONGEST_WINDOW = 8192
ANALYZER_SETTINGS = ("analysis_method", "analysis_window", "analysis_step", "window_cycles")
BARS_LAYER = "current-bars"


class PipelineError(ValueError):
    """A run that can't start, in words for the page."""


def _runtime_class() -> Any:
    try:
        from browser_runtime import BrowserFftRuntime
    except ModuleNotFoundError as exc:
        raise PipelineError(
            f"This version of the code can't run here: it has no {exc.name}. "
            "Versions from before the browser runtime was added don't work."
        ) from exc
    return BrowserFftRuntime


def _analyzer_values(values: Mapping[str, Any]) -> dict[str, Any]:
    """The launch settings this version takes; the others are left at its default."""
    known = inspect.signature(_runtime_class().__init__).parameters
    return {name: values[name] for name in ANALYZER_SETTINGS if name in values and name in known}


def _snapshot(runtime: Any) -> dict:
    reply = json.loads(runtime.snapshot())
    if "error" in reply:
        raise PipelineError(reply["error"]["message"])
    return reply["ok"]


def _document(structure: Mapping[str, Any]) -> dict:
    """The part of a snapshot's structure that ``structure.set`` takes."""
    document = {"output_backend": "direct", "layers": structure["layers"]}
    if structure.get("colors"):
        document["colors"] = structure["colors"]
    return document


def describe() -> dict:
    """The settings of this version of the code, for the page to draw its controls."""

    runtime_class = _runtime_class()
    known = inspect.signature(runtime_class.__init__).parameters
    from matrix_controller.definitions import application_parameters

    analyzer = []
    for parameter in application_parameters("fft"):
        if parameter.name in ANALYZER_SETTINGS and parameter.name in known:
            analyzer.append({
                "name": parameter.name,
                "default": parameter.default,
                "choices": list(parameter.choices or ()),
                "help": parameter.description,
            })
    runtime = runtime_class(sample_rate=44100)
    try:
        structure = _snapshot(runtime)["structure"]
    finally:
        runtime.close()
    descriptor = next(
        (layer for layer in structure["capabilities"]["layer_types"] if layer.get("layer_type") == BARS_LAYER),
        {},
    ).get("settings") or {}
    return {
        "analyzer": analyzer,
        "layer": descriptor,
        "defaults": next(
            layer["settings"] for layer in structure["layers"] if layer["layer_type"] == BARS_LAYER
        ),
    }


def test_clip() -> tuple[np.ndarray, int, list]:
    """The repository's 120 BPM test track and when its hits are."""
    path = Path(__file__).resolve().parents[2] / "tests" / "fft_music_track.py"
    spec = importlib.util.spec_from_file_location("studio_test_track", path)
    track = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(track)  # type: ignore[union-attr]
    samples, truth = track.synth()
    return samples, track.SR, [[float(at), band] for at, band in truth]


class PipelineRun:
    """One configuration over one clip, advanced a slice at a time."""

    def __init__(self, job: Mapping[str, Any], samples: np.ndarray, emit: Emit) -> None:
        self._emit = emit
        self._samples = np.asarray(samples, dtype=np.float32)
        self.sample_rate = int(job["sample_rate"])
        self._width = int(job.get("columns", 64))
        self._height = int(job.get("rows", 64))
        self._fps = float(job.get("fps", 60))
        self._job = job
        sound_clock.restart()
        self._runtime = self._build()
        self.canvas = install_canvas(self._runtime)
        self._block = int(self._runtime.block_size)
        self._probe: Any = None
        self._probe_blocks = 0
        self._signals = self._start_signals(self._runtime)
        self._next_block = 0
        self._blocks = math.ceil(len(self._samples) / self._block)
        self._next_frame = 0
        self._frames: list[bytes] = []
        self._first_frame = 0
        self._rows: list[np.ndarray] = []
        self._render_seconds = 0.0
        self._bars = 0
        self.finished = False
        layout = {}
        if self._signals is not None:
            from core.music_signals import SIGNAL_LAYOUT

            layout = {name: list(indices) for name, indices in SIGNAL_LAYOUT.items()}
        # The analyzer whose bars the first visible layer shows.
        self._shown = self._shown_analyzer(self._runtime)
        self._bars = len(self._plan(self._runtime, self._shown).bar_floor)
        emit({
            "type": "started",
            "sample_rate": self.sample_rate,
            "block": self._block,
            "columns": self._width,
            "rows": self._height,
            "fps": self._fps,
            "signals": layout,
            "signal_count": self._signal_count,
            "bars": self._bars,
            "bar_hz": self._bar_hz(),
            "frames_per_chunk": FRAMES_PER_CHUNK,
            "window": self._window_size(self._runtime, self._shown),
        }, b"")

    # -- setting up ------------------------------------------------------------
    def _build(self) -> Any:
        runtime = _runtime_class()(
            sample_rate=self.sample_rate,
            width=self._width,
            height=self._height,
            **_analyzer_values(self._job.get("analyzer") or {}),
        )
        snapshot = _snapshot(runtime)
        document = _document(self._job.get("structure") or snapshot["structure"])
        overrides = self._job.get("layer") or {}
        if overrides:
            layer = next((each for each in document["layers"] if each["layer_type"] == BARS_LAYER), None)
            if layer is None:
                raise PipelineError("These layers have no bars to set.")
            known = layer["settings"]
            layer["settings"] = {**known, **{k: v for k, v in overrides.items() if k in known}}
        reply = json.loads(runtime.handle("command", json.dumps({
            "expected_revision": snapshot["revision"],
            "command": {"operation": "action", "action": "structure.set", "args": document},
        })))
        if "error" in reply:
            raise PipelineError(reply["error"]["message"])
        runtime._active_plan.begin_frame()  # the new layers are staged until a frame starts
        return runtime

    def _start_signals(self, runtime: Any) -> Any:
        """The hit and level detector's view, or None in a version without one."""
        self._signal_count = 0
        activate = getattr(runtime.audio, "set_signals_active", None)
        if activate is None:
            return None
        activate(True)
        from core.music_signals import SIGNAL_COUNT

        self._signal_count = SIGNAL_COUNT
        return runtime.audio.signals_view()

    @staticmethod
    def _shown_analyzer(runtime: Any) -> Any:
        plan = runtime._active_plan.active
        shown = getattr(plan, "_shown_analyzer", None)
        return runtime.audio if shown is None or not hasattr(shown, "read_levels") else shown

    @staticmethod
    def _record(runtime: Any, analyzer: Any) -> Any:
        token = getattr(analyzer, "_token", None) or runtime.audio._primary_projection_token
        return runtime.audio._projection_record(token)

    def _plan(self, runtime: Any, analyzer: Any) -> Any:
        return self._record(runtime, analyzer).plan

    def _window_size(self, runtime: Any, analyzer: Any) -> int:
        return len(self._plan(runtime, analyzer).window)

    def _bar_hz(self) -> list:
        """Each bar's middle, in Hz; None for bars with no FFT bin and for notes."""
        plan = self._plan(self._runtime, self._shown)
        if getattr(plan, "notes", None) is not None:
            return [None] * len(plan.bar_floor)
        hz = self.sample_rate / plan.fft_size
        return [round(float(np.mean(bins)) * hz, 1) if len(bins) else None for bins in plan.bin_indices]

    # -- running ---------------------------------------------------------------
    def _samples_at(self, first: int, count: int) -> np.ndarray:
        """``count`` samples from ``first`` on, with silence outside the clip."""
        out = np.zeros(count, dtype=np.float32)
        start, stop = max(0, first), min(len(self._samples), first + count)
        if stop > start:
            out[start - first : stop - first] = self._samples[start:stop]
        return out

    def advance(self, seconds: float) -> bool:
        """Work for about ``seconds``; False once the clip is finished."""

        if self.finished:
            return False
        now = sound_clock.real_perf_counter
        until = now() + seconds
        size, rate = self._block, self.sample_rate
        while self._next_block < self._blocks:
            index = self._next_block
            block = self._samples_at(index * size, size)
            heard = (index + 1) * size
            CLOCK.set_elapsed(heard / rate)
            started = now()
            published = self._runtime.push_block(block)
            cost = now() - started
            if published:
                self._rows.append(self._row(heard, cost))
            self._next_block += 1
            while self._next_frame / self._fps <= heard / rate:
                started = now()
                self._runtime.render_frame()
                self._render_seconds += now() - started
                self._frames.append(self.canvas.pixels.tobytes())
                self._next_frame += 1
                if len(self._frames) == FRAMES_PER_CHUNK:
                    self._send_frames()
            if now() >= until:
                break
        done = self._next_block >= self._blocks
        self._send_steps()
        if done:
            self._send_frames()
            self.finished = True
        self._emit({
            "type": "done" if done else "progress",
            "until": min(self._next_block * size, len(self._samples)) / rate,
            "frames": self._next_frame,
            "render_ms": 1000 * self._render_seconds / max(1, self._next_frame),
        }, b"")
        return not done

    def _row(self, heard: int, cost: float) -> np.ndarray:
        row = np.zeros(2 + self._signal_count + self._bars, dtype=np.float32)
        row[:1].view(np.uint32)[0] = heard
        row[1] = cost * 1e6
        if self._signals is not None:
            values = self._signals.get_fft_magnitudes()
            if values is not None:
                row[2 : 2 + self._signal_count] = values
                self._signals.release_fft_magnitudes()
        bars = self._shown.get_fft_magnitudes()
        if bars is not None:
            row[2 + self._signal_count :] = bars
            self._shown.release_fft_magnitudes()
        return row

    def _send_steps(self) -> None:
        if self._rows:
            self._emit({"type": "steps", "count": len(self._rows)}, np.concatenate(self._rows).tobytes())
            self._rows = []

    def _send_frames(self) -> None:
        if self._frames:
            count = len(self._frames)
            self._emit(
                {"type": "frames", "first": self._first_frame, "count": count},
                zlib.compress(b"".join(self._frames), 1),
            )
            self._first_frame += count
            self._frames = []

    # -- looking inside --------------------------------------------------------
    def contents(self, heard: int) -> dict:
        """What the analyzer holds once it has heard ``heard`` samples.

        A second, idle runtime with the same settings hears only the sound its longest
        window can hold, up to that point, with its hops in the same places. So the
        values are the analyzer's own, and the run going on is not disturbed.
        """

        if self._probe is None:
            self._probe = self._build()
            self._start_signals(self._probe)
        probe, size = self._probe, self._block
        analyzer = self._shown_analyzer(probe)
        end = max(1, round(heard / size))
        cycle = max(1, LONGEST_WINDOW // size)
        count = 2 * cycle + (end - self._probe_blocks) % cycle
        plan = self._plan(probe, analyzer)
        audio_class = type(probe.audio)
        original = inspect.getattr_static(audio_class, "_project_into", None)
        seen: dict[str, Any] = {}
        index = end - count

        class Levels:
            """Stands in for the level meter: the bars before the floor is taken off."""

            armed = True

            @staticmethod
            def accumulate(bars: np.ndarray) -> None:
                seen["levels"] = np.array(bars)

        def capture(magnitudes: np.ndarray, own: Any, destination: np.ndarray, meter: Any = None) -> None:
            if own is not plan:
                original.__func__(magnitudes, own, destination, meter)
                return
            # A layer's own analysis can be slower than the blocks, so the last one counts.
            seen.update(magnitudes=np.array(magnitudes), heard=(index + 1) * size)
            original.__func__(magnitudes, own, destination, Levels)

        if isinstance(original, staticmethod):
            audio_class._project_into = staticmethod(capture)
        try:
            for index in range(end - count, end):
                probe.push_block(self._samples_at(index * size, size))
        finally:
            if isinstance(original, staticmethod):
                audio_class._project_into = original
        self._probe_blocks += count

        bars = analyzer.get_fft_magnitudes()
        bars = np.zeros(self._bars, np.float32) if bars is None else np.array(bars, dtype=np.float32)
        analyzer.release_fft_magnitudes()
        window = np.asarray(plan.window, dtype=np.float32)
        samples, copied = self._window_samples(
            probe, analyzer, seen.get("heard", end * size), len(window)
        )
        scale = float(getattr(plan, "spectrum_scale", 1.0))
        cycles = self._cycles(probe, analyzer)
        reply: dict[str, Any] = {
            "type": "contents",
            "heard": seen.get("heard", end * size),
            "window": len(window),
            "cycles": cycles,
            "fft_size": int(plan.fft_size),
            "from_analyzer": copied,
            "samples": _packed(samples),
            "shape": _packed(window),
            "bars": _packed(bars),
            "floor_db": _packed(_decibels(np.asarray(plan.bar_floor) * scale)),
        }
        if "levels" in seen:
            reply["level_db"] = _packed(_decibels(seen["levels"] * scale))
        if "magnitudes" in seen:
            reply["spectrum_db"] = _packed(_decibels(seen["magnitudes"] * 2.0 / float(np.sum(window))))
        return reply

    def _cycles(self, runtime: Any, analyzer: Any) -> int:
        analysis = getattr(self._record(runtime, analyzer), "analysis", None)
        if analysis is not None:
            return int(getattr(analysis, "cycles", 0))
        audio = runtime.settings.audio
        return int(audio.window_cycles) if getattr(audio, "analysis_method", "") == "per_frequency" else 0

    def _window_samples(self, runtime: Any, analyzer: Any, end: int, size: int) -> tuple[np.ndarray, bool]:
        """The samples in the window: the analyzer's own buffer where it can be read."""
        audio = runtime.audio
        own = getattr(self._record(runtime, analyzer), "analysis", None) is not None
        held = getattr(audio, "_history_buffer" if own else "_window_buffer", None)
        if held is None and not own and size == self._block:
            held = audio.latest_samples
        if held is not None and len(held) >= size:
            return np.array(held[-size:], dtype=np.float32), True
        return self._samples_at(end - size, size), False

    def close(self) -> None:
        self._runtime.close()
        if self._probe is not None:
            self._probe.close()


def _decibels(values: np.ndarray) -> np.ndarray:
    return 20.0 * np.log10(np.maximum(np.abs(values), 1e-7))


def _packed(values: np.ndarray) -> str:
    return base64.b64encode(np.asarray(values, dtype="<f4").tobytes()).decode("ascii")


class PipelineHost:
    """Answers the page's requests for one pipeline; the host calls ``work`` when idle."""

    def __init__(self, emit: Emit) -> None:
        self._emit = emit
        self._samples: np.ndarray | None = None
        self._run: PipelineRun | None = None
        self._run_id: Any = None

    def _emit_for_run(self, header: dict, payload: bytes) -> None:
        self._emit({**header, "run": self._run_id}, payload)

    def set_clip(self, samples: Any) -> None:
        raw = samples.to_py() if hasattr(samples, "to_py") else samples
        self._samples = np.frombuffer(raw, dtype=np.float32) if not isinstance(raw, np.ndarray) else raw

    def handle(self, request: Any) -> None:
        """One request, a mapping or its JSON; a problem becomes an ``error`` message."""
        request = json.loads(request) if isinstance(request, str) else request
        kind = request.get("type")
        try:
            if kind == "describe":
                self._emit({"type": "describe", **describe()}, b"")
            elif kind == "test-clip":
                samples, rate, truth = test_clip()
                self._emit({"type": "test-clip", "sample_rate": rate, "truth": truth}, samples.tobytes())
            elif kind == "run":
                self._end_run()
                if self._samples is None:
                    raise PipelineError("There is no clip yet.")
                # Every message says which run it is from, so the page can drop late ones.
                self._run_id = request["job"].get("id")
                self._run = PipelineRun(request["job"], self._samples, self._emit_for_run)
            elif kind == "contents":
                if self._run is not None:
                    reply = self._run.contents(int(request["heard"]))
                    self._emit_for_run({**reply, "id": request.get("id")}, b"")
        except Exception as exc:
            self._fail(exc)

    def work(self, seconds: float = 0.1) -> bool:
        """Go on with the run; False when there is nothing to do."""
        if self._run is None or self._run.finished:
            return False
        try:
            return self._run.advance(seconds)
        except Exception as exc:
            self._end_run()
            self._fail(exc)
            return False

    def _end_run(self) -> None:
        run, self._run = self._run, None
        if run is not None:
            run.close()

    def _fail(self, exc: Exception) -> None:
        text = str(exc) if isinstance(exc, PipelineError) else f"{type(exc).__name__}: {exc}"
        self._emit_for_run({"type": "error", "message": text}, b"")
