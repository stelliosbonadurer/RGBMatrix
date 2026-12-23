# Handoff: Update saved layer

## Outcome

M2 is done; the user chose to keep it. Criteria are in [plan.md](plan.md), evidence in
`log.md` (kept in the retired RGBMatrix_Agents history).

| Criterion | Result |
| --- | --- |
| 1 Targets listed, source first | met (rules test, browser) |
| 2 Form names its target | met (browser) |
| 3 Values replaced, identity kept, at 32 of 32 | met (rules, store test, browser) |
| 4 Stale or deleted is reported, nothing written | met (store test, browser with a second client) |
| 5 Source lifetime | met, except two send-timing gaps in `STATE.md`, which can't overwrite anything |
| 6 Refused while the output fixes settings | met (rules, browser) |
| 7 Field errors block | met (browser) |
| 8 Other behavior unchanged | met for what the browser check exercised, and T1 |
| 9 Docs | met |

T1: 99 tests pass on the final source. Browser: 41 of 41, with status, runtime, and
`structure.set` stubbed. The reviewer found no high-severity problem; the log lists what
was fixed and what was left. The conflict flow and source wiring have no kept automated
test.

Decisions D-004 to D-008 (called D-001 to D-005 during intake) are in `plan.md`.
Parking lot: deprecating `pillow-bulk` became a
[roadmap entry](../../../roadmap.md#deprecate-pillow-bulk) (medium), as the user
agreed.

## Repository and operational state

Source commit `df00618` on `main`, 2 ahead of `origin/main`. The records are in the docs
commit that follows it. Nothing was pushed. No hardware was used; the Pi last ran `741a367`.
The throwaway store and browser script were outside both repositories.

## Risks and open questions

A real launch, a phone, and the Pi's own saved file are unchecked until M11. M3 to M10's
questions are in [SCOPE.md](../SCOPE.md#starting-points-and-open-questions).

## Next step

M3, rename a custom theme and its users.

## Next-agent prompt

```text
quick-items · rename-custom-theme
Development mode. Project quick-items, milestone 3 (Rename a custom theme).
Read ../RGBMatrix_Agents/AGENTS.md, then in that repo plans/current/quick-items/SCOPE.md,
STATE.md, and 2026-12-02-2-update-saved-layer/handoff.md.
Start a new session with topic rename-custom-theme, then do intake. Ask me M3's open
question from SCOPE.md and any other design questions one at a time, and don't write
code before my "go".
Do only M3. Put anything else in the parking lot.
No hardware access. Don't push.
```
