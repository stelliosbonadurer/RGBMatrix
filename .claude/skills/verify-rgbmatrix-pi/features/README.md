# RGBMatrix hardware verification map

This directory is the maintained source for proving RGBMatrix behavior on the real
Pi and panel. Read this index and `../SKILL.md` (approval gates) before any
hardware step, then use the matching feature file as the recipe. Page and controller
UI behavior is mapped in `../../verify-rgbmatrix-local/features/`. Prove it there
first.

## Baseline preconditions

- The user approved hardware work this session (a check), or only `status` is used.
- The candidate is a commit. The Mac's `pi` remote (or `--host`) reaches the Pi.
- `python3 tools/pi/pi_cycle.py status` reads healthy (SKILL.md, Doctor), and its
  HEAD is recorded as the rollback point.
- The check is stated before it starts: commit, runs, and pass criteria.

## Driving conventions

- Run from the `rgb_Matrix` root on the Mac. Use `pi_cycle.py` subcommands, not
  hand-written SSH, wherever a subcommand covers the step.
- One question per check. Add modes, sources, or longer durations only when the
  question needs them.
- Never leave two programs driving the panel. If `check` exits 3 with an FFT
  process alive, stop and ask.

## Proof and skip reporting

- Proof is the printed results table, the exit code, the Pi evidence path, and a
  final `status`, all recorded in the session `log.md`.
- `check` gates telemetry (timing, callbacks, throttling), not what the panel shows.
  Say what was not observed. Visual claims need the user's own look at the panel.
- Report every gate that failed, with its value, and every step that was skipped,
  with the reason.

## Feature entry contract

Each feature file starts with an H1 title and one paragraph describing the
user-visible behavior. It then uses exactly four H2 sections in this order:
`Sub-features`, `How to get to it (user POV)`, `Driving it with pi_cycle`, and
`Gotchas`. The driving section starts with `Preconditions:` and pairs each action
with an exact command and its observable result.

## Features

| Feature | Status |
| --- | --- |
| [Deploy and service health](./deploy-and-health.md): put a commit on the Pi and prove the controller comes back healthy | Not yet driven by this skill. `status` awaits the user's approval to run |
| [FFT panel check](./fft-panel-check.md): gated telemetry runs of Evolvi Music on real audio | Not yet driven by this skill (the harness has run in past sessions) |
| [Foreground runs](./foreground-runs.md): bounded runs for what `check` doesn't cover | Driven in flight-tracker M4 (2026-12-27): a direct run and a managed launch |
