# Multi-layer frame rate and the pause between frames (2026-12-30)

**Question.** Why do three Music FFT layers run at half the frame rate of one, and does
a pause sized to each frame (`RGBMATRIX_FFT_PACING=adaptive`) beat the fixed 5 ms?

**Outcome so far.**

- Combining bars in one NumPy call (`632379e`) and drawing them as native lines
  (`2b976ae`) took one layer from 84–92 to 134 FPS and three layers with particles from
  40 to 67. Three layers without particles stayed at one step, 64–68. Kept.
- The first adaptive pause (`f83f5b9`) took three layers to a steady 134 FPS but was
  slower with particles in one run of two, so it **failed the keep rule**. `fixed` stays
  the default.
- The cause is fixed and tested on the Mac only. **The corrected version has not run on
  the Pi**, so nothing below shows that it passes there.

## Conditions

All Pi runs: `pi_cycle.py check`, `direct`, Bluetooth music, 512-sample window, 5 s
settle and 20 s measured, one launch structure per setup, throttling `0x0`, no callback
or worker failures. Music was not the same passage in each run. The panel's refresh
measured 7.38–7.45 ms (`adafruit-hat-pwm`), so frame rates step at about 134, 67, and 45.

Setups: **one** `current-bars` layer; **three** of them with their own ranges;
**three + particles**, the same with particles on.

Limits: analyzed/published ≥ 95%, result-age p95 < 23.22 ms. **Bold** is over a limit.

## Pi: skipping unseen physics, one-call analysis, line drawing

One run each, except one layer, which ran first and last.

| Commit | Setup | Swap FPS | Unique FPS | Analyzed | Result-age p50 / p95 |
| --- | --- | ---: | ---: | ---: | ---: |
| `5d579bf` skip unseen physics | one | 91.7, 84.4 | 71.3, 68.3 | 99.3%, 99.1% | 9.1 / 18.3, 9.6 / 18.7 ms |
| | three | 63.6 | 60.3 | **80.9%** | 8.6 / 22.5 ms |
| | three + particles | 39.6 | 38.9 | **73.5%** | 22.0 / **31.1** ms |
| `632379e` one-call analysis | one | 90.4, 68.5 | 69.0, 64.4 | 98.1%, 98.7% | 11.9 / 19.6, 13.9 / 20.7 ms |
| | three | 67.7 | 63.7 | 98.7% | 13.7 / **25.1** ms |
| | three + particles | 45.1 | 45.0 | 95.2% | 20.9 / 21.6 ms |
| `2b976ae` line drawing | one | 134.5, 134.3 | 77.8, 77.3 | 98.5%, 97.7% | 7.1 / 15.5, 7.0 / 15.9 ms |
| | three | 67.6 | 64.2 | 98.0% | 13.8 / 22.0 ms |
| | three + particles | 66.8 | 63.3 | 95.8% | 13.9 / **24.4** ms |

Evidence on the Pi: `~/rgb-matrix-evidence/`, folders `20261230T122956Z` to
`20261230T131914Z`. The one-layer runs at `5d579bf` and `632379e` sat between two steps,
which is why repeats differ.

## Pi: fixed against adaptive pause (`f83f5b9`)

**Plan.** `check f83f5b9 --run-plan bluetooth:direct:20 --pacing
fixed,adaptive,adaptive,fixed --launch-structure <setup>` for each setup. **Keep rule,
set beforehand:** three layers clearly faster, no setup slower, ≥ 95% analyzed, and sound
no older than with `fixed`; otherwise `fixed` stays.

| Setup | Pause | Swap FPS | Unique FPS | Analyzed | Result-age p50 | Result-age p95 | CPU cores |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| one | fixed | 134.6, 134.3 | 77.0, 77.8 | 98.43%, 98.32% | 7.05, 7.10 ms | 17.2, 14.7 ms | 0.56, 0.57 |
| one | adaptive | 134.8, 134.5 | 77.5, 77.3 | 97.91%, 97.74% | 7.05, 7.05 ms | 15.8, 16.2 ms | 0.57, 0.57 |
| three | fixed | 76.1, 94.7 | 63.4, 64.1 | 97.91%, 98.49% | 13.61, 11.02 ms | 21.2, 21.1 ms | 0.62, 0.63 |
| three | adaptive | 134.5, 134.5 | 76.9, 77.3 | 98.26%, 98.72% | 7.10, 7.10 ms | 18.7, 18.3 ms | 0.77, 0.78 |
| three + particles | fixed | 66.4, 66.5 | 61.4, 63.2 | **93.44%**, 95.24% | 13.87, 13.91 ms | **26.9**, **24.2** ms | 0.95, 0.95 |
| three + particles | adaptive | 62.6, 67.0 | 58.9, 62.8 | **94.89%**, **94.95%** | 13.98, 13.87 ms | **26.7**, **26.1** ms | 0.95, 0.95 |

