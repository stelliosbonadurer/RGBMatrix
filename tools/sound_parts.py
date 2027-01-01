#!/usr/bin/env python3
"""Learn what tells drums from held sounds, and score how well the program splits them.

Both need a folder of songs with separate tracks, as ``.stem.mp4`` files whose streams are the
mix, drums, bass, the rest, and voices. MUSDB18's are, and its free 7 second excerpts are enough
(https://zenodo.org/records/3270814). No sound is in this repository; ADR-0024 says what was
used. It runs on a computer with ``ffmpeg``, not on the Pi, and ``learn`` also needs PyTorch, which
the program doesn't.

    python tools/sound_parts.py learn FOLDER   # writes core/sound_parts_table.py, in about 10 minutes
    .venv/bin/python tools/sound_parts.py score FOLDER [--room]

Keep the songs for ``score`` in another folder than those for ``learn``.
"""

from __future__ import annotations

import argparse
import base64
from concurrent.futures import ProcessPoolExecutor
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import textwrap
import time
import types

if "learn" not in sys.argv:
    for _name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
        os.environ.setdefault(_name, "1")  # the songs run side by side instead

import numpy as np  # noqa: E402  (after the settings of its threads)

PROGRAM = Path(__file__).resolve().parents[1] / "my_programs" / "fft_program"
TABLE = PROGRAM / "core" / "sound_parts_table.py"
RATE, LONGEST = 44_100, 8192
LENGTH = 300_000  # samples of each song, 6.8 s
UNITS = 64  # of the network
CLIPS, TOGETHER = 4000, 8  # mixed for learning, and so many at once
STEPS = 2800
SKIP = 0.5  # seconds before the scores count
sys.path.insert(0, str(PROGRAM))
sys.modules.setdefault("sounddevice", types.ModuleType("sounddevice"))  # the program imports it


def songs(folder: Path) -> list[Path]:
    return sorted(folder.rglob("*.stem.mp4"))


def read(path: Path) -> np.ndarray:
    """Drums, bass, the rest, and voices."""
    tracks = np.zeros((4, LENGTH), np.float32)
    for index in range(4):
        command = ["ffmpeg", "-v", "error", "-i", str(path), "-map", f"0:{index + 1}", "-ac", "1", "-ar", str(RATE), "-f", "f32le", "-"]
        sound = np.frombuffer(subprocess.run(command, capture_output=True, check=True).stdout, np.float32)[:LENGTH]
        tracks[index, :len(sound)] = sound
    return tracks


def read_all(folder: Path) -> np.ndarray:
    with ProcessPoolExecutor(6) as pool:
        return np.stack(list(pool.map(read, songs(folder))))


def through_a_room(parts: np.ndarray, seed: int) -> np.ndarray:
    """Drums and the rest, each through the room of ``tools/beats.py``, its noise with the rest."""
    random, tail = np.random.default_rng(seed), RATE // 2
    echo = random.standard_normal(tail) * 10 ** (-6 * np.arange(tail) / RATE) * 0.02
    echo[0] = 1.0
    echo[int(0.002 * RATE):int(0.02 * RATE)] *= 2
    size = parts.shape[-1] + tail
    hertz = np.maximum(np.fft.rfftfreq(size, 1 / RATE), 1.0)
    room = np.fft.rfft(echo, size) / np.sqrt(1 + (90 / hertz) ** 4) / np.sqrt(1 + (hertz / 9000) ** 4)
    heard = np.fft.irfft(np.fft.rfft(parts, size) * room, size)[:, :parts.shape[-1]]
    noise = np.cumsum(random.standard_normal(parts.shape[-1]))
    noise -= np.convolve(noise, np.ones(441) / 441, "same")
    heard[1] += noise * heard.sum(0).std() / noise.std() * 10 ** (-15 / 20)
    return heard.astype(np.float32)


# ---- learn -----------------------------------------------------------------------------------
_TRACKS: np.ndarray | None = None


def _take_tracks(path: str) -> None:
    global _TRACKS
    _TRACKS = np.load(path, mmap_mode="r")


def _mix(seed: int) -> np.ndarray:
    """One made-up mix: the bands' power of its drums, its rest, and both, and the short window's."""
    from core import sound_parts as parts

    assert _TRACKS is not None
    random = np.random.default_rng(seed)
    first = int(random.integers(len(_TRACKS)))
    other = first if random.random() < 0.5 else int(random.integers(len(_TRACKS)))
    sound = np.zeros((2, LENGTH), np.float32)
    if random.random() > 0.08:
        sound[0] = _TRACKS[first, 0] * 10 ** (random.uniform(-9, 5) / 20)
    for track in range(1, 4):
        if random.random() > 0.12:
            sound[1] += _TRACKS[other, track] * 10 ** (random.uniform(-8, 4) / 20)
    sound[1] = np.roll(sound[1], int(random.integers(RATE)))
    if random.random() < 0.4:
        sound = through_a_room(sound, seed)
    sound *= 10 ** (random.uniform(-35, 0) / 20)
    ends = np.arange(LONGEST, LENGTH + 1, parts.STEP)

    def bands(samples: np.ndarray, window: int, count: int, lowest: float) -> np.ndarray:
        cut = np.lib.stride_tricks.sliding_window_view(samples, window)[ends - window]
        return np.abs(np.fft.rfft(cut * np.hanning(window))) ** 2 @ parts.band_matrix(window, count, lowest, RATE)

    both = sound.sum(0)
    found = [bands(one, parts.LONG, parts.BANDS, parts.LOWEST) for one in (*sound, both)]
    found.append(bands(both, parts.SHORT, parts.SHORT_BANDS, parts.SHORT_LOWEST))
    return np.log10(np.concatenate(found, 1) + 1e-9).astype(np.float16)


