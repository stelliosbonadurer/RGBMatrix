# Log: Find home: city search

<!-- Append short entries as work happens: what changed (files and why), exact test
commands with results, measurements, failed approaches that matter. Raw output
goes in artifacts/ with a link here. Don't restate plan.md. -->

## Parking lot

<!-- Out-of-scope discoveries, one line each. Triaged with the user at closeout. -->
- Decimal comma: in comma locales the iPhone's decimal keypad types `,`, and `parseValue`
  rejects `51,5` (`Number`), on every float box. Low.
- FFT floor-point Offset (dB) boxes (`static/js/fft_editor.js` `entry()`, `offset_db` minimum −100)
  hardcode `inputMode: 'decimal'`, so an iPhone can't type their minus sign. Low. Parked at review (user).

## Entries

- Intake setup (user): T1 + a local page journey; no hardware in M3b (M4 resumes from
  step 3 on the M3b commit under the check approved in `2026-12-27-2`); commit at the gate.
- Minus sign, found at M4 step 3: the home fields are `createField` floats, so
  `inputMode = 'decimal'` (`static/js/ui.js`), and the iPhone's decimal keypad has no minus
  key; `parseValue` itself accepts `-`. Only the two home fields have a negative minimum
  (all launch parameters and file fields checked).
- Nominatim, read 2026-12-27 (usage policy and Search API docs): at most 1 request/s for
  the whole application; a valid Referer or User-Agent identifying the application; no
  autocomplete or search-as-you-type ("must not implement such a service on the client
  side"); visible attribution, ODbL data; results must be cached client-side, repeated
  identical queries can be blocked; user-triggered app use is fine "provided that your
  number of users is moderate"; apps must be able to switch service on request; a proxy
  with caching is suggested; code written by LLMs must follow the policy, and its use must
  be the developer's deliberate decision (the user chose it, D-021). Endpoint
  `/search?q=&format=jsonv2&limit=`; `lat`/`lon` are strings.
- One live request from the Mac (`q=Reykjavik`, generic User-Agent, nothing personal):
  HTTP 200, `access-control-allow-origin: *`, `lat`/`lon` strings, `display_name` in the
  local language. A browser fetch from the page works.
- Build (D-023): `model.js` `numberInputMode(parameter)` (`text` when the minimum is a
  number below zero, else `numeric` for int, `decimal` for float); `ui.js` `createField`
  uses it. A box with no minimum keeps its keypad, as D-023 is worded.
- Build (D-022): `web_service.py` `PROGRAM_PAGE_CONNECT_HOSTS` and `program_page_policy`
  widening `connect-src` for Flight Tracker only. `static/js/programs/flight_tracker.js`:
  `SEARCH_ENDPOINT` and the other constants, `searchKey`, `searchUrl`, `parsePlaces`,
  `createPlaceSearch` (busy, 1 s gap through an injected clock and wait, per-key cache,
  failures not cached), `searchMessage`, `fetchPlaces` (Referer policy, no credentials,
  10 s `AbortSignal.timeout`), `createHomeEditor` wrapping `createFileEditor` (search block
  prepended to `.file-body`; `setDisabled` also locks the search), `fileEditors.home`.
  `app.css`: `.ft-search*`, `.ft-places`, `.ft-place`; the search box reuses `.field`'s
  input style.
- Tests: `tests/js/flight_tracker.test.mjs` (+6: URL and constants, parsing and rounding,
  empty and cache, busy and gap, failures, messages), `tests/js/model.test.mjs` (+1,
  D-023), `tests/test_web_service.py` (the page policy now also checks `connect-src` and
  `PROGRAM_PAGE_CONNECT_HOSTS`), `tests/test_web_pages.py` (+1: the search endpoint is on
  the one connect host, and only this module names it).
- T1: `.venv/bin/python -m unittest tests.test_web_pages tests.test_web_service
  tests.test_registry tests.test_program_files tests.test_flight_tracker
  tests.test_import_boundaries tests.test_source_rules tests.test_fft_catalog
  tests.test_fft_settings_reference tests.test_doc_paths -q` — 239 tests, 39 s, OK.
  `node --test tests/js/*.test.mjs` — 349 tests, all pass (`node --test tests/js/` takes
  no directory: one spurious failure). `git diff --check` clean.
- Wording: the generic home section has no Save button (Launch or Send update saves a file), so the filled-in line and criterion 4 read "Launch or Send update" instead of "Save or Launch".
- Local page journey (`verify-rgbmatrix-local`), one-off, kept in the session scratchpad
  (ft-find-home.mjs); evidence in the skill's git-ignored
  `artifacts/20261227-125209/ft-find-home/` — 8 steps PASS, source `86d6a8e` plus this
  session's uncommitted changes. Real: the page, its CSP header (`connect-src 'self'
  https://nominatim.openstreetmap.org`, `img-src` tile host kept), the keyboards
  (Latitude and Longitude `inputmode="text"`, Radius km `decimal`), Launch's own save
  path (home read back over the API at revision 1: `{latitude: 10.12346, longitude: -0.45}`,
  made-up values) and a fresh browser showing it; status idle, `pid` null. Stubbed in
  the browser: `POST /api/v1/run` (503) and Nominatim (made-up places; `Fail City` → 503);
  every other request leaving 127.0.0.1 aborted (none was made). Seen: typing and an
  empty Enter send nothing; Search sends one GET with the exact URL, Referer
  `http://127.0.0.1:8765/` (origin only), no cookie, `Accept: application/json`; two
  places listed with the attribution link; choosing one fills `10.12346`/`-20.76543` as
  2 unsent changes with nothing saved; `test town` + Enter answered from memory (still 1
  request); the failure line, old places cleared, boxes kept; 2 requests in all.
  Local run stopped.
- Review (fresh-context, Opus): no blocking bugs; the wrapper provides every method
  `program.js` calls on a non-self-saving editor. Verified findings: criterion 7 pending
  (closeout); D-023 also reaches the FFT page's Base floor (dBFS) — the intake line above
  saying only the home fields have a negative minimum missed the FFT catalog (`min`
  there; `noise_floor_dbfs` −120, `offset_db` −100); the gap used wall-clock time and is
  per page; one CSP test built its expectation with the code's own replace; the wrapper's
  locked state is untested (no DOM in the JS tests; accepted); the live message was
  hidden and shown at once; the plan said "Save or Launch".
- User: keep, with revisions; park the Offset boxes. Revisions: `createPlaceSearch` uses
  `performance.now()` and waits at most one gap (+1 test); the message line stays present
  and only its text changes; `test_web_service` also asserts the literal `connect-src`
  and `img-src` text; `docs/programs.md` says the gap and memory are per page and names
  the FFT field; D-023 and criterion 4 amended in `plan.md`.
- Reruns: `node --test tests/js/flight_tracker.test.mjs` — 16 pass;
  `.venv/bin/python -m unittest tests.test_web_service -q` — OK.
