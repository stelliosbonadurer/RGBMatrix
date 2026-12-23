# 2026-11-20: separate matrix process versus in-process rendering

**Outcome: split rejected by the user (fft-modular-runtime M4 D-012) and removed
(D-013, `276dbaf`).** The candidate stays in history at `64348bf`. See
[ADR-0001](../decisions/0001-single-process-fft-runtime.md).

## Question

Does moving layer presentation, the output backend, the canvases, and `SwapOnVSync`
into a separate matrix process (with analysis and capture in the parent, connected by
a latest-value numeric transport) improve throughput or isolate the renderer from the
GIL enough to justify its cost?

## Method

`tools/pi/pi_cycle.py measure-split <baseline> <candidate>`, report-only, run once:
baseline `44f653e`, candidate `64348bf`, Pi starting at `8c6bd7d`, tool commit
`6664a1f`. Eight 300 s runs alternating baseline and candidate on both backends
(`direct`, `pillow-bulk`), one layer, physical mic with a speaker at a fixed level.
An earlier v1 sequence stopped on a miscalibrated gate and was superseded.

## Results (`direct` arm means)

| Metric | Baseline | Candidate | Ratio |
|---|---:|---:|---:|
| Swap FPS | 104.12 | 103.83 | 0.997 |
| Published FPS | 84.38 | 83.70 | 0.992 |
| Unique-content FPS | 60.58 | 60.42 | 0.997 |
| Result age p50 | 7.03 ms | 12.54 ms | 1.78 |
| Result age p95 | 22.92 ms | 25.05 ms | 1.09 |
| Drop fraction | 0.02% | 1.26% | — |
| CPU (cores) | 0.846 | 0.868 | 1.03 |
| Memory p95 (PSS) | 42.5 MiB | 75.9 MiB | 1.79 |

`pillow-bulk` matched: swap FPS +1.1%, the same result-age penalty. One-minute window
ranges of result-age p95 did not overlap (baseline 22.7–23.2 ms, candidate
24.8–25.3 ms). Every candidate run exceeded the 23.22 ms p95 reference, which every
baseline run stayed under.

## Interpretation

At one sparse layer (4–8% lit) the render thread wasn't starving analysis, so the
isolation bought nothing and the extra hop cost latency and memory. The evidence
doesn't cover dense or many-layer loads; a revisit would be justified only if render
load is shown to starve analysis in-process. `measure-split` and
`tests/test_pi_cycle_measure.py` remain as report-only tooling for this comparison and
are not a general measurement command.
