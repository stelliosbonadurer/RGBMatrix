# Handoff: Phone page

## Outcome

M3 is done and kept, revised after the review ([plan](plan.md), [log](log.md)). Flight
Tracker is registered with a private Home file, `--units`, a phone snapshot, and a page
showing the flights as a list, a radar plot, and an opt-in OpenStreetMap street map.
Decisions D-013 to D-018; the map was added to M3 (SCOPE scope change log).

- 1 Registered: met (`test_registry`, `FlagTests`, `test_controller_config`; the CLI
  fixture only adds Flight Tracker).
- 2 Home is private: met (`test_web_service.ProgramFilesApiTests`, `MainTests`), with the
  user-accepted limit that pairing off opens it (review finding 1, roadmap).
- 3 No home: met (`MainTests`, `LiveTests`, the local journey's last steps).
- 4 Units: met (`UnitsTests`; aviation output unchanged).
- 5 Live snapshot: met as amended (no new lock; one row per aircraft) (`LiveTests`).
- 6 Page: met (`tests/js/flight_tracker.test.mjs`, the local journey: Home save through
  Launch, list, radar, street map with intercepted tiles; live data was stubbed).
- 7 Boundaries: met (`test_import_boundaries`, including the new D-018 test).
- 8 Records: met; `ARCHITECTURE.md`'s generated tables are FFT only and unchanged.

T2: 1474 tests, only the known `test_fft_audio_source` error. After the review fixes:
the touched suites, the rule suites, and the local journey again, all passing.

Dropped at triage: a street map with pan and zoom (the user chose the fixed view, and
zooming would request street-level tiles around home).

## Repository and operational state

Committed on `main` in the commit that adds this file; not pushed. `pics/` is the user's
and was left out. The Pi was not touched.

## Risks and open questions

See [STATE.md](../STATE.md#known-risks-and-limits). Nothing has run on the Pi; M4 is the
first real run, with real tiles and a phone browser.

## Next step

M4 Pi check, docs, closeout: deploy, save a home from the phone, a bounded run showing
live cards, the clock, and the offline screen, then the service back on its previous
program ([SCOPE](../SCOPE.md#m4-pi-check)).

## Next-agent prompt

```text
flight-tracker · pi-check
Development mode. Project flight-tracker, M4 Pi check, docs, closeout.
Read docs/plans/flight-tracker/STATE.md and 2026-12-27-1-phone-page/handoff.md.
Hardware needs the user's approval this session; pi_cycle check covers FFT only, so plan a deploy, a bounded run, and a restart.
The home is saved from the phone page (private file), never in argv; keep any real location out of the records.
```
