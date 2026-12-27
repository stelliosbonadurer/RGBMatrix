# Flight tracker: current state

Last updated: 2026-12-27 by `2026-12-27-4-pi-check-resume` · Source: `50c2f0b` on `main` · Project complete (D-024); deployed on the Pi

## Built so far

- **M1 Flight data (done).** `my_programs/flight_tracker/`, standard library only:
  `geo.py`, `fetch.py` (the only network code), `adsb.py`, `routes.py`, `filters.py`,
  `poller.py`, `probe.py`.
- **M2 Panel (done).** `render.py`, `display.py`, `panel.py`, `main.py`.
- **M3 Phone page (done).** Registered with live control and the private `home` file
  (`home.py`, `live.py`, `--units`, SET HOME). Page module
  `matrix_controller/static/js/programs/flight_tracker.js`: list, radar, opt-in street map.
- **M3b Find home (done).** The page's own home editor (`fileEditors.home`, wrapping
  `createFileEditor`) adds a place search through OSM Nominatim from the phone;
  `numberInputMode` in `static/js/model.js` gives signed number boxes the full keyboard.
- **M4 Pi check (done, offline step waived).** A direct run at a public airport
  (`86d6a8e`), then on `50c2f0b` a phone launch with home found by name: live cards, the
  clock, the page's list, radar, and street map, `daemon` with no coordinates in argv.
  The offline screen was not seen (D-024, roadmap). M5 not started (roadmap).

## Decisions in force

- D-001, D-004, D-005: adsb.lol `/v2/point` positions; adsbdb routes, ≤ 4 lookups a poll,
  cached in memory; made-up fixtures only. D-003: M1–M4 core, M5 extras approved singly.
- D-006, D-007: requests carry home rounded to 0.1° and radius + 8 km.
- D-008, D-013: home is the private `home` file (`{latitude, longitude}`, both `null` for
  none), given in `RGB_MATRIX_PROGRAM_CONFIG`, never argv; a direct run's `--lat`/`--lon`
  win. Its `GET` needs control access, which with pairing off every request has.
- D-009 to D-012, D-014: rotation by hex, display times, offline after 60 s, layouts, units.
- D-015 to D-018: phone snapshot of formatted rows, no coordinates; street map ≤ 9 tiles,
  opt-in; the control plane imports only `home.py`.
- D-019: M4's offline screen comes from a temporary nftables table rejecting non-loopback
  output from uid 1 (`daemon`), with a `systemd-run` safety timer. D-020: M4 adds a direct
  run at a public airport (Heathrow), 60 s, SIGTERM from `timeout` through `sudo -E`.
- D-021: phone geolocation only over HTTPS for the controller, a pending
  [roadmap plan](../../roadmap.md#phone-location-over-https).
- D-022: place search from the phone to `nominatim.openstreetmap.org`: only on Search or
  Enter, one at a time, ≥ 1 s apart (per page, monotonic clock), cached per query, ≤ 5
  places, 5 decimals, origin-only Referer, no credentials, notice and ODbL attribution.
- D-023: a number box whose minimum is below zero gets `inputMode = 'text'`.
- D-024: closed without the offline step and M5; D-008/D-013/D-018 become ADR-0009,
  D-016/D-017/D-022 ADR-0010.

## Interfaces and invariants

- Draw loop and phone read `Poller.snapshot()`; `display.screen` and `taking_turns` are
  the one rule for both. `render.py` imports no `rgbmatrix`; every op fits 64×64.
- No request, argv, status, or log carries the exact home; only `fetch.py` touches the
  network from the Pi; the controller makes no internet request (the phone fetches tiles
  and places itself).
- `TILE_TEMPLATE`'s host equals `PROGRAM_PAGE_IMAGE_HOSTS` and `SEARCH_ENDPOINT`'s host
  equals `PROGRAM_PAGE_CONNECT_HOSTS` in `web_service.py` (`test_web_pages`); only this
  page widens `img-src` and `connect-src`. The page CSP forbids style attributes.
- The home section has no Save button: Launch or Send update saves the file.

## Tests

`tests/test_flight_tracker.py`, `tests/js/flight_tracker.test.mjs` (16), and
`tests/js/model.test.mjs` for D-023. T1 also runs `test_registry`, `test_program_files`,
`test_controller_config`, `test_web_service`, `test_web_pages`, `test_import_boundaries`.
Run the JS suites with `node --test tests/js/*.test.mjs` (a directory argument fails).

## Reusable tooling

`my_programs/flight_tracker/probe.py --lat --lon --radius-km`: one live poll from the Mac,
at a public place. The page journeys (M3, M3b) were one-off; the
[M3b log](2026-12-27-3-find-home/log.md) describes the last. Direct and managed Pi runs:
the Pi skill's `.claude/skills/verify-rgbmatrix-pi/features/foreground-runs.md`.

## Known risks and limits

- adsb.lol, adsbdb, OSM tiles and Nominatim are free services with no uptime promise;
  Nominatim may ask the app to switch service (one constant and its CSP host).
- adsbdb routes are fixed per callsign and sometimes wrong (roadmap).
- With pairing off, any LAN client can read the home file and the snapshot (roadmap).
- What is typed into the search goes to openstreetmap.org; the page says so.
- Not seen on the Pi: the offline screen (internet cut or setup AP); the data's age on
  the page while live.
- A route can arrive mid-card, so a card's title can switch from callsign to IATA number.
