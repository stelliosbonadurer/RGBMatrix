# 0003: One audio capture and one FFT per process

Status: Accepted 2026-11-22; amended 2026-12-30 by [ADR-0012](0012-analysis-per-layer.md):
layers can have their own analyses. One capture stays the rule.
Source: fft-modular-runtime M7 D-001/D-002; fft-analysis-window D-009

## Context

The first analyzer registry treated each frequency range as its own analyzer. In a
2026-11-21 hardware sample, two analyzers opened the exclusive USB microphone twice
and the second open failed. Ranges differ only in how one spectrum is grouped into
bars.

## Decision

Capture, transform, and projection have separate identities:

- **Capture** (device, rate, channels, dtype, block size): exactly one per process.
  Never open a second `InputStream` for the same device.
- **Transform** (Hann, block size, 8192-point FFT): exactly one; `AnalyzerRegistry`
  rejects a second.
- **Projection** (range, frequency scale, floor, floor points, aggregation, weight
  points): a per-layer setting. Equivalent projections deduplicate into one
  `AudioProjection`; the primary projection is never removed.

The analysis window (block size) is a launch parameter, not a layer setting. Since
2026-12-30 an analysis runs every 512 or 256 new samples and longer windows overlap, or
follow each other with the `separate` analysis method.

The `per_frequency` method (2026-12-30) runs five FFTs per analysis, one for each window
size, and blends them into one spectrum (`core/frequency_windows.py`). It keeps this
decision's rule: one capture, and one analysis result that every layer reads. It adds a
second, energy-preserving copy of that spectrum when a layer uses `band_energy`.

## Consequences

- Every layer reads the same spectrum; a range change is a projection change staged
  with the layer plan, not a new analyzer.
- The projection key must agree in four places: the registry,
  `CURRENT_BARS_PROJECTION_SETTING_NAMES`, telemetry's `_PROJECTION_FIELDS`, and the
  page's `mappingKey()`. Presentation settings must never split a projection.
- Each distinct projection still costs frame time (Python bin loop).
- A layer's own window comes from this same capture ([ADR-0012](0012-analysis-per-layer.md)).
- The `music-signals` analyzer reads the same capture in the FFT worker and runs only
  while a layer uses it.

## Evidence

Two-range Pi qualification on `981b36d`: one stream, one ALSA capture, exactly one
rFFT per generation ([pi-check-results.md](../benchmarks/pi-check-results.md)).
