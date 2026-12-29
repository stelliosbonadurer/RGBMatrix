# Implementation log

- Read current implementation/tests, architecture, known issues, project workflow,
  and archived Network Watcher scope/state/latest handoff.
- Preserved the user's pre-existing work. Created a separate project directory;
  left the modified plans index untouched.
- Delegated service, panel consumers, and web UI to three workers with disjoint
  file ownership and agreed snapshot/API contracts.
- The first session ended at its usage limit with the panel-stop route, one asset route,
  and the docs missing. A second agent session resumed from the working tree: it added
  those, D-007 to D-009, and tests, and removed the program page's old live panel.
- Committed `8c6e196`; `pi_cycle.py deploy` exit 0 (previous `50c2f0b`), unit installed, FFT
  relaunched with its saved layers. Final `status`: active, healthy, clean, 53.0 °C, `0x0`.
- Join alert (D-010): committed `43fe7e6`; `pi_cycle.py deploy` exit 0 (previous `8c6e196`).
- Relaunching FFT there from a full layer snapshot failed: a launch accepts only
  `output_backend` and `layers`, so FFT refused the extra fields and started with its default
  layer. The alert had the same bug. The user's 4-layer scene was briefly replaced; the alert was
  turned off before any real alert ran, and the layers were restored and matched.
- Fixed in `ce1fbc0`, with a test that passes the alert's own capture through FFT's real
  validator and fails on the old code. Full suite: 1,537 tests, the one known error. Deployed.
- Rehearsal on the Pi (2026-12-29): the real `ArrivalAlert` class, driven over HTTP with a test
  card. Watcher launched at 0.8 s, card reported from 1.7 s to 16.4 s, FFT relaunched at 17.0 s
  with all 4 layers matching. Alert then turned on. Final `status`: active, healthy, clean,
  detached at `ce1fbc0`, 57.9 °C, `0x0`, packages match pins.
