# Handoff: Scenes and layers

## Outcome

M1 is done; the user chose to keep it. Criteria are in [plan.md](plan.md), evidence in
`log.md` (kept in the retired RGBMatrix_Agents history).

| Criterion | Result |
| --- | --- |
| 1 No "preset" on either page | met (source scan, browser, reviewer) |
| 2 Add panel lists only saved layers | met (browser; no automated test) |
| 3 Library Scenes and Layers sections | met (browser) |
| 4 Older records and file layout | met (new store test; file written by `143aaf3`, read back by it) |
| 5 Stored data and API unchanged | met (diff, reviewer) |
| 6 Docs | met (scan, reviewer) |
| 7 Other behavior unchanged | met for what the browser check exercised |

T1: 98 tests pass. Browser: 46 checks pass; run before the review fixes, which changed only
docs, comments, and tests. Reviewer: no runtime or data defects. Old wording remains in one
fixture and title in `tests/js/fft_library.test.mjs`.

Scope: the user added M10, noise floor override; the final check is now M11. Parking lot:
Library Save layer… dropped, two outdated doc claims fixed, nothing deferred to pending.

## Repository and operational state

Source commit `0746d3f` on `main`, 1 ahead of `origin/main`. The records are in the docs
commit that follows it. Nothing was pushed. No hardware was used; the Pi last ran `741a367`.
The throwaway store and scripts were outside both repositories.

## Risks and open questions

The Pi's own saved file and a real phone are unchecked until M11. M2 to M10's questions are
in [SCOPE.md](../SCOPE.md#starting-points-and-open-questions).

## Next step

M2, update a saved layer in place.

## Next-agent prompt

```text
quick-items · update-saved-layer
Development mode. Project quick-items, milestone 2 (Update a saved layer).
Read ../RGBMatrix_Agents/AGENTS.md, then in that repo plans/current/quick-items/SCOPE.md,
STATE.md, and 2026-12-02-1-scenes-and-layers/handoff.md.
Start a new session with topic update-saved-layer, then do intake. Ask me M2's open
question from SCOPE.md and any other design questions one at a time, and don't write
code before my "go".
Do only M2. Put anything else in the parking lot.
No hardware access. Don't push.
```
