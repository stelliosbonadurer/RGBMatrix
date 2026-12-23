# Foreground runs

For what `check` doesn't cover (controller changes, non-FFT programs, anything that
isn't an FFT telemetry run), the agent deploys the commit, stops the service, runs
the program in the foreground for a bounded time, then restarts the service. The
user sees that program on the panel during the run.

## Sub-features

- `fg-program` runs a managed program (`sorts`, `graph_traversal`, `system_info`) with a time bound.
- `fg-controller` runs controller code paths that need the real system (sudo, privilege drop, systemd).
- `fg-restore-service` restarts the service and confirms it afterwards.

## How to get to it (user POV)

- SSH from the Mac to the `pi` remote's host, after `pi_cycle.py deploy <sha>`.
- The user sees the program on the panel, then the boot display again.

## Driving it with pi_cycle

Preconditions:

- Hardware work approved this session. The exact commands, duration, and pass
  criteria are stated to the user before starting.
- `deploy <sha>` succeeded, and `status` is healthy.

- **Deploy.** Run `python3 tools/pi/pi_cycle.py deploy <sha>`. Same results as in
  deploy-and-health.
- **Stop the service.** On the Pi:
  `sudo systemctl stop rgb-matrix-web@<user>.service`.
  `systemctl is-active` reads `inactive`.
- **Bounded run.** Start the program the way the controller would, with an outer
  `timeout`, and write output under a new `/run/<dir>`. The FFT child drops to
  `daemon`, which can't traverse `/home/<user>`. The process ends by itself or at
  the timeout, and the exit code and log are captured.
- **Restart.** Run `sudo systemctl start rgb-matrix-web@<user>.service`, then
  `python3 tools/pi/pi_cycle.py status` from the Mac. The lines read `active` and
  `healthz ok`.
- **Clean up.** Remove the `/run/<dir>` you created, after moving anything worth
  keeping to `~/rgb-matrix-evidence/` on the Pi.

## Gotchas

- Take the program's exact command from the controller, not memory.
  `python3 launch_rgbmatrix.py --program <module> --no-sudo --dry-run` prints a
  launch line, and `matrix_controller/definitions.py` / `registry.py` build the
  managed argv. This recipe hasn't been run by this skill yet. Write the exact
  commands into this file after the first approved run.
- Never leave the service stopped. Restart it even when the run fails.
- Only the programs and processes you started may be stopped. Find anything else
  with `pgrep -af` and report it, never kill it.
