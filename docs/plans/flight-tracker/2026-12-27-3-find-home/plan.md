# Find home: city search

Project: [flight-tracker](../SCOPE.md) · Milestone: M3b Find home (new, [D-021](../2026-12-27-2-pi-check/plan.md#decisions))
Session: `2026-12-27-3-find-home` · Started: 2026-12-27

<!-- Written during intake and approved before building. Update it when a decision
changes; otherwise leave it alone. Progress belongs in log.md, results in handoff.md. -->

## Goal

Let the user set Flight Tracker's home without knowing its coordinates: a city search
on the page (D-022), and coordinate boxes an iPhone can type a minus sign into (D-023).
Record phone geolocation over HTTPS as a pending plan (D-021). Then M4 resumes.

## Acceptance criteria

1. **Minus sign (D-023).** A number box whose minimum is below zero has
   `inputMode = 'text'`; other float boxes keep `decimal` and int boxes `numeric`. On
   the page, `-0.45` typed into Longitude saves as `-0.45`.
2. **Search box (D-022).** The Home location section of the Flight Tracker page shows a
   "Find by name" box, a Search button, and the notice that typed text goes to
   openstreetmap.org. Other programs' file sections are unchanged.
3. **Requests.** Search or Enter sends one `GET
   https://nominatim.openstreetmap.org/search?q=<encoded>&format=jsonv2&limit=5` with
   `referrerPolicy: 'strict-origin-when-cross-origin'` and `credentials: 'omit'`. Typing
   sends nothing; an empty box sends nothing; a second search while one is in flight
   sends nothing; two requests are at least 1 s apart; a repeated query (trimmed,
   case-insensitive) is answered from the page's memory without a request.
4. **Results.** Up to 5 place names, with "Data © OpenStreetMap contributors, ODbL".
   Choosing one writes Latitude and Longitude rounded to 5 decimals and marks them
   changed; nothing is saved until Launch or Send update (amended after the review: the
   generic section has no Save button). No match, a failed request, or an
   unusable answer each shows a plain line, and the boxes keep their values.
5. **Page policy.** `/programs/flight_tracker` adds
   `https://nominatim.openstreetmap.org` to `connect-src` (beside its tile host in
   `img-src`); every other page's policy is unchanged; a test keeps the page module's
   search URL equal to the server's host.
6. **Boundaries.** The control plane still makes no internet request and imports no
   new flight module; no tracked file, fixture, test, or doc holds a real location.
7. **Records.** `docs/operations/web-service.md` (page policy) and `docs/programs.md`
   (page) describe the search; the roadmap has the HTTPS geolocation section (D-021);
   SCOPE has M3b and its scope change line; STATE is rewritten.

## Test plan

**T1 + local page journey** (user, setup), about 3–4 minutes, needs loopback sockets and
headless Chromium.

- JS: `node --test tests/js/flight_tracker.test.mjs tests/js/model.test.mjs
  tests/js/program_files.test.mjs` plus a new test for the D-023 rule.
- Python: `test_web_pages`, `test_web_service`, `test_registry`, `test_program_files`,
  `test_flight_tracker`, and the rule suites (`test_import_boundaries`,
  `test_source_rules`, `test_fft_catalog`, `test_fft_settings_reference`,
  `test_doc_paths`); `git diff --check`.
- Local journey (`verify-rgbmatrix-local`): the Flight Tracker page in a loopback
  instance, Nominatim answered by an intercepted route with made-up places (no real
  request): search, choose, the boxes fill, Save, the saved file; Enter; the repeat
  answered from memory; a failure line; the page's CSP header.

Covers the new page code, the policy, and regressions in the touched controller suites.
Can't show the real Nominatim answers or Safari on the iPhone (keyboard, CORS, Referer);
M4's resumed check does.

## Scope

- **In:** D-022 and D-023 with their tests; the `connect-src` widening in
  `web_service.py`; the docs and records in criterion 7.
- **Out:** phone geolocation and HTTPS (roadmap, D-021); any Pi access (M4); FFT,
  network plane, and other programs' pages.
- **Deferred** (to docs/roadmap.md at closeout): from the parking lot.

## Hardware and operations

None in M3b. M4 resumes afterwards from its step 3 on the M3b commit, under the check
approved in [`2026-12-27-2`](../2026-12-27-2-pi-check/plan.md#hardware-and-operations).

## Baseline

- HEAD `86d6a8e` on `main`, not pushed. The Pi is on `86d6a8e` (M4 paused, rollback point `7b194d4`).
- `git status --short`: `?? pics/` (the user's; left out) and
  `?? docs/plans/flight-tracker/2026-12-27-2-pi-check/` (the paused M4 session's records, this conversation's).

## Decisions

<!-- D-001 — title. Decision, the deciding evidence, rejected alternatives, and the
user's answer when one was asked. Record real choices only, not restated scope.
Mark superseded decisions instead of deleting them. -->

D-022 — City search on the Flight Tracker page, from the phone to OSM Nominatim. A
"Find by name" box and Search button at the top of the Home location section, built by
the page module's own `fileEditors.home` wrapping the generic editor (no `program.js`
change). The phone requests `https://nominatim.openstreetmap.org/search?q=…&format=jsonv2&limit=5`;
the Pi makes no internet request. Only `/programs/flight_tracker` adds the host to
`connect-src`, from one constant a test keeps equal to the server's (so the service can be
switched on request). Policy: search only on Search or Enter; one request at a time, at
least 1 s apart; answers cached per query for the page's life; Referer = the
controller's origin (`strict-origin-when-cross-origin`), no credentials. Up to 5 results;
choosing one fills Latitude and Longitude rounded to 5 decimals and marks them changed;
nothing is saved until Save or Launch. Notice: the typed text goes to openstreetmap.org;
attribution with the results. Rejected: a caching proxy on the Pi (the control plane
makes no internet requests, SCOPE protected behavior), search-as-you-type (forbidden by
the policy), auto-picking the first result. User approved, 2026-12-27.

D-023 — A number box whose minimum is below zero gets `inputMode = 'text'` in
`createField` (`static/js/ui.js`), so the iPhone shows its full keyboard with `-`
instead of the decimal keypad, which has none. Parsing is unchanged. It reaches the
home's Latitude and Longitude and, through `createField`, the FFT page's Base floor
(`noise_floor_dbfs`, −120 to −20), whose every value is negative (corrected after the
review: intake checked launch parameters and file fields but not the FFT catalog). The
FFT floor-point Offset boxes hardcode the decimal keypad and are parked. Rejected: N/S and E/W selectors
(more page code, pasted signed values need handling) and a ± button. User's answer,
2026-12-27.
