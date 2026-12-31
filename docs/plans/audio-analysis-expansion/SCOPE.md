# Audio analysis expansion

Status: active
Started: 2026-12-27

## Objective

Expand Evolvi RGB beyond spectrum bars with reusable musical-event, rhythm, pitch,
harmony, timbre, and time-domain features while preserving one audio capture,
low-latency rendering, and the compiled hot path.

## Definition of done

- A reviewed architecture assigns capture, transforms, shared feature extraction,
  historical state, publication, and layer consumption to concrete owners.
- Every proposed capability has an algorithm, inputs, outputs, visual uses, Pi cost
  estimate, implementation options, and limitations.
- A prioritized vertical-slice roadmap and baseline-relative validation plan exist.
- No implementation starts until the user accepts the architecture and the first
  milestone's acceptance and hardware-measurement gates.

## In scope

- Onset, beat, tempo, pitch, chroma/chords, centroid, flux, waveform/RMS, flatness,
  bandwidth, and harmonic/percussive analysis.
- Reuse of the existing capture, FFT, `music-signals`, runtime graph, transports, and
  layer compiler.
- Update-rate, window, state, event, feature-requirement, disablement, and benchmark
  design.

## Out of scope

- Production code, generated catalogs, phone controls, new layer implementations,
  dependency installation, Pi access, and hardware measurements.
- Polyphonic transcription, source classification, neural inference, and changes to
  panel output or pacing.

## Protected behavior and baseline

Baseline: `40bf8600` on `main`. Preserve ADR-0001 through ADR-0003 and ADR-0005: one
process, one `InputStream`, one transform until a measured multi-transform design is
approved, whole-structure updates, and a concrete array-based frame plan. Preserve the
accepted direct renderer and existing bars/music-automata behavior.

## Milestones

| # | Milestone | Status | Sessions |
| --- | --- | --- | --- |
| M0 | Research and architecture proposal | done | `2026-12-27-1-research` |
| M1 | Review and decide first vertical slice | todo | — |
| M2 | Implement approved low-cost slice | blocked on M1 | — |
| M3 | Measure and decide rhythm/tonal expansion | blocked on M1 | — |

## Deferred items

- Exact implementation milestones after M1; do not pre-approve them from the proposal.
- Reconstructed harmonic/percussive audio. The proposal recommends feature masks and
  ratios first; waveform reconstruction needs a separate demonstrated visual need.
- Polyphonic note transcription and machine-learned chord or beat models.

## Scope change log

| Date | Change | Approved in |
| --- | --- | --- |
| 2026-12-27 | Initial research scope from the user's request; implementation held for review. | `2026-12-27-1-research` |
