# Multi-layer frame rate and the pause between frames (2026-12-30)

**Question.** Why do three Music FFT layers run at half the frame rate of one, and does
a pause sized to each frame (`RGBMATRIX_FFT_PACING=adaptive`) beat the fixed 5 ms?

**Outcome.**

- Combining bars in one NumPy call (`632379e`) and drawing them as native lines
  (`2b976ae`) took one layer from 84–92 to 134 FPS and three layers with particles from
  40 to 67. Three layers without particles stayed at one step, 64–68. Kept.
- The first adaptive pause (`f83f5b9`) took three layers to a steady 134 FPS but was
  slower with particles in one run of two, so it **failed the keep rule**.
- The corrected one (`d28f930`) **passed it**: three layers 80–86 to 134 FPS, the user's
  four layers 67.6 to 134, one layer and particles no slower. The four layers'
  sound age, measured later at `194a64a`, is within the limit. The user made `adaptive`
  the default on 2026-12-30; `RGBMATRIX_FFT_PACING=fixed` goes back.
- Four layers could stay at 67 FPS for up to a minute (2026-12-31): short surges of loud music cost
  [seconds at half speed](#stuck-at-half-speed-after-a-launch-2026-12-31). The pause now
  [rides them out](#riding-out-surges-2026-12-31): 120–132 FPS on the Pi after the first seconds.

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

(The 58 and 26 are one stretch of 85 with a single two-refresh frame inside.)

The pacer chose both the pause and the number of refreshes from the third longest of the
last 32 frames. In the dozen frames before the slow stretches, drawing took 3.6–5.3 ms
(one frame 7.4) against a median of 3.75, and the time outside drawing and swapping
reached 13.3 ms against a median of 9.2. That was enough to step down to three
refreshes, and stepping back takes 60 roomy frames, although the median drawing time
*during* the two stretches, 3.9 and 3.6 ms, was no longer than usual.

**Fix.** The middle of the last 32 frames now decides how many refreshes a frame takes;
the third longest still sizes the pause. A cluster costs its own frames only.

## Mac: the fix against the same kind of clusters

Simulated clock, not the Pi: 7.4 ms refresh, noise that lasts from frame to frame, 6%
late wake-ups, and a ten-frame cluster (20% more work, half waking late) about every 400
frames. Mean of four 30 s runs. "Slow" is frames per run in stretches over ten frames
below the scene's usual rate. "Work" is everything but the pause and the swap; on the Pi
that is about 1.1 ms for one layer, 2.5 for three, 3.5 for the user's four, and 8 with
particles.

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

## Pi: the corrected pause (`d28f930`)

Same plan and keep rule as for `f83f5b9`, plus the user's own scene: four
`current-bars` layers, particles off, saved as `launch-structure.json` in its evidence.

| Setup | Pause | Swap FPS | Unique FPS | Analyzed | Result-age p50 | Result-age p95 | CPU cores |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| one | fixed | 134.1, 134.2 | 77.0, 77.2 | 97.56%, 97.56% | 7.11, 6.77 ms | 17.2, 17.1 ms | 0.56, 0.57 |
| one | adaptive | 134.5, 134.6 | 77.7, 77.0 | 98.61%, 96.34% | 7.13, 7.07 ms | 14.7, 17.1 ms | 0.57, 0.57 |
| three | fixed | 79.7, 85.7 | 64.0, 63.7 | 98.43%, 98.14% | 13.24, 12.28 ms | 21.2, 21.2 ms | 0.62, 0.62 |
| three | adaptive | 133.5, 134.4 | 77.2, 77.3 | 96.92%, 97.97% | 7.12, 7.08 ms | 16.5, 16.6 ms | 0.76, 0.75 |
| three + particles | fixed | 66.4, 66.7 | 61.9, 62.8 | **94.25%**, **94.31%** | 13.90, 13.92 ms | **26.3**, **25.6** ms | 0.95, 0.94 |
| three + particles | adaptive | 67.0, 66.7 | 63.9, 63.0 | 95.41%, 95.24% | 13.91, 13.89 ms | 22.8, **25.1** ms | 0.97, 0.93 |
| user's four | fixed | 67.6, 67.5 | not measured | 97.97%, 98.20% | not measured | not measured | 0.67, 0.67 |
| user's four | adaptive | 134.0, 134.1 | not measured | 98.61%, 98.03% | not measured | not measured | 0.89, 0.92 |

Evidence: `20261230T134827Z-d28f930` (one, PASS), `20261230T135016Z-d28f930` (three,
PASS), `20261230T135205Z-d28f930` (three + particles, FAIL),
`20261230T135355Z-d28f930` (user's four, FAIL).

- **No slow stretches** (over ten frames) in any of the 16 runs.
- **Three + particles** fails its check on result age in three runs of four, both fixed
  runs included.
- **User's four** fails on result age under both pauses because telemetry then
  followed only the default projection, which this scene doesn't use: it logged one analysis sequence for the whole run and an age of hours. So the
  keep rule's sound-age part is unproven for this scene.
- Drawing twice as often costs CPU: about 0.13 cores more for three layers, 0.24 for four.
- Nobody recorded how the panel looked.

## Pi: sound age of the user's four layers (`194a64a`)

One adaptive run of 20 s, once telemetry followed the range a scene shows. The user had
changed one theme since the runs above (Mid Tones, `vice_purple` to `aurora`), so it isn't
a strict repeat.

| Setup | Pause | Swap FPS | Unique FPS | Analyzed | Result-age p50 / p95 | CPU cores |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| user's four | adaptive | 133.9 | 76.6 | 96.87% | 7.10 / 20.3 ms | 0.94 |

Evidence: `20261230T140624Z-194a64a` (PASS). There is no `fixed` run to compare the age
with; it is under the 23.22 ms limit.

## Stuck at half speed after a launch (2026-12-31)

**Seen on the Pi** (`68d43cf`, live page, FPS read once a second, two launches of each). These are
observations, not a planned comparison.

| Setup | After launch 1 | After launch 2 |
| --- | --- | --- |
| Four bar layers and album art | about 67 FPS for 15 s, then 130 | about 67 FPS for 56 s, then 130 |
| Three bar layers, the music moving the colors | 105–131 FPS at once | 116–132 FPS at once |

**Likely cause** (inferred from the code and a simulation): the first seconds are slow, so
frames take two refreshes. Taking one again needed 60 frames in a row with 1.5 ms to spare, which a scene
that fills most of a refresh never has. If long sleeps also end late, that counts as work.

**First fix** (`6d54f04`, since replaced). After 3 s at the slower speed, a scene that fits or is within 1.5 ms of it gets a trial of
the faster one, in which 18 of 24 frames must fit.

**Simulated:** the real pacer, a 7.45 ms refresh, two minutes, work varying by ±15 % with 3 %
of frames 3 ms longer, long sleeps ending on time or 1 ms late, with and without 4 s of slow frames at first:

| Usual work | Before | With trials |
| --- | --- | --- |
| 3.5 ms | full speed about 1 s after a slow start | the same |
| 4.5 and 5.0 ms | after a slow start: 1 s, 36 s, or never within two minutes | full speed at most 0.2 s after the slow frames end |
| 5.5 ms | never after a slow start; with late sleeps never at all | at most 0.2 s, or 3 s after launch |
| 6.0 ms (the edge) | 66 FPS | 66–69 FPS; the faster speed for up to 14 % of frames |
| 6.2–7.9 ms | 66 FPS | 66 FPS; 1–2 % of frames in trials, one every 24 s in the end |
| 9.0 ms | 66 FPS | 66 FPS, never tried |

A frame that doesn't fit takes two refreshes in a trial too, so a failed one hardly shows;
the audio threads get the 1 ms pause for those frames. At first a trial needed only half its frames
to fit: at 6.0 ms that gave 41 % short pauses for no more FPS, so it became three quarters.

**On the Pi** (`6d54f04`, 2026-12-31, live page, one launch of the four bar layers and album art, FPS about once a
second from the fifth second): 116, 116, 74, 74, 66, 67, 67, 65, 65, 74, 125, 125, 69, 69, 66, 66, 66, 92, 129,
129, 126, 126, 80. Then the settings were changed from the page and the run stopped; a second launch was not done.
So the trials reach full speed within seconds but this scene doesn't hold it: it **fails** the pass condition
set before (full speed within a few seconds, at each launch). It started fast and slowed after about six seconds, so
"the first seconds are slow" doesn't explain it. Not known: what makes its frames longer then, and whether it settles later.

**Work per frame, the same four bar layers** (2026-12-31, `6d54f04` plus a temporary log on the render thread, not
kept; one launch each, live music from the USB mic, not the same passage; CPU at 1800 MHz throughout):

| Run | Mean FPS | Seconds above 100 FPS | Middle drawing time, by second | Middle work, by second |
| --- | ---: | ---: | ---: | ---: |
| With album art (60 s) | 72 | 6 of 60 | 3.9–5.4 ms | 4.9–6.5 ms |
| Without (50 s) | 115 | 37 of 50 | 1.7–6.5 ms | 2.6–7.6 ms |

- **The music makes the difference.** Work is mostly 5.0–5.7 ms, and about 6.4 fits one refresh. In loud passages, more
  bars and more overflow take it above that for a moment: all three drops in the second run came with
  a middle frame of 6.1–6.5 ms.
- **A short surge costs seconds.** About a quarter of a second above the limit goes to half speed; the way back is a trial
  3 to 24 s later, though the frames fit again long before. The second run was at full speed for good after a quiet moment.
- **Not song recognition** (inferred): it had its answer after 9 s and the first run stayed slow for most of the next 50, with
  the drawing's CPU time close to its elapsed time, so nothing else was holding it up. The runs' difference can come from the music.
- The log itself disturbed the first run: it printed once a second where the pacer counts it at once, which can cause a
  drop. In the second it printed elsewhere. So compare the first run's work, not its FPS.

## Riding out surges (2026-12-31)

A frame that misses at full speed costs only itself; half speed costs every frame. What half speed is for
is the long pause it gives the audio threads. So now the speed changes only when 18 of the last
24 frames say so, in either direction; [internals](../internals.md) has the rules.

Simulated, the real pacer of each version, mean of three runs of 60 s. "Most possible" never slows down. The first two rows
draw their work from what the Pi logged for each second (middle and 90th percentile), so they
aren't the logged frames themselves:

| Work | `68d43cf` | `6d54f04` | Now | Most possible | Speed changes a minute now |
| --- | ---: | ---: | ---: | ---: | ---: |
| Four layers, logged run 1 | 70.5 | 116.4 | 125.7 | 127.5 | 3 |
| Four layers, logged run 2 | 111.8 | 124.1 | 129.2 | 129.4 | 2 |
| 5.4 ms, 7.2 ms for 0.25 s of every 3 s | 66.6 | 72.8 | 128.6 | 128.6 | 0 |
| 5.4 ms, 7.2 ms for 1 s of every 4 s | 66.8 | 69.8 | 113.0 | 117.4 | 30 |
| 5.4 ms, 7.2 ms for 10 s of every 20 s | 67.1 | 67.1 | 99.5 | 100.7 | 18 |
| 6.0 ms ± 16 % | 68.8 | 71.2 | 100.1 | 100.1 | 0 |
| 6.4 ms ± 16 % | 66.4 | 66.6 | 67.2 | 87.0 | 9 |
| 7.2 ms ± 16 % | 66.5 | 66.5 | 66.6 | 71.3 | 9 |
| 9.0 ms ± 16 % | 66.6 | 66.6 | 66.6 | 67.1 | 1 |

The price: during a surge the audio threads get the 1 ms pause for up to 24 frames that miss, about a third of a second, before
the pauses get long.

**On the Pi** (`0009a03`, 2026-12-31, live page, USB mic, live music, the four bar layers and album art, two launches of 50 s,
FPS about once a second):

| | First seconds | After that | Seconds above 100 FPS |
| --- | --- | --- | ---: |
| Launch 1 | 65–73 FPS for about 7 s | 113–132 FPS | 84 % |
| Launch 2 | 65–82 FPS for about 6 s | 115–132 FPS | 87 % |

- No drop to 67 FPS after the first seconds. A later look at launch 2, 20 s, had 95–130 FPS.
- **Analysis:** in those 20 s 147 results a second (138 at the lowest) and 99 new ones shown. The pass condition was the user's three
  layers' 157–160, so this part is **not met**. The older versions weren't measured with these four layers, so it isn't known
  whether the pacing or the fourth layer costs those 6 %. At half speed at most 67 can be shown.
- No audio warnings in the service's log. The user's three layers afterwards: 91–133 FPS and 161 results a second.
- These are observations on the live page, not a planned comparison.

## Still open

- Why the first six or seven seconds after a launch stay slow, and what costs the four layers 6 % of the analysis results.
- Cheaper drawing of bars with a height gradient and overflow, which would keep the four layers off the edge.

- A scene that only just fits its refreshes gets pauses near the 1 ms minimum (the
  11 ms row above). None of the setups run on the Pi was that close.
