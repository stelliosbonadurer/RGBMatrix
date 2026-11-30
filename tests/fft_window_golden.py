"""Golden 512-sample analysis reference (fft-analysis-window D-006, D-016).

The fixture ``tests/fixtures/analysis_window_golden.json`` pins the compiled
standard-analysis plan and the analyzer's bar outputs at the default 512-sample
window, as produced by a fixed commit (the accepted FFT baseline ``79dbe52``).
``test_fft_window_numerics`` recomputes every case with this same code on the
current tree and requires exact equality.

Regenerate only from the baseline commit, never from the tree under test:

    git worktree add /tmp/fft-golden 79dbe52
    .venv/bin/python tests/fft_window_golden.py \\
        --fft-root /tmp/fft-golden/my_programs/fft_program \\
        --source-commit 79dbe52 --out tests/fixtures/analysis_window_golden.json
    git worktree remove /tmp/fft-golden

Only APIs that already existed at ``79dbe52`` are used: ``config.settings``,
``StandardAnalysisCandidate.from_settings``, ``AudioProcessor`` with
``create_projection``, ``_audio_callback``, and ``_process_latest_samples_once``.
One processor per case runs the single-projection path (``_analyze_into``); one
processor per sample rate holding every case runs the shared-spectrum path.
"""

from __future__ import annotations

import argparse
import contextlib
from dataclasses import replace
import io
import json
from pathlib import Path
import subprocess
import sys
from types import ModuleType, SimpleNamespace
from typing import Any, Callable, Optional
from unittest import mock

import numpy as np

FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "analysis_window_golden.json"
NUM_BARS = 64
BLOCK_SIZE = 512
FFT_SIZE = 8192
REGENERATE_HINT = (
    "regenerate from the 79dbe52 baseline only, as the docstring of "
    "tests/fft_window_golden.py describes"
)
# Printed by the test on a mismatch.
REGENERATE_COMMAND = (
    "git worktree add /tmp/fft-golden 79dbe52 && .venv/bin/python "
    "tests/fft_window_golden.py --fft-root /tmp/fft-golden/my_programs/fft_program "
    "--source-commit 79dbe52 --out tests/fixtures/analysis_window_golden.json && "
    "git worktree remove /tmp/fft-golden"
)

# A non-flat floor curve: offsets at three positions, so bars take different floors.
FLOOR_POINTS = [
    {"position": 0.0, "offset_db": 6.0},
    {"position": 0.5, "offset_db": -3.0},
    {"position": 1.0, "offset_db": -12.0},
]


def case_specs() -> list[dict[str, Any]]:
    """Name, sample rate, and settings overrides for each golden case."""

    cases: list[dict[str, Any]] = [
        {"name": "default-44100", "sample_rate": 44_100, "overrides": {}},
        {"name": "default-48000", "sample_rate": 48_000, "overrides": {}},
    ]
    for aggregation in ("mean", "band_energy", "max"):
        for scale in ("log", "linear"):
            cases.append({
                "name": f"{aggregation}-{scale}",
                "sample_rate": 44_100,
                "overrides": {
                    "sensitivity.aggregation": aggregation,
                    "frequency.frequency_scale": scale,
                    # Full range rather than zoom, so linear and log both fill bars.
                    "frequency.zoom_mode": False,
                },
            })
    cases.append({
        "name": "floor-curve",
        "sample_rate": 44_100,
        "overrides": {
            "sensitivity.noise_floor_dbfs": -50.0,
            "sensitivity.floor_points": FLOOR_POINTS,
        },
    })
    return cases


def make_frames(sample_rate: int = 44_100) -> dict[str, list[float]]:
    """The fixed 512-sample input frames. Stored in the fixture, never regenerated
    by the test, so a change in NumPy's random streams can't move the reference."""

    n = np.arange(BLOCK_SIZE)
    rng = np.random.default_rng(20261129)
    bin_centred = 186 * sample_rate / FFT_SIZE  # FFT bin 186, about 1001 Hz
    frames = {
        "silence": np.zeros(BLOCK_SIZE),
        "full-scale-sine": np.sin(2 * np.pi * bin_centred * n / sample_rate),
        "tone-mix": (
            0.3 * np.sin(2 * np.pi * 220.5 * n / sample_rate)
            + 0.1 * np.sin(2 * np.pi * 1733.3 * n / sample_rate + 0.4)
            + 0.03 * np.sin(2 * np.pi * 5021.7 * n / sample_rate + 1.1)
        ),
        "noise": rng.standard_normal(BLOCK_SIZE) * 0.05,
    }
    return {
        name: [float(value) for value in samples.astype(np.float32)]
        for name, samples in frames.items()
    }


