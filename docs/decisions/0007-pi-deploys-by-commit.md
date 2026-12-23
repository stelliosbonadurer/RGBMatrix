# 0007: The Pi runs exact commits, deployed and checked from the Mac

Status: Accepted 2026-11-20
Source: test-telemetry-infra M1 D-002, M3 D-002/D-005, M4 D-001/D-002/D-003/D-007/D-008

## Context

Before 2026-11-20 the Pi ran a hand-edited working tree, so no measurement could name
the code it measured.

## Decision

- The Pi checkout is a clean, detached checkout of an exact SHA. The Mac pushes over
  SSH (the `pi` git remote, ref `deploy`); the Pi needs no credentials.
- `tools/pi/pi_cycle.py` (Mac) sends `tools/pi/remote.py` over SSH stdin. `deploy`
  prints the previous SHA as the rollback point; `restore` is always the user's call.
- `check` builds argv from the checkout's controller, asserts the Pi is at the
  Mac-resolved SHA, and takes its gates from the Mac's tool version, never from the
  candidate. It never deploys.
- The target host comes from `--host`, `RGBMATRIX_PI_HOST`, or the `pi` remote. No
  hostname is committed.
- Evidence stays on the Pi under `~/rgb-matrix-evidence/`, never pruned
  automatically. Telemetry is enabled only by FFT CLI flags, with a versioned schema
  pinned by `tests/test_fft_telemetry.py`.

## Consequences

- A candidate must be committed before any hardware check.
- Never reset or clean the Pi's tree: `deploy` refuses a dirty tree, and the user
  decides.
- Measurements quote commit SHAs; a dirty tree needs file hashes.

## Evidence

Usage and gates: [development.md](../development.md#pi-cycle-scripts).
