# Pi check results, 2026-11-21 to 2026-12-30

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

## Album themes and the Song recognition switch (`08e6e5f`, 2026-12-30)

The first check of `08e6e5f` failed `analyzed_published` (limit 95%), so it was compared
with `117380c`, the commit before. USB mic, `direct`, adaptive pause, window 512, the
user's own layers: three `current-bars` visible, one hidden, and a hidden `album-art`
layer. Song recognition off. Runs are in the order they were made.

| Commit | Seconds | Swap FPS | Unique FPS | Analyzed | Result-age p95 | Evidence |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| `08e6e5f` | 30 | 134.8 | 55.0 | **92.15%** | 21.5 ms | `20261230T190711Z-08e6e5f` |
| `117380c` | 30 | 134.7 | 55.2 | 96.21% | 21.5 ms | `20261230T191118Z-117380c` |
| `08e6e5f` | 30 | 134.8 | 55.0 | **94.07%** | 21.5 ms | `20261230T191201Z-08e6e5f` |
| `08e6e5f` | 30 | 134.3 | 55.0 | **89.78%** | 21.5 ms | same |
| `117380c` | 30 | 134.5 | 55.2 | **94.93%** | 21.5 ms | `20261230T191321Z-117380c` |
| `117380c` | 120 | 134.6 | 54.8 | **92.30%** | 21.5 ms | `20261230T191953Z-117380c` |
| `08e6e5f` | 120 | 134.9 | 54.9 | **94.58%** | 21.5 ms | `20261230T192206Z-08e6e5f` |

- **Rule set beforehand** for the four middle runs: the new commit averages within one
  point of the old. **Failed:** 91.9% against 95.6%. The 120 s runs, added afterwards,
  came out the other way.
- **All runs, weighted by time:** 93.4% for `117380c`, 93.5% for `08e6e5f`. No
  difference shows, and both miss the limit in this setup.
- **Too noisy for 30 s runs:** 30 s stretches of the `117380c` runs range from 89.7% to
  96.2%, and those of `08e6e5f` from 89.8% to 96.4%.
- **Same work per frame:** on the Mac both commits make the same function calls per
  frame with these layers, and `audio.py` and `pacing.py` didn't change.
- **Likely cause (inference):** USB blocks reach the program in pairs. Of the frames
  that showed a new result, 45% and 48% (the 120 s runs) were two or more results
  further on, against 8% on Bluetooth (`20261230T143127Z-117380c`). `SwapOnVSync` holds
  the GIL until the refresh, and the worker analyzes only the newest block, so the first
  of a pair is lost when the second gets in before the worker runs.