def _settings(modules: SimpleNamespace, overrides: dict[str, Any],
              audio_hook: Optional[Callable[[Any], Any]]) -> Any:
    settings = modules.Settings()
    for path, value in overrides.items():
        section, field = path.split(".")
        setattr(getattr(settings, section), field, value)
    if audio_hook is not None:
        settings.audio = audio_hook(settings.audio)
    return settings


def _processor(modules: SimpleNamespace, settings: Any, sample_rate: int) -> Any:
    device = {"name": "golden input", "default_samplerate": sample_rate}
    with mock.patch.object(
        modules.audio_module.sd, "query_devices", lambda *_a, **_k: device, create=True
    ), contextlib.redirect_stdout(io.StringIO()):
        processor = modules.AudioProcessor(
            settings.audio, settings.frequency, settings.sensitivity, NUM_BARS
        )
        processor.setup()
    return processor


def _feed(processor: Any, samples: np.ndarray) -> None:
    processor._audio_callback(samples.reshape(-1, 1), len(samples), None, None)
    if not processor._process_latest_samples_once():
        raise RuntimeError("the analyzer did not publish a result")


def _read(source: Any) -> list[float]:
    bars = source.get_fft_magnitudes()
    try:
        return [float(value) for value in bars]
    finally:
        source.release_fft_magnitudes()


def bin_ranges(bin_indices: Any) -> list[list[int]]:
    """Each bar's FFT bins as ``[start, stop)``; an empty bar is ``[0, 0]``.

    A bar's bins are contiguous by construction (one frequency interval), so the
    range is exact; anything else is refused rather than silently compressed.
    """

    ranges = []
    for bins in bin_indices:
        values = [int(i) for i in bins]
        if not values:
            ranges.append([0, 0])
            continue
        if values != list(range(values[0], values[-1] + 1)):
            raise RuntimeError("a bar's FFT bins are not contiguous")
        ranges.append([values[0], values[-1] + 1])
    return ranges


def _plan_document(plan: Any) -> dict[str, Any]:
    return {
        "fft_size": int(plan.fft_size),
        "aggregation": plan.aggregation,
        "spectrum_scale": float(plan.spectrum_scale),
        "bin_ranges": bin_ranges(plan.bin_indices),
        "bin_weights": [float(value) for value in plan.bin_weights],
        "bar_floor": [float(value) for value in plan.bar_floor],
    }


def compute(
    modules: SimpleNamespace,
    frames: dict[str, list[float]],
    audio_hook: Optional[Callable[[Any], Any]] = None,
) -> dict[str, Any]:
    """Plans and bar outputs for every case, from the modules of one checkout.

    ``modules`` holds ``Settings``, ``AudioProcessor``, and ``audio_module`` (the
    imported ``core.audio``). ``audio_hook`` maps each case's ``AudioSettings``
    before the processor is built; the test passes the D-009 resolver.
    """

    arrays = {name: np.asarray(values, dtype=np.float32) for name, values in frames.items()}
    specs = case_specs()
    window: Optional[list[float]] = None
    cases: list[dict[str, Any]] = []
    shared_groups: dict[int, list[tuple[dict[str, Any], Any]]] = {}
    for spec in specs:
        settings = _settings(modules, spec["overrides"], audio_hook)
        if settings.audio.block_size != BLOCK_SIZE:
            raise RuntimeError(f"golden cases are at {BLOCK_SIZE} samples")
        processor = _processor(modules, settings, spec["sample_rate"])
        plan = processor.active_plan
        plan_window = [float(value) for value in plan.window]
        if window is None:
            window = plan_window
        elif plan_window != window:
            raise RuntimeError(f"{spec['name']}: the Hann window differs between cases")
        single = {}
        for name, samples in arrays.items():
            _feed(processor, samples)
            single[name] = _read(processor)
        case = {
            "name": spec["name"],
            "sample_rate": spec["sample_rate"],
            "plan": _plan_document(plan),
            "single": single,
            "shared": {},
        }
        cases.append(case)
        shared_groups.setdefault(spec["sample_rate"], []).append((case, settings))

    # Shared spectrum: one processor per rate, the first case primary and every
    # other case a projection, so the worker takes its multi-projection branch.
    for sample_rate, members in shared_groups.items():
        first_case, first_settings = members[0]
        processor = _processor(modules, first_settings, sample_rate)
        sources = [(first_case, processor)]
        with contextlib.redirect_stdout(io.StringIO()):
            for case, settings in members[1:]:
                candidate = modules.StandardAnalysisCandidate.from_settings(
                    settings.audio, settings.frequency, settings.sensitivity, NUM_BARS
                )
                sources.append((case, processor.create_projection(candidate)))
        if len(sources) < 2:
            # One case at this rate: add a twin projection to force sharing.
            candidate = processor.analysis_candidate
            sources.append(({"shared": {}}, processor.create_projection(candidate)))
        for name, samples in arrays.items():
            _feed(processor, samples)
            for case, source in sources:
                case["shared"][name] = _read(source)

    return {
        "block_size": BLOCK_SIZE,
        "fft_size": FFT_SIZE,
        "num_bars": NUM_BARS,
        "window": window,
        "cases": cases,
    }


