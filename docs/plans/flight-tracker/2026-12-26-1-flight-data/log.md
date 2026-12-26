# Log: Flight data

<!-- Append short entries as work happens: what changed (files and why), exact test
commands with results, measurements, failed approaches that matter. Raw output
goes in artifacts/ with a link here. Don't restate plan.md. -->

## Parking lot

<!-- Out-of-scope discoveries, one line each. Triaged with the user at closeout. -->
- Wrong routes from adsbdb for reused callsigns (live probe): a plausibility check
  (does the aircraft's position and climb or descent fit the origin or destination?) could hide them.

## Entries

- 2026-12-26: session folder created; baseline in plan.md.
- 2026-12-26: API probes from the Mac (public point near a major airport, generic
  User-Agent; raw output kept out of the repo, since adsbdb's route data may not be
  republished):
  - `GET api.adsb.lol/v2/point/{lat}/{lon}/15` works: 22 aircraft. Every record had
    `hex`, `r`, `t`, `alt_baro` (a number, or the string `"ground"`), `gs`, `lat`,
    `lon`, `seen_pos`, `dst` (nm from the query point) and `dir`; `flight` (padded
    with spaces) in 19 of 22; `track` in only 9, `true_heading` in 14; `baro_rate` in
    5. Top level: `ac`, `msg`, `now` (ms), `total`, `ctime`, `ptime`.
  - `POST api.adsb.lol/api/0/routeset` answers `201` with an empty body: no routes.
    `adsb.im/api/0/routeset` answers `403`: allowed only for non-commercial use with a
    unique User-Agent carrying contact details, plain HTTP, and callsigns batched for
    at least 30 s. The SCOPE's route plan (D-001) doesn't hold as written.
  - `GET api.adsbdb.com/v0/callsign/{callsign}` works (`200`): airline name, ICAO and
    IATA codes, IATA flight number (`callsign_iata`), and origin and destination with
    IATA/ICAO codes, name, municipality, and coordinates. Unknown callsigns are `404`.
    Its README: route data "may not be copied, published, or incorporated into other
    databases" without permission. No rate limit stated.
- 2026-12-26: built `my_programs/flight_tracker/` (`geo.py`, `fetch.py`, `adsb.py`,
  `routes.py`, `filters.py`, `poller.py`, `probe.py`), `tests/test_flight_tracker.py`,
  the flight-tracker rule in `tests/test_import_boundaries.py`, and its row in the
  repository-map tests table. The transport is `fetch.py`, not an http.py: the probe runs
  as a script with its folder first on `sys.path`, where an http.py would shadow the
  standard library's `http` (a test now checks no module name collides).
- 2026-12-26: first run of the new suite, 37 tests: 2 errors (tests passed `"u"` as a
  URL) and 1 failure that showed `MAX_RADIUS_KM = 400` was arbitrary. Now 450 km, the
  largest round value whose request (radius + 8 km) stays under adsb.lol's 250 nm cap,
  with a test for that. 38 tests OK.
- 2026-12-26: the boundary rule fails on a planted `numpy`/`rgbmatrix` import (file
  removed after the check).
- 2026-12-26: live probes from the Mac, public airport points only:
  `probe.py --lat 51.47 --lon -0.45 --radius-km 15` (about 22:40 local): 1 flight, route
  found, exit 0, 1.1 s. `probe.py --lat 33.64 --lon -84.43 --radius-km 25`: 18 flights,
  routes for the nearest 4 (the budget), exit 0, 2.8 s. One of the 4 routes is wrong
  (a Delta flight landing at that airport listed as JFK-SFO): adsbdb's fixed route data
  is wrong for some reused callsigns, as D-004 expected.
- 2026-12-26: T1 `.venv/bin/python -m unittest tests.test_flight_tracker tests.test_import_boundaries tests.test_source_rules tests.test_doc_paths -q`: 51 tests, 0.6 s, 1 failure (this log backticked a file that doesn't exist); fixed, `test_doc_paths` rerun OK. `git diff --check` clean.
- 2026-12-26: fresh-context review (Opus, read-only): 13 findings. Reproduced locally:
  an empty `RouteCache` passed to `Poller` is replaced (`cache or ...` with `__len__`);
  a huge JSON integer raises `OverflowError` out of `parse_point` (fails the whole
  answer, AC1); a deeply nested body raises `RecursionError` out of `get_json`
  (escapes `look_up` too, so that poll's positions are lost, AC6); the backoff's
  `2**failures` overflows after ~1,024 failures; one callsign that keeps failing blocks
  every other lookup (`CS0` three polls running). Also: the catch-all in `run()` records
  no error; the tests use the constants instead of pinning 1 h / 12 h / 2,000 / 4 /
  8 s / 1 MiB; no single test covers AC2's URL, header, and body together. Privacy
  (inference): lookups start when an aircraft crosses the exact-radius circle around
  home, so lookup times matched against public tracks could locate home beyond the
  0.1° grid. Nits: `seen` fallback, no `alt_geom` fallback, unused `limit`, an all-empty
  route counted as known, "1 flights".
- 2026-12-26: revisions after review (D-007 and the amended criteria in plan.md):
  `filters.lookup_order` picks lookups from the rounded circle; `fetch` turns
  `RecursionError` into `FetchError`; `adsb._number` drops values too large for a
  float; age only from `seen_pos`; `alt_geom` fallback; an all-empty route is unknown;
  `RouteCache.failed`/`waiting` skip a failed callsign for 60 s; the poller's
  `_failed` handles position failures and unexpected errors alike, records the error,
  and stops doubling at 16; `cache is not None`; the probe's plural. Tests: constants
  pinned, the location check through the real `get_json`, and a test for each fix.
- 2026-12-26: T1 rerun, same command: 58 tests OK (45 in `test_flight_tracker`);
  `git diff --check` clean. Live probe `--lat 33.64 --lon -84.43 --radius-km 15`:
  12 flights, 4 routes, chosen nearest the rounded point (a flight 3 km from the query
  point had none yet), exit 0, 2.9 s. Another wrong adsbdb route (a departure listed
  between two other airports).
