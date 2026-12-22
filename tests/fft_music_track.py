"""A deterministic test track with known hits (the ground truth for onsets).

Copied from the music-automata M0 prototype (``synth.py``) for the M2 signal
criteria; keep it identical so results stay comparable with the prototype's.

120 bpm. Sections (seconds):
  A  0-8   kick only
  B  8-16  kick, 8th hats, a mid pad chord (sustained, no onsets)
  C 16-24  louder: kick, snare on 2 and 4, 16th hats, pad
  D 24-29  silence
  E 29-35  quiet (-12 dB): 16th hats and a soft snare
  F 35-40  kick and snare fading to nothing
Ground truth: kick -> bass, snare -> mid and treble, hat -> treble.
"""

from __future__ import annotations

import numpy as np

SR = 44100

SECTIONS = [("A kick", 0, 8), ("B +hats+pad", 8, 16), ("C full, loud", 16, 24),
            ("D silence", 24, 29), ("E quiet hats", 29, 35), ("F fade", 35, 40)]


def synth(seconds: float = 40.0, sr: int = SR, seed: int = 1):
    rng = np.random.default_rng(seed)
    n = int(seconds * sr)
    out = np.zeros(n, np.float32)
    truth: list[tuple[float, str]] = []

    def add(sig, t, gain):
        i = int(t * sr)
        j = min(n, i + len(sig))
        if i < n:
            out[i:j] += gain * sig[: j - i]

    tk = np.arange(int(0.35 * sr)) / sr
    kick = np.sin(2 * np.pi * np.cumsum(45 + 75 * np.exp(-tk * 25)) / sr) * np.exp(-tk * 9)
    kick[:44] *= np.linspace(0, 1, 44)  # 1 ms fade-in, like a real sample start
    ts = np.arange(int(0.25 * sr)) / sr
    noise = np.diff(rng.standard_normal(len(ts) + 1))
    snare = 0.5 * noise / np.abs(noise).max() * np.exp(-ts * 22) + 0.5 * np.sin(2 * np.pi * 190 * ts) * np.exp(-ts * 30)
    th = np.arange(int(0.06 * sr)) / sr
    hn = np.diff(rng.standard_normal(len(th) + 2), 2)
    hat = hn / np.abs(hn).max() * np.exp(-th * 80)

    for sig in (kick, snare, hat):  # 5 ms fade-out: a hard cut clicks
        sig[-220:] *= np.linspace(1, 0, 220)

    beat = 0.5
    for i in range(int(seconds / (beat / 4))):
        t = i * beat / 4
        q = i % 16  # sixteenth within the bar
        on_beat, eighth = q % 4 == 0, q % 2 == 0
        snare_beat = q in (4, 12)
        if t < 8:
            g, kicks, snares, hats = 1.0, on_beat, False, False
        elif t < 16:
            g, kicks, snares, hats = 1.0, on_beat, False, eighth
        elif t < 24:
            g, kicks, snares, hats = 2.0, on_beat, snare_beat, True
        elif t < 29:
            continue
        elif t < 35:
            g, kicks, snares, hats = 0.25, False, snare_beat, True
        else:
            g, kicks, snares, hats = max(0.0, (40 - t) / 5), on_beat, snare_beat, False
        if g <= 0.02:
            continue
        if kicks:
            add(kick, t, 0.45 * g); truth.append((t, "bass"))
        if snares:
            add(snare, t, 0.30 * g); truth += [(t, "mid"), (t, "treble")]
        if hats:
            add(hat, t, (0.10 if eighth else 0.06) * g); truth.append((t, "treble"))

    # Sustained mid pad (A minor-ish), 1 s attack and release, sections B and C.
    t0, t1 = 8.0, 24.0
    tp = np.arange(int((t1 - t0) * sr)) / sr
    env = np.minimum(1, np.minimum(tp / 1.0, (t1 - t0 - tp) / 1.0)) * np.where(tp > 8, 2.0, 1.0)
    pad = sum(np.sin(2 * np.pi * f * tp) for f in (440, 523.25, 659.25)) / 3
    add(pad * env, t0, 0.05)

    peak = np.abs(out).max()
    if peak > 0.95:
        out *= 0.95 / peak
    return out, sorted(truth)
