# Panel

Project: [flight-tracker](../SCOPE.md) · Milestone: M2 Panel
Session: `2026-12-26-2-panel` · Started: 2026-12-26

<!-- Written during intake and approved before building. Update it when a decision
changes; otherwise leave it alone. Progress belongs in log.md, results in handoff.md. -->

## Goal

The flight tracker draws on the panel: a direct CLI run with a location polls in the
background and shows the nearest flights as rotating cards, a clock when none match,
and an offline screen when the data is old, then clears the panel on SIGTERM. Screens
are built as drawing operations that tests check on the Mac (D-008 to D-012).

## Acceptance criteria

<!-- Observable outcomes, written before implementation. -->
1. **Flags (D-008, D-010).** `application_parameters("flight_tracker")` gives
   `--radius-km` (float, 15, 1–450), `--min-altitude-ft` (int, 0, 0–60000; 0 means no
   lower limit), `--max-altitude-ft` (int, 60000, 0–60000; 60000 means no upper limit),
   `--show-ground` and `--hide-unknown-routes` (bool, off), `--max-flights` (int, 5,
   1–10), `--display-seconds` (int, 5, choices 3/5/10/20), and the shared
   `--time-zone`. `main.py` adds required `--lat`/`--lon`. A bad location or band is an
   argparse error (exit 2). The registry, the flag fixture, and other programs' flags
   are unchanged.
2. **Card (D-012).** Given a flight, the card shows each field in its place and color,
   with the fallbacks: flight number → callsign → registration → hex; `---` with no
   route; no arrow under 250 ft/min; `GROUND` on the ground; missing numbers left out,
   not shown as `None`. Distances in nm, speed in kt, altitude in ft.
3. **Fits the panel.** On every screen, each text op ends inside 64 px for its font's
   width and every op lies inside 64×64; text is ASCII plus `↑ ↓ → °`, all present in
   the 4×6 and 5×8 fonts. Tests check this over cards with long names and missing fields.
4. **Rotation (D-009, D-010).** Cards show the nearest `max_flights`, nearest first,
   each for `display_seconds`, with an `i/n` counter and a bar for the time left, then
   start over. The next card comes from the latest snapshot by hex; a flight that
   leaves the snapshot is skipped at the next frame; a card's numbers follow the latest
   snapshot while it is shown.
5. **Screens (D-011).** No poll ended yet: `CONNECTING`. Never fetched and failing:
   `OFFLINE`, `NO DATA YET`, the error. Data over 60 s old: `OFFLINE`, its age, the
   last error, the time; never a card. Data up to 60 s old with no flights: the clock in
   `--time-zone` with the date and `NO FLIGHTS`, `WITHIN <radius>NM`. A hex that
   appears twice counts once (*added after review*). A route error alone
   changes nothing. The 60 s is a constant pinned in `ConstantTests`.
