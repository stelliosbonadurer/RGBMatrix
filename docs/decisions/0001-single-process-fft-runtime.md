# 0001: The FFT runtime is one process

Status: Accepted 2026-11-20
Source: fft-modular-runtime M4 D-012 (user decision), D-013; roadmap D-008/D-009

## Context

Python threads share the GIL, and the November 17 refactor showed render load
starving analysis ([L-002](../lessons.md#l-002-threads-are-not-isolation)). A separate
matrix process (analysis and capture in the parent, layer presentation, backend,
canvases, and swap in a child, latest-value numeric transport between them) was the
candidate isolation boundary. The roadmap required building clean in-process seams
first and treating the split as a measured decision gate.

## Decision

Keep one process and one interpreter. The split candidate (`64348bf`) was measured,
rejected, and removed (`276dbaf`).

## Consequences

- The audio callback, the analysis worker, the listener, and the render loop are
  threads in one process; hot paths must stay array-based and allocation-free so
  they don't contend for the GIL ([ADR-0002](0002-compiled-hot-path.md)).
- No shared-memory transport, child lifecycle, or second privilege drop to maintain.
- Revisit only with evidence that render load starves analysis in-process (analyzer
  rate, missed hops, audio overruns), measured on dense or many-layer scenes.
- `pi_cycle.py measure-split` remains as report-only tooling for this comparison.

## Evidence

[2026-11-20-matrix-process-split.md](../benchmarks/2026-11-20-matrix-process-split.md):
FPS within 1%, +5.5 ms median and +2.1 ms p95 result age, +33 MiB PSS, about +2% CPU.
