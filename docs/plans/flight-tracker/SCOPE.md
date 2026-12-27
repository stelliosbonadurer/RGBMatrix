# Flight tracker

Status: complete (2026-12-27)
Started: 2026-12-26

A new managed program that shows the aircraft flying near home on the 64×64 panel,
one card per flight, in the manner of commercial flight-tracking LED displays. It is
an original program with a generic name: no product branding, no airline logos.

## Objective

Choose Flight Tracker on the phone, enter a home location and a radius, and the panel
shows the flights overhead in turn: who is flying, from where to where, in what, and
how high, fast, and far away. When the sky is empty it shows a clock.

## Definition of done

Each milestone's outcomes below are met, T2 passes with only the known
`test_fft_audio_source` order error, and a Pi check on the final commit shows live
traffic on the panel.

**M1 Flight data**
- From a home location and a radius, the program gets the aircraft in range from
  adsb.lol about every 10 s and turns each one into a flight record: callsign,
  registration, aircraft type, altitude, ground speed, track, vertical rate, and
  distance and bearing from home.
- New callsigns get their airline name, IATA flight number, and origin and
  destination from adsbdb (D-004). A callsign is looked up once per cache period, not
  once per poll, and an unknown route is remembered as unknown.
- Filters work: radius, an altitude band, hide aircraft on the ground, hide flights
  with no known route.
- A failed or slow request never stops the program: it backs off, keeps the last data
  with its age, and reports the last error.
- The exact home location never leaves the Pi. Requests send a rounded point with a
  radius enlarged to cover the rounding; the exact distance filter runs locally.
- No test touches the network.

**M2 Panel**
- One flight card at a time, nearest first, each held for the chosen display time,
  with every field readable in the upstream 4×6 and 5×8 fonts on 64×64.
- More flights than the chosen limit shows the nearest ones only, or a "too many
  flights" screen (decided at M2 intake).
- No matching flights shows a clock; no data (offline, or the API failing) shows a
  plain offline screen with the data's age, not stale cards presented as live.
- A direct CLI run with a location draws live traffic; SIGTERM clears the panel.

**M3 Phone page**
- Flight Tracker is in the program list. Its page sets location, radius, altitude
  band, display time, and units, and launches it.
- While it runs, the page lists the flights in range, the data's age, and the last
  error, and shows them on a radar plot or, once switched on, a street map on
  OpenStreetMap tiles (added 2026-12-27, D-016).
- The home location is stored only on the Pi. No tracked file, fixture, test, or doc
  holds a real location.
- Generated files are regenerated, and other programs launch as before.

**M3b Find home** (added 2026-12-27, D-021)
- The Home location section finds places by name through OpenStreetMap's Nominatim,
  from the phone, under its usage policy; choosing one fills the coordinates (D-022).
- The coordinate boxes take a minus sign on an iPhone (D-023).

**M4 Pi check**
- On the Pi, a bounded run on home Wi-Fi shows live cards for real overhead traffic,
  the clock when none match, and the offline screen when the internet is cut, and the
  service is back on its previous program afterwards.

**M5 Extras (optional)**
Each is approved and closed separately, in any order:
- **Follow a flight** by callsign or registration (`/v2/callsign`, `/v2/reg`),
  shown wherever it is in the world.
- **Sleep schedule**: dim or blank the panel between two times.
- **Radar view**: a square map of nearby aircraft around home, as an alternative screen.

## In scope

The milestones above, their tests, the phone page, and the docs they make wrong
(`docs/programs.md`, the generated settings tables, the repository map).

## Out of scope

- Airline logos and any product's name or artwork.
- Paid flight APIs (FlightAware, FlightRadar24, AirLabs) and API keys.
- Drawn tracking areas (polygons), arrivals and departures boards for home airports,
  weather, flight analytics, and push alerts.
- A local ADS-B receiver (RTL-SDR and `readsb`). The source module keeps that door
  open (D-001); adding it is a later project.
