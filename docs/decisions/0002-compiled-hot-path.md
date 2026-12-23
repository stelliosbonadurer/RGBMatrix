# 0002: Compile modular configuration into a concrete per-frame plan

Status: Accepted 2026-11-19 (supersedes the November 17 refactor's data-plane design)
Source: modular analyzers and layers roadmap R-D-003, R-D-010, R-D-011; fft-modular-runtime M1–M3

## Context

The November 17 refactor modeled analyzers and layers well but executed them through
generic, Python-heavy machinery: per-sample ring writes, spectra boxed as tuples and
validated per layer, a coverage compositor, and several full-frame copies. It lost a
third of the legacy frame rate and starved the analyzer.

## Decision

Configuration may be modular and declarative, but each frame runs a precompiled,
ordered plan:

- Validation, normalization, and compilation happen off the frame path
  (`core/runtime_graph.py`, `core/analysis_plan.py`, `core/layer_plan.py`).
- The frame path uses stable NumPy buffers and preallocated state, with no mappings,
  boxed pixels, generic command lists, or per-frame validation. New allocations,
  copies, waits, and locks in a hot path must be named and justified.
- The audio callback does one bulk copy and per-block metadata; the worker projects
  spectra before publication through fixed two-slot latest-value transports. No
  queues or backlogs in the data path.
- No general compositor: clear once, then draw visible layers bottom to top. Alpha,
  masks, intermediate surfaces, or a draw-command protocol wait for a real layer that
  needs one.
- The timing model (5 ms post-frame sleep, `SwapOnVSync`) is unchanged by this
  roadmap; pacing work needs its own justification.

## Consequences

- Adding a layer type means a compiled kernel, not a generic adapter
  (`core/layer_types.py`). Tests pin allocation budgets (tracemalloc) for engine and
  layer hot paths.
- Changes to the data plane, threading, or output path need a same-hardware,
  baseline-relative check early, not only unit tests
  ([L-008](../lessons.md#l-008-passing-tests-dont-prove-performance-gate-on-hardware-early)).

## Evidence

[2026-11-18-fft-refactor-regression.md](../benchmarks/2026-11-18-fft-refactor-regression.md);
lessons L-001 to L-008. The compiled runtime kept about 102–104 swap FPS for one layer
([pi-check-results.md](../benchmarks/pi-check-results.md)).
