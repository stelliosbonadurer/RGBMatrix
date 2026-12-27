# Phone page

Project: [flight-tracker](../SCOPE.md) · Milestone: M3 Phone page
Session: `2026-12-27-1-phone-page` · Started: 2026-12-27

<!-- Written during intake and approved before building. Update it when a decision
changes; otherwise leave it alone. Progress belongs in log.md, results in handoff.md. -->

## Goal

Flight Tracker becomes a program the phone launches: it is in the program list, its
page sets the private home location, radius, altitude band, display time, and units,
and while it runs the page shows the flights in range as a list, a radar plot, and an
opt-in street map, with the data's age and the last error.

## Acceptance criteria

1. **Registered.** `GET /api/v1/visualizations` lists `flight_tracker` with its
   flags, `units` included, and its `home` file; `controller_config` accepts a
   `visualizations.flight_tracker` section and `boot.visualization_id:
   "flight_tracker"`. Every other program's entry and argv are unchanged (the
   regenerated `cli_flag_vectors.json` only adds Flight Tracker).
2. **Home is private (D-013).** The `home` file's `GET` answers 401 without control
   access and the document with it; other programs' file `GET`s stay public. `PUT`
   is checked by `home.py` (a latitude of 91, or one value `null`, is 400
   `invalid_program_file`). A launch receives the saved home in
   `RGB_MATRIX_PROGRAM_CONFIG`; the argv and `GET /api/v1/status` hold no latitude or
   longitude.
3. **No home saved.** A launch succeeds, the panel shows SET HOME (fits 64×64 in the
   DrawGlyph model), no request is made, and the page says to set a home location.
   A direct run with `--lat`/`--lon` still works, and they win over the file.
4. **Units (D-014).** `--units aviation|imperial|metric` changes the card, the quiet
   clock's WITHIN line, and the list rows; every variant fits 64×64; `aviation`
   draws exactly what M2 drew.
