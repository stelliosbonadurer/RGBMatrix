# Deploy and service health

Deploy puts one committed source tree on the Pi and restarts the controller on it.
The user sees the phone UI and the boot display come back. This proves that the
commit starts and serves on the real system, with real systemd, sudo, and paths.
It is enough on its own for controller-only changes that the local skill already
proved in the UI.

## Sub-features

- `pi-status` reads the Pi's service, checkout, tree, temperature, throttling, and packages (read-only).
- `pi-deploy` force-pushes the commit to the Pi's `deploy` ref, checks it out detached, and restarts the web unit.
- `pi-health` confirms that `/healthz` answers after the restart (deploy waits up to 30 s).
- `pi-restore` returns to an earlier commit on the user's decision.

## How to get to it (user POV)

- From the Mac, `rgb_Matrix` root: `python3 tools/pi/pi_cycle.py status | deploy <sha> | restore <ref>`.
- The user's own view: `http://raspberrypi.local:8080/` on the phone, and the panel's boot display.

## Driving it with pi_cycle

Preconditions:

- Hardware work approved this session. The candidate is committed on the Mac.
- `status` reads healthy, with a clean Pi tree.

- **Preflight.** Run `python3 tools/pi/pi_cycle.py status`. Exit 0, and the lines
  read `active`, `healthz ok`, `(detached)`, `tree clean`, and `throttled 0x0`.
  Record the HEAD.
- **Deploy.** Run `python3 tools/pi/pi_cycle.py deploy <sha>`. Exit 0, it prints the
  previous SHA (the rollback point), and `/healthz` answers within 30 s. Exit 2 with
  a dirty tree means stop and ask the user.
- **Confirm.** Run `python3 tools/pi/pi_cycle.py status` again. The checkout reads
  `<sha> (detached)`, the tree is clean, the service is `active`, and `healthz ok`.
- **Restore** (only on the user's decision). Run
  `python3 tools/pi/pi_cycle.py restore <previous sha>`. Exit 0, and `status` shows
  that SHA. `restore <current sha>` also restarts a stopped service.

## Gotchas

- `deploy` restarts only `rgb-matrix-web@`. Network-helper changes need that unit's
  own approved restart, and then a `system_info` relaunch to show the result.
- `deploy` pushes with `+<sha>:refs/heads/deploy`, so the Pi's `deploy` ref may move
  backward. The Pi's reflog keeps the old value. Exit 2 from `deploy` can still mean
  the ref moved.
- A healthy `/healthz` proves the HTTP layer started, not that a visualization runs.
  Use the FFT panel check for that.
