# Benchmarks and empirical findings

Hardware measurements that shaped the design, failed attempts included. Each file says
what was measured, on which source, and what was decided. Numbers hold only for the
workload they measured ([L-010](../lessons.md#l-010-a-result-holds-only-for-the-workload-it-measured)).
Treat them as history: re-measure before using one to justify a new change.

| File | Question | Outcome |
| --- | --- | --- |
| [2026-early-fft-optimization-notes.md](2026-early-fft-optimization-notes.md) | Why the first modular FFT was slower than the monolithic script | Several "optimizations" (LUTs, caching) made it worse on the Pi; kept as anecdotal notes, no raw data |
| [2026-11-18-fft-refactor-regression.md](2026-11-18-fft-refactor-regression.md) | Did the November 17 multi-analyzer refactor keep legacy performance? | No: 36–70 FPS against legacy 94, more CPU and memory, analyzer starvation. Rolled back |
| [2026-11-19-output-path-direct-vs-pillow.md](2026-11-19-output-path-direct-vs-pillow.md) | Is one Pillow `SetImage` faster than many `SetPixel` calls? | No: −2.3% swap FPS on one sparse layer. Direct stays the default |
| [2026-11-20-matrix-process-split.md](2026-11-20-matrix-process-split.md) | Does a separate matrix process help? | No: FPS within 1%, +5.5 ms median result age, +33 MiB. Rejected and removed |
| [2026-12-30-multi-layer-frame-rate.md](2026-12-30-multi-layer-frame-rate.md) | Why do three FFT layers run at half speed, and does an adaptive pause help? | One-call analysis and line drawing kept. Adaptive takes three layers from 76–95 to 134 FPS; its first version failed with particles, the corrected one passed. `adaptive` is now the default |
| [2026-12-31-music-slope.md](2026-12-31-music-slope.md) | How much does music fall toward the treble, as the bars measure it? (Mac) | Little up to 1.6 kHz, faster above, and more for `mean` than for `band_energy`. The Balanced weighting shape makes up for it |
| [2026-12-31-beat.md](2026-12-31-beat.md) | How many beats are right? (Mac, recordings) | About 90 % of the beats shown, on 200 songs and 698 dance excerpts that nothing was learned from. Half or double tempo is the main error |
| [pi-check-results.md](pi-check-results.md) | Report-only numbers from later Pi checks | Multi-layer, multi-projection, analysis-window, and layer-type costs; drums and held sounds, with their scores through the microphone; on the USB mic 4–10% of blocks go unanalyzed on two commits alike |

## Reference environment

Unless a file says otherwise:

- Raspberry Pi 4, Raspberry Pi OS Bookworm, Python 3.11.2, NumPy 1.24.2, Pillow 9.4.0.
- One 64×64 HUB75 panel on an Adafruit Bonnet, GPIO slowdown 2. Mapping `adafruit-hat`
  until 2026-11-23, `adafruit-hat-pwm` after ([quality mode](../development.md#quality-pwm-mode)).
- 11 PWM bits at 130 ns LSB, so `SwapOnVSync` waits for a refresh of about 9.6–9.9 ms
  (about 104 Hz). A one-layer loop is refresh-bound
  ([L-009](../lessons.md#l-009-display-fps-is-not-fresh-content-fps)).
- Dayton iMM-6C USB microphone at 44.1 kHz, 512-sample blocks, 8192-point FFT, live
  music at a fixed speaker level.

## Metrics

- **Swap FPS:** frames swapped per second, repeats included.
- **Unique-content FPS:** swapped frames whose analysis sequence changed. It is at
  most sample rate ÷ block size (86 Hz at 512), so don't gate it above 512 samples.
- **Result age:** time from the audio block's capture to its display. The standard
  gate is p95 ≤ 23.22 ms (two 512-sample blocks).
- **Analyzed/published fraction:** audio generations that produced a published result.
- Callback status, worker failures, throttling (`vcgencmd get_throttled` = `0x0`), CPU,
  and PSS/RSS are recorded alongside.

## Reproducing

`tools/pi/pi_cycle.py check` runs the standard gated measurement from the Mac and keeps
raw evidence on the Pi under `~/rgb-matrix-evidence/<stamp>-<sha7>/`
([Pi cycle scripts](../development.md#pi-cycle-scripts)). Hardware runs need the user's
approval and, when the result decides something, a measurement plan
([AGENTS.md](../../AGENTS.md#hardware-and-deployment-safety)). Raw artifacts from the
runs below stay on the Pi or in the history of the retired `RGBMatrix_Agents`
repository; they are not copied here.
