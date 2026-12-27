# Pi check, docs, closeout

Project: [flight-tracker](../SCOPE.md) · Milestone: M4 Pi check, docs, closeout
Session: `2026-12-27-2-pi-check` · Started: 2026-12-27

<!-- Written during intake and approved before building. Update it when a decision
changes; otherwise leave it alone. Progress belongs in log.md, results in handoff.md. -->

## Goal

Close the flight-tracker project's core (M1–M4): see Flight Tracker on the real Pi and
panel, through the phone with the saved home and through a direct command-line run,
then record what was seen, write the foreground-run recipe into the Pi skill, and close
the records. Tested source: `86d6a8e` (M3); this session changes docs and records only.

## Acceptance criteria

Each is observed on the Pi or the panel; "panel" means the user looked and said so.

1. **Deploy.** `deploy 86d6a8e` exits 0 and prints the previous SHA; `status` reads
   active, healthz ok, `86d6a8e` detached, clean tree, throttled `0x0`.
2. **Direct run (D-020).** With the service stopped, a 60 s run with an airport's public
   coordinates (`--lat`/`--lon`) shows live cards on the panel; at 60 s `timeout`
   sends SIGTERM through sudo, the panel goes blank, and the exit status is 0. The log
   under `/run` shows the start and `stopped` lines and no traceback.
3. **Managed launch with the saved home.** The user saves a home on the phone page and
   launches Flight Tracker. The child runs as `daemon`, its argv has no `--lat`/`--lon`
   or coordinates, and the panel shows live cards for real traffic (or the clock if
   none is in range, then criterion 4 is met at the same time).
4. **Clock.** Launched with Min altitude 60000 ft, the panel shows the quiet clock.
5. **Phone.** While it runs, the page lists the flights with the data's age, the radar
   plot draws them, and the street map, once switched on, shows real OSM tiles in the
   phone's browser.
6. **Offline (D-019).** With the rule in place, the panel shows the offline screen
   within about 70 s with the data's age, and the page shows the last error; after the
   table is deleted, live data returns within about 30 s.
7. **Afterwards.** The user relaunches Music FFT from the phone, the panel clears as the
   child stops; `status` reads healthy; no `ft_offline_check` table, no `/run` output
   directory, and no Flight Tracker process remain.
8. **Records.** The Pi skill's foreground-run recipe holds the exact commands; the
   docs say what was seen on the Pi; SCOPE marks M4 done; no record holds the home.

## Test plan

**T0 + rule suites** (user, setup): `git diff --check` and
`.venv/bin/python -m unittest tests.test_import_boundaries tests.test_source_rules
tests.test_fft_catalog tests.test_fft_settings_reference tests.test_doc_paths -q`,
under 30 s, no special permissions. Covers the doc paths and rules for the docs this
session edits. T2 passed on `86d6a8e` at M3 (1474 tests, only the known
`test_fft_audio_source` error) and the source doesn't change; a source fix would
re-ask for T1/T2.

**T3 check** (approved this session): the hardware sequence below, about 25 minutes
with the user watching. It shows the binding, readability, privilege drop with the
environment variable, live data, real tiles, and the offline path; it can't show
correctness of adsbdb routes or a real router outage (D-019 approximates one), and
it is not a measurement.

## Scope

- **In:** the Pi check below; docs that the check proves wrong or incomplete
  (`docs/programs.md`, `docs/known-issues.md` if a defect is found); the Pi skill's
  foreground-run recipe; SCOPE, STATE, and the session records.
- **Out:** any source change (a defect found goes to the parking lot, or re-asks if it
  blocks the check); M5 extras; the setup-AP offline case (LAN loss, not internet).
- **Deferred** (to docs/roadmap.md at closeout): from the parking lot.

## Hardware and operations