def learn(folder: Path) -> tuple[dict[str, np.ndarray], int]:
    import torch

    from core import sound_parts as parts

    bands, size = parts.BANDS, 2 * (parts.BANDS + parts.SHORT_BANDS)
    with tempfile.TemporaryDirectory() as place:
        tracks = read_all(folder)
        count = len(tracks)
        np.save(f"{place}/tracks.npy", tracks)
        del tracks
        with ProcessPoolExecutor(6, initializer=_take_tracks, initargs=(f"{place}/tracks.npy",)) as pool:
            clips = np.stack(list(pool.map(_mix, range(CLIPS), chunksize=20)))
    print(f"mixed {len(clips)} clips from {count} songs", flush=True)

    torch.manual_seed(1)
    random = np.random.default_rng(1)
    enter, unit = torch.nn.Linear(size, UNITS), torch.nn.GRU(UNITS, UNITS, batch_first=True)
    leave = torch.nn.Linear(2 * UNITS, bands)
    every = [*enter.parameters(), *unit.parameters(), *leave.parameters()]
    optimizer = torch.optim.Adam(every, 3e-3)
    losses: list[float] = []
    for step in range(STEPS):
        for group in optimizer.param_groups:
            group["lr"] = 3e-3 * min(1.0, (1 - step / STEPS) * 1.6) + 2e-5
        # Some miss every second step, as a late worker or longer capture blocks do.
        skip = 1 + int(random.random() < 0.3)
        chosen = clips[np.sort(random.choice(len(clips), 16, replace=False)), ::skip].astype(np.float32)
        drums, rest, both, short = (10 ** chosen[..., a:b] for a, b in (
            (0, bands), (bands, 2 * bands), (2 * bands, 3 * bands), (3 * bands, None)))
        long_log, short_log = np.log10(both + 1e-7), np.log10(short + 1e-8)
        level, part = long_log.mean(-1), skip * parts.STEP / RATE / parts.LEVEL_SECONDS
        for at in range(1, level.shape[1]):
            level[:, at] = level[:, at - 1] * (1 - part) + level[:, at] * part
        change = [np.diff(one, axis=1, prepend=one[:, :1]) * 2 for one in (long_log, short_log)]
        heard = np.concatenate([long_log - level[..., None], short_log - level[..., None], *change], -1)
        new = torch.tanh(enter(torch.from_numpy(heard.astype(np.float32))))
        share = torch.sigmoid(leave(torch.cat([new, unit(new)[0]], -1)))
        usual = both.mean((1, 2), keepdims=True) + 1e-9
        drums, rest, both = (torch.from_numpy((one / usual).astype(np.float32)) for one in (drums, rest, both))
        # Quiet sound counts too: the fourth root of a power is near what a bar shows.
        loss = sum((((cut * both + 1e-6) ** 0.25 - (true + 1e-6) ** 0.25)[:, 60 // skip:] ** 2).mean()
                   for cut, true in ((share, drums), (1 - share, rest)))
        optimizer.zero_grad()
        loss.backward()
        torch.nn.utils.clip_grad_norm_(every, 1.0)
        optimizer.step()
        losses.append(loss.item())
        if step % 200 == 199:
            print(f"step {step + 1}: {np.mean(losses[-200:]):.4f}", flush=True)
    found = {name: value.detach().numpy() for name, value in unit.named_parameters()}
    own, before = found["weight_ih_l0"], found["weight_hh_l0"]
    own_add, before_add = found["bias_ih_l0"], found["bias_hh_l0"]
    gates = slice(0, 2 * UNITS)
    return {
        "enter": enter.weight.detach().numpy().T, "enter_add": enter.bias.detach().numpy(),
        "turn": np.concatenate([own[gates], before[gates]], 1).T, "turn_add": (own_add + before_add)[gates],
        "new": own[2 * UNITS:].T, "new_add": own_add[2 * UNITS:],
        "old": before[2 * UNITS:].T, "old_add": before_add[2 * UNITS:],
        "leave": leave.weight.detach().numpy().T, "leave_add": leave.bias.detach().numpy(),
    }, count


def write_table(numbers: dict[str, np.ndarray], count: int) -> None:
    shapes = "".join(f'    ("{name}", {value.shape}),\n' for name, value in numbers.items())
    data = b"".join(value.astype("<f2").tobytes() for value in numbers.values())
    lines = "\n".join(textwrap.wrap(base64.b85encode(data).decode(), 118))
    TABLE.write_text(
        '"""The numbers of the network that tells drums from held sounds (ADR-0024).\n\n'
        f"Written by ``tools/sound_parts.py learn`` from {count} songs with separate tracks, mixed anew and partly\n"
        "through a made-up room. ``sound_parts.py`` says what they do. The songs are 7 second excerpts from\n"
        "MUSDB18 (Rafii, Liutkus, Stöter, Mimilakis, and Bittner, https://doi.org/10.5281/zenodo.1117372), which\n"
        "is for non-commercial, educational use; none of their sound is here. Learn them from other songs\n"
        'for any other use.\n"""\n\n'
        "import base64\n\nimport numpy as np  # type: ignore\n\n"
        f"_SHAPES = (\n{shapes})\n\n\n"
        "def weights() -> dict[str, np.ndarray]:\n"
        '    """Each set of numbers by its name."""\n'
        '    numbers = np.frombuffer(base64.b85decode("".join(_DATA.split())), dtype="<f2").astype(np.float32)\n'
        "    found, start = {}, 0\n"
        "    for name, shape in _SHAPES:\n"
        "        size = int(np.prod(shape))\n"
        "        found[name] = numbers[start:start + size].reshape(shape)\n"
        "        start += size\n"
        "    return found\n\n\n"
        f'# Two bytes for each number, as text.\n_DATA = r"""\n{lines}\n"""\n',
        encoding="utf-8",
    )


# ---- score -----------------------------------------------------------------------------------
def _score(job: tuple[Path, bool, int, float]) -> np.ndarray | None:
    """For one song: what each view shows of the drums and of the rest, and how like the truth it is."""
    from core.layer_analysis import SharedSpectra
    from core.sound_parts import CUT, DRUMS, HELD, STEP, SoundParts

    path, room, window, strength = job
    tracks = read(path)
    sound = np.stack([tracks[0], tracks[1:].sum(0)])
    if room:
        sound = through_a_room(sound, sum(path.stem.encode()))
    spectra, model = SharedSpectra(LONGEST), SoundParts(RATE, STEP, LONGEST)
    hann = np.hanning(window)
    hertz = np.fft.rfftfreq(LONGEST, 1 / RATE)
    cuts = np.searchsorted(hertz, np.geomspace(60, 12000, 65))
    cuts[1:] = np.maximum(cuts[1:], cuts[:-1] + 1)
    both, bars = sound.sum(0), []
    for count in range(LONGEST // STEP, LENGTH // STEP + 1):
        end = count * STEP
        spectra.load(both[end - LONGEST:end], count)
        model.hear(spectra, count)
        if count < (LONGEST + SKIP * RATE) // STEP or count % 2:
            continue
        true = np.abs(np.fft.rfft(sound[:, end - window:end] * hann, LONGEST))
        mixed = np.abs(spectra.spectrum(window))
        drums, held = (model.gains(part, CUT * strength) for part in (DRUMS, HELD))
        lines = (true[0], true[1], drums * true[0], drums * true[1], held * true[1], held * true[0], drums * mixed, held * mixed)
        bars.append([np.sqrt(np.add.reduceat(line * line, cuts[:-1])) for line in lines])
    drums, rest, *shown, drum_view, held_view = np.moveaxis(np.array(bars), 1, 0)
    if min(drums.mean(), rest.mean()) < 0.03 * max(drums.mean(), rest.mean()):
        return None
    like = [np.corrcoef(a.ravel(), b.ravel())[0, 1] for a, b in ((drum_view, drums), (held_view, rest))]
    return np.array([100 * one.sum() / of.sum() for one, of in zip(shown, (drums, rest, rest, drums))] + like)


def score(folder: Path, room: bool, windows: list[int], strength: float) -> None:
    print("window | drum view: drums, rest, likeness | held view: rest, drums, likeness")
    with ProcessPoolExecutor(6) as pool:
        for window in windows:
            jobs = [(path, room, window, strength) for path in songs(folder)]
            found = np.array([one for one in pool.map(_score, jobs) if one is not None])
            a, b, c, d, e, f = found.mean(0)
            print(f"{window:6d} | {a:3.0f} % {b:3.0f} % {e:.2f} | {c:3.0f} % {d:3.0f} % {f:.2f}   ({len(found)} songs)")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("do", choices=("learn", "score"))
    parser.add_argument("folder", type=Path)
    parser.add_argument("--room", action="store_true")
    parser.add_argument("--windows", type=int, nargs="+", default=[512, 2048, 8192])
    parser.add_argument("--strength", type=float, default=0.5)
    chosen = parser.parse_args()
    if not songs(chosen.folder):
        parser.error("no .stem.mp4 files there")
    if chosen.do == "score":
        score(chosen.folder, chosen.room, chosen.windows, chosen.strength)
        return 0
    began = time.monotonic()
    write_table(*learn(chosen.folder))
    print(f"wrote {TABLE.name} after {time.monotonic() - began:.0f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
