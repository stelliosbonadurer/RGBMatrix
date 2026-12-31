# Handoff: Rename custom theme

## Outcome

M3 is done; the user chose to keep it. Criteria are in [plan.md](plan.md), evidence in
`log.md` (kept in the retired RGBMatrix_Agents history).

| Criterion | Result |
| --- | --- |
| 1 A rename changes only the display name | met (program-file test, browser; swap included) |
| 2 New name shown everywhere | met in every place the browser check looked |
| 3 Drafts, second client, running FFT keep the theme | met (browser, running FFT stubbed) |
| 4 Random IDs and starting names | met (rules, browser) |
| 5 Bad names blocked, equal names told apart | met (parser and rules tests, browser) |
| 6 Old files load and keep their fields | met, except an old theme with no category still gains `custom` on an editor save, as before |
| 7 Missing themes, limits, catalog | met; `fft_catalog.json` unchanged |
| 8 Docs | met |

T1: 208 tests pass on the final source. Browser: 56 of 56. The reviewer found no
high-severity problem; the log lists what was fixed and what was left.

Decisions D-016 to D-019 are in force. D-009 to D-015 (rewriting every record) were agreed
during intake, then superseded before any code when the user proposed IDs with display names.

Parking lot, as the user agreed:
[64 custom themes and the message size](../../../roadmap.md#send-descriptions-once-not-with-every-status)
(low, medium) and the [quick item](../../../roadmap.md#quick-items) "Separate IDs for layers
inside scenes" (low).

## Repository and operational state

Source commit `abcfbea` on `main`, 3 ahead of `origin/main`. The records are in the docs
commit that follows it. Nothing was pushed. No hardware was used; the Pi last ran `741a367`.
The throwaway store and browser script were outside both repositories.

## Risks and open questions

A real launch, a phone, and the Pi's own saved files are unchecked until M11. M3's limits
(open pages after a deploy, rollback) are in [STATE.md](../STATE.md#known-risks-and-limits).
M4 to M10's questions are in [SCOPE.md](../SCOPE.md#starting-points-and-open-questions).

## Next step

M4, setup Wi-Fi password. M4 to M9 can go in any order; M7 and M8 don't need the Pi.

## Next-agent prompt

```text
quick-items · setup-wifi-password
Development mode. Project quick-items, milestone 4 (Setup Wi-Fi password).
Read ../RGBMatrix_Agents/AGENTS.md, then in that repo plans/current/quick-items/SCOPE.md,
STATE.md, and 2026-12-02-3-rename-custom-theme/handoff.md.
Start a new session with topic setup-wifi-password, then do intake. Ask me M4's open
questions from SCOPE.md and any other design questions one at a time, and don't write
code before my "go".
Do only M4. Put anything else in the parking lot.
No hardware access until I ask for it: M4's Pi check takes the Pi off the LAN, so I must
be present. Don't push.
```
