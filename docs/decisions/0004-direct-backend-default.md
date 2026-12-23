# 0004: `direct` is the default output backend

Status: Accepted 2026-11-19; amended 2026-12-16 (`pillow-bulk` deprecated)
Source: roadmap R-D-002, R-D-007; fft-modular-runtime M6 D-001–D-003; agent-doc-checks session 1 D-001

## Context

The output-path experiment found one Pillow `SetImage` no faster than direct
`SetPixel` for a sparse layer, but noted that dense or multi-layer scenes might
reverse it. Both paths were kept so that could be tested.

## Decision

- `direct` (native `SetPixel` through `BarsUnifiedVisualizer`) is the default and the
  only backend every layer type supports.
- `pillow-bulk` stays an explicit choice (`RGBMATRIX_FFT_OUTPUT_PATH` or a structure's
  `output_backend`), never chosen automatically. It is restricted: theme `ocean`,
  overflow on, no gradient, shadows, peaks, or full mode, brightness 1.0, at 64×64.
- Since 2026-12-16 `pillow-bulk` is deprecated: routine hardware checks judge
  `direct` only, and new features need not support it. Removing or hiding it is on
  the [roadmap](../roadmap.md#deprecate-pillow-bulk).

## Consequences

- The compiler rejects an unsupported backend/layer combination before activation.
- Every new per-layer color setting needs a `pillow-bulk` constraint, until the
  backend is removed.

## Evidence

[2026-11-19-output-path-direct-vs-pillow.md](../benchmarks/2026-11-19-output-path-direct-vs-pillow.md);
`pillow-bulk` failed the result-age gate on a lit panel at `7b2cf90`
([pi-check-results.md](../benchmarks/pi-check-results.md)).
