# Remove master theorem

Project: [quick-items](../SCOPE.md) · Milestone: M7 Program colors (scope change: Master Theorem dropped)
Session: `2026-12-22-1-remove-master-theorem` · Started: 2026-12-22

<!-- Written during intake and approved before building. Update it when a decision
changes; otherwise leave it alone. Progress belongs in log.md, results in handoff.md. -->

## Goal

Remove the Master Theorem visualization, which the user called a failure.

## Acceptance criteria

<!-- Observable outcomes, written before implementation. -->
- The registry, controller config, and phone UI no longer offer `master_theorem`.
- Its program, model, renderer, and tests are gone; graph traversal is unaffected.
- Current architecture docs and skills no longer list it.

## Test plan

<!-- Approved at the go gate. Tier (T0–T3) and why; one-line summary with rough
runtime and permissions; what it covers and can't show. Tier commands:
architecture/development.md. Amend it, and re-ask, only on a significant change. -->

## Scope

- **In:** Source removal, tests, READMEs, current architecture docs, verify skills, quick-items M7.
- **Out:** Archived plans and `docs_overview/` (user notes) stay unchanged.
- **Deferred** (to plans/pending at closeout):

## Hardware and operations

<!-- "None authorized"; or "Check:" plus commit, files, runs, and pass condition in
a line or two; or "Measurement:" plus the approved plan (AGENTS.md). -->

Check: deploy `7b194d4`; pass is a healthy service, six programs listed without `master_theorem`, and served `fft_layout.js` with a 5 dB margin. Approved by the user ("commit both and deploy to the Pi").

## Baseline

- rgb_Matrix `main` at `78a4ea7` (Allow multi-layer FFT structure updates to finish); 21 pre-existing change(s)
  - ` M README.md`
  - ` M architecture/README.md`
  - ` M config/matrix-controller.json`
  - ` M matrix_controller/controller_config.py`
  - ` M matrix_controller/definitions.py`
  - ` M matrix_controller/registry.py`
  - ` M matrix_controller/static/js/programs/fft_layout.js`
  - ` M my_programs/dsa_visualizations/__init__.py`
  - `D  my_programs/dsa_visualizations/master_theorem.py`
  - `D  my_programs/dsa_visualizations/model.py`
  - `D  my_programs/dsa_visualizations/rendering.py`
  - ` M tests/fixtures/cli_flag_vectors.json`
  - ` M tests/js/fft_layout.test.mjs`
  - ` M tests/test_controller_config.py`
  - ` M tests/test_import_boundaries.py`
  - ` M tests/test_launcher.py`
  - `D  tests/test_master_theorem.py`
  - ` M tests/test_registry.py`
  - ` M tests/test_runtime_transport.py`
  - ` M tests/test_web_pages.py`
  - `?? pics/Photos-1-001.zip`
- RGBMatrix_Agents `main` at `e303310` (Record Calibrate all (D-009) and the removed All layers buttons and cost note; 1258420 deployed and kept on the Pi (rollback 83af694)); 16 pre-existing change(s)
  - ` M .claude/skills/verify-rgbmatrix-local/SKILL.md`
  - ` M .claude/skills/verify-rgbmatrix-local/features/home.md`
  - ` M .claude/skills/verify-rgbmatrix-pi/features/foreground-runs.md`
  - ` M architecture/README.md`
  - ` M architecture/architecture.md`
  - ` M architecture/managed-visualization-inventory.md`
  - ` M architecture/repository-map.md`
  - ` M architecture/web-service-operations.md`
  - ` M plans/current/auto-noise-floor/STATE.md`
  - ` M plans/current/quick-items/SCOPE.md`
  - `?? plans/current/auto-noise-floor/2026-12-22-3-calibrate-all-timeout/handoff.md`
  - `?? plans/current/auto-noise-floor/2026-12-22-3-calibrate-all-timeout/log.md`
  - `?? plans/current/auto-noise-floor/2026-12-22-3-calibrate-all-timeout/plan.md`
  - `?? plans/current/auto-noise-floor/2026-12-22-4-calibration-headroom/handoff.md`
  - `?? plans/current/auto-noise-floor/2026-12-22-4-calibration-headroom/log.md`
  - `?? plans/current/auto-noise-floor/2026-12-22-4-calibration-headroom/plan.md`

## Decisions

<!-- D-001 — title. Decision, the deciding evidence, rejected alternatives, and the
user's answer when one was asked. Record real choices only, not restated scope.
Mark superseded decisions instead of deleting them. -->
