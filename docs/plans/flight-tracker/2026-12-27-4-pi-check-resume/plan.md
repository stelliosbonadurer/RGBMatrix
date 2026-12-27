# Pi check resumed, docs, closeout

Project: [flight-tracker](../SCOPE.md) · Milestone: M4 Pi check, docs, closeout
Session: `2026-12-27-4-pi-check-resume` · Started: 2026-12-27

<!-- Written during intake and approved before building. Update it when a decision
changes; otherwise leave it alone. Progress belongs in log.md, results in handoff.md. -->

## Goal

Finish M4 from step 3 of the [paused M4 plan](../2026-12-27-2-pi-check/plan.md#hardware-and-operations)
on the M3b commit `50c2f0b`: the user finds home by name on the phone and launches
Flight Tracker, then the clock, the offline screen, and back to Music FFT; record what
was seen, write the foreground-run recipe into the Pi skill, and close the project's
core (M1–M4). This session changes docs and records only.

## Acceptance criteria

The M4 plan's [criteria](../2026-12-27-2-pi-check/plan.md#acceptance-criteria) 3–8 apply
unchanged, on `50c2f0b`; 1 is re-met by deploying `50c2f0b`; 2 was met on `86d6a8e` in
`2026-12-27-2` (the panel and program code did not change in M3b). Added for M3b's
"not seen" items:

- 3b **Find home on the phone.** In the phone's browser on the Pi's page, a place search
  returns real Nominatim results, choosing one fills Latitude and Longitude, the
  coordinate boxes take a minus sign on the iPhone keyboard, and Launch saves the home.

## Test plan

**T0 + rule suites** (setup): `git diff --check` and the rule suites
(`tests.test_import_boundaries tests.test_source_rules tests.test_fft_catalog
tests.test_fft_settings_reference tests.test_doc_paths`), under 30 s, no special
permissions. Covers doc paths and rules for the docs this session edits. T1 passed on
`50c2f0b` in M3b and the source doesn't change; a source fix would re-ask for T1/T2.

**T3 check** (to be reconfirmed this session): steps 1 and 3–5 of the M4 plan, about
20 minutes with the user watching. Shows privilege drop with the saved home, live data,
the clock, real tiles and Nominatim in the phone's browser, the iPhone keyboard, and the
offline path; it can't show adsbdb route correctness or a real router outage (D-019
approximates one), and it is not a measurement.

## Scope

- **In:** the Pi check; docs it proves wrong or incomplete (`docs/programs.md`,
  `docs/known-issues.md` if a defect is found); the Pi skill's foreground-run recipe;
  SCOPE, STATE, the M4 session records, and this session's.
- **Out:** any source change (a defect goes to the parking lot, or re-asks if it blocks
  the check); M5 extras; the setup-AP offline case.
- **Deferred** (to docs/roadmap.md at closeout): this log's parking lot and the M4
  session's.

## Hardware and operations

**Check** on `50c2f0b` (pending reconfirmation this session). Rollback point `7b194d4`
(the Pi's checkout before M4); the Pi is on `86d6a8e` now. Commands from the Mac
repository root, the Pi side over SSH to the `pi` remote's host.

1. `python3 tools/pi/pi_cycle.py deploy 50c2f0b`, then `status`.
2. Skipped (met in `2026-12-27-2`).
3. Managed run: the user finds and saves the home and launches with defaults; I read
   the child's user and argv with `ps` (never its environment) and the home file's
   presence by name only (not its contents). Then Min altitude 60000 (clock), then
   defaults again.
4. Offline (D-019): `systemd-run` safety timer (180 s), then table `inet
   ft_offline_check` with `meta skuid 1 oifname != "lo" reject` in an output chain; about
   90 s; delete the table and stop the timer.
5. The user relaunches Music FFT; `status`; no table, `/run/ft-check`, or Flight Tracker
   process left. Any `/run` output goes to `~/rgb-matrix-evidence/<stamp>-50c2f0b-flight-tracker/`
   first, with nothing naming the home.

Stop and restart even on failure; never kill a process this session didn't start.
Keep `50c2f0b` or `restore 7b194d4` is the user's call afterwards.

## Baseline

- HEAD `50c2f0b` on `main`, not pushed.
- `git status --short`: `?? pics/` (the user's; left out).
- Pi (`status`, bootstrap): active, healthz ok, `86d6a8e` detached, clean tree, 58.9 °C,
  throttled `0x0`, packages match pins, `system_info` 0 processes.

## Decisions

<!-- D-001 — title. Decision, the deciding evidence, rejected alternatives, and the
user's answer when one was asked. Record real choices only, not restated scope.
Mark superseded decisions instead of deleting them. -->
D-019 and D-020 (M4 plan) stay in force.

D-024 — Close and archive the project without the offline step or M5. After the
managed run, clock, and phone checks passed, the user chose to wrap up: criterion 6 (the
offline screen on the Pi) is waived and goes to the roadmap with the setup-AP case; the
M5 extras go to the roadmap as unapproved ideas; the project's SCOPE is set to complete
and the folder deleted per `docs/plans/README.md` rule 6, after a closeout commit that
holds the final records. Lasting cross-project decisions become ADR-0009 (private
program files: D-008, D-013, D-018) and ADR-0010 (third-party hosts fetched by the phone:
D-016, D-017, D-022). The test plan gains T2 on `50c2f0b`, which the definition of done
requires (last run on `86d6a8e`). The agent proposed the plan; user's answer: approved,
2026-12-27.
