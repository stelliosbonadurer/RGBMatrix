# Log: Phone page

<!-- Append short entries as work happens: what changed (files and why), exact test
commands with results, measurements, failed approaches that matter. Raw output
goes in artifacts/ with a link here. Don't restate plan.md. -->

## Parking lot

<!-- Out-of-scope discoveries, one line each. Triaged with the user at closeout. -->
- A street map with pan and zoom (the rejected Leaflet option, D-017), if wanted later.
- A configurable tile provider: OSM's policy recommends not hard-coding the tile URL.
- The page could refuse a half-filled home (one of latitude/longitude) before Launch; today the server's 400 is shown (review finding 8, low).
- Read access with pairing off: the private home file and the live snapshot are readable by any LAN client while `require_pairing` is false (review finding 1; follows D-036).
- A maintained `features/` entry and journey for Flight Tracker in the `verify-rgbmatrix-local` skill (this session's journey was one-off, in the scratchpad).

## Entries

### 2026-12-27 · Intake

Decisions D-013 to D-018 in [plan.md](plan.md#decisions).

#### Scope triage

Confirmed by the user 2026-12-27 ("scope stands, allow launch with no home").

1. Registry entry with live control and the private `home` file; `controller_config` section and boot list.
2. `home.py`, tracked `config/home.json` (`null`/`null`), `main.py` reads `RGB_MATRIX_PROGRAM_CONFIG` (CLI `--lat`/`--lon` win), a SET HOME screen, no polling without a home. Launching with no home is allowed.
3. `ProgramFileSpec.private`, a nullable decimal file-editor field, the CSP exception for `/programs/flight_tracker`.
4. `--units` (D-014).
5. `live.py` snapshot (D-015, D-016) and a lock-published draw view.
6. Page module `static/js/programs/flight_tracker.js`: list, radar, opt-in street map (D-017).
7. The D-018 boundary test.
8. Regenerated settings tables and CLI fixture.
9. Docs: `docs/programs.md`, `docs/repository-map.md`, `docs/operations/web-service.md`; SCOPE's scope change log and protected line.
10. Tests named in the plan, and a `verify-rgbmatrix-local` run.

Deferred: in the parking lot above. Already tracked elsewhere: M5 radar, the roadmap items, the title switching mid-card.

### 2026-12-27 · Go

Go given with the plan as written; a commit is expected at the close.

### 2026-12-27 · Build

- **Program.** `home.py` (parser, `read_home`; `geo.Home` now uses its
  `check_coordinate`), `config/home.json` (`null`/`null`). `render.py`: unit
  formatters (`distance_text`, `altitude_text`, `speed_text`, `climb_text`,
  `track_text`), `route_text`/`aircraft_text` shared with the phone, `no_home`.
  `display.py`: `screen()` and `taking_turns()` hold the screen and rotation rules
  for both the panel and the phone; `Display` takes `units`. `live.py`:
  `phone_view`, a snapshot-only `LiveControl`, `start_listener`. `main.py`:
  `--lat`/`--lon` optional (both or neither), else the saved home from
  `RGB_MATRIX_PROGRAM_CONFIG` or the tracked file; no home means no `Poller` and the
  SET HOME screen; a managed run starts the listener.
- **Controller.** `--units` in `definitions.py`; the registry entry with the private
  `home` file and `FLIGHT_TRACKER_HOME_FIELDS`; `ProgramFileSpec.private`,
  `ProgramFileStore.is_private`, a 401 on a private `GET` without control access;
  `program_page_policy` and `PROGRAM_PAGE_IMAGE_HOSTS`; the boot list and the
  `visualizations.flight_tracker` section in `controller_config.py`.
- **Page.** `file_editor.js` and `model.js` accept a `decimal` field (`nullable`:
  empty is `null`); `programs/flight_tracker.js` (list, radar, street map); its route;
  `app.css` `ft-*` styles. Tiles are placed through CSSOM because the page CSP blocks
  style attributes.
- **Generated.** `tests/fixtures/cli_flag_vectors.json` regenerated
  (`python -m tests.test_web_pages --write-fixture`): 150 lines added, all Flight
  Tracker. `ARCHITECTURE.md`'s generated tables cover FFT only, so they are unchanged.
- **Docs.** `docs/programs.md` (allowlist row, details), `docs/repository-map.md`,
  `docs/operations/web-service.md` (private file, page policy), SCOPE (M3 map, the
  D-018 protected line, scope change log).

Minor adjustments, not plan changes:
- Criterion 5's "one named lock": none is needed. The phone view is a pure function of
  the poller's frozen snapshot, read under the lock `Poller.snapshot()` already
  takes; the screen and rotation come from `display.screen` and
  `display.taking_turns`, not from the draw loop's `Display` state.
- Docs this change made wrong, beyond the three named: `docs/internals.md` ("exactly
  seven"), web-service.md's allowlist and program-file count, `ARCHITECTURE.md` and
  `README.md` package rows, and the compile commands in `docs/development.md`.

Focused runs while building:
- `.venv/bin/python -m unittest tests.test_flight_tracker -q`: 85 tests, OK, after one
  wrong expectation in a new test (13 nm, not 14).
- `tests.test_registry tests.test_program_files tests.test_controller_config -q`: 55 OK.
- `tests.test_web_service.ProgramFilesApiTests -q`: 8 OK.
- `tests.test_import_boundaries -q`: 10 OK; the D-018 test fails when `home.py`
  imports `geo` (checked by a temporary edit, then restored).
- `node --test tests/js/flight_tracker.test.mjs tests/js/program_files.test.mjs`: 19 OK.
- `tests.test_web_pages tests.test_browser_demo_host tests.test_doc_paths -q`: OK.

### 2026-12-27 · Test gate

- T0 compile: `.venv/bin/python -m compileall -q launch_rgbmatrix.py matrix_controller matrix_network tools tests my_programs/... my_programs/flight_tracker my_programs/*.py`: OK.
- T2: `.venv/bin/python -m unittest discover -s tests -q`: 1474 tests in 64 s, 2 skipped,
  1 error, the known order-dependent `test_fft_audio_source` one
  (`test_portaudio_host_failure_is_a_public_bounded_error`). Nothing else failed.
- Local page check (`verify-rgbmatrix-local`), one-off journey kept in the session
  scratchpad, evidence in the skill's git-ignored
  `artifacts/20261227-105812/flight-tracker-m3/` (13 steps, PASS; source `68860df`,
  dirty hash `64398771bb03`). Real: the page, the Home save through Launch's own path
  (read back over the API, revision 1, and in a fresh browser), the inline range
  error, status idle with `pid` null and no location in it. Stubbed in the browser:
  `POST /api/v1/run` (503, so no child starts on the Mac) and, for the live panel only,
  `GET /api/v1/status` and `GET /api/v1/runtime` with made-up flights. Every request
  leaving 127.0.0.1 was aborted except OSM tiles, which were answered with a 1×1
  placeholder PNG: 6 tiles per view, each URL the HTTPS template, each Referer
  `http://127.0.0.1:8765/` (origin only), no new requests across two polls, 6 again
  after a reload with the street map remembered (`localStorage` held only
  `rgbmatrix.flightTracker.streetMap: on`).
- First run (`20261227-105655`) passed but its shots showed the radar's outer ring
  label under the N mark, and street-map labels hard to read on a dark tile. Ring
  labels moved inside each ring below the east axis; street-map labels got a light
  halo. Rerun on a fresh run passed; `tests.test_web_pages -q` OK after the tweak.
- Not driven: Send update while running, and a real run's snapshot (the Mac has no
  `rgbmatrix`); the private `GET`'s 401 (the local config has pairing off;
  `test_web_service` covers it).

### 2026-12-27 · Review

Fresh-context reviewer (read-only) on the diff against plan.md. Findings, each checked:
1. Confirmed: with `require_pairing` off (the tracked config, D-036) "private" gives no
   protection: any LAN client can read the home file and `/api/v1/runtime`. Already
   named at D-013 intake as following the access setting; docs now say so
   (`docs/programs.md`, web-service.md). Policy question for the user.
2. Confirmed (node: at −60°, south edge y=392 in a 379 px view): `viewSpan` measured
   only the north half-height. Fixed: the largest of east, north, and south extents,
   latitudes clamped to Mercator's ±85.0511°; the JS test now checks all four edges
   are inside the view at ±45°, −60°, ±84.9°, and that one zoom deeper wouldn't fit.
3. Confirmed by reading: `streetMap()` made new tile `<img>`s every redraw and threw
   them away when the key matched; detached images still load. Fixed: images are
   built only when the view's tiles change (`tileImages`), the overlay every draw.
4. Confirmed: a repeated hex made two phone rows and a count the panel doesn't use.
   Fixed: one row per aircraft, nearest first (D-009); plan criterion 5 amended.
5. Confirmed: a ground or altitude-less row still showed a climb. Fixed to match the card.
6. Confirmed: plan criterion 5 still named a lock (amended now); STATE.md's "imports no
   flight code" is rewritten at the close.
7. JS comment without an assertion (added); a possible start-up race in
   `test_a_managed_run_answers_the_phone` (the SIGTERM now waits for the listener's
   answer; 5 reruns OK).
8. Low, parked: one of latitude/longitude filled passes the page and is refused by the
   server (400, shown) at Launch.

After the fixes: `node --test tests/js/flight_tracker.test.mjs` 9 OK;
`tests.test_web_pages tests.test_doc_paths tests.test_flight_tracker -q` OK.
- Local page journey rerun after the fixes on a fresh run: `20261227-110707/flight-tracker-m3-review/`,
  13 steps PASS (dirty hash `5b22a308ea55`), 6 tiles per view, Referer origin only,
  nothing else left 127.0.0.1.

### 2026-12-27 · Decision

User: keep M3 as built; review finding 1 stays as is (option 1): read access follows
`require_pairing` (D-036), and the item goes to the roadmap.
