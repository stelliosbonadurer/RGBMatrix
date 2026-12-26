# Flight data

Project: [flight-tracker](../SCOPE.md) · Milestone: M1 Flight data
Session: `2026-12-26-1-flight-data` · Started: 2026-12-26

<!-- Written during intake and approved before building. Update it when a decision
changes; otherwise leave it alone. Progress belongs in log.md, results in handoff.md. -->

## Goal

The flight tracker's data layer, with no panel: from a home location and a radius, a
background poller keeps a current, filtered, nearest-first list of flights with
routes, its age, and its last error. A print-only probe shows it on live data.

## Acceptance criteria

<!-- Observable outcomes, written before implementation. -->
1. **Parsing.** A synthetic adsb.lol `/v2/point` answer becomes aircraft records with
   callsign (padding stripped), registration, ICAO type, altitude or on-ground,
   ground speed, heading (`track`, else `true_heading`, else none), vertical rate,
   and position. Altitude falls back to `alt_geom`. Positions older than 60 s, or
   without `seen_pos`, and malformed records are dropped, and a bad record never
   fails the whole answer. *(Amended after review: `alt_geom`, no `seen` fallback.)*
2. **Location privacy (D-006).** Every request URL carries the point rounded to 0.1°
   and the radius plus 8 km in nm, capped at 250 nm. A test asserts the exact
   coordinates appear in no request URL, header, or body. Route lookups are chosen
   from the aircraft in that rounded circle, nearest to the rounded point first, so
   their timing reveals no more than the position request (D-007, amended after
   review).
3. **Distance.** Distance and bearing come from the exact home location; adsb.lol's
   `dst`/`dir` are ignored.
4. **Filters.** Radius, altitude band (min/max ft), hide on-ground, and hide unknown
   routes (a flight waiting for its lookup counts as unknown); the result is sorted
   nearest first.
5. **Routes (D-004, D-005).** An adsbdb answer gives airline name, IATA flight number,
   and origin and destination (IATA code and city). A `404` is cached as unknown for
   1 h, an answer for 12 h, a failure not at all. The cache holds at most 2,000
   entries, oldest dropped. At most 4 lookups per poll, never for a flight outside
   the rounded circle or without a callsign. A route answer with no usable field
   counts as unknown. A callsign whose lookup failed is skipped for 60 s, so it can't
   block the others. *(Amended after review.)*
6. **Failures.** A timeout, HTTP error, oversize body, or bad JSON never stops the
   poller: it keeps the last flights and their age, records the last error, and waits
   20 → 40 → 80 s … at most 300 s, however long the outage, back to 10 s after a
   success. An unexpected error is handled the same way and recorded. A route
   failure doesn't discard the positions. *(Amended after review: wording matches the
   code; long outages; unexpected errors.)*
7. **Snapshot.** The poller gives readers an immutable snapshot (flights, fetch time,
   age, last error) under a lock, so M2's draw loop needs no other synchronisation.
8. **No network in tests.** Every test uses a fake transport; a guard fails any test
   that reaches `urllib.request.urlopen`.
9. **Requests** send `rgb-matrix-flight-tracker` as the User-Agent and nothing that
   identifies the user, with an 8 s timeout and a 1 MiB body cap.
10. **Boundaries.** `test_import_boundaries` checks that the package is standard
    library and project code only (no `rgbmatrix`, NumPy, audio, or `samplebase`).
11. **Probe.** `probe.py --lat --lon --radius-km` runs one poll and prints the flights
    as a table; one run from the Mac at a public airport location shows real flights
    with routes.

## Test plan

T1 (user, intake): `tests/test_flight_tracker.py` plus `test_import_boundaries`,
`test_source_rules`, and `test_doc_paths`, under a minute, no special permissions. One
probe run from the Mac at a public airport (live internet, approved at intake).
Covers parsing, rounding, filters, the cache, backoff, the snapshot, and the
boundaries. Can't show adsb.lol's or adsbdb's behaviour over hours (rate limits,
outages), route accuracy, or anything on the panel or the Pi.

## Scope

- **In:** package `my_programs/flight_tracker/` (geo, http, adsb, routes, filters,
  poller, probe), `tests/test_flight_tracker.py`, a flight-tracker rule in
  `tests/test_import_boundaries.py`, a tests-table row in `docs/repository-map.md`.
- **Out:** panel code, launch parameters, registry entry, phone page, CLI flag
  fixture (M2, M3); units and display time.
- **Deferred** (to docs/roadmap.md at closeout): none yet.

## Hardware and operations

None authorized: no Pi access. Live calls from the Mac to adsb.lol and adsbdb at a
public airport location are allowed to sanity-check parsing (user, intake).
A commit is expected at the close.

## Baseline

- Commit `d19664c` on `main`.
- `git status --short` at the start:
  - ` M docs/plans/README.md`, ` M docs/roadmap.md`, `?? docs/plans/flight-tracker/`:
    the project records written in the planning conversation that opened this session
    (not the user's own work; uncommitted).
  - `?? pics/`: the user's; left out of this task.

## Decisions

- **D-004 — Routes and airline names from adsbdb.** One `GET
  api.adsbdb.com/v0/callsign/{callsign}` per new callsign gives the airline name, the
  IATA flight number, and origin and destination; a few lookups at most per poll,
  nearest flights first. Amends the route part of D-001; positions stay on adsb.lol.
  Evidence: the 2026-12-26 probes in log.md (adsb.lol `routeset` empty, adsb.im
  `routeset` refused without contact details). Rejected: adsb.im `routeset` (contact
  details on every request, plain HTTP, 30 s batching, airline names still needed) and
  no routes in M1. adsbdb's route data may not be republished, so fixtures are
  synthetic. User chose option 1.
- **D-005 — The route cache is in memory only.** Answers kept 12 h, unknown callsigns
  1 h, at most about 2,000 entries with the oldest dropped. A restart looks up the
  flights in range again. Rejected: a file under the controller state directory like
  Network Watcher's `history.py` (file handling around the privilege drop, versioning,
  and a growing on-disk copy of adsbdb data, for routes a few polls sooner after a
  restart). User chose option 1.
- **D-006 — Requests carry a location rounded to 0.1°.** The request radius grows by
  8 km (the worst-case offset at any latitude), capped at adsb.lol's 250 nm; distance,
  bearing, and the radius filter use the exact location on the Pi, and adsb.lol's own
  `dst`/`dir` are ignored. Rejected: 0.05° (neighbourhood-level precision for 4 km less
  margin) and the exact location (home position sent every poll). User chose option 1.
- **D-007 — Route lookups are chosen from the rounded circle.** Candidates for lookup
  are the aircraft within the request radius of the rounded point (the area adsb.lol
  returns), nearest to that point first; the display still filters by the exact
  radius from home. Evidence: the review's inference that lookups started at the
  exact-radius circle, so their times against public tracks could place home beyond
  the 0.1° grid. Costs more lookups (about 2.4× the area at 15 km), spread by the
  budget. Rejected: keeping exact-home lookups with the leak recorded as a limit.
  User chose this option after the review.
