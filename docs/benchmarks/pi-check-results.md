# Pi check results, 2026-11-21 to 2026-12-22

Numbers from routine Pi checks and small measurements after the modular runtime was
built. Most are **report-only**: they came from a check meant to prove a commit runs,
not from a planned comparison. They show where costs lie, but none of them chose a
design on its own. USB mic and the [reference environment](README.md#reference-environment)
unless stated.

## Shared spectrum projections (fft-modular-runtime M7, 2026-11-22)

300 s runs; gates passed: one stream, one ALSA capture, exactly one rFFT per audio
generation, ≥ 97.5% coverage, no worker failures or throttling.

| Configuration | Commit | Swap FPS | Unique FPS | Result-age p95 |
| --- | --- | ---: | ---: | ---: |
| One layer, `direct` | `23e4935` | 102.1 | 59.9 | 23.23 ms |
| Two layers, one shared range, `direct` | `23e4935` | 96.8 | 58.6 | 23.01 ms |
| Two ranges (80–1950 / 2000–6300 Hz), `direct` | `981b36d` | 78.5 | 69.4 | 19.07 ms |
| Two ranges, `pillow-bulk` | `981b36d` | 71.4 | 65.6 | 18.72 ms |

With two projections about 35% of frames miss the ~9.9 ms refresh (two layers on one
projection: about 8%). The user accepted it by eye. The cause was never profiled; the
per-projection Python bin loop is the main suspect
([roadmap](../roadmap.md#fft-performance)).

## Bluetooth input (bluetooth-audio-input, `cfb00c9`, 2026-11-21)

Five-minute protected run, four legs (USB `direct` and `pillow-bulk` 60 s each,
Bluetooth `direct` and `pillow-bulk` 90 s each), all gates passed. Bluetooth
result-age p95: 16.107 ms (`direct`) and 16.027 ms (`pillow-bulk`) against 23.22 ms.

## Level controls (fft-level-controls M5, `7b2cf90`, 2026-11-27)

- `direct` gate check passed. A stress config (band-energy aggregation, spread 4) ran
  at 21.2 ms p95 result age against 23.22 ms: little margin.
- A low-rate run (`sleep_delay` 45 ms, about 19 FPS) failed the result-age gate;
  below refresh rate, result age rises by about the VSync wait (inference).
- `pillow-bulk` failed the result-age gate: 26.5 ms at 71 FPS on a lit panel, against
  19.3 ms at 100 FPS at `6e48874` on a dark one. Cause unproven; parity deferred.
- Observation: `direct` swapped at 116–122 FPS with about 60 unique content frames per
  second, higher than the ~104 FPS of earlier one-layer runs. The cause of the
  difference wasn't established.

## Live FPS counters (fft-live-fps, `796a6e3`, 2026-11-27)

- M4: eight layers roughly halved swap FPS against one; one observation per arm, so
  the backend comparison was inconclusive.
- T3: `direct`, `pillow-bulk`, `direct`, 30 s each, all gates passed: swap FPS
  112.3–122.7, analyzed/published 98.1–98.6%, result-age p95 19.5–19.6 ms.

## Frequency projection (fft-frequency-projection M9, `863d254`, 2026-11-28)

Two `direct` layers with peaks on two projections: about 44 swap FPS, about 41.6 with
the level meter armed, against about 122 for one default layer. Report-only.

## Analysis window sizes (fft-analysis-window M5, `f6d65bc`, 2026-11-29)

USB mic, `direct`, 60 s × 2 per size:

| Window | Result |
| --- | --- |
| 512, 1024 | clean |
| 2048 | **loses about two thirds of the input**: callbacks at 6.85 Hz against 21.53 expected, a callback status on 406 of 411 callbacks; repeatable |
| 4096, 8192 | 0–3 callback statuses per run |

Process-tree CPU went from 0.78 to 0.54 cores (512 → 8192); the CPU sampler wasn't
cross-checked against `top`. All five sizes looked acceptable on the panel and were
kept by user decision (D-021); the follow-up item for the 2048 fault was dropped
in the 2026-12-02 pending cleanup. Bluetooth above 512 is unverified.

## Music automata layer (music-automata, `1d1376b`, 2026-12-22)

- `music-automata` alone: 93.9 swap FPS.
- Over a bars layer: 64.8 swap FPS (bars alone 117.6), and the bars' result-age p95 was
  27.6 ms, over the 23.2 ms gate. Kept by the user.
- Process-tree CPU rose from 0.75 to about 0.9 cores; the detector's own cost isn't
  separable.

## Not yet measured

- Cellular automata on the Pi: the gate (p95 total ≤ 33.3 ms and ≥ 29.5 generations/s
  per automaton at speed 30) never ran. Dense cyclic and 1-D boards go through the
  Python `SetPixel` loop and are the first suspects.
