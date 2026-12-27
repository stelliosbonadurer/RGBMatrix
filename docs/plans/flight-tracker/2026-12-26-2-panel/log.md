# Log: Panel

<!-- Append short entries as work happens: what changed (files and why), exact test
commands with results, measurements, failed approaches that matter. Raw output
goes in artifacts/ with a link here. Don't restate plan.md. -->

## Parking lot

<!-- Out-of-scope discoveries, one line each. Triaged with the user at closeout. -->
- A reusable ops-to-PNG panel preview for any program (from intake triage; M5's radar view might want it).
- `my_programs/network_watcher/main.py` sets SIGINT to ignored during cleanup and never restores it, and installs its SIGTERM handler before `try` (an early SIGTERM skips the clear); `flight_tracker/main.py` fixes both.

## Entries

### 2026-12-26 Intake

Setup: M2, T1, Mac only, commit at the close. D-008 to D-012 recorded in plan.md; scope
triage and go confirmed.

Facts checked: the flag fixture is built from the registry (`tests/test_web_pages.py`),
so `definitions.py` entries without a registry entry leave generated files alone; the
schema allows `int` choices; 4x6 and 5x8 both have `↑ ↓ → °`; the Python binding
UTF-8-encodes `DrawText` text and the C++ side decodes it; ascent/descent 5/1 (4x6),
7/1 (5x8), 16/4 (10x20).

### 2026-12-27 Build

- `matrix_controller/definitions.py`: `FLIGHT_TRACKER_PARAMETERS`,
  `FLIGHT_TRACKER_NO_CEILING_FT`, and the `application_parameters` entry (D-008, D-010).
- `my_programs/flight_tracker/render.py`: card, quiet, offline, connecting (D-012).
  Card text starts at x=1, so 4x6 lines hold 15 characters, not 16 (the airline is
  cut at 15); the counter shows `1/1` too, as in the mockup.
- `my_programs/flight_tracker/display.py`: screen choice (D-011) and rotation by hex (D-009).
- `my_programs/flight_tracker/panel.py`: fonts (4x6, 5x8, 10x20) before matrix init, replay.
- `my_programs/flight_tracker/main.py`: `--lat`/`--lon`, poll thread, 0.1 s frames;
  SIGTERM/Ctrl-C stop, clear, swap; restores both signal handlers (unlike Network
  Watcher's, see parking lot), so in-process tests leave the runner's handlers alone.
  Per frame it builds one small list of ops (not a hot path; no NumPy).
- `tests/test_flight_tracker.py`: 20 new tests (render, display, flags, main with a
  fake `rgbmatrix` and poller, panel replay); `ConstantTests` pins 60 s and 250 ft/min.
- `docs/repository-map.md`: the `test_flight_tracker` row.
- Focused: `.venv/bin/python -m unittest tests.test_flight_tracker -q`: 65 tests, 0.02 s, OK.
- Fit test corrected after reading upstream DrawGlyph (lib/bdf-font.cc in the ignored checkout): text at
  y fills rows y − ascent … y + descent − 1 (the first version was one row loose at
  the top). Rerun: 65 tests OK.

### 2026-12-27 Test gate (T1, as approved)

- `.venv/bin/python -m py_compile my_programs/flight_tracker/*.py matrix_controller/definitions.py`: OK.
- `git diff --check`: clean; new files checked for trailing whitespace: none.
- `.venv/bin/python -m unittest tests.test_flight_tracker tests.test_import_boundaries tests.test_source_rules tests.test_doc_paths tests.test_registry tests.test_controller_config tests.test_web_pages -q`:
  119 tests, 1.4 s, OK (none skipped).

### 2026-12-27 Mac CLI proof (criterion 7)

Real `main.py` with a fake `rgbmatrix` (scratchpad `ft_harness/`, not kept: a 64×64
buffer, BDF glyphs placed as upstream `DrawGlyph` does, a PNG at each screen change and
after the last swap). Three runs, each ended with SIGTERM:

- Heathrow (public airport), 15 km, `Europe/London`, 50 s: exit 0. `CONNECTING`, then
  cards; four flights in range, later three (`1/4`… then `1/3`…), wrapping back to the
  nearest; altitudes updated within a card; one callsign's title switched to its IATA
  number when its route arrived mid-card; last frame blank. About 0.11 s a frame.
- Open ocean (South Pacific), 15 s: exit 0, `CONNECTING` then the quiet clock
  (`2:58 PM`, `SUN DEC 27`, `NO FLIGHTS`, `WITHIN 8.1NM`), last frame blank.
- Same, `https_proxy` at a closed local port, 15 s: exit 0, `OFFLINE`, `NO DATA YET`,
  the error, the time; last frame blank. The error wraps as `UNREACHABLE` /
  `([ERRNO 61]`, losing `CONNECTION REFUSED` (raised at review).
- PNGs looked at: card, quiet, offline; fields where D-012 puts them, arrows and `°` drawn.
- Not seen: the stale-data path on live data (covered by `DisplayTests`), the real
  binding, the panel itself.

### 2026-12-27 Review

Fresh-context reviewer (Opus, read-only) on the diff against plan.md. Verified here:

1. `test_doc_paths` failed on this log's backticked upstream path, written after the
   gate (criterion 8). Fixed: no backticks.
2. A hex repeated in one snapshot stalled the rotation on it for good (reproduced:
   `[a, a, b]` showed `A1` forever). Fixed: `display._distinct` keeps the first
   (nearest) of each hex, up to `max_flights`; per frame it builds one small list and
   set (named allocation; not a hot path). Test added.
3. A SIGTERM between installing the handler and `try` would exit 1 without clearing.
   Fixed: installed inside `try`. The test now checks SIGTERM is the handler while
   drawing and ignored during the final clear (was untested).
4. A garbage altitude (~10^12) left an empty climb-rate op past x = 64. Fixed: the op is
   skipped when nothing fits; added to the fit test.
5. The missing-`--lat` test didn't check exit 2. Fixed.

Left as accepted limits (user chose fixes 1–5): Ctrl-C followed by SIGTERM within
microseconds during cleanup can skip the clear; a SIGTERM after the handlers are put
back ends with -15 after the panel is already blank. Network Watcher's main has the
same three gaps (parking lot).

Also (user, review): the offline error drops `[Errno n]` and brackets and uses up to
three lines (D-012 amended).

Reruns: `.venv/bin/python -m unittest tests.test_flight_tracker tests.test_doc_paths tests.test_import_boundaries -q`:
77 tests, 0.6 s, OK; whitespace clean. Offline harness rerun (4 s): exit 0,
`UNREACHABLE` / `CONNECTION` / `REFUSED`, last frame blank.
