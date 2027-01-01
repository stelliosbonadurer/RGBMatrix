# Agent instructions

Evolvi RGB: a Raspberry Pi 4 drives a 64×64 HUB75 panel, controlled from a phone. The main
program is a real-time music FFT visualizer. "Evolvi RGB" is the display name only; code,
env vars, storage keys, systemd units, and Pi paths keep their `rgb_Matrix` / `rgb-matrix`
names. Likewise the visualizer is shown as "Evolvi Music" (until 2026-12-31 "Music FFT"),
and its program ID, files, and code stay `fft`. Don't rename them without a scoped
project. The source is authoritative: when a doc disagrees with the code, trust the code
and fix the doc.

## Map

| Area | Code | Read first |
| --- | --- | --- |
| Control plane: HTTP service, phone pages, one supervised child | `matrix_controller/` | [ARCHITECTURE.md](ARCHITECTURE.md), [docs/internals.md](docs/internals.md) |
| Network plane: root helper, setup AP, recovery button | `matrix_network/` | [docs/operations/network-fallback.md](docs/operations/network-fallback.md) |
| Evolvi Music runtime (layers, projections, backends) | `my_programs/fft_program/` | [docs/internals.md](docs/internals.md#fft-runtime-module-ownership), [docs/analyzers.md](docs/analyzers.md) (what it can hear) |
| Other managed programs | `my_programs/` (sorts, graph traversal, cellular automata, network watcher, system info) | [docs/programs.md](docs/programs.md) |
| Pi deploy/check, FFT layer tool | `tools/pi/`, `tools/fft_layers.py` | [docs/development.md](docs/development.md#pi-cycle-scripts) |
| Config, deploy assets, tests | `config/`, `deploy/`, `tests/` | [docs/repository-map.md](docs/repository-map.md) |

Read on demand, not up front:

- [docs/development.md](docs/development.md): Mac test environment, commands, telemetry, validation tiers, change patterns.
- [docs/glossary.md](docs/glossary.md): what scene, layer, mood, theme, and Color 1 to 4 mean. Use these words.
- [docs/known-issues.md](docs/known-issues.md): open defects and traps. Check it before editing an area.
- [docs/lessons.md](docs/lessons.md): mistakes already paid for, each with the check that catches it.
- [docs/decisions/](docs/decisions/README.md): ADRs in force, including rejected designs
  (separate matrix process, generic compositor, Pillow upload as the default).
- [docs/benchmarks/](docs/benchmarks/README.md): Pi measurements, failed optimizations included.
- [docs/operations/](docs/operations/web-service.md): web service and Pi deployment;
  Bluetooth in [`my_programs/fft_program/docs/bluetooth_audio.md`](my_programs/fft_program/docs/bluetooth_audio.md).
- [docs/history.md](docs/history.md): every finished project in a few lines, decisions still in force, and ideas the user dropped;
  [docs/roadmap.md](docs/roadmap.md): what is left (not approved work); [docs/plans/](docs/plans/README.md): the active projects.
- [docs/guides/](docs/guides/fft-math.md): FFT math explainer, connection guide, cheatsheet.

## Begin every task

1. Read the request and the records it names. For project work, read the project's
   `SCOPE.md`, `STATE.md`, and latest session `handoff.md` only, not every session.
2. Run `git status --short`. Pre-existing modified or untracked files are the user's
   work: don't overwrite, discard, reformat, or fold them in without approval.
3. Read the implementation and its tests before proposing a change.
4. Keep scope tight. Out-of-scope findings go to [docs/roadmap.md](docs/roadmap.md)
   with the user's agreement, not into the current change.

## Engineering constraints

- **FFT hot path** ([ADR-0002](docs/decisions/0002-compiled-hot-path.md)): validate and
  compile off the frame path; per frame, use stable NumPy buffers with no per-frame
  allocation, boxing, or validation. Name every new allocation, copy, lock, or wait.
  No per-sample Python work in the audio callback.
- **One process, one capture** ([ADR-0001](docs/decisions/0001-single-process-fft-runtime.md),
  [ADR-0003](docs/decisions/0003-one-capture-one-transform.md),
  [ADR-0012](docs/decisions/0012-analysis-per-layer.md)): never open a second `InputStream`;
  frequency ranges are per-layer projections, and layers' own analyses share the capture.
- **Whole-structure updates** ([ADR-0005](docs/decisions/0005-whole-structure-updates.md)):
  FFT changes are complete `structure.set` documents applied between frames; clients build
  from the snapshot, never from hardcoded copies.
- **Boundaries** (enforced by `test_import_boundaries`, `test_source_rules`): the control
  plane imports no NumPy, matrix, or audio code; no shell in `matrix_controller/`,
  `matrix_network/`, or `tools/`; `matrix_network/` opens no internet socket and never
  launches visualizations.
- **Generated files**: `static/fft_catalog.json`, `static/ca_patterns.json`,
  `tests/fixtures/cli_flag_vectors.json`, and the settings tables in `ARCHITECTURE.md` are
  generated; a failing test prints the regenerate command.
- Don't edit the ignored `rpi-rgb-led-matrix/` checkout or legacy scripts unless asked.

## Validate

Use the Mac venv (`.venv`, Python 3.11 with the Pi's NumPy/Pillow pins;
[setup](docs/development.md#mac-test-environment)). Tiers ([details](docs/development.md#validation-tiers)):

- **T0** compile check, focused tests, `git diff --check`.
- **T1** T0 plus every touched area's suites from the [tests table](docs/repository-map.md#tests).
- **T2** everything: `.venv/bin/python -m unittest discover -s tests -q` (needs loopback
  sockets and Node 22+; one known order-dependent error in `test_fft_audio_source`).
- **T3** hardware (below). Page changes: prove them with the `verify-rgbmatrix-local` skill.

Tests can't prove audio content, native bindings, GPIO timing, privilege drop, or panel
output. Say so explicitly when a change touches them.

## Hardware and deployment safety

The Pi is a single-user device next to the user. The one loss that can't be undone is
overwriting the Pi's uncommitted work: never reset, overwrite, or remove files there that
a deploy doesn't need. The `verify-rgbmatrix-pi` skill makes these rules concrete.

- **Approval.** Don't deploy, stop or restart services, run anything on the Pi, or do LAN
  tests without approval. A request to try or test something on the Pi approves a
  **check**; a **measurement** (anything that decides a backend, a promotion, or a
  performance question) needs its own approved plan naming baseline and candidate
  commits, conditions, run order and duration, metrics, gates, and the decision rule.
- **Check.** State the commit, runs, and pass condition first. The candidate must be
  committed. From the repository root on the Mac: `python3 tools/pi/pi_cycle.py status`,
  then `deploy <sha>` (it prints the previous SHA, the rollback point; if it refuses a
  dirty Pi tree, stop and ask), then `check <sha>` (default one 30 s `direct` run).
  For anything `check` can't run, deploy, stop the service, do bounded foreground runs
  with output under `/run`, restart, and confirm with `status`.
- **Evidence and backups stay on the Pi.** Record commands, exit codes, the printed
  table, final Pi state, the evidence path, and the previous SHA.
- **After.** Propose keep or restore and wait for the user's decision; approval to test is
  not approval to promote. Remove overrides, temporary config, `/run` output, and stray
  processes.

## Records and workflows

- **Development mode:** when the user says "development mode", read and follow
  [docs/workflows/development-mode.md](docs/workflows/development-mode.md).
- **Critic:** only when the user asks to consult the critic, follow
  [docs/workflows/critic.md](docs/workflows/critic.md).
- Number decisions (`D-001`) within a project; promote cross-project ones to an ADR.
  Write acceptance criteria as observable outcomes before implementing. Separate facts,
  measurements, inferences, recommendations, and user decisions.
- Never commit or push without the user's approval ([CLAUDE.md](CLAUDE.md#commits)).
- This repository is public: write addresses, MACs, usernames, and home paths as
  placeholders (`<user>`, `<pi-host>`). Backticked source paths in docs must exist
  (`tests/test_doc_paths.py`).
