# Flight tracker: current state

Last updated: 2026-12-26 by `2026-12-26-1-flight-data` · Source: the M1 commit on `main` (after `d19664c`)

## Built so far

- **M1 Flight data (done).** `my_programs/flight_tracker/`, standard library only, no
  panel and no registry entry yet:
  - `geo.py`: distance and bearing, compass point, the 0.1° request grid, request radius.
  - `fetch.py`: the only network code, `get_json` (generic User-Agent, 8 s per socket
    operation, 1 MiB cap); every failure is a `FetchError`, `NotFound` for 404.
  - `adsb.py`: `/v2/point` URL and parsing into frozen `Aircraft` records.
  - `routes.py`: adsbdb `Route`/`Airport` parsing, `RouteCache`, `look_up`.
  - `filters.py`: `Filters`, `candidates` (exact radius), `lookup_order` (rounded
    circle), `flights`.
  - `poller.py`: `Poller` (thread loop, backoff) and its frozen `Snapshot`.
  - `probe.py`: one poll printed as a table, for live checks from the Mac.

## Decisions in force

- D-001 (planning): positions from adsb.lol `/v2/point`, behind its own module in the
  `readsb` format so a local receiver can be added later. Its route part is replaced
  by D-004.
- D-002 (planning): a second active project beside quick-items.
- D-003 (planning): M1–M4 core; follow a flight, sleep schedule, radar view are
  optional M5 extras, each approved separately.
- D-004 (2026-12-26-1): routes, airline names, and IATA flight numbers from adsbdb
  `/v0/callsign/{callsign}`, at most 4 lookups a poll. Its data may not be republished:
  fixtures are made up, nothing is stored on disk.
- D-005 (2026-12-26-1): route cache in memory only: 12 h known, 1 h unknown, 60 s after
  a failure, 2,000 entries.
- D-006 (2026-12-26-1): requests carry home rounded to 0.1° and the radius + 8 km
  (cap 250 nm, so `MAX_RADIUS_KM` is 450); distance and filters use the exact home.
- D-007 (2026-12-26-1): route lookups are chosen from the rounded circle, nearest the
  rounded point first, never from the exact radius.

## Interfaces and invariants

- Readers call `Poller.snapshot()`: an immutable `Snapshot` (`flights` tuple of frozen
  `Flight`, `fetched_at` on the poller's clock, `age(now)`, `last_error`,
  `route_error`). M2's draw loop needs no other lock.
- No request may carry the exact home location, and lookup choice must not depend on
  it (D-006, D-007); tests check both.
- Only `fetch.py` touches the network; tests block `urlopen`. The package is standard
  library only, except that a future `main.py` and `panel.py` may import `rgbmatrix`
  (`test_import_boundaries`). No module may be named like a standard-library module:
  `probe.py` runs as a script with its folder first on `sys.path`.
- The control plane imports none of it.

## Tests

`tests/test_flight_tracker.py` (45 tests, under 0.1 s; values from the plan are pinned
in `ConstantTests`), plus the flight-tracker rule in `tests/test_import_boundaries.py`.

## Reusable tooling

`my_programs/flight_tracker/probe.py --lat --lon --radius-km`: one live poll printed as
a table. Run it at a public place, not home, when its output is shared. Not on the Pi.

## Known risks and limits

- adsb.lol and adsbdb are free services with no uptime promise or published rate limit.
- adsbdb's route data is fixed per callsign and sometimes wrong (2 of 8 in the M1
  probes): [roadmap](../../roadmap.md#2026-12-26--flight-tracker--medium--wrong-routes-from-adsbdb).
- For M2: the 8 s timeout bounds each socket operation, not the whole request, so a
  trickling server can hold a poll much longer; only the snapshot's age shows it.
  Decide whether the offline screen's age threshold covers this.
- With D-007, routes for flights nearest home can arrive a poll or two later than
  those nearer the rounded point.
- On the Pi's setup AP there is no internet, so no flights.