6. **Panel and main.** `panel.py` loads 4×6, 5×8, and 10×20 before matrix init and
   replays the ops; `main.py` starts the poller thread, draws every frame from
   `Poller.snapshot()` and the display, and on SIGTERM or Ctrl-C stops the poller,
   clears and swaps the canvas, and exits 0 (a second SIGTERM can't cut that short).
7. **Mac CLI proof.** The real `main.py`, run against a fake `rgbmatrix` in the
   session scratchpad, draws live traffic at a public airport location into PNG
   frames (card, and the clock or offline screen where seen), and after SIGTERM the
   last frame is blank and the exit code is 0. Not kept in the repo.
8. **Boundaries.** No test touches the network; `test_import_boundaries` (stdlib only
   apart from `rgbmatrix` in `main.py`/`panel.py`), `test_source_rules`, and
   `test_doc_paths` pass; the control plane imports no flight code.

## Test plan

T1 (user, intake): `tests/test_flight_tracker.py` with the new render, display, panel
(fake canvas and graphics), and main-loop tests, plus `test_import_boundaries`,
`test_source_rules`, `test_doc_paths`, and the control-plane suites that read
`definitions.py` (`test_registry`, `test_controller_config`, `test_web_pages` for the
flag fixture; Node 22+ for its JS part). About 1 minute, no special permissions. Then
the Mac CLI proof (criterion 7): live internet to adsb.lol and adsbdb at a public
airport, a few minutes. Covers layouts, fit, rotation, screen choice, the flag
contract, and the CLI and SIGTERM path through a fake binding. Can't show the real
`rgbmatrix` binding, font rendering on the panel, readability at a distance,
brightness, or the privilege drop: those are M4's Pi check.

## Scope

- **In:** `matrix_controller/definitions.py` (flight-tracker parameters and their
  `application_parameters` entry); `my_programs/flight_tracker/` `render.py`,
  `display.py`, `panel.py`, `main.py`; `tests/test_flight_tracker.py`; the
  `test_flight_tracker` row in `docs/repository-map.md`; the fake-`rgbmatrix` harness
  in the session scratchpad (not kept).
- **Out:** units choice, registry entry, controller defaults, phone page, `live.py`,
  `docs/programs.md`, location storage (M3); the real-panel run (M4).
- **Deferred** (to docs/roadmap.md at closeout): a reusable ops-to-PNG panel preview
  for any program (parking lot; user agreed at triage).

## Hardware and operations

None authorized: no Pi access (user, intake). The real-panel CLI run and the SIGTERM
clear move to M4's Pi check. Live calls from the Mac to adsb.lol and adsbdb at a public
airport location are allowed (as in M1). A commit is expected at the close (user, intake).

## Baseline

- Commit `457be78` on `main`.
- `git status --short` at the start: `?? pics/` (the user's; left out of this task).

## Decisions

<!-- D-001 — title. Decision, the deciding evidence, rejected alternatives, and the
user's answer when one was asked. Record real choices only, not restated scope.
Mark superseded decisions instead of deleting them. -->

- **D-008 — Launch flags in `definitions.py`, location in `main.py`.** A
  `FLIGHT_TRACKER_PARAMETERS` tuple and an `application_parameters("flight_tracker")`
  entry, reusing the time-zone spec; no registry entry, so no generated file changes
  (the flag fixture is built from the registry). `main.py` adds `--lat`/`--lon` itself,
  leaving M3's location-storage question open. Rejected: the location as a
  `ParameterSpec` now (decides M3 early), and local argparse only (M3 rework, drift).
  User chose option 1.

- **D-009 — More flights than the limit: the nearest N.** Cards rotate through the
  nearest `--max-flights` (1–10, default 5), nearest first, then start over, with a
  `2/5` counter. At each card change the next flight is taken from the latest snapshot
  by aircraft hex; a flight that leaves mid-card is skipped at once. Rejected: a "too
  many flights" screen (near an airport it would be most of the day) and a per-cycle
  summary card (one more screen; can be added later). User chose option 1.

- **D-010 — Display time: 3, 5, 10 or 20 s, default 5.** An `int` flag with
  choices, `--display-seconds` (the schema allows int choices). Rejected: any whole number 2–60 s (a number box on the phone,
  and very short holds are hard to read). User chose option 1.

- **D-011 — Offline by data age, 60 s.** Before the first good poll: `CONNECTING`,
  or `OFFLINE` with the error once a poll has failed. After it: data up to 60 s old
  shows cards or the clock; older shows `OFFLINE`, the age, and a short error. One
  failed poll (10 s, then a 20 s retry) stays under 60 s; two in a row cross it; a
  stuck read with no error crosses it too. Route errors never count. A constant pinned
  in a test, not a flag. Rejected: offline on `last_error` (flashes on one blip, misses
  a stuck read) and 30 s (one failure can cross it). User chose option 1.

- **D-012 — The four screens.** Card: flight (IATA number, else callsign, else
  registration, else hex) and a `2/5` counter; origin→destination codes (grey `---`
  with no route) in 5×8; airline, type and registration, altitude with a climb arrow
  and rate (none under 250 ft/min, `GROUND` on the ground), speed and track, distance
  and direction from home in 4×6; a bar for the time left. Quiet: the time in 10×20, the
  date, `NO FLIGHTS`, `WITHIN <radius>`. Offline: `OFFLINE`, the data's age (or `NO DATA
  YET`), the error on up to two lines (*amended after review: three lines, without
  `[Errno n]` or brackets*), the time. Connecting: `FLIGHTS`,
  `CONNECTING...`. Capitals, aviation units (ft, kt, nm) until M3's units question,
  12-hour clock in `--time-zone`. Rejected: city names (don't fit 12 characters).
  User approved the mockup; the three-line error was the user's choice after the review.
