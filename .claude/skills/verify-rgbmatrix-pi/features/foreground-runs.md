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
- **Read the managed argv.** While the program (or the boot display) runs under the
  controller: `ps -eo user,pid,ppid,args | grep "[m]y_programs/"`. The `root` line is
  `sudo -n -E <venv python> <script> <matrix flags> <program flags>`; its child runs as
  `daemon` once the matrix drops privileges. Copy the matrix flags from it. Never print
  the process environment: `RGB_MATRIX_PROGRAM_CONFIG` can hold private program files.
- **Stop the service.** On the Pi:
  `sudo systemctl stop rgb-matrix-web@<user>.service`.
  `systemctl is-active` reads `inactive`.
- **Bounded run.** Make a new output directory the user owns (the program drops to
  `daemon`, which can't traverse `/home/<user>`), e.g. `sudo install -d -o <user>
  /run/ft-check`, then from the program's folder:
  `sudo -n -E timeout --preserve-status -k 10 -s TERM 60 <venv python> main.py <matrix
  flags> <program flags> > /run/ft-check/direct.log 2>&1; echo $?`. `timeout` sends
  SIGTERM through sudo at 60 s and `--preserve-status` returns the program's own exit
  status, 0 for a clean stop. Proven for Flight Tracker (`--lat`/`--lon` at a public
  airport) in flight-tracker M4, 2026-12-27: exit 0, the log's start and `stopped`
  lines, the panel blank at 60 s.
- **Restart.** Run `sudo systemctl start rgb-matrix-web@<user>.service`, then
  `python3 tools/pi/pi_cycle.py status` from the Mac. The lines read `active` and
  `healthz ok`.
- **Managed launch** (privilege drop with the controller's environment): the user
  launches from the phone; the `ps` line above shows the child as `daemon` and its
  argv, which must hold no private values (Flight Tracker's home reaches it only in
  `RGB_MATRIX_PROGRAM_CONFIG`).
- **Clean up.** Remove the `/run/<dir>` you created, after moving anything worth
  keeping to `~/rgb-matrix-evidence/<stamp>-<sha7>-<program>/` on the Pi.

## Gotchas

- Take the program's exact command from the controller, not memory: the running
  child's argv (above), or `python3 launch_rgbmatrix.py --program <module> --no-sudo
  --dry-run`; `matrix_controller/definitions.py` / `registry.py` build the managed argv.
- Use `sudo -E`, as the controller does. Plain `sudo` resets HOME to `/root`, and the
  font lookups in Flight Tracker, Network Watcher, and System Info use `Path.home()`:
  the run exits 1 at once with `Couldn't load font` (roadmap, 2026-12-27).
- `pgrep -f <name>` over SSH also matches the SSH shell's own command line. Use the
  `[m]y_programs` bracket form, or `ps`, before reporting a process still running.
- Never leave the service stopped. Restart it even when the run fails.
- Only the programs and processes you started may be stopped. Find anything else
  with `pgrep -af` and report it, never kill it.
