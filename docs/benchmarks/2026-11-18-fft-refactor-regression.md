# 2026-11-18: the November 17 FFT refactor regression

**Outcome: refactor rejected; the source was restored to `f23a34a`.** This is the
evidence behind [ADR-0002](../decisions/0002-compiled-hot-path.md) and lessons
L-001 to L-008.

## What was tried

A multi-analyzer, multi-layer rewrite of the FFT program, built and functionally
qualified on 2026-11-17. Its design:

- one audio capture into a timestamped ring buffer, written sample by sample in the
  callback;
- a scheduler thread that ran each distinct analyzer once per hop and cached
  immutable spectrum frames, converted to Python tuples;
- an opaque top-down coverage compositor building a full RGB frame, published with
  one `SetImage` plus `SwapOnVSync`;
- a deadline-based frame scheduler (60 FPS target, 240 ceiling).

It passed a broad unit suite, isolated transform benchmarks, and a reduced
30 FPS / 2048-sample profile. None of those gates compared it end to end with
the legacy program.

## Method

Same Pi, iMM-6C input, 64×64 panel, matrix flags, and 512-sample audio geometry
([environment](README.md#reference-environment)). Order: refactor at 60 FPS, refactor
at 240 FPS, legacy (512-sample blocks, 8192-point FFT, 5 ms post-frame delay), then
refactor with `RGBMATRIX_FFT_UNCAPPED=1` (no application waits, `SwapOnVSync` kept).
30-second measurement windows.

## Results

| Metric | Refactor 60 | Refactor 240 | Refactor no-wait | Legacy |
|---|---:|---:|---:|---:|
| Content FPS | 36.16 | 46.43 | 70.22 | 94.04 |
| Process CPU | ~127% | 122.06% | 110.36% | 85.82% |
| RSS | ~67.5 MiB | 69.7 MiB | 66.0–67.0 MiB | 56.4–56.6 MiB |
| Render (refactor) / publish interval (legacy) p50 | 15.94 ms | 15.01 ms | 15.64 ms | 9.84 ms |
| p95 | 22.76 ms | 23.82 ms | 23.79 ms | 19.07 ms |
| p99 | 25.97 ms | 28.03 ms | 27.87 ms | 19.86 ms |
| Analyzer rate | 46.38 Hz | 34.50 Hz | 21.59 Hz | coupled to render loop |
| Missed analyzer hops | 1,194 | 1,552 | 1,714 | n/a |
| Audio overruns | 0 | 1 | 61 | counter unavailable |
| Temperature | 51.1 °C | 56.4 °C | 56.9 °C | 54.5 °C |

No run was throttled. The bulk `SetImage` path was active in every refactor run.

## Diagnosis

- The 60 FPS deadline scheduler skipped a whole interval when a frame was late;
  removing it raised output from 36 to 70 FPS. A contributor, not the root cause.
- Uncapped rendering starved the analyzer (46 → 22 Hz) and caused 61 audio overruns
  in 30 s: Python threads share the GIL, and neither `SetImage` nor `SwapOnVSync`
  is declared `nogil`.
- The callback looped per sample under the ring lock; legacy did one NumPy slice per
  block.
- Each 4,097-bin spectrum was boxed into Python floats, then validated and converted
  again per layer.
- The one-layer render path allocated spans, scanned rows twice, updated three
  buffers per pixel, and copied the frame twice before upload.

## What a successor must do

Bulk array movement in the callback and analyzer, a direct one-layer fast path,
projection before publication, no per-frame validation, and an early
same-hardware, legacy-relative end-to-end gate before the feature surface is built.
The modular runtime that followed (fft-modular-runtime, 2026-11-19 to 11-22) was
built this way and kept about 102–104 swap FPS for one layer.