5. **Live snapshot (D-015, D-016).** While it runs, `GET /api/v1/runtime` returns the
   flights passing the filters, nearest first, at most 20, each with its formatted row,
   whether it is taking turns, and its east/north offset as a fraction of the radius;
   plus the data's age, the last error, the panel's screen, and the request circle
   (D-006's rounded point and radius). It holds no aircraft coordinates, and home
   appears only as its offset from the request circle's centre (control access only).
   ~~The draw loop publishes the view under one named lock.~~ Amended during the
   build: no new lock; the view is built from the poller's frozen snapshot, read
   under the lock `Poller.snapshot()` already takes ([log](log.md)). One row per
   aircraft, as the panel counts them (amended after the review).
6. **Page.** The Flight Tracker page edits Home with the other options, saves it on
   Launch, and shows the list, the radar plot (default), and the street map once
   switched on, with the notice, at most 9 tiles, each with
   `referrerpolicy="strict-origin-when-cross-origin"`, and "© OpenStreetMap
   contributors" visible (D-017). Only `/programs/flight_tracker` adds
   `https://tile.openstreetmap.org` to `img-src`; every other page's CSP is unchanged.
7. **Boundaries (D-018).** The control plane reaches `flight_tracker/home.py` and no
   other flight module; `home.py` imports no other flight module; the flight package
   stays standard library apart from `rgbmatrix` in `main.py` and `panel.py`.
8. **Records and generated files.** The settings tables and the CLI fixture are
   regenerated; `docs/programs.md`, `docs/repository-map.md`, and
   `docs/operations/web-service.md` describe the program, the private flag, and the
   CSP exception. No tracked file holds a real location (tests use made-up points).

## Test plan

**T2 plus a local page check.**

- T2: the full suite, `.venv/bin/python -m unittest discover -s tests -q`, about
  2–4 minutes, needs loopback sockets and Node 22+. Covers the new flight modules,
  the registry, the program-file store and its private `GET`, the per-page CSP, the
  boundary rules, the generated files, the page modules (`node --test`), and every
  other program's tests. The known `test_fft_audio_source` order error is expected.
- `verify-rgbmatrix-local`: a throwaway loopback controller driven by headless
  Chromium, a few minutes, no Pi. It covers saving Home, launching, the list, radar,
  and street-map toggle, with screenshots. Tile requests are intercepted in the
  browser, so no request reaches OpenStreetMap.
- Can't show: the real panel, readability, the privilege drop with the environment,
  live data accuracy, real OSM tiles in a phone browser (Safari), or the setup AP.
  Those are M4.

## Scope

- **In:** the triaged list in the [log](log.md#scope-triage) (confirmed 2026-12-27).
- **Out:** a map with pan and zoom, a configurable tile provider, M5's panel radar.
- **Deferred** (to docs/roadmap.md at closeout): see the log's parking lot.

## Hardware and operations

None authorized. M4 is the Pi check.

## Baseline

- HEAD `68860df` on `main`
- `git status --short` at the baseline:

  ```text
  ?? pics/
  ```

  `pics/` is the user's and stays out of this session.

## Decisions

<!-- D-001 — title. Decision, the deciding evidence, rejected alternatives, and the
user's answer when one was asked. Record real choices only, not restated scope.
Mark superseded decisions instead of deleting them. -->

D-013 — The home location is a private program file. Flight Tracker registers a
`home` program file (`latitude`, `longitude`), saved on the Pi as
`program-files/flight_tracker.home.json` and handed to each launch in
`RGB_MATRIX_PROGRAM_CONFIG`, so it is never in argv, `GET /api/v1/status`, or the
generated tables. A new `private` flag on `ProgramFileSpec` makes that file's `GET`
need control access (today every program file's `GET` is public); the generic
editor gains a decimal field. The tracked default holds no location, and a launch
without a saved home shows a "set home" screen. Direct CLI runs keep `--lat`/`--lon`.
Evidence: status echoes `parameters` publicly (`web_service.py`, `supervisor.py`
`_status_locked`); the page forgets launch values once another program has run
(`program.js` baseline); program files are 0600, atomic, and reach the child by
environment (`program_files.py`). Rejected: launch parameters (public in status,
world-readable cmdline, re-typed each launch); parameters with redaction and phone
`localStorage` (breaks "stored only on the Pi", per phone); the controller config
file (not settable from the phone). User's answer: option 1.

D-014 — Units are a display-only `--units` choice: `aviation` (default, D-012's
card), `imperial` (ft, mph, mi, ft/min), `metric` (m, km/h, km, m/s). It changes
the card, the quiet clock's "WITHIN" line, and the page's flight list. The filter
flags keep their units (`radius_km`, `min_altitude_ft`, `max_altitude_ft`), named in
their labels. Evidence: every variant fits 15 small-font characters
(`10668M ↑12`, `835KM/H 270°`). Rejected: converting the inputs on the page
(rounding makes phantom unsent changes; other clients still see km/ft); flags read
in the chosen units (a units switch silently changes the radius up to 1.85×);
aviation only (drops units from SCOPE). User's answer: option 1.

D-015 — The phone's flight list comes from a read-only live snapshot, built like
Network Watcher's (`live.py` answering `snapshot` on the per-run runtime socket; a
page module's `createLivePanel` polling `GET /api/v1/runtime`, which needs control
access). The child formats each row in the chosen units with the card's own
functions. The list holds every flight that passes the filters, nearest first, at
most 20, with the ones taking turns on the panel marked. The snapshot also carries
the data's age, the last error, and the panel's screen. It never holds home or
aircraft coordinates. Known limit: distance and bearing to named flights, checked
against public ADS-B positions, can place home within a few hundred metres; the panel
shows the same, and the list needs control access. Rejected: raw numbers formatted
by the page (unit formatting in two languages); only the flights taking turns (can't
explain a missing flight). User's answer: option 1.

D-016 — The page gets a map with two modes: a radar plot drawn by the page (home
centred, north mark, rings at the radius and half of it, a dot, heading line, and
flight number per flight, the flights taking turns highlighted, a tap highlights the
row) and a street map on OpenStreetMap tiles. The snapshot gives each flight's
offset from home as a fraction of the radius (east, north), from `geo.py`, so M5's
panel radar can reuse the projection. This adds the map to M3 (scope change, logged
in SCOPE at close). Evidence: pages are served `img-src 'self' data:`
(`web_service.py` `PAGE_CONTENT_SECURITY_POLICY`) and `Referrer-Policy:
no-referrer`; OSM's tile policy (read 2026-12-27) requires the exact HTTPS tile URL,
an accurate Referer, visible "© OpenStreetMap contributors", honoured cache headers,
and no prefetching. Rejected: deferring the map. User's answer: "both 1 and 2 as
options". The street map's details are D-017.

D-017 — The street map is a fixed view written by hand: the page picks the zoom that
fits the request circle (D-006's 0.1° point, radius + 8 km, carried in the
snapshot) and lays out at most 3×3 tiles, with an SVG overlay for home, the radius
ring, and the flights. No pan or zoom, no dependency. Safeguards (proposed, not
objected to): off by default with radar the default; switching on shows that the
phone asks openstreetmap.org for map pictures of the area; the phone remembers only
that it is on; the CSP gains `https://tile.openstreetmap.org` in `img-src` for
`/programs/flight_tracker` only; tile images use
`referrerpolicy="strict-origin-when-cross-origin"`; "© OpenStreetMap contributors"
visible bottom-right; the exact HTTPS template in one constant. Rejected: vendored
Leaflet (~150 KB third-party code; zooming in requests street-level tiles around
home). User's answer: option 1.

D-018 — The Home file's parser is `my_programs/flight_tracker/home.py` (standard
library; latitude −90…90, longitude −180…180, both numbers or both `null`, no other
keys), imported lazily by the registry like the Graph Traversal, FFT-themes, and
Cellular Automata parsers. A new boundary test lets the control plane reach
`flight_tracker/home.py` and no other flight module, and `home.py` import no other
flight module. SCOPE's protected-behavior line is amended to match. Evidence:
`registry.py` `_validate_graph_traversal_render` and its siblings;
`test_import_boundaries` doesn't enforce "no flight code" today. Rejected: a second
copy of the rules in `matrix_controller/` (breaks web-control-refactor D-047, can
drift); checking only in the child (a bad save would show up only at launch). User's
answer: option 1.