- Phone geolocation: browsers allow it only on secure origins and the controller is
  plain HTTP on the LAN ([ADR-0006](../../decisions/0006-lan-control-access.md)), so
  the location is found by name or entered by hand. Serving the controller over HTTPS
  is a [pending plan](../../roadmap.md#phone-location-over-https) (D-021).
- Any change to the FFT runtime, the network plane, or the shared matrix settings.

## Protected behavior and baseline

Source baseline `d19664c` on `main`; `pics/` was untracked at the baseline and is the
user's. Protect: every existing program launches and draws as before; the control
plane makes no internet requests and imports no flight code except
`my_programs/flight_tracker/home.py`, the Home file's parser (D-018, `test_import_boundaries`);
`matrix_network/` is untouched (`tests/test_source_rules.py`); no new Python
dependency on the Pi (stdlib `urllib` and `json` only); the FFT hot path is not
touched.

## Milestones

| # | Milestone | Status | Sessions |
| --- | --- | --- | --- |
| 1 | Flight data: fetch, parse, filters, route cache, backoff | done | [2026-12-26-1](2026-12-26-1-flight-data/handoff.md) |
| 2 | Panel: card, rotation, busy, quiet clock, offline | done | [2026-12-26-2](2026-12-26-2-panel/handoff.md) |
| 3 | Phone page and launch settings, list and map | done | [2026-12-27-1](2026-12-27-1-phone-page/handoff.md) |
| 3b | Find home: city search, a minus sign on iPhone | done | [2026-12-27-3](2026-12-27-3-find-home/handoff.md) |
| 4 | Pi check, docs, closeout | done (offline screen waived, D-024) | [2026-12-27-2](2026-12-27-2-pi-check/handoff.md), [2026-12-27-4](2026-12-27-4-pi-check-resume/handoff.md) |
| 5 | Extras: follow a flight, sleep schedule, radar view (optional) | not started; [roadmap](../../roadmap.md#flight-tracker-extras) (D-024) | |

M1 to M4 go in order; M3b was added mid-M4 and comes before M4's remaining steps. M5 starts only after M4 and with its own approval per extra.
M4 needs the Pi, the user's approval, and internet on the Pi.

## Starting points and open questions

Facts were read at `d19664c` and from adsb.lol's OpenAPI document on 2026-12-26. Each
question is asked at its milestone's intake; the recommendation is a starting position.

### Shape of the program
- Build it like Network Watcher (`my_programs/network_watcher/main.py`): a
  `NativeMatrixApp`, parameters from `matrix_controller/definitions.py`, a background
  data thread, a render module that returns drawing operations (tested on the Mac),
  a panel module that loads BDF fonts before the privilege drop, and a live-control
  module for the phone snapshot. Registry entry in `matrix_controller/registry.py`,
  defaults in `matrix_controller/controller_config.py`.
- Planned package: my_programs/flight_tracker/ with source, routes, tracker, render,
  panel, live, and main modules.

### M1 Flight data
- Positions: `GET https://api.adsb.lol/v2/point/{lat}/{lon}/{radius}` (radius in
  nautical miles, up to 250). Records use the `readsb` aircraft format, which already
  carries `flight`, `r` (registration), `t` (ICAO type), `alt_baro`, `gs`, `track`,
  `baro_rate`, `lat`, `lon`, and `seen_pos`.
- Routes, airline names, and IATA flight numbers: `GET
  https://api.adsbdb.com/v0/callsign/{callsign}` (D-004). adsb.lol's `routeset`
  returned nothing and adsb.im's needs contact details (2026-12-26 probes). adsbdb's
  route data may not be republished: synthetic fixtures only.
- Q: the route and airline cache. Recommended: a file in the program's own folder under
  the controller state directory, opened before the privilege drop as Network Watcher's
  `history.py` does, with entries kept about 12 hours.
- Q: rounding. Recommended: round to 0.1° and add the worst-case offset (about 8 km)
  to the request radius.
- Polls send a generic User-Agent and nothing that identifies the user.

### M2 Panel
- 64×64 fits two 5×8 lines and six 4×6 lines (16 characters each): flight number,
  airline, origin and destination codes, type and registration, altitude with climb
  arrow, speed and track, distance and direction from home.
- Q: more than N flights: show the nearest N, or a "too many flights" screen?
  Recommended: nearest N.
- Q: display time choices. Recommended: 3, 5, 10, 20 s, default 5.

### M3 Phone page
- Q: where the location lives. Options: launch parameters (saved with the program's
  launch settings on the Pi) or a program config file (a Pi-side override of a tracked
  placeholder default, [program config files](../../operations/web-service.md#program-config-files)).
  Either way the tracked default is a placeholder. Check how saved launch values are
  stored and echoed before choosing.
- Q: units: aviation (ft, kt, nm), imperial (ft, mph, mi), metric (m, km/h, km).

### M4 Pi check
- `pi_cycle check` covers only FFT, so this is a deploy, then a bounded foreground run
  with output under `/run`, then a restart ([roadmap item](../../roadmap.md#2026-12-16--pi-tools--low--pi_cycle-run-for-programs-other-than-fft)).
- Tests can't show live data accuracy, panel readability, or behavior when the Pi is
  on its setup AP without internet; this check is where those are seen.

## Deferred items

- [Wrong routes from adsbdb](../../roadmap.md#2026-12-26--flight-tracker--medium--wrong-routes-from-adsbdb)
  (medium, from M1).
- [Network Watcher cleanup signal gaps](../../roadmap.md#2026-12-27--network-watcher--low--cleanup-signal-gaps)
  (low, from M2; Network Watcher's code, found while building Flight Tracker's `main.py`).
- [Private files and snapshots are open while pairing is off](../../roadmap.md#2026-12-27--controller-access--medium--private-files-and-snapshots-are-open-while-pairing-is-off)
  (medium, from M3's review; follows D-036).
- [Half-filled home is refused only at Launch](../../roadmap.md#2026-12-27--flight-tracker-page--low--half-filled-home-is-refused-only-at-launch)
  (low, from M3's review).
- [Configurable map tile provider](../../roadmap.md#2026-12-27--flight-tracker-page--low--configurable-map-tile-provider)
  (low, from M3).
- [Flight Tracker in the local verify map](../../roadmap.md#2026-12-27--tools--low--flight-tracker-in-the-local-verify-map)
  (low, from M3).
- [Phone location over HTTPS](../../roadmap.md#phone-location-over-https) (pending plan, D-021).
- [Decimal comma is refused in number boxes](../../roadmap.md#2026-12-27--controller-pages--low--decimal-comma-is-refused-in-number-boxes)
  (low, from M3b).
- [Floor-point Offset boxes have no minus key on iPhone](../../roadmap.md#2026-12-27--fft-page--low--floor-point-offset-boxes-have-no-minus-key-on-iphone)
  (low, from M3b's review).
- [Offline screen not yet seen on the Pi](../../roadmap.md#2026-12-27--flight-tracker--low--offline-screen-not-yet-seen-on-the-pi)
  (low, from M4, D-024).
- [Font lookup needs HOME to survive sudo](../../roadmap.md#2026-12-27--programs--low--font-lookup-needs-home-to-survive-sudo)
  (low, from M4).
- [Flight Tracker extras](../../roadmap.md#flight-tracker-extras) (M5, not started, D-024).

## Scope change log

| Date | Change | Approved in |
| --- | --- | --- |
| 2026-12-26 | Project created: adsb.lol as the data source (D-001), a second active project beside quick-items (D-002), M1–M4 core with the extras as optional M5 (D-003) | planning conversation, 2026-12-26 |
| 2026-12-26 | Routes and airline names from adsbdb instead of `routeset` (D-004, amends D-001) | [2026-12-26-1](2026-12-26-1-flight-data/plan.md) |
| 2026-12-27 | M2's real-panel CLI run and SIGTERM clear move to M4's Pi check; M2 proves them on the Mac through a fake binding | [2026-12-26-2](2026-12-26-2-panel/plan.md) |
| 2026-12-27 | M3 adds a map to the phone page: a radar plot and an opt-in OpenStreetMap street map (D-016, D-017); the control plane may import the Home file's parser (D-018) | [2026-12-27-1](2026-12-27-1-phone-page/plan.md) |
| 2026-12-27 | M4 offline screen by a temporary nftables rule (D-019) and a direct run at a public airport (D-020); M4 paused after its direct run for a new M3b, city search through Nominatim from the phone and a minus sign on iPhone (D-021 to D-023); phone geolocation over HTTPS becomes a pending roadmap plan | [2026-12-27-2](2026-12-27-2-pi-check/plan.md), [2026-12-27-3](2026-12-27-3-find-home/plan.md) |
| 2026-12-27 | Project closed: M4's offline-screen criterion waived and M5 not started, both to the roadmap; lasting decisions to ADR-0009 and ADR-0010 (D-024) | [2026-12-27-4](2026-12-27-4-pi-check-resume/plan.md) |
