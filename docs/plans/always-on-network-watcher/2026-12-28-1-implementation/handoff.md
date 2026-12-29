# Handoff: always-on network watcher

## Outcome

The controller scans the network every 60 s from one thread, whatever is on the panel.
`/network-watcher` shows devices and history; the panel display starts only on request.
An opt-in join alert briefly takes over the panel when a device arrives.
Decisions D-001 to D-010 are in [plan.md](plan.md).

## Checked locally (2026-12-28, the watcher before its commit)

- Full suite: 1,524 tests, one error, the known order-dependent
  `test_portaudio_host_failure_is_a_public_bounded_error`. Run as parallel processes.
- Browser journey `network-watcher`: 11 of 11 steps, run `20261228-232901`. The page and
  scripts are real; the watcher, status, and launch replies are fixtures.
- Journey `fft-scenes` fails at step 2 (layer brightness) on this tree and on a clean
  `40bf860` alike, so its selector is out of date. Not fixed here.

## Checked on the Pi (2026-12-28)

`8c6e196` deployed, its systemd unit installed, service restarted. The ownership step
exited 0; all 10 saved devices kept their first-seen times. Two scans finished about 60 s
apart with no errors while Music FFT ran, at 118 to 121 swaps/s and about 15 ms slowest
frame both during and between scans. That is an observation, not a measurement.

### Join alert (2026-12-29, `ce1fbc0`)

Full suite before deploying: 1,537 tests, the same one known error. The `network-watcher`
journey passed 12 of 12 steps, run `20261228-235355`, before the layer fix, which changed no
page code. On the Pi, a rehearsal with a test card ran the real takeover code over HTTP: the
display read the snapshot and reported the card for about 15 s, then Music FFT came back with
all 4 layers. The layer bug found while deploying `43fe7e6` is in [log.md](log.md).

## Not checked

A real device joining, from the scan through the controller's own relaunch; how the panel
looked, since only telemetry was read; Cellular Automata's overlay on the Pi; audio during
scans; and scans' effect on FFT timing by an approved measurement.

## Repository and Pi

Pushed to `origin/main` through `ce1fbc0`, which the Pi runs with the alert on. To undo only the
alert, go back to `8c6e196`, not `43fe7e6`, which loses FFT's layers. Before the watcher:
`50c2f0b`.

The old unit, device history, and FFT layers are on the Pi in
`~/rgb-matrix-evidence/20261228-8c6e196-network-watch/`; delete them once the watcher has
run well for a while. The FFT state from before the join alert is in `~/rgb-matrix-evidence/20261229-join-alert/`; delete it
too once a real alert has worked. After a rollback to `50c2f0b`, reinstall `unit.before` and give
`network-watcher/` back to `daemon`, or the old version can't save devices.
`docs/plans/README.md` has no entry for this project, because it holds the user's own
uncommitted edit.

## Next step

Reconnect a phone that has been off Wi-Fi for more than 10 minutes. Watch for the card within
about a minute, then for the previous program to return.
