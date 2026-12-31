# Audio analysis expansion: current state

Last updated: 2026-12-27 by `2026-12-27-1-research` · Source: uncommitted on `main`

## Built so far

- M0: [proposal.md](proposal.md) assesses the current audio path, compares eleven
  capabilities, recommends a compiled demand-driven feature pipeline, and gives a
  staged validation and benchmark plan.
- No production code, tests, generated files, dependencies, or Pi state changed.

## Decisions in force

- None from this project. The proposal's recommendations and open decisions are not
  accepted decisions.
- Existing ADR-0001, ADR-0002, ADR-0003, and ADR-0005 remain binding.

## Interfaces and invariants

- `AudioProcessor` owns the one stream, current block, analysis worker, one FFT, bar
  projections, and the optional `MusicSignalsDetector`.
- `AnalyzerRegistry` rejects a second transform and stages projection/signal use with
  `PreparedProjectionPlan`.
- `OrderedLayerPlan` leases one latest result per analyzer group and calls compiled
  layer functions; it does not resolve IDs or validate per frame.
- Structure updates replace layers and backend while analyzers remain launch-owned.

## Tests

- Documentation-only T0: `test_doc_paths` and `git diff --check`.
- No audio correctness or performance claim was tested. The Pi estimates in the
  proposal remain estimates until an approved T3 measurement.

## Reusable tooling

- Existing deterministic 120 BPM track: `tests/fft_music_track.py`.
- Existing FFT telemetry and `tools/pi/pi_cycle.py` are suitable foundations, but the
  proposed feature-stage timings and accuracy reports do not exist yet.

## Known risks and limits

- Existing Pi data does not isolate detector cost from music-automata rendering.
- Current capture retains only the latest callback block; long/overlapping windows need
  a shared bounded history before pitch, robust chroma, or HPSS can be correct.
- Latest-value vectors do not preserve every event timestamp. Event semantics need an
  explicit M1 decision.
- Latest `librosa` is incompatible with the Pi's Python 3.11; `aubio` and Essentia have
  license/build/maintenance concerns described in the proposal.