def dumps(value: Any, indent: int = 0) -> str:
    """JSON with objects indented and every list without objects on one line.

    Floats use ``repr``, which round-trips exactly, so the fixture is bit-exact.
    """

    pad = " " * indent
    if isinstance(value, dict):
        inner = ",\n".join(
            f"{pad} {json.dumps(key)}: {dumps(item, indent + 1)}"
            for key, item in value.items()
        )
        text = "{\n" + inner + "\n" + pad + "}"
    elif isinstance(value, list) and any(isinstance(item, dict) for item in value):
        inner = ",\n".join(f"{pad} {dumps(item, indent + 1)}" for item in value)
        text = "[\n" + inner + "\n" + pad + "]"
    else:
        text = json.dumps(value, separators=(",", ":"))
    return text + "\n" if indent == 0 else text


def load_modules(fft_root: Path) -> SimpleNamespace:
    """Import one checkout's FFT modules with a stand-in ``sounddevice``."""

    # The checkout's own root too, for anything core imports from it.
    sys.path[:0] = [str(fft_root), str(fft_root.resolve().parents[1])]
    sys.modules.setdefault("sounddevice", ModuleType("sounddevice"))
    from config.settings import Settings  # noqa: E402
    import core.audio as audio_module  # noqa: E402
    from core.analysis_plan import StandardAnalysisCandidate  # noqa: E402

    loaded = Path(audio_module.__file__).resolve()
    if fft_root.resolve() not in loaded.parents:
        raise RuntimeError(f"core.audio came from {loaded}, not {fft_root}")
    return SimpleNamespace(
        Settings=Settings,
        AudioProcessor=audio_module.AudioProcessor,
        StandardAnalysisCandidate=StandardAnalysisCandidate,
        audio_module=audio_module,
    )


def checkout_head_matches(fft_root: Path, commit: str) -> bool:
    """True when the checkout holding ``fft_root`` is a git checkout at ``commit``."""

    def rev(*args: str) -> Optional[str]:
        result = subprocess.run(
            ["git", "-C", str(fft_root), "rev-parse", *args],
            capture_output=True, text=True,
        )
        return result.stdout.strip() if result.returncode == 0 else None

    head = rev("HEAD")
    return head is not None and head == rev("--verify", f"{commit}^{{commit}}")


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--fft-root", type=Path, required=True,
                        help="my_programs/fft_program of the baseline checkout")
    parser.add_argument("--source-commit", required=True,
                        help="The baseline commit the checkout is at")
    parser.add_argument("--out", type=Path, default=FIXTURE_PATH)
    args = parser.parse_args(argv)
    if not checkout_head_matches(args.fft_root, args.source_commit):
        parser.error(f"{args.fft_root} is not a git checkout at {args.source_commit}")

    modules = load_modules(args.fft_root)
    frames = make_frames()
    document = {
        "description": (
            "Golden 512-sample FFT analysis reference (fft-analysis-window D-006, "
            "D-016): compiled plans and bar outputs from the baseline commit. "
            "Compared exactly by tests/test_fft_window_numerics.py; "
            + REGENERATE_HINT + "."
        ),
        "source_commit": args.source_commit,
        "numpy_version": np.__version__,
        "frames": frames,
        **compute(modules, frames),
    }
    args.out.write_text(dumps(document), encoding="utf-8")
    print(f"wrote {args.out} ({len(document['cases'])} cases)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
