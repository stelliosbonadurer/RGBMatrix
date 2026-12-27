# Flight tracker: current state

Last updated: 2026-12-27 by `2026-12-27-1-phone-page` · Source: the M3 commit on `main` (after `68860df`)

## Built so far

- **M1 Flight data (done).** `my_programs/flight_tracker/`, standard library only:
  `geo.py`, `fetch.py` (the only network code), `adsb.py`, `routes.py`, `filters.py`,
  `poller.py` (thread loop, backoff, frozen `Snapshot`), `probe.py`.
- **M2 Panel (done).** `render.py` (screens as drawing ops), `display.py` (screen choice,
  rotation), `panel.py` (fonts before matrix init), `main.py`.
- **M3 Phone page (done).** Registered as `flight_tracker` with live control and the
  private `home` program file. `home.py` (parser, the saved home), `live.py` (phone
  snapshot), `--units`, a SET HOME screen. Page module
  `matrix_controller/static/js/programs/flight_tracker.js`: flight list, radar plot,
  opt-in OpenStreetMap street map. Controller: `ProgramFileSpec.private`, a nullable
  `decimal` file-editor field, a per-page CSP for the tile host. Not yet run on the Pi.

## Decisions in force

- D-001: positions from adsb.lol `/v2/point`, behind its own module (a local receiver later).
- D-003: M1–M4 core; M5 extras each approved separately.
- D-004, D-005: adsbdb routes, at most 4 lookups a poll, cached in memory (12 h known,
  1 h unknown, 60 s after a failure, 2,000 entries); made-up fixtures only.
- D-006, D-007: requests carry home rounded to 0.1° and radius + 8 km; lookups chosen
  from the rounded circle; distances and filters use the exact home.
- D-008, D-013: the home location is never a launch parameter. It is the private
  `home` file (`{latitude, longitude}`, both `null` for none), given to a managed launch
  in `RGB_MATRIX_PROGRAM_CONFIG`; a direct run's `--lat`/`--lon` win. No home: SET HOME,
  no `Poller`, no requests. `GET` needs control access, which with `require_pairing`
  off (D-036) every request has; kept so (user, M3).
- D-009 to D-012: nearest `--max-flights` take turns by hex; `--display-seconds` 3/5/10/20;
  offline after 60 s; the screen layouts. One row per aircraft on the phone too.
- D-014: `--units` aviation (default) / imperial / metric changes the card, the clock's
  WITHIN line, and the phone rows; filters keep km and ft.
- D-015, D-016: the phone snapshot holds formatted rows (at most 20), turns marks, offsets
  as a fraction of the radius, age, errors, screen, the request circle, and home's offset
  from it; never aircraft or home coordinates.
- D-017: street map is a fixed view of the request circle, ≤ 9 tiles, off by default,
  `referrerpolicy="strict-origin-when-cross-origin"`, visible attribution; only
  `/programs/flight_tracker` allows `https://tile.openstreetmap.org` in `img-src`.
- D-018: the control plane imports `my_programs/flight_tracker/home.py` and no other
  flight module; `home.py` imports no other flight module.

## Interfaces and invariants

- The draw loop and the phone both read `Poller.snapshot()` (one frozen reference under
  the poller's lock); `display.screen` and `display.taking_turns` are the one rule for
  both. Cards and ages use the poller's monotonic clock; only clock text uses wall time.
- `render.py` imports no `rgbmatrix`; every op fits 64×64 in the DrawGlyph model. Text is
  capitals, ASCII plus `↑ ↓ → °`. The phone rows use the same formatters.
- No request, argv, status, or log may carry the exact home. Only `fetch.py` touches the
  network; tests block `urlopen`. Standard library only, except `rgbmatrix` in `main.py`
  and `panel.py`. No module named like a standard-library module.
- The page module's `TILE_TEMPLATE` host must equal `PROGRAM_PAGE_IMAGE_HOSTS` in
  `web_service.py` (`test_web_pages`). Tile images are placed through CSSOM; the page
  CSP forbids style attributes.

## Tests

`tests/test_flight_tracker.py` (85 tests, under 0.1 s) and `tests/js/flight_tracker.test.mjs`.
Because the controller holds the flags, registry entry, and home file, T1 also runs
`test_registry`, `test_program_files`, `test_controller_config`, `test_web_service`,
`test_web_pages`, and `test_import_boundaries`.

## Reusable tooling

`my_programs/flight_tracker/probe.py --lat --lon --radius-km`: one live poll as a table,
from the Mac, at a public place. M3's local page journey was one-off; the
[M3 log](2026-12-27-1-phone-page/log.md) describes it, and a maintained one is a roadmap item.

## Known risks and limits

- adsb.lol and adsbdb are free services with no uptime promise; OSM tiles may be blocked
  without notice if usage breaks their policy.
- adsbdb routes are fixed per callsign and sometimes wrong (roadmap).
- With pairing off, any LAN client can read the home file and the live snapshot (roadmap).
- Nothing yet seen on the real panel or a real run: the binding, readability, privilege
  drop with the environment variable, live data, real tiles in Safari, and the setup AP
  (OFFLINE) are M4's check.
- A route can arrive mid-card, so a card's title can switch from callsign to IATA number.
