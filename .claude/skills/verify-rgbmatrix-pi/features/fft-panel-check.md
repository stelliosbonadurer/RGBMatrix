# FFT panel check

The check runs Evolvi Music on the deployed commit with real audio input and the real
panel, for a bounded time, under telemetry. It then gates frame delivery, analysis
freshness, callback rate, and throttling. It's the standard hardware proof for any
FFT, audio, layer, backend, or data-plane change.

## Sub-features

- `check-default` runs one 30 s `direct` run after a 5 s settle, from the USB mic.
- `check-backend` adds `pillow-bulk` (`--modes direct,pillow-bulk`) when the change touches that backend.
- `check-window` sets the analysis window for every run (`--analysis-window N`, one of the Pi checkout's choices).
- `check-run-plan` runs a mixed sequence, for example Bluetooth input (`--run-plan usb-mic:direct:60,bluetooth:direct:90`).

## How to get to it (user POV)

- From the Mac, `rgb_Matrix` root: `python3 tools/pi/pi_cycle.py check <sha> [options]`, after `deploy <sha>`.
- The user sees the panel switch to the FFT during the runs, then back to the
  previous service state.

## Driving it with pi_cycle

Preconditions:

- Hardware work approved this session. The deploy feature is done: the Pi is detached at `<sha>`, with a clean tree.
- The commit is at or after `8c6bd7d` (telemetry schema v3).
- For `usb-mic` runs, the mic is plugged in. For `bluetooth`, a phone is paired and streaming.

- **Default check.** Run `python3 tools/pi/pi_cycle.py check <sha>`. Exit 0, and the
  Markdown table shows every gate passing for run `usb-mic-direct` (or the
  label it prints). The last lines name `~/rgb-matrix-evidence/<stamp>-<sha7>/` on
  the Pi.
- **Gates to read in the table:** the process exited 0 in time without SIGKILL,
  schema v3, `valid` and `duration_complete`, `sample_count` > 0,
  `analyzed_published_fraction` ≥ 0.95, `result_age` p95 < 2 × block / sample rate
  (23.22 ms at 512 / 44.1 kHz), callback rate within 2 %, zero callback-status and
  worker-failure deltas, capacity not exhausted, and no current or new sticky
  throttle bits.
- **Backend change.** Run
  `python3 tools/pi/pi_cycle.py check <sha> --modes direct,pillow-bulk`. Both runs
  pass their gates.
- **Window change.** Run `python3 tools/pi/pi_cycle.py check <sha> --analysis-window 2048`.
  Labels carry `-w2048`, and a report-only window comparison section is added.
  Exit 2 before anything stops means the window isn't one of the checkout's choices.
- **After.** Run `python3 tools/pi/pi_cycle.py status`. The service is `active` and
  `healthz ok`. Record the table, exit code, evidence path, and final state in `log.md`.

## Gotchas

- `check` doesn't deploy. A Pi that isn't detached at `<sha>` with a clean tree gets
  exit 2.
- Exit 3 with an FFT process still alive leaves the service stopped on purpose.
  Don't kill by name. Ask.
- The CPU-cores column has only run against a fake `/proc`. Compare it with `top`
  on the first real run before trusting it.
- Gates passing doesn't prove the picture is right. Ask the user to look at the
  panel when the change is visual.
- A longer `--duration` or a mode comparison that decides something is a
  **measurement**. It needs its own approved plan.
