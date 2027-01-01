# 0012: A layer can choose its own analysis

Status: Accepted 2026-12-30
Source: user request (a layer that reacts quickly beside one with bass detail); amends
[ADR-0003](0003-one-capture-one-transform.md)

## Context

One analysis window serves every layer, so a long window for bass detail also slows a
layer meant to follow a solo. The capture already delivers small blocks and keeps
recent ones, so a second window needs no second capture.

## Decision

- A `current-bars` layer has `analysis_method`: `shared` (default) reads the launch's
  analysis; `overlapping`, `separate`, and `per_frequency` give the layer its own, with
  `analysis_window` or `window_cycles`. They are layer settings, changed live by
  `structure.set`.
- One capture stays the rule. The source, capture block, and analysis step stay launch
  parameters, common to every analysis.
- The launch's analysis is unchanged; its results are published first.
  A layer's choice that equals it uses it, and equal choices share one.
- Analyses of the same sound share FFTs by window size (`SharedSpectra` in
  `core/layer_analysis.py`). There are five sizes, so an analysis tick never runs more
  than five FFTs, whatever the layers choose.
- A hidden layer's own analysis runs only while its level meter is read.
- The analysis is part of the projection key, with the range settings.

## Consequences

- The worker does more per tick when layers differ, up to that bound.
- The callback also wakes the worker for blocks that finish no launch window, while a
  layer has its own analysis.
- A layer's first own result comes with the next block, from the sound already kept, so
  a new choice never holds up the panel.
- The launch's analysis ran even when no layer read it. Since `347ff1b` (2026-12-31) it stops then.
- Background noise reads differently between windows, so a layer's noise floor may need
  adjusting with its window.

## Evidence

- `tests/test_fft_layer_analysis.py`: each choice, beside each of four launches, gives the
  same bars bit for bit as a run launched with it; the launch's bars don't change.
- Mac, median time per tick (2026-12-30, a 256 step):

| Launch analysis | Layers' own | Time |
| --- | --- | ---: |
| 1024 | none | 35 µs |
| 1024 | 512 | 74–81 µs |
| 1024 | 512 and 8192 | 109 µs |
| 1024 | per frequency, 16 | 159 µs |
| per frequency, 16 | none | 147 µs |
| per frequency, 16 | 1024 | 162 µs |
| per frequency, 16 | per frequency 8 and 32, 512, 4096 | 204 µs |

Two runs of 4 s per row.

- Pi (`88d41e5`): one visible layer on its own 512 window beside a 2048 launch showed 116.2
  new pictures a second against 117.9 without, one short run each
  ([pi-check-results.md](../benchmarks/pi-check-results.md)). Several different analyses at
  once are not measured there.
