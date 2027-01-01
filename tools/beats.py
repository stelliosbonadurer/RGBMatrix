#!/usr/bin/env python3
"""Learn what sound does at each place in a beat, and score the program's beat tracker.

Both need folders with recordings and, for each one, a text file of the same name ending in
``.beats``, whose lines start with the seconds of a beat. Neither sound nor marks are in this
repository; docs/plans/colors-and-themes/music-moves-colors.md says which were used. It runs on a
computer with ``ffmpeg``, not on the Pi, and feeds the program's own ``AudioProcessor``.

    .venv/bin/python tools/beats.py learn FOLDER   # writes core/beat_table.py
    .venv/bin/python tools/beats.py score FOLDER   # tables of how many beats are right

``--room`` plays them through a made-up small speaker, living room, and microphone. ``learn``
always takes every recording both ways.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
import contextlib
import functools
import io
import os
from pathlib import Path
import subprocess
import sys
import types
from typing import Any

for _name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
    os.environ.setdefault(_name, "1")  # the recordings run side by side instead

import numpy as np  # noqa: E402  (after the settings of its threads)

PROGRAM = Path(__file__).resolve().parents[1] / "my_programs" / "fft_program"
TABLE = PROGRAM / "core" / "beat_table.py"
RATE, PARTS = 44_100, 16
SKIP = 6.0  # seconds before the scores count
NEAR = 0.07  # seconds from a marked beat


def _core() -> Any:
    sys.modules.setdefault("sounddevice", types.ModuleType("sounddevice"))
    if str(PROGRAM) not in sys.path:
        sys.path.insert(0, str(PROGRAM))
    from config.settings import AudioSettings, FrequencySettings, SensitivitySettings
    from core import audio, beat_tracker

    return AudioSettings, FrequencySettings, SensitivitySettings, audio, beat_tracker


def read(path: Path) -> np.ndarray:
    command = ["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(RATE), "-f", "f32le", "-"]
    return np.frombuffer(subprocess.run(command, capture_output=True, check=True).stdout, np.float32)


def through_a_room(samples: np.ndarray, seed: int) -> np.ndarray:
    """No deep bass, half a second of reverberation, noise 15 dB below, and quiet."""
    random, tail = np.random.default_rng(seed), RATE // 2
    echo = random.standard_normal(tail) * 10 ** (-6 * np.arange(tail) / RATE) * 0.02
    echo[0] = 1.0
    echo[int(0.002 * RATE):int(0.02 * RATE)] *= 2
    size = len(samples) + tail
    hertz = np.maximum(np.fft.rfftfreq(size, 1 / RATE), 1.0)
    spectrum = np.fft.rfft(samples, size) * np.fft.rfft(echo, size)
    spectrum *= 1 / np.sqrt(1 + (90 / hertz) ** 4) / np.sqrt(1 + (hertz / 9000) ** 4)
    heard = np.fft.irfft(spectrum, size)[:len(samples)]
    noise = np.cumsum(random.standard_normal(len(samples)))
    noise -= np.convolve(noise, np.ones(441) / 441, "same")
    heard += noise * heard.std() / noise.std() * 10 ** (-15 / 20)
    return (heard * 0.02).astype(np.float32)


def listen(samples: np.ndarray, **audio: Any) -> tuple[np.ndarray, np.ndarray]:
    """What the tracker had at each of its times: (seconds, the three numbers) and
    (seconds, place, length of a beat, confidence)."""
    AudioSettings, FrequencySettings, SensitivitySettings, module, _tracker = _core()
    device = {"name": "recording", "default_samplerate": RATE}
    module.sd.query_devices = lambda *_args, **_more: device
    settings = AudioSettings(**{"capture_block_size": 256, **audio})
    owner = module.AudioProcessor(settings, FrequencySettings(), SensitivitySettings(), 64)
    with contextlib.redirect_stdout(io.StringIO()):
        owner.setup()
    clock = [0.0]
    tracker = owner.beats
    tracker.clock = lambda: clock[0]
    heard: list[tuple[float, ...]] = []
    known: list[tuple[float, ...]] = []
    take = tracker._onsets.take

    def noted() -> np.ndarray:
        numbers = take()
        heard.append((clock[0] - tracker._behind, *numbers))
        return numbers

    tracker._onsets.take = noted
    size = settings.callback_size
    last = None
    for start in range(0, len(samples) - size + 1, size):
        clock[0] = (start + size) / RATE
        tracker.want()
        owner._audio_callback(samples[start:start + size].reshape(-1, 1), size, None, None)
        owner._process_latest_samples_once()
        beat = tracker.beat
        if beat is not None and beat is not last:
            known.append((beat.at, beat.place, beat.seconds, beat.confidence))
            last = beat
    return np.array(heard), np.array(known)


def marks_of(path: Path) -> np.ndarray:
    lines = path.with_suffix(".beats").read_text().splitlines()
    return np.sort(np.array([float(line.split()[0]) for line in lines if line.strip()]))


def recordings(folder: Path) -> list[Path]:
    """Those with marks for more than eight beats."""
    return [path for path in sorted(folder.rglob("*"))
            if path.suffix.lower() in (".wav", ".mp3", ".flac", ".m4a", ".ogg")
            and path.with_suffix(".beats").exists() and len(marks_of(path)) > 8]


def _run(path: Path, room: bool, audio: dict[str, Any]) -> tuple[np.ndarray, np.ndarray, float]:
    samples = read(path)
    if room:
        samples = through_a_room(samples, sum(path.stem.encode()))
    return (*listen(samples, **audio), len(samples) / RATE)


def run_all(paths: list[Path], room: bool, audio: dict[str, Any] | None = None) -> list[Any]:
    with ProcessPoolExecutor(max(1, (os.cpu_count() or 2) - 2)) as pool:
        return list(pool.map(functools.partial(_run, room=room, audio=audio or {}), paths, chunksize=4))


# ---- learn -----------------------------------------------------------------------------------
def learn(paths: list[Path]) -> tuple[np.ndarray, np.ndarray]:
    """The mean and spread of the three numbers at each place between two marked beats."""
    found: list[list[np.ndarray]] = [[] for _ in range(PARTS)]
    for room in (False, True):
        for path, (heard, _known, _length) in zip(paths, run_all(paths, room)):
            marks, times = marks_of(path), heard[:, 0]
            before = np.searchsorted(marks, times, "right") - 1
            good = (before >= 0) & (before < len(marks) - 1) & (times > 2)
            before = before[good]
            place = (times[good] - marks[before]) / (marks[before + 1] - marks[before])
            part = np.floor(place * PARTS + 0.5).astype(int) % PARTS
            for index in range(PARTS):
                found[index].append(heard[good][part == index, 1:])
    groups = [np.concatenate(group) for group in found]
    return (np.stack([group.mean(0) for group in groups]),
            np.stack([np.cov(group.T) for group in groups]) + 1e-3 * np.eye(3))


def write_table(mean: np.ndarray, covariance: np.ndarray, count: int) -> None:
    def rows(values: np.ndarray) -> str:
        if values.ndim == 1:
            return "(" + ", ".join(f"{value:.4f}" for value in values) + ")"
        return "(" + ", ".join(rows(value) for value in values) + ")"

    def block(name: str, values: np.ndarray) -> str:
        return f"{name} = (\n" + "".join(f"    {rows(value)},\n" for value in values) + ")\n"

    TABLE.write_text(
        '"""How much bass, middle, and treble rise at each sixteenth of a beat, the beat itself first.\n\n'
        f"Written by ``tools/beats.py learn`` from {count} recordings with marked beats, each as it is and\n"
        'through a made-up room. ``beat_tracker.py`` says what the numbers are.\n"""\n\n'
        + block("MEAN", mean) + "# How they vary there, and with each other.\n" + block("COVARIANCE", covariance))