- **Decision:** kept by the user. The missed limit was
  fixed the same day by 256-sample mic blocks
  ([below](#a-256-sample-mic-period-with-a-larger-buffer-2026-12-30)).
- **Not measured:** the cost of Song recognition or an album theme in use, and how the
  themes look on the panel.

## Catching up on paired blocks (Mac, 2026-12-30, rejected)

The worker analyzed the block before the newest too, when it had missed it. Never
committed or run on the Pi. The user's layers on the Mac, with a simulated panel (7.43 ms
refresh, a swap that holds the GIL) and a simulated mic that delivers pairs 0.2 or 3 ms
apart; range of four 6 s runs, two for each spacing:

| | Newest only | With catch-up |
| --- | ---: | ---: |
| Analyzed | 59–66% | 99.8% |
| New results shown per second | 44–47 | 47–51 |
| Sound age at the swap, p50 | 11.0–13.5 ms | 11.8–13.8 ms |
| Sound age at the swap, p95 | 16.9–20.2 ms | 19.1–21.3 ms |
| Shown results that were the older of a pair | 2–9% | 8–16% |

- **Bars gain nothing:** the older result is usually replaced before a frame draws it, and
  the newest waits for it.
- **Beat detection gains nothing measurable:** on four synthetic 60 s tracks, dropping 0%,
  7%, or 10% of blocks (the first of a pair) found the same share of bass, mid, and treble
  hits.
- **Limits:** the simulation drops far more blocks than the Pi's 4–10%, and real music
  wasn't tried.

## Not yet measured

- Cellular automata on the Pi: the gate (p95 total ≤ 33.3 ms and ≥ 29.5 generations/s
  per automaton at speed 30) never ran. Dense cyclic and 1-D boards go through the
  Python `SetPixel` loop and are the first suspects.

## Analysis methods and the 2048-sample mic fault (`3ae7365`, 2026-12-30)

USB mic, `direct`, window 2048, 30 s each, the user's own layers with one `current-bars`
visible. Both passed every gate, with no callback or worker failures.

| Method | Swap FPS | Unique FPS | Analyses/s (expected) | Analyzed | Result-age p95 (limit) | CPU cores | Evidence |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `overlapping` | 134.4 | 55.4 | 84.3 (86.1) | 97.95% | 21.4 ms (23.2) | 0.50 | `20261230T225417Z-3ae7365` |
| `separate` | 134.3 | 21.6 | 21.5 (21.5) | 100.00% | 53.7 ms (92.9) | 0.44 | `20261230T225458Z-3ae7365` |

The mic was also opened on its own, without the visualizer, for 5 s per setting:

| Callback block | Requested latency | ALSA period / buffer | Sound received | Input overflows |
| ---: | --- | --- | ---: | ---: |
| 512 | high (default) | 512 / 2048 | 100% | 0 |
| 1024 | high | 1024 / 3072 | 100% | 0 |
| 2048 | high | 2048 / 4096 | **31.6%** | 40 of 41 callbacks |
| 2048 | low | 2048 / 4096 | **31.6%** | 40 of 41 callbacks |
| 2048 | 0.2 s | 4096 / 12288 | 100% | 0 |
| 4096 | high | 4096 / 8192 | 100% | 0 |

So the M5 fault above is in the capture setup, not the analysis: it comes with a
2048-sample period in a 4096-sample buffer. Why that pair fails while 4096 / 8192, also
two periods, doesn't is not known. Neither method can hit it, because callbacks stay at
512 samples (since `128c662`).

## Smaller mic blocks and lower latency (2026-12-30)

The USB mic opened on its own with the visualizer stopped, 4–7 s per row. "Bunched" is
the share of callbacks less than half a block's time after the one before. "Load" is a
thread that holds the GIL 7 ms at a time, standing in for the panel swap. PortAudio's
default is the `high` latency.

| Block | Latency | ALSA period / buffer | Load | Sound received | Bunched | Longest gap |
| ---: | --- | --- | --- | ---: | ---: | ---: |
| 512 | high | 512 / 2048 | no | 100% | 39% | 23.1 ms |
| 256 | high | 512 / 2048 | no | 100% | 70% | 23.1 ms |
| 128 | high | 512 / 2048 | no | 100% | 85% | 24.6 ms |
| 512 | 0.02 s | 512 / 1536 | no | 100% | 39% | 23.0 ms |
| 512 | low | 512 / 1024 | no | 100% | 39% | 23.1 ms |
| 256 | 0.012 s | 256 / 768 | no | 100% | 19% | 11.5 ms |
| 256 | low | 256 / 512 | no | 100% | 19% | 11.0 ms |
| 512 | high | 512 / 2048 | yes | 100% | 39% | 30.1 ms |
| 512 | 0.02 s | 512 / 1536 | yes | 100% | 39% | 30.0 ms |
| 512 | low | 512 / 1024 | yes | 100% | 39% | 30.0 ms |
| 256 | low | 256 / 512 | yes | **83.6%**, 103 overflows | 22% | 22.6 ms |

- **The pairs come from the capture, not from drawing:** they are there with the
  visualizer stopped. The GIL-holding swap explains only why the first of a pair goes
  unanalyzed (the album themes section above).
- **Latency alone changes nothing at 512.** A 256-sample ALSA period spaces blocks
  better, but in a 512-sample buffer it loses sound under load.
- **Not measured:** a 256-sample period in a larger buffer under load, and any of these
  settings in the visualizer itself.
- The Bluetooth loopback also delivered 512, 256, and 128 without loss (10%, 55%, and
  78% bunched), but with no phone connected and on the loopback's other capture end.
- Nothing changed: blocks stay at 512 samples with the default latency.

## A 256-sample mic period with a larger buffer (2026-12-30)

The gap left above: USB mic alone, visualizer stopped, GIL held 7 ms at a time, 8 s per
row, no overflows in any. "New pictures" is computed from the callback times: how many
frames of a 134 Hz panel would show a new 512-sample result. The visualizer itself
reported 54–55 per second with the first row's settings.

| Block | Latency | ALSA period / buffer | Sound received | New pictures/s |
| ---: | --- | --- | ---: | ---: |
| 512 | high (as used so far) | 512 / 2048 | 100% | 52.7, 52.7 |
| 256 | 0.012 s | 256 / 768 | 100% | 83.5 |
| 256 | 0.0175 s | 256 / 1024 | 100% | 83.4 |
| 256 | 0.0235 s | 512 / 1536 | 100% | 52.9 |
| 256 | 0.029 s | 512 / 1536 | 100% | 53.3 |

**Chosen:** 256 with 0.0175 s, the larger of the two buffers that keep a 256 period.

On the Mac, the visualizer's own callback, worker, and three `current-bars` layers with
a simulated panel (134.6 Hz, swaps that hold the GIL) and blocks spaced like the idle Pi
measurements, two 5 s runs each:

| Block | New results shown/s | Analyzed | Callback CPU |
| ---: | ---: | ---: | ---: |
| 512 | 57.4, 57.4 | 70–71% | 1.7 ms/s |
| 256 | 79.6, 80.6 | 100% | 2.3 ms/s |
| 128 (evenly spaced: its Pi timing isn't known) | 86.0, 85.6 | 100% | 3.1 ms/s |

**In the visualizer on the Pi** (`dde187b`): USB mic, `direct`, window 1024, overlapping,
120 s, three `current-bars` layers visible. Passed every gate. Evidence:
`20261230T231938Z-dde187b`.

| Swap FPS | Unique FPS | Analyzed | Result-age p95 | Callback failures | CPU cores |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 134.4 | 82.5 | 100.00% | 14.3 ms | 0 | 0.65 |

The 30 s check of `3ae7365` with 512-sample blocks (window 2048, one bars layer) had
55.4 unique FPS, 97.95%, and 21.4 ms. CPU isn't comparable: the layers differ.

**128-sample blocks**, mic alone, GIL held as above, 6 s per row:

| Block | Latency | ALSA period / buffer | Sound received | Overflows | New pictures/s |
| ---: | --- | --- | ---: | ---: | ---: |
| 128 | 0.0061 s | 128 / 384 | **95.9%** | 31 | 82.7 |
| 128 | 0.009 s | 256 / 768 | 99.7% | 2 | 81.3 |
| 128 | 0.0175 s | 256 / 1024 | 100% | 0 | 81.9 |
| 256 | 0.0175 s | 256 / 1024 | 100% | 0 | 82.7 |

So 128 gains nothing, and loses sound with a 128 period. 256 stays.

Not measured: louder music, longer runs, or Song recognition in use with this buffer.

## A 256-sample analysis step (Mac simulation, 2026-12-30)

Same simulation as above: 256-sample mic blocks spaced like the idle Pi's, a simulated
134.6 Hz panel whose swaps hold the GIL, three `current-bars` layers, two 5 s runs each.
Other work was running on the Mac, so compare the rows only with each other.

| Step | Window | New results shown/s | Analyses/s |
| ---: | ---: | ---: | ---: |
| 512 | 1024 | 75.4, 76.6 | 84 |
| 256 | 512 | 101.8, 105.8 | 132–136 |
| 256 | 1024 | 105.2, 104.6 | 131–134 |
| 256 | 8192 | 104.0, 103.2 | 132 |

The Pi did better: 117 unique FPS at a 256 step (`eceda5a`, below).

## A window per frequency (Mac, 2026-12-30)

`per_frequency` against one window for every bar, 256-sample step, on a generated clip:
two held notes at 82.4 and 98 Hz (the user's Bass Linear layer), and noise ticks like a
hi-hat (bars above 6 kHz). Times are from the tick's start to the bars passing half
height going up and coming down.

| Method | Dip between the notes, share of the lower peak | Up | Down |
| --- | ---: | ---: | ---: |
| `overlapping`, 512 | 100% (no dip) | 7 ms | 20 ms |
| `overlapping`, 8192 | 45% | 55 ms | 148 ms |
| `per_frequency`, 8 cycles | 100% (no dip) | 7 ms | 20 ms |
| `per_frequency`, 16 cycles | 51% | 7 ms | 20 ms |
| `per_frequency`, 32 cycles | 45% | 7 ms | 20 ms |

One analysis takes 138 µs on the Mac against 32 µs for one FFT. In the panel simulation
above it showed 104.8-106.4 new results a second, and `overlapping` 106.6-106.8.

**On the Pi** (`eceda5a`): USB mic, `direct`, 256-sample step, 60 s each, three
`current-bars` layers visible. Both passed every gate with no audio failures.

| Method | Swap FPS | Unique FPS | Analyses/s | Result-age p95 | CPU cores | Temp | Evidence |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `overlapping`, 1024 | 134.3 | 117.2 | 169.0 | 12.2 ms | 0.72 | 52.5 °C | `20261230T234320Z-eceda5a` |
| `per_frequency`, 16 cycles | 133.4 | 117.9 | 169.1 | 12.1 ms | 0.93 | 54.0 °C | `20261230T234431Z-eceda5a` |

The same layers at a 512 step (`dde187b`, 120 s, above) had 82.5 unique FPS and 0.65
cores. Not measured: 8 and 32 cycles, louder music, or longer runs. Nobody compared the
look on the panel during the runs.

## A layer's own analysis, and particle radius (Pi, 2026-12-30)

`88d41e5`, USB mic, `direct`, 256-sample step. The standard check (default layer, 512
window, 30 s) passed every gate: 134.6 swap FPS, 116.7 unique FPS, 169.7 analyses/s,
result-age p95 11.7 ms, 0.62 cores, no audio failures, 55.0 °C, throttled `0x0`.
Evidence: `20261231T010818Z-88d41e5`.

Then the user's seven saved layers, one of them visible (Main Spectrum), launched at
`overlapping`, 2048. Each row is a relaunch with that one layer changed, read from the
service's status: five readings 2 s apart, each over its last 6 s, starting 13 s in.

| Main Spectrum | Swap FPS | Unique FPS | Slowest frame |
| --- | ---: | ---: | ---: |
| as saved | 134.4 | 117.9 | 15.5 ms |
| its own `overlapping` 512 | 133.7 | 116.2 | 19.0 ms |
| 24 particles, radius 3 | 134.4 | 117.1 | 16.0 ms |
| 24 particles, radius 1 | 134.6 | 117.3 | 15.5 ms |

One run each, so the differences may be noise. The service's status has no CPU,
result-age, or audio-failure numbers. Settled particles fade out and stop being moved, and
the room's sound wasn't recorded, so the balls may have been mostly hidden. Not measured:
several layers with different analyses, many balls or interacting layers of them, or
changing a layer's analysis live on the Pi. Nobody reported on the look.

**Particles over the top, and a radius up to 15** (`a9d5b38`): the standard check (default
layer, no particles, 512 window, 30 s) passed every gate: 134.8 swap FPS, 118.3 unique FPS,
168.5 analyses/s, result-age p95 11.6 ms, 0.61 cores, no audio failures, 56.4 °C, throttled
`0x0`. Evidence: `20261231T011649Z-a9d5b38`. The user's layers, restored after it with three
visible and one of those with radius 4 particles, read 134.1 swap FPS and 119.4 unique FPS,
slowest frame 15.0 ms: one reading over 4 s, 12 s after launch. Not measured: balls larger
than radius 4. The user kept this version.

**Notes** (`8abe8b9`): the standard check (default layer, so frequency bars, 512 window,
30 s) passed every gate: 134.5 swap FPS, 118.1 unique FPS, 168.6 analyses/s, result-age p95
11.45 ms, 0.61 cores, no audio failures, 56.0 °C, throttled `0x0`. Evidence:
`20261231T013241Z-8abe8b9`. The user's layers, restored after it, read 133.8 swap FPS and
116.6 unique FPS, slowest frame 7.6 ms: one reading. Not measured: a layer that shows notes.
The user kept this version.

**Color from notes, and higher limits** (`a367add`): the standard check (default layer, so
no note theme, 512 window, 30 s) passed every gate: 134.5 swap FPS, 117.7 unique FPS, 166.8
analyses/s, result-age p95 11.72 ms, 0.61 cores, no audio failures, 57.9 °C, throttled
`0x0`. Evidence: `20261231T015310Z-a367add`. The user's eight layers, restored after it with
two visible, read 133.4 swap FPS and 116.1 unique FPS, slowest frame 14.9 ms: one reading.
Not measured: a layer with a note theme.
The user kept this version.

**16 layers** (`21aaa3b`): the standard check (default layer, 512 window, 30 s) passed every
gate: 134.4 swap FPS, 117.7 unique FPS, 166.7 analyses/s, result-age p95 11.59 ms, 0.60
cores, no audio failures, 56.0 °C, throttled `0x0`. Evidence: `20261231T023028Z-21aaa3b`. The
user's eight layers, restored after it with two visible, read 134.6 swap FPS and 117.1 unique
FPS, slowest frame 7.6 ms: one reading. Not measured: more than eight layers. The user kept
this version.

**Theme rotation** (`f3f4f67`): the standard check (default layer, so no rotation, 512
window, 30 s) passed every gate: 134.8 swap FPS, 117.7 unique FPS, 169.8 analyses/s,
result-age p95 11.53 ms, 0.61 cores, no audio failures, 54.5 °C, throttled `0x0`. Evidence:
`20261231T024820Z-f3f4f67`. The user's nine layers, restored after it with one visible and no
rotation, read 133.2 swap FPS and 116.9 unique FPS, slowest frame 15.9 ms: one reading.

Then one `warm` bars layer with Gradient on, launched six ways through the web service, with
the user's audio settings (overlapping 2048 window, step 256) and the live microphone. The
rotating ones had a 5 s fade every 5 s, so they were always fading. Swap FPS from the
service's status, three readings over about 9 s, from 11 s after launch:

| | No shadows | Shadows |
|---|---:|---:|
| One theme | 134.3-134.6 | 59.8-89.7 |
| Blend with `ocean` | 134.5-134.7 | 59.9-76.8 |
| Dip through dark to `rainbow` | 134.2-134.4 | 67.7-68.6 |

Without shadows a fade doesn't lower the frame rate. With them the rate is about half even
without a rotation, and it moved with the room's sound, which wasn't controlled, so these
runs can't show what a fade adds. Not measured: several rotating layers at once, or a change
at a new song with real music. The user kept this version.

**Shared colors** (`b8f9ef0`): the standard check (default layer, so no parts, 512 window,
30 s) passed every gate: 134.1 swap FPS, 115.9 unique FPS, 168.9 analyses/s, result-age p95
11.57 ms, 0.59 cores, no audio failures, 53.5 °C, throttled `0x0`. Evidence:
`20261231T032948Z-b8f9ef0`. The user's nine layers, restored after it with one visible and no
parts, read 134.1 swap FPS and 115.3 unique FPS, slowest frame 15.6 ms: one reading. Not
measured: layers with parts, or a shared theme that moves. The user kept this version.

## Drums and held sounds

(Pi, 2026-12-31, `1aba2d1`.) Gate, set before the runs: with the split, about 172 analyses/s and at most 10 % fewer
swaps than the same windows without it. The user's scene of six layers with two visible, launched through the web
service with the live USB microphone in an uncontrolled room, in the order A B C C B A; each run read twice from the service's
status, from 25 s after launch:

| | Analyses/s | Swap FPS | Slowest frame | CPU (100 % = a core) |
|---|---:|---:|---:|---:|
| A: the scene, 512 window | 168.3-170.5 | 133.6-134.8 | 15.6-18.1 ms | 96-97 % |
| B: both visible layers with an overlapping 2048 window | 159.6-164.7 | 132.8-134.0 | 19.0-19.7 ms | 106-107 % |
| C: B, one on the drums and one on the held sounds | 87.3-91.4 | 117.4-130.6 | 28.4-32.3 ms | 292-296 % |

C failed the gate. Single analyses of made-up sound, with the visualizer stopped, OpenBLAS at one and at three threads (two
runs each, medians of the analysis):

| | 1 thread | 3 threads |
|---|---:|---:|
| 512 window, no split | 398-417 µs | 438-462 µs |
| 512, drums | 2209-2246 µs | 2323-2327 µs |
| 2048, no split | 448-492 µs | 475-481 µs |
| 2048, drums and held | 2608-2622 µs | 2656-2669 µs |
| A window per frequency, held | 3655-3860 µs | 3928-3971 µs |

Next to the running visualizer, 2048 with drums and held took 3215-3363 µs with one thread and 4401-4814 µs with three, and its
processor time was 1.0 and 2.3 times the clock time. So the three threads gained nothing and took the cores that draw. `main.py`
now gives OpenBLAS one thread.

**With one thread** (`ee0996e`): the same scene, settings, order, and readings as the first table.

| | Analyses/s | Swap FPS | Slowest frame | CPU (100 % = a core) |
|---|---:|---:|---:|---:|
| A: the scene, 512 window | 167.8-169.5 | 132.9-133.8 | 16.7-22.8 ms | 93-97 % |
| B: both visible layers with an overlapping 2048 window | 159.1-162.6 | 132.4-133.1 | 17.5-22.6 ms | 107 % |
| C: B, one on the drums and one on the held sounds | 109.9-122.1 | 132.0-132.9 | 16.1-21.7 ms | 117 % |

The swaps pass: the split no longer costs any. The analyses still fail the gate, at about two thirds of the target. Everything was
53-55 °C and throttled `0x0`. A and B didn't gain from the change. Not measured: how much worse the split hears when it misses
steps, as it was learned at 172 a second.

**With less unseen work** (`347ff1b`): unpadded FFTs for the network, gains only for the frequencies shown, and no work for hidden
layers and the unused default view. Same scene, settings, order, and readings. The service now counts every analysis that
published bars; in these runs each one includes the shared one that was counted before.

| | Analyses/s | Swap FPS | Slowest frame | CPU (100 % = a core) |
|---|---:|---:|---:|---:|
| A: the scene, 512 window | 168.1-170.4 | 133.3-134.0 | 15.6-22.2 ms | 90-93 % |
| B: both visible layers with an overlapping 2048 window | 165.3-168.6 | 132.8-133.5 | 17.7-22.7 ms | 97-102 % |
| C: B, one on the drums and one on the held sounds | 124.9-140.6 | 132.8-133.4 | 17.4-18.4 ms | 115-118 % |

52-55 °C, throttled `0x0`. The swaps pass; the analyses still miss the gate of about 172. In C, next to the running visualizer, an
analysis takes about 4.1 ms by itself: 1.5 in the 8192-point FFTs (the layers' 2048 window, and the 512 and 8192 ones that the
colors read for loudness and notes), 1.2 in the split, and the rest in reading the bars.

**What missed steps do to the split** (Mac, the 50 held-back songs, 2048 window, strength 50 %, steps left out by chance):

| Steps missed | Drums: drums left | Drums: rest left | Likeness | Held: rest left | Held: drums left | Likeness |
|---|---:|---:|---:|---:|---:|---:|
| none | 51 % | 20 % | 0.79 | 86 % | 58 % | 0.91 |
| a quarter | 49 % | 19 % | 0.77 | 87 % | 61 % | 0.91 |
| half | 43 % | 17 % | 0.73 | 88 % | 66 % | 0.90 |

On the Pi 18 to 27 % are missed in C. The user kept this version.

**Through the Pi's microphone** (`347ff1b`, 2026-12-31). 16 of the 50 held-back songs, spread evenly from the worst to the
best score, played on a Bluetooth speaker in a quiet room: each as the mix, as only the drums, and as everything but the drums,
at the same gain. The Pi recorded with `arecord` at 44.1 kHz, with the visualizer stopped, and the split was scored afterwards on
the Pi. It heard the recorded mix, and the two separate recordings were the truth. Same 16 songs in every row, 2048 window:

| | Strength | Drums: drums left | Drums: rest left | Likeness | Held: rest left | Held: drums left | Likeness |
|---|---:|---:|---:|---:|---:|---:|---:|
| Clean files | 50 % | 50 % | 19 % | 0.78 | 88 % | 60 % | 0.93 |
| Simulated room | 50 % | 36 % | 15 % | 0.69 | 91 % | 74 % | 0.95 |
| **Microphone** | 50 % | 42 % | 16 % | 0.73 | 90 % | 67 % | 0.92 |
| Clean files | 100 % | 39 % | 11 % | 0.75 | 82 % | 49 % | 0.91 |
| Microphone | 100 % | 32 % | 9 % | 0.65 | 85 % | 57 % | 0.91 |

- Without a split, the recorded mix has a likeness of 0.56 to the drums and 0.87 to the rest.
- By song, the drums' likeness runs from 0.21 to 0.93, median 0.78. The four songs with the lowest scores on clean files fall from 0.59
  to 0.44 on average, and the other 12 from 0.85 to 0.83.
- By window at 50 %, 512 to 8192: 0.63, 0.69, 0.73, 0.73, 0.63. So 2048 and 4096 are level here.
- Above 2500 Hz, 43 % of the rest stays in the drum bars, against 36 % on clean files.
- The music was about 29 dB over the room's noise in a level test with one song, and no recording clipped (highest peak -21 dBFS). The
  separate recordings add up to the mix (likeness 0.97 to 0.99), and 16 times the level gives the same scores.
- Limits: one speaker, place, volume, and quiet room. These are the scores of the split, without the noise floor, the auto level, or missed
  steps. Bluetooth moved the timing within some songs by up to 9 ms, which may cost the short windows a little.

**Noise floor** in the same quiet room, set by the page's Calibrate all: of the bars' peak readings over 10 seconds, 61 % were over
the old floor (-78 dBFS with one point) and 2 % over the calibrated curve.
