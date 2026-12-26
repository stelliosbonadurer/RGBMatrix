# Handoff: Flight data

## Outcome

M1 is done and kept: the data layer in `my_programs/flight_tracker/` with its tests
([plan](plan.md), [log](log.md)). All 11 acceptance criteria are met; 1, 2, 5, and 6
were amended after the review (D-007 and the review fixes, recorded in plan.md).

- 1 Parsing, 3 Distance, 4 Filters, 7 Snapshot, 8 No network, 10 Boundaries: met,
  `tests/test_flight_tracker.py` and the boundary rule (planted-import check in the log).
- 2 Location privacy: met through the real `get_json`, and lookups are chosen from the
  rounded circle (D-007).
- 5 Routes, 6 Failures, 9 Requests: met; the values are pinned in `ConstantTests`.
- 11 Probe: three live runs at public airports, exit 0, routes found (log).

T1: 58 tests OK, `git diff --check` clean. The close's rule suites passed.

## Repository and operational state

Committed on `main` in the commit that adds this file; not pushed. `pics/` is the
user's and was left out. The Pi was not touched.

## Risks and open questions

See [STATE.md](../STATE.md#known-risks-and-limits). The main one for M2: a stuck
socket read only shows as data age.

## Next step

M2 Panel: the card, rotation, the busy and quiet screens, and the offline screen, with
a direct CLI run. Open questions are in [SCOPE.md](../SCOPE.md#m2-panel).

## Next-agent prompt

```text
flight-tracker · panel
Development mode. Project flight-tracker, M2 Panel.
Read docs/plans/flight-tracker/STATE.md and 2026-12-26-1-flight-data/handoff.md.
No hardware access unless the user approves a Pi check this session.
The draw loop reads Poller.snapshot(); render must stay testable on the Mac like network_watcher/render.py.
```