# ---- score -----------------------------------------------------------------------------------
def levels(marks: np.ndarray) -> list[np.ndarray]:
    """The marked beats, and the other ways to count them: twice, half, off the beat, in threes."""
    step = np.diff(marks)
    return [marks, np.sort(np.append(marks, marks[:-1] + step / 2)), marks[::2], marks[1::2], marks[:-1] + step / 2,
            marks[::3], marks[1::3], marks[2::3],
            np.sort(np.concatenate([marks, marks[:-1] + step / 3, marks[:-1] + 2 * step / 3]))]


def right(beats: np.ndarray, marks: np.ndarray) -> np.ndarray:
    """Which beats are in place and at the right distance from the one before, at the excerpt's best level."""
    best = np.zeros(len(beats), dtype=bool)
    for level in levels(marks):
        if len(level) < 2 or len(beats) < 2:
            continue
        nearest = np.abs(level[None] - beats[:, None]).argmin(1)
        apart = np.gradient(level)[nearest]
        good = (np.abs(level[nearest] - beats) < np.minimum(NEAR, 0.175 * apart)) & (
            np.abs(np.gradient(beats) - apart) < 0.175 * apart)
        best = good if good.sum() > best.sum() else best
    return best


def beats_in(known: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The times of the beats that a listener would be shown, and the confidence then. As
    ``BeatClock`` does, it counts none within half a beat of the last."""
    times, confidence, last = [], [], -99.0
    number = np.floor(known[0, 1])
    for at, place, seconds, sure in known:
        if np.floor(place) != number:
            when = at - (place - np.floor(place)) * seconds
            if at - last >= 0.5 * seconds:
                times.append(when)
                confidence.append(sure)
                last = at
            number = np.floor(place)
    return np.array(times), np.array(confidence)


def score(paths: list[Path], room: bool, sure: float, audio: dict[str, Any] | None = None) -> dict[str, float]:
    shown = good = every = 0
    exact, either, first, f_scores = [], [], [], []
    styles: dict[str, list[int]] = {}
    for path, (_heard, known, length) in zip(paths, run_all(paths, room, audio)):
        marks = marks_of(path)
        end = min(length, marks[-1] + 0.5)
        beats, confidence = beats_in(known)
        confident = known[known[:, 3] >= sure, 0]
        first.append(confident[0] if len(confident) else np.inf)
        here = (beats >= SKIP) & (beats < end)
        inside = marks[(marks >= SKIP) & (marks < end)]
        if len(inside) < 4:
            continue
        fine, over = right(beats[here], marks), confidence[here] >= sure
        every, shown, good = every + len(fine), shown + over.sum(), good + (fine & over).sum()
        style = styles.setdefault(path.stem.split("__")[0] if "__" in path.stem else path.parent.name, [0, 0, 0])
        for index, value in enumerate((len(fine), over.sum(), (fine & over).sum())):
            style[index] += int(value)
        hits = len({int(np.abs(inside - beat).argmin()) for beat in beats[here] if np.abs(inside - beat).min() <= NEAR})
        f_scores.append(2 * hits / (here.sum() + len(inside)))
        if here.sum() > 2:
            ratio = np.median(np.diff(inside)) / np.median(np.diff(beats[here]))
            exact.append(abs(ratio - 1) < 0.06)
            either.append(min(abs(ratio / by - 1) for by in (1, 2, 0.5, 3, 1 / 3)) < 0.06)
    for name, (count, seen, fine_ones) in sorted(styles.items()):
        print(f"    {name:18s} shown {100 * seen / max(1, count):3.0f} %, of those right {100 * fine_ones / max(1, seen):3.0f} %")
    return {"recordings": len(f_scores), "beats right (F)": 100 * float(np.mean(f_scores)),
            "tempo exactly": 100 * float(np.mean(exact)), "or half, double": 100 * float(np.mean(either)),
            "beats shown": 100 * shown / every, "of those right": 100 * good / max(1, shown),
            "seconds until sure": float(np.median(first)), "never sure": 100 * float(np.mean(np.isinf(first)))}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("do", choices=("learn", "score"))
    parser.add_argument("folder", type=Path)
    parser.add_argument("--room", action="store_true")
    parser.add_argument("--separate", action="store_true", help="blocks of 512 samples, each all new")
    parser.add_argument("--sure", type=float, default=None, help="the least confidence of a beat that is shown")
    chosen = parser.parse_args()
    paths = recordings(chosen.folder)
    if not paths:
        parser.error("no recordings with .beats files there")
    if chosen.do == "learn":
        write_table(*learn(paths), len(paths))
        print(f"learned from {len(paths)} recordings; wrote {TABLE.name}")
        return 0
    sure = chosen.sure if chosen.sure is not None else _core()[-1].SURE
    audio = {"analysis_method": "separate", "capture_block_size": 512} if chosen.separate else {}
    for name, value in score(paths, chosen.room, sure, audio).items():
        print(f"{name:20s} {value:6.1f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
