# Handoff: Panel

## Outcome

M2 is done and kept, revised after the review: `render.py`, `display.py`, `panel.py`,
`main.py` in `my_programs/flight_tracker/`, the flags in `matrix_controller/definitions.py`,
and 21 new tests ([plan](plan.md), [log](log.md)). All 8 acceptance criteria are met;
5 and the offline screen in D-012 were amended after the review.

- 1 Flags, 2 Card, 3 Fit, 4 Rotation, 5 Screens: met, `tests/test_flight_tracker.py`
  (`FlagTests`, `RenderTests`, `DisplayTests`, values pinned in `ConstantTests`).
- 6 Panel and main: met, `MainTests` runs the real `main()` against a fake binding,
  including SIGTERM being ignored during the final clear.
- 7 Mac CLI proof: met, three live runs plus one after the review (log). The PNGs
  were in the scratchpad and not kept.
- 8 Boundaries: met after the review fixed a doc-path failure in this log.

T1: 119 tests OK at the gate; after the review fixes, the touched suites (77 tests)
and the close's rule suites (23 tests) passed.

Dropped at triage: a reusable ops-to-PNG panel preview tool (user's call; not needed now).

## Repository and operational state

Committed on `main` in the commit that adds this file; not pushed. `pics/` is the
user's and was left out. The Pi was not touched.

## Risks and open questions

See [STATE.md](../STATE.md#known-risks-and-limits). Nothing has been seen on the real
panel yet; that is M4.

## Next step

M3 Phone page: the registry entry, controller defaults, the page, a live snapshot
for the phone, and where the home location is stored. Open questions are in
[SCOPE.md](../SCOPE.md#m3-phone-page).

## Next-agent prompt

```text
flight-tracker · phone page
Development mode. Project flight-tracker, M3 Phone page.
Read docs/plans/flight-tracker/STATE.md and 2026-12-26-2-panel/handoff.md.
No hardware access unless the user approves a Pi check this session.
Flags already live in definitions.py (D-008); decide location storage first, then the units question.
```
