# Handoff: Find home: city search

## Outcome

M3b is done and kept, revised after the review ([plan](plan.md), [log](log.md)). It was
added mid-M4 when the user couldn't enter a home on the phone (D-021). The Home location
section finds places by name through OSM Nominatim, sent by the phone (D-022), and signed
number boxes get the full keyboard, since the iPhone decimal keypad has no minus key
(D-023; it also fixes the FFT page's Base floor).

- 1 Minus sign: met (`model.test.mjs`; the journey saved a typed `-0.45`).
- 2 Search box and notice: met (the journey's step 1).
- 3 Requests: met within one page (`flight_tracker.test.mjs`; the journey saw one GET,
  origin-only Referer, no cookie, the repeat answered from memory). The gap is per page
  by design (documented).
- 4 Results: met (choosing fills 5 decimals as unsent changes; failures keep the boxes).
- 5 Page policy: met (`test_web_service`, `test_web_pages`, the journey's CSP header).
- 6 Boundaries: met (rule suites; no new flight import; made-up places only).
- 7 Records: met at this closeout.

T1: 239 Python tests and 349 JS tests passed; the local journey 8/8. After the review:
the touched suites again, passing. Not covered by a test: the editor wrapper's locked
state (no DOM in the JS tests). Not seen: real Nominatim answers, CORS and the Referer in
Safari, the iPhone keyboard — M4 step 3.

## Repository and operational state

Committed on `main` in the commit that adds this file, with the paused M4 session's
records; not pushed. `pics/` is the user's and was left out. The Pi is still on `86d6a8e`
(rollback point `7b194d4`), not touched in M3b; it needs the M3b commit for M4 step 3.

## Risks and open questions

See [STATE.md](../STATE.md#known-risks-and-limits). Deferred: [decimal comma](../../../roadmap.md#2026-12-27--controller-pages--low--decimal-comma-is-refused-in-number-boxes),
[FFT Offset boxes](../../../roadmap.md#2026-12-27--fft-page--low--floor-point-offset-boxes-have-no-minus-key-on-iphone),
[phone location over HTTPS](../../../roadmap.md#phone-location-over-https) (pending plan).

## Next step

Resume M4 from step 3: deploy the M3b commit, the user finds home by name on the phone
and launches, then the clock, the offline rule, and back to Music FFT
([M4 plan](../2026-12-27-2-pi-check/plan.md#hardware-and-operations)).

## Next-agent prompt

```text
flight-tracker · pi-check-resume
Development mode. Project flight-tracker, M4 Pi check from step 3, docs, closeout.
Read docs/plans/flight-tracker/STATE.md, 2026-12-27-2-pi-check/plan.md and 2026-12-27-3-find-home/handoff.md.
The M4 check was approved in 2026-12-27-2; confirm it again in the new session before deploying the M3b commit (rollback 7b194d4).
The home is found by name or typed on the phone, saved in the private file, never in argv; keep any real location out of the records.
```