Evidence: `20261230T133609Z-f83f5b9` (one, PASS), `20261230T133758Z-f83f5b9` (three,
PASS), `20261230T133947Z-f83f5b9` (three + particles, FAIL).

- **Rule failed:** with particles, adaptive averaged 64.8 FPS against 66.5.
- Three + particles misses a limit under either pause; that cost is the particles', not
  the pacing's.

## Cause of the slow particle run

Refreshes each frame took, from the saved frame times:

| Run | 2 | 3 | 4 | Unbroken stretches of 3 (over 10 frames) |
| --- | ---: | ---: | ---: | --- |
| fixed | 1280 | 48 | 0 | none |
| adaptive | 1058 | 193 | 1 | 58, 26, 87 frames |
| adaptive, repeat | 1319 | 20 | 0 | none |
| fixed, repeat | 1301 | 29 | 0 | none |

The pacer chose both the pause and the number of refreshes from the third longest of the
last 32 frames. Before the slow stretches, about ten frames ran 8–10.6 ms (one at 14.9)
against a median near 8. That was enough to step down to three refreshes, and stepping
back takes 60 roomy frames, although the median frame *during* two of the stretches
measured 7.1 and 7.7 ms and fitted two.

**Fix.** The middle of the last 32 frames now decides how many refreshes a frame takes;
the third longest still sizes the pause. A cluster costs its own frames only.

## Mac: the fix against the same kind of clusters

Simulated clock, not the Pi: 7.4 ms refresh, noise that lasts from frame to frame, 6%
late wake-ups, and a ten-frame cluster (20% more work, half waking late) about every 400
frames. Mean of four 30 s runs. "Slow" is frames per run in stretches over ten frames
below the scene's usual rate.

| Work per frame | FPS fixed | FPS `f83f5b9` | FPS corrected | Slow, `f83f5b9` | Slow, corrected | Mean pause, corrected |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1.8 ms (one layer) | 97.6 | 120.1 | 130.6 | 302 | 0 | 3.7 ms |
| 3.4 ms (three layers) | 67.3 | 86.4 | 130.0 | 288 | 0 | 2.1 ms |
| 7.9 ms (three + particles), no clusters | 66.4 | 66.1 | 66.6 | 31 | 0 | 4.7 ms |
| 7.9 ms (three + particles) | 65.7 | 64.1 | 66.4 | 122 | 0 | 4.5 ms |
| 5.4 ms (edge of one refresh) | 67.0 | 66.4 | 74.7 | 0 | 0 | 5.8 ms |
| 6.0 ms (edge of one refresh) | 66.8 | 66.1 | 66.4 | 0 | 0 | 6.5 ms |
| 11.0 ms | 44.9 | 45.6 | 65.8 | 0 | 12 | 1.6 ms |
| 12.6 ms (edge of two) | 44.7 | 44.4 | 47.8 | 12 | 130 | 5.6 ms |
| 13.4 ms | 44.6 | 44.0 | 44.6 | 38 | 0 | 5.9 ms |

The simulation reproduces the particle run (64.1 FPS with slow stretches against 62.6 on
the Pi) but is harsher than the Pi on light scenes, which held 134 there.

The real program, on the Mac with a simulated panel (7.35 ms refresh, a swap that holds
the GIL) and microphone, drawing slowed to Pi speed, 7 s per run:

| Setup | Pause | Swap FPS | Unique FPS | Analyzed | Result-age p50 / p95 |
| --- | --- | ---: | ---: | ---: | ---: |
| one | fixed | 135.9 | 85.8 | 100.0% | 7.3 / 14.6 ms |
| one | adaptive, corrected | 136.0 | 86.1 | 100.0% | 7.3 / 14.6 ms |
| three | fixed | 68.0 | 66.5 | 99.2% | 14.6 / 14.7 ms |
| three | adaptive, corrected | 136.0 | 86.1 | 100.0% | 7.3 / 14.6 ms |
| three + particles | fixed | 68.0 | 67.1 | 99.8% | 14.6 / **23.9** ms |
| three + particles | adaptive, corrected | 67.8 | 66.5 | 100.0% | 13.7 / 15.0 ms |

macOS wakes sleeps up to 4.8 ms late, longer sleeps later, which held adaptive at 65 FPS
with three layers. The runs above end their pauses on time, as the Pi's results suggest
it does.

## Still open

- Run the corrected version on the Pi under the same plan and keep rule.
- A scene that only just fits its refreshes gets pauses near the 1 ms minimum (the
  11 ms row above), which leaves the audio threads less time than `fixed` does. Whether
  analysis keeps up there can only be measured on the Pi, so include such a scene.