**Check** on `86d6a8e`, approved by the user this session. Rollback point `7b194d4`
(the Pi's checkout at bootstrap). Previous program: Music FFT. Commands run from the
Mac repository root; the Pi side over SSH to the `pi` remote's host.

1. `python3 tools/pi/pi_cycle.py deploy 86d6a8e`, then `status`.
2. Direct run (D-020): on the Pi, the launcher's dry-run for the managed argv's
   matrix flags; `sudo systemctl stop rgb-matrix-web@<user>.service`; a new
   `/run/ft-check` owned by `<user>`;
   `sudo -n timeout --preserve-status -k 10 -s TERM 60 /usr/bin/python3 main.py
   <matrix flags> --lat <airport> --lon <airport>` in `my_programs/flight_tracker`,
   output to `/run/ft-check/direct.log`; `sudo systemctl start …`; `status`.
   Pass: criterion 2.
3. Managed run: the user saves the home and launches with defaults; I read the child's
   user and argv with `ps` (printing no environment). Pass: criteria 3 and 5. The user
   relaunches with Min altitude 60000. Pass: criterion 4. The user relaunches with
   defaults.
4. Offline (D-019): `sudo systemd-run --on-active=180 nft delete table inet
   ft_offline_check` (the safety timer), then the table and an output chain rule
   `meta skuid 1 oifname != "lo" reject`; wait about 90 s; delete the table and stop
   the timer. Pass: criterion 6.
5. The user relaunches Music FFT; `status`; check that no table, `/run/ft-check`, or
   Flight Tracker process is left. Pass: criterion 7. The `/run` log moves to
   `~/rgb-matrix-evidence/<stamp>-86d6a8e-flight-tracker/` first, with nothing in it
   naming the home (the direct run used the airport).

Stop and restart even on failure; never kill a process this session didn't start.
Keep `86d6a8e` or `restore 7b194d4` is the user's call afterwards.

## Baseline

- HEAD `86d6a8e` on `main`, not pushed.
- `git status --short`: `?? pics/` (the user's; left out).

## Decisions

<!-- D-001 — title. Decision, the deciding evidence, rejected alternatives, and the
user's answer when one was asked. Record real choices only, not restated scope.
Mark superseded decisions instead of deleting them. -->

D-019 — The offline screen is produced by a temporary nftables rule on the Pi, not a
router cut. A dedicated table (`inet ft_offline_check`) rejects non-loopback output from
uid 1 (`daemon`, the user the program runs as after the matrix drops privileges), so DNS
and HTTPS both fail as in a real outage while the controller, SSH, the phone, and the
live-control loopback socket are unaffected. It stays about 90 s, then the whole table is
deleted; a transient `systemd-run` timer deletes it after 180 s if the session is lost,
and nothing is written to `/etc/nftables.conf`, so a reboot clears it too. Evidence: the
Pi has `/usr/sbin/nft` and no `iptables` (Bookworm, read-only probe this session); the
setup AP starts only on LAN loss, not internet loss (`docs/operations/network-fallback.md`).
Rejected: unplugging the router (a real outage, but the whole home loses internet; the
recommendation) and skipping it on hardware. User's answer: option 2.

D-020 — Add a direct command-line run, as well as the phone launch, to meet M2's moved
criterion (SCOPE scope change log, 2026-12-27): `--lat`/`--lon` with London Heathrow's
public coordinates (about 51.47, -0.45; the agent's pick, the user named none), 60 s,
SIGTERM from `timeout` through sudo. It runs before the managed part because `deploy`
already ends Music FFT and a service restart brings up the boot display, so Music FFT
is relaunched once, at the end. Rejected: the phone launch only (SIGTERM through the
supervisor alone). User's answer: option 1.

D-021 — The user's mid-check requests are new work, not M4. City search by name comes
first, as a new milestone M3b ("Find home") in session `2026-12-27-3-find-home`, using an
online lookup from the phone (OSM Nominatim; the user chose it over a bundled city list
and pasted coordinates). Phone location ("use my location") is possible only on a secure
origin; of a Shortcut, an HTTPS helper page, and serving the controller over HTTPS, the
user chose HTTPS for the controller, recorded as a pending plan (a roadmap section), not
built now. M4 resumes after M3b from step 3. The agent recommended the Shortcut.
User's answers, 2026-12-27.
