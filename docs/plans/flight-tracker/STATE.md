# Flight tracker: current state

Last updated: 2026-12-27 by `2026-12-26-2-panel` · Source: the M2 commit on `main` (after `457be78`)

## Built so far

- **M1 Flight data (done).** `my_programs/flight_tracker/`, standard library only:
  `geo.py` (distance, bearing, 0.1° request grid), `fetch.py` (the only network code),
  `adsb.py` (`/v2/point` parsing), `routes.py` (adsbdb routes, in-memory cache),
  `filters.py`, `poller.py` (thread loop, backoff, frozen `Snapshot`), `probe.py`.
- **M2 Panel (done).** `render.py` (card, quiet clock, offline, connecting, as drawing
  ops), `display.py` (screen choice and card rotation), `panel.py` (fonts before
  matrix init, replay), `main.py` (direct CLI run). Launch flags are
  `FLIGHT_TRACKER_PARAMETERS` in `matrix_controller/definitions.py`; `--lat`/`--lon`
  are added by `main.py`. Not in the registry, no phone page yet.

## Decisions in force

- D-001 (planning): positions from adsb.lol `/v2/point`, readsb format, behind its own
  module so a local receiver can be added later.
- D-002, D-003 (planning): second active project; M1–M4 core, M5 extras each approved separately.
- D-004 (M1): routes, airline names, IATA numbers from adsbdb, at most 4 lookups a poll;
  its data may not be republished: made-up fixtures, nothing on disk.
- D-005 (M1): route cache in memory: 12 h known, 1 h unknown, 60 s after a failure, 2,000 entries.
- D-006, D-007 (M1): requests carry home rounded to 0.1° and radius + 8 km; lookups are
  chosen from the rounded circle; distances and filters use the exact home.
- D-008 (M2): flags in `definitions.py` with no registry entry (generated files
  untouched); the location stays in `main.py` until M3 decides where it is stored.
  `--min-altitude-ft 0` and `--max-altitude-ft 60000` mean no limit.
- D-009 (M2): the nearest `--max-flights` (1–10, default 5) take turns, nearest first,
  tracked by hex; one that leaves is replaced at once; a repeated hex counts once.
- D-010 (M2): `--display-seconds` 3, 5, 10 or 20, default 5.
- D-011 (M2): offline when data is over 60 s old (`display.STALE_SECONDS`), whatever the
  error; `CONNECTING` before the first poll ends; route errors never change the screen.
- D-012 (M2): the four screens' layouts ([plan](2026-12-26-2-panel/plan.md#decisions)),
  capitals, aviation units, 12-hour clock in `--time-zone`; the offline error drops
  `[Errno n]` and uses up to three lines.

## Interfaces and invariants

- The draw loop reads `Poller.snapshot()` (one frozen reference under a lock) and
  `Display.frame(snapshot, monotonic_now, wall_now)`; cards and ages use the poller's
  monotonic clock, only the clock text uses wall time.
- `render.py` imports no `rgbmatrix`; `DrawText(y)` fills rows y − ascent … y +
  descent − 1 (upstream DrawGlyph), and tests check every op fits 64×64 in that model.
  Text is capitals, ASCII plus `↑ ↓ → °` (in both 4x6 and 5x8).
- No request may carry the exact home location, and lookup choice must not depend on
  it (D-006, D-007). Only `fetch.py` touches the network; tests block `urlopen`.
- Standard library only, except `rgbmatrix` in `main.py` and `panel.py`
  (`test_import_boundaries`). No module named like a standard-library module.
- The control plane imports no flight code.

## Tests

`tests/test_flight_tracker.py` (66 tests, under 0.1 s): M1's suites plus render, display,
flags, and `main()` against a fake `rgbmatrix` and poller. Because `definitions.py`
holds the flags, T1 also runs `test_registry`, `test_controller_config`, `test_web_pages`.

## Reusable tooling

`my_programs/flight_tracker/probe.py --lat --lon --radius-km`: one live poll as a table,
from the Mac, at a public place. M2's fake-`rgbmatrix` PNG harness was throwaway
(scratchpad); the [M2 log](2026-12-26-2-panel/log.md) says how it was built.

## Known risks and limits

- adsb.lol and adsbdb are free services with no uptime promise or published rate limit.
- adsbdb routes are fixed per callsign and sometimes wrong:
  [roadmap](../../roadmap.md#2026-12-26--flight-tracker--medium--wrong-routes-from-adsbdb).
- Nothing yet seen on the real panel: the binding, readability, brightness, privilege
  drop, and SIGTERM on the Pi are M4's check.
- A route can arrive mid-card, so a card's title can switch from callsign to IATA number.
- Ctrl-C followed by SIGTERM within microseconds during cleanup can skip the clear; a
  SIGTERM after the handlers are restored exits −15 with the panel already blank.
- On the Pi's setup AP there is no internet, so the panel shows `OFFLINE`.
