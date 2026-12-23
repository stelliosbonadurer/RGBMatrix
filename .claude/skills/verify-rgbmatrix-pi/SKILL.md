---
name: verify-rgbmatrix-pi
description: Prove an RGBMatrix commit on the real Raspberry Pi and 64x64 LED panel (deploy, then a gated FFT telemetry check on real audio, or bounded runs for other programs) with tools/pi/pi_cycle.py from the Mac. Use only when the user approves hardware work this session ("test it on the Pi", "run a Pi check"), or when a change touches audio, the data plane, a backend, GPIO, native bindings, timing, or anything the local Mac UI can't show. Every step except the read-only status needs the user's approval. For page and controller UI behavior, use verify-rgbmatrix-local instead.
---

# Verify RGBMatrix on the Pi (hardware)

The Pi is a single-user device next to the user. It drives the panel through the
`rgb-matrix-web@<user>.service` controller. The harness is `tools/pi/pi_cycle.py` in
the `rgb_Matrix` checkout. It runs on the Mac with the system `python3` (standard
library only) and sends `tools/pi/remote.py` over SSH. Nothing is installed on the Pi.
Run every command from the `rgb_Matrix` root.

The controlling rules are in the repository's `AGENTS.md` ("Hardware and deployment
safety"). Read that section before the first hardware step of a session.
This skill only makes those rules concrete. If the two disagree, AGENTS.md wins.

## Approval gates (read first)

| Action | Changes the Pi? | Needs |
| --- | --- | --- |
| `pi_cycle.py status` | No (read-only, no sudo) | Nothing. Still say you're running it. |
| `pi_cycle.py deploy <sha>` | Yes: force-pushes the `deploy` ref, stops and starts the service | The user asked this session to try or test on the Pi (approves a **check**) |
| `pi_cycle.py check <sha>` | Yes: stops the service for the runs, restarts it | Same approval as deploy |
| `pi_cycle.py restore <ref>` | Yes | The user's explicit decision. Propose it, never assume it |
| Bounded foreground runs, other SSH commands that change state | Yes | Same approval as a check, stated first |
| Anything that decides something (backend choice, promotion, performance comparison) | Yes | A **measurement**: its own approved plan (AGENTS.md) |

Never reset, overwrite, or delete files on the Pi that a deploy doesn't need. The
Pi's uncommitted work is the one loss that can't be undone. If `deploy` refuses a
dirty Pi tree, stop and ask. Never clean it yourself.

## Launch (target and preflight)

There's nothing to launch: the service runs at boot. "Launch" means putting the
candidate commit on the Pi.

- **Target.** `--host`, else `$RGBMATRIX_PI_HOST`, else the `pi` git remote
  (`ssh://<user>@raspberrypi.local/~/rgb_Matrix`). The checkout is `--checkout`, else
  `$RGBMATRIX_PI_CHECKOUT`, else the remote's path. No hostname is committed.
- **The candidate must be committed.** The Pi checks out whole commits. A dirty Mac
  tree isn't what runs. Commits happen only at the user's approved commit gate
  (plain `git commit`; see CLAUDE.md), never just to enable a check.
- **State the check before starting**, in a line or two: the commit, the runs
  (modes, source, duration), and what counts as a pass.

## Doctor

```bash
python3 tools/pi/pi_cycle.py status
```

Read-only. It exits 0 whenever SSH works (255 when SSH fails), so judge it by the
printed lines, not the exit code. Healthy before a deploy or check means:

- `service   rgb-matrix-web@<user>.service: active`
- `healthz   ok (...)`
- `checkout  <sha> (detached)`. Note this SHA: it's the rollback point if nothing else is.
- `tree      clean`. `DIRTY: [...]` means stop and ask the user; deploy and check will refuse.
- `throttled 0x0`. Any of the low bits (`0x1`–`0x8`) set means undervoltage or
  throttling **now**: stop and report. Sticky bits (`0x10000`–`0x80000`) alone mean
  it happened since boot. Record the value, because a sticky bit that is already set
  can't reveal a repeat during the check.
- `temp` is plausible: past session logs show about 45–58 °C.
- `packages  match pins`. `DRIFT ...` is flagged, not fatal. Record it.
- `system_info N process(es)`: 1 when the boot display is showing, 0 when another
  program (often FFT) is running. Either is fine. Just record which.

