# Always-on network watcher

Status: active
Started: 2026-12-28

## Objective

Observe the Pi's local network continuously at a 60-second cadence, independently
of the selected visualization. Show devices and history on a dedicated phone page;
panel presentation is an explicit opt-in.

## Definition of done

1. One scanner runs for the controller lifetime, including while idle and while
   any visualization runs. Switching programs does not reset observation.
2. The dedicated web screen shows devices, arrivals/departures, scan age and errors
   without launching a program. Device identification overrides persist.
3. Opening or refreshing the page never takes over the panel. An explicit action
   shows Network Watcher there. Cellular Automata's existing opt-in consumes the
   same observations without another scanner.
4. Scans do no work on the FFT frame/audio paths; cadence, shutdown, failure
   recovery, and stale snapshots have deterministic tests.
5. Existing history is retained; legacy ownership migration is narrowly scoped.
6. Full local tests and phone-browser journeys pass, with any pre-existing
   failures separately identified. Hardware/performance claims remain unverified
   until an approved Pi measurement.

## In scope

Controller-owned worker, shared read-only panel snapshots, global HTTP read and
marking API, dedicated page, existing panel consumers, deployment migration assets,
tests, browser proof, and maintained documentation.

## Out of scope

New discovery protocols, vendor databases, bandwidth tracking, notifications outside
the existing panel/page, FFT changes, cross-program overlays, Pi deployment or
performance measurements, commits, and pushes.

## Protected behavior and baseline

Source baseline: `40bf86006e806a449933c2abc9b270102cb321e1`, branch `main`.
One visualization owns the panel; control-plane imports remain hardware-free;
the privileged network helper remains separate. Preserve the 10-minute absence
threshold and two-scan warm-up. Existing user changes are excluded: the plans
index, audio-analysis-expansion records, and pictures.

## Milestones

| # | Milestone | Status | Sessions |
| --- | --- | --- | --- |
| M0 | Plan and interface contracts | done | 2026-12-28-1-implementation |
| M1 | Persistent scanner and safe lifecycle | done locally | 2026-12-28-1-implementation |
| M2 | Global API and web screen | done locally | 2026-12-28-1-implementation |
| M3 | Optional panel consumers, no duplicate scans | done locally | 2026-12-28-1-implementation |
| M4 | Integrated tests, browser verification, documentation | done locally | 2026-12-28-1-implementation |

## Deferred items

Hardware qualification requires its own approved baseline/candidate measurement
plan. No hardware performance conclusion is part of local completion.

## Scope change log

| Date | Change | Approved in |
| --- | --- | --- |
| 2026-12-28 | Opt-in join alert that takes over the panel, then puts the program back | User's request in this conversation |
| 2026-12-28 | Initial scope; autonomous planning and delegated implementation | User's request in this conversation |
