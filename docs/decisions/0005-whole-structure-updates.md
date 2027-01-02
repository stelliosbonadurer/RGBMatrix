# 0005: FFT changes are whole structure documents applied between frames

Status: Accepted 2026-11-23
Source: roadmap R-D-006; web-control-refactor D-015, D-051, D-064; fft-level-controls D-007, D-028

## Context

Early designs exposed per-control live patches. They needed per-field validation in
the child, partial-state handling, and keyboard and patch paths that drifted apart.
A layered runtime makes partial edits harder still.

## Decision

- The layer structure (`output_backend` plus up to 16 ordered layers; 8 until 2026-12-30;
  and since 2026-12-30 the optional shared `colors`, [ADR-0015](0015-shared-colors.md)) is the FFT's
  only runtime configuration. `structure.set` takes the whole document; there is no
  `PATCH` and no per-control live edit. One exception since 2026-12-30: moving the color
  map's points ([ADR-0016](0016-color-map-steering.md)).
- A change is validated and compiled on the listener thread, then swapped by the
  render thread between frames. An invalid or failed change leaves the previous plan
  active. One structural request may be in flight at a time.
- A layer that keeps its ID keeps its auto-level envelope, bars, and peaks; a new ID
  starts fresh.
- A launch may carry one structure (`RGB_MATRIX_LAUNCH_STRUCTURE`), applied by the
  same validator before the first frame. The child persists nothing; scenes and saved
  layers live in the web service.
- Launch parameters (audio source, analysis window, matrix settings) change only by
  relaunching.

## Consequences

- Clients (the FFT page, `tools/fft_layers.py`) build from the snapshot's structure and
  capabilities, never from hardcoded copies, and send the complete document back.
- Every object in a runtime command is capped at 64 fields (`MAX_RUNTIME_CHANGES`,
  raised from 32 to 48 on 2026-12-29 for the particle settings and to 64 on 2026-12-30), and a layer's settings are
  one object. The byte limits are nearer; see [known issues](../known-issues.md).
- The page owns the draft; stored shapes go through one reconcile path
  (`reconcile` in `fft_reconcile.js`) so the child can stay strict.

## Evidence

Transaction and rollback rules: [internals.md](../internals.md#layers-projections-and-structure-changes).
