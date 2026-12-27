# Log: Pi check resumed, docs, closeout

<!-- Append short entries as work happens: what changed (files and why), exact test
commands with results, measurements, failed approaches that matter. Raw output
goes in artifacts/ with a link here. Don't restate plan.md. -->

## Parking lot

<!-- Out-of-scope discoveries, one line each. Triaged with the user at closeout. -->
- The M4 session's two items carry over ([log](../2026-12-27-2-pi-check/log.md#parking-lot)).
- Offline screen (criterion 6) not seen on the Pi: skipped by the user's decision (D-024).
- M5 extras (follow a flight, sleep schedule, panel radar view) not started; the project
  closes without them (D-024).

## Entries

- Bootstrap: `python3 tools/pi/pi_cycle.py status` — exit 0: web service active, `/healthz`
  ok, detached at `86d6a8e`, clean tree, 58.9 °C, throttled `0x0`, packages match pins,
  `system_info` 0 processes.
- The private home file is saved under the controller state directory
  (`/var/lib/rgb-matrix-controller/program-files/` by default), outside the checkout, so
  saving it can't dirty the Pi's tree.
- Intake (user): M4; T0 + rule suites; T3 check reconfirmed; Music FFT was running and is
  the program to return to; commit at the gate. Scope as planned; go given.
- `python3 tools/pi/pi_cycle.py deploy 50c2f0b` — exit 0: previous `86d6a8e`, current
  `50c2f0b`, healthz ok. `status` after — exit 0: active, healthz ok, `50c2f0b` detached,
  clean tree, 57.4 °C, throttled `0x0`, packages match pins, `system_info` 2 processes
  (boot display). The unit sets `RGBMATRIX_STATE_DIR=/var/lib/rgb-matrix-controller`;
  `program-files/` already holds a `flight_tracker.home.json` from an earlier save
  (contents not read). Criterion 1 met.
- Step 3, find home (user, iPhone): the search returned places, choosing one filled the
  coordinates, the coordinate boxes showed a minus key, Launch saved and launched.
  Criterion 3b met.
- Managed child (`ps -eo user,pid,ppid,args`, no environment): `root` runs `sudo -n -E
  <venv python> ~/rgb_Matrix/my_programs/flight_tracker/main.py <matrix flags as in the M4
  log> --radius-km 15.0 --min-altitude-ft 0 --max-altitude-ft 60000 --max-flights 5
  --display-seconds 5 --units aviation --time-zone <tz>`; its child runs as `daemon` with
  the same argv. No `--lat`/`--lon` and no coordinates. Panel (user): live cards.
  Criterion 3 met.
- Phone (user, iPhone Safari): the flight list, the radar plot, and the
  street map with real OSM tiles all worked. Criterion 5 met but for the data's age, looked at in step 4.
- Relaunched with Min altitude 60000 (user): the panel shows the quiet clock. Criterion 4 met.
- The user chose to wrap up and archive the project instead of the offline step (D-024):
  no nftables table, safety timer, or `/run/ft-check` was created this session.
  Criterion 6 not met; the data's age on the page (criterion 5's last part) was not
  looked at.
- Step 5: the user relaunched Music FFT. `python3 tools/pi/pi_cycle.py status` — exit 0:
  active, healthz ok, `50c2f0b` detached, clean tree, 57.9 °C, throttled `0x0`, packages
  match pins, `system_info` 0 processes. Over SSH: no Flight Tracker process, the FFT
  child and its sudo wrapper running, no `/run/ft-check`, no `ft_offline_check` table.
  No `/run` output this session, so no new evidence folder. Criterion 7 met.
- Closeout approved (user): keep `50c2f0b` on the Pi; parking lot to the roadmap (two low
  quick items, a low M5 section); T2 on `50c2f0b`; ADRs 0009 and 0010; two commits, the
  closeout then the archive (deleting `docs/plans/flight-tracker/`).
- T2 on `50c2f0b`'s source (docs mid-edit): `.venv/bin/python -m unittest discover -s
  tests -q` — 1475 tests, 64 s, `FAILED (errors=1, skipped=2)`: only the known
  order-dependent `test_fft_audio_source` error
  (`test_portaudio_host_failure_is_a_public_bounded_error`). The doc rules rerun at the
  drift check.
- Docs: roadmap (Flight Tracker extras section; quick items for the offline screen and the
  font lookup), `docs/programs.md` (seen on the Pi, replacing the stale "not yet seen"
  line), the Pi skill's `foreground-runs.md` recipe (exact commands, `sudo -E`, `pgrep`
  self-match) and its feature map status.
