# Handoff: Pi check resumed, docs, closeout

<!-- At most one page, written for the next agent. Link to plan.md and log.md
instead of repeating them. Write it at closeout. -->

## Outcome

M4 is done on `50c2f0b` and the flight-tracker project is complete; the user chose to
wrap up without the offline step and M5 (D-024, [plan](plan.md#decisions)). Criteria are
the [M4 plan's](../2026-12-27-2-pi-check/plan.md#acceptance-criteria); see the [log](log.md).

- 1 Deploy: met (`50c2f0b`, previous `86d6a8e`; the project's rollback point `7b194d4`).
- 2 Direct run: met in `2026-12-27-2` on `86d6a8e` (program code unchanged since).
- 3 Managed launch: met (`daemon`, no coordinates in argv, live cards). 3b Find home:
  met (real Nominatim places, minus key on the iPhone, Launch saved).
- 4 Clock: met. 5 Phone: met for the list, radar, and real OSM tiles; the data's age was
  not looked at.
- 6 Offline: not met, waived by the user (roadmap quick item).
- 7 Afterwards: met (Music FFT back, healthy, nothing left over).
- 8 Records: met (Pi skill recipe, `docs/programs.md`, SCOPE, STATE, roadmap).

T2 on `50c2f0b`: 1475 tests, only the known `test_fft_audio_source` error.

## Repository and operational state

Committed on `main` in the commit that adds this file (records, roadmap, docs, Pi skill);
the next commit archives the project (ADR-0009, ADR-0010, links, deleting
`docs/plans/flight-tracker/`). Neither is pushed. `pics/` is the user's, left out.
Pi: `50c2f0b` kept (user), Music FFT running, healthy, throttled `0x0`; no nftables
table, timer, or `/run` output was made this session. The saved home stays in the Pi's
`program-files/` (private, not in any record). Evidence of the direct run:
`~/rgb-matrix-evidence/20261227T193340Z-86d6a8e-flight-tracker-direct/` on the Pi
(two small logs at a public airport; keep, or delete at will).

## Risks and open questions

[STATE.md](../STATE.md#known-risks-and-limits). Deferred at this closeout: the offline
screen on the Pi, the font lookup's HOME dependency, and the M5 extras
([SCOPE deferred list](../SCOPE.md#deferred-items)).

## Next step

None for this project. The other active project is quick-items; its next milestone is
M5 Web control access, which also settles the roadmap's "private files and snapshots are
open while pairing is off".

## Next-agent prompt

```text
quick-items · web-control-access
Development mode. Project quick-items, M5 Web control access.
Read docs/plans/quick-items/SCOPE.md, STATE.md and its latest session handoff.md.
No hardware access unless approved this session.
flight-tracker is complete and archived; its private home file is one of the reads M5's access rules must cover (roadmap, 2026-12-27, controller access).
```
