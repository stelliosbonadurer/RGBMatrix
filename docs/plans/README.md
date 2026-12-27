# Plans

One folder per active project. Deferred ideas are in [`../roadmap.md`](../roadmap.md);
decisions that outlive a project are in [`../decisions/`](../decisions/README.md).

## Active

- [quick-items](quick-items/SCOPE.md): the promoted quick items, FFT session resume,
  and a noise-floor override, one per milestone, then a final check. Started
  2026-12-02; M1–M4 are done, M5–M11 are todo. State: [STATE.md](quick-items/STATE.md).
- [flight-tracker](flight-tracker/SCOPE.md): a new program showing the flights near
  home on the panel from adsb.lol data, with a phone page. Started 2026-12-26; M1–M3b are
  done, M4 is paused after its direct run, M5 is todo. State: [STATE.md](flight-tracker/STATE.md).

## Finished projects

Projects finished before 2026-12-22 (test-telemetry-infra through music-automata,
agent-doc-checks, auto-noise-floor, network-watcher) and their session records live in
the history of the retired `RGBMatrix_Agents` repository. Their lasting decisions are in
[`../decisions/`](../decisions/README.md), their measurements in
[`../benchmarks/`](../benchmarks/README.md), and their open items in the roadmap.

## Layout

```text
docs/plans/
  <project-slug>/
    SCOPE.md                      intent: objective, definition of done, milestones
    STATE.md                      reality: what exists now (about one page)
    YYYY-MM-DD-N-<topic>/         one folder per substantial session
      plan.md  log.md  handoff.md (templates in ../workflows/templates/)
```

`N` counts that project's sessions on that date. What each record holds:
[development mode, Records](../workflows/development-mode.md#records).

## Rules

1. Every session serves one project and names its `SCOPE.md` milestone in `plan.md`.
2. Read `SCOPE.md`, `STATE.md`, and the latest session `handoff.md` before starting;
   older sessions only when a specific question needs them.
3. Work that doesn't serve the milestone goes to the roadmap, with the user's
   agreement, linked from `handoff.md` and the `SCOPE.md` deferred list.
4. `SCOPE.md` changes only with user approval, recorded as a decision in the session
   and a line in its scope change log.
5. `STATE.md` is rewritten at every closeout, not appended to; keep it under about
   6,000 bytes.
6. When a project ends: set `Status:` in `SCOPE.md`, move its lasting decisions into an
   ADR and its measurements into `benchmarks/`, leave open items in the roadmap, then
   delete the project folder. Git history keeps the records.

## `SCOPE.md` template

```markdown
# <Project name>

Status: active | paused | complete | abandoned
Started: YYYY-MM-DD

## Objective
One or two sentences: what changes for the user when this is done.

## Definition of done
Observable acceptance criteria.

## In scope
## Out of scope
## Protected behavior and baseline
Accepted baseline (commit, deployment) and behavior that must not regress.

## Milestones
| # | Milestone | Status | Sessions |
| --- | --- | --- | --- |

## Deferred items
## Scope change log
| Date | Change | Approved in |
| --- | --- | --- |
```
