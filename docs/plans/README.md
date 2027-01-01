# Plans

One folder for each active project, and nothing else. What is done: [history.md](../history.md). What is left: [roadmap.md](../roadmap.md).

## Active

- [library-refactor](library-refactor/SCOPE.md): scenes that follow their saved layers and moods, and a Library page for all of it. In design.

What may come next is in the [roadmap](../roadmap.md).

Finished projects have no folder. [history.md](../history.md) lists what each did, and where its records are in git history.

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
6. When a project ends: give it a few lines in [history.md](../history.md), with its last commit and the decisions that
   still hold; move decisions that constrain other work into an ADR, measurements into `benchmarks/`, and open items
   to the roadmap. Then delete its folder. Git history keeps the records.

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