## Drive

Pick the recipe from the feature map, [`features/README.md`](features/README.md):

- **FFT check** (the default): `deploy <sha>`, then `check <sha>` with the default
  30 s `direct` run. See [`features/fft-panel-check.md`](features/fft-panel-check.md).
- **Deploy and service health** for controller-only changes:
  [`features/deploy-and-health.md`](features/deploy-and-health.md).
- **Other programs and anything `check` doesn't cover**: bounded foreground runs.
  See [`features/foreground-runs.md`](features/foreground-runs.md).

UI behavior belongs in `verify-rgbmatrix-local` (its `features/` map). Run that first:
a page bug found on the Mac costs no Pi time. This skill proves what the Mac can't:
the panel, audio input, frame timing, native bindings, privilege drop, and systemd
behavior.

## Evidence

**Evidence stays on the Pi.** Don't copy recovery archives or raw run output to the
Mac (AGENTS.md).

- `check` writes `~/rgb-matrix-evidence/<stamp>-<sha7>/` on the Pi (contents:
  development.md, "Pi cycle scripts"). The Mac prints progress, the results table,
  and that path.
- Foreground runs write under `/run/...` (the FFT child drops to `daemon`, which can't
  traverse `/home/<user>`). Move what's worth keeping to `~/rgb-matrix-evidence/` on
  the Pi before cleanup.
- **The record** goes in the session's `log.md` (development mode). It holds the
  commit, every exact command with its exit code, the printed table, the final Pi
  state (a `status` after), the Pi evidence path, and the previous SHA from
  `deploy`. A one-line summary in the style of past logs:
  `` `python3 tools/pi/pi_cycle.py status` — exit 0: web service active, `/healthz` ok, detached at `<sha7>`, clean tree, 52.5 °C, throttled `0x0`, packages match pins. ``
- State what was **not** observed. `check` gates telemetry, not pixels. Unless the
  user looked at the panel and said so, don't claim what it displayed.

## Cleanup

- `check` restarts the service and confirms `/healthz` itself, even after failures.
  Exception: exit 3 with an FFT process still alive leaves the service stopped on
  purpose (two programs must never drive the panel). Report it and don't kill by
  name. Ask the user.
- After foreground runs: restart the service and confirm with `status`. Remove
  runtime overrides, temporary config, and `/run` output directories you created.
  Leave stray processes you didn't start alone and report them.
- **Keep or restore is the user's call.** Propose keeping the candidate or
  `restore <previous sha>`, with your reasoning, and wait. Approval to test is not
  approval to promote.
- In `handoff.md`, list what was kept and removed on the Pi, and name each backup
  with a keep or delete recommendation.

## Helpers

No scripts of its own. The harness is in the source repository:

- `python3 tools/pi/pi_cycle.py status | deploy <sha> | check <sha> [--modes direct,pillow-bulk] [--duration S] [--settle S] [--analysis-window N] [--run-plan source:mode:seconds[:window],...] | restore <ref>`
- Exit codes: the `pi_cycle.py` module docstring.
- Gates and evidence layout: `docs/development.md`, section "Pi cycle scripts".

## Gotchas

- `deploy` restarts only the web unit (`rgb-matrix-web@`). Code that runs when the
  network helper (`rgb-matrix-network@`) starts takes effect only after that unit's
  own approved restart, and `system_info` then needs a relaunch to show the result
  (setup-wifi-password session log, 2026-12). `deploy` also doesn't reinstall
  systemd unit files. It only stops, checks out, and starts (development.md, "Pi
  cycle scripts").
- `check <sha>` resolves the SHA on the Mac and requires the Pi to already be
  detached at it with a clean tree. Run `deploy` first.
- `check` accepts telemetry schema v3 only: commits at or after `8c6bd7d`.
- If the Mac drops the SSH session or you press Ctrl+C, the Pi side finishes the
  current run, skips the rest, restarts the service, and keeps the evidence.
- `pillow-bulk` runs belong in a check only when the change touches that backend or
  the user asks. A backend comparison is a measurement.
- `tests/test_pi_cycle.py` fakes SSH, sudo, systemd, and `vcgencmd`. Only a real run
  proves sudo policy, signal relay through sudo, `/run` permissions, and timing.
