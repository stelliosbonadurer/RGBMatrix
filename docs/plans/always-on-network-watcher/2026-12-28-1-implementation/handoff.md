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

## Not checked

Real scans from the web service, the systemd unit and history ownership change, panel
output, the snapshot read after the privilege drop, and any effect of scans on FFT frame
timing or audio. All need the Pi.

## Repository and Pi

Not committed or pushed; Pi untouched. The modified `docs/plans/README.md`,
`audio-analysis-expansion/`, and `pics/` are the user's own work and must stay out of this
project's commit. The plans index has no entry for this project yet for that reason.

## Next step

Commit if the user approves, then an approved Pi check: deploy, reinstall the web unit
([web-service.md](../../../operations/web-service.md#enable-at-boot)), confirm the saved
devices survived, watch a few scans with Music FFT running, then show and stop the panel
display. A performance claim needs a separate approved measurement plan.
