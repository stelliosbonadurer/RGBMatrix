# Handoff: always-on network watcher

## Outcome

The controller scans the network every 60 s from one thread, whatever is on the panel.
`/network-watcher` shows devices and history; the panel display starts only on request.
Decisions D-001 to D-009 are in [plan.md](plan.md).

## Checked locally (2026-12-28, `40bf860` plus uncommitted changes)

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

## Not checked

The panel display and its snapshot read after the privilege drop, Cellular Automata's
overlay, audio during scans, and scans' effect on FFT timing by an approved measurement.

## Repository and Pi

Not pushed. Previous Pi commit: `50c2f0b`. The old unit, device history, and FFT layers are
on the Pi in `~/rgb-matrix-evidence/20261228-8c6e196-network-watch/`; delete them once the
watcher has run well for a while. After a rollback, reinstall `unit.before` and give
`network-watcher/` back to `daemon`, or the old version can't save devices.
`docs/plans/README.md` has no entry for this project, because it holds the user's own
uncommitted edit.

## Next step

Show Network Watcher on the panel from the phone, look at it, and stop it.
