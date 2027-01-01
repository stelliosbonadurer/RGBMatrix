# Plans

One folder per active project. Deferred ideas are in [`../roadmap.md`](../roadmap.md);
decisions that outlive a project are in [`../decisions/`](../decisions/README.md).

## Active

- [colors-and-themes](colors-and-themes/proposal.md): colors that change by themselves, match
  across layers, and are steered from the phone. Steps 1 to 4 are built, and of
  [the music moves the colors](colors-and-themes/music-moves-colors.md) parts A
  (loudness and tone), B (notes and big moments), and C (the beat), whose cost on the Pi isn't measured. Started 2026-12-30.
- [audio-analysis-expansion](audio-analysis-expansion/SCOPE.md): new things to read from the sound. Windows and
  analyses per layer, notes, loudness and tone, big moments, the beat, and drums apart from held sounds
  are built; drum hits, chords, and pitch aren't. Started 2026-12-27.
  State: [STATE.md](audio-analysis-expansion/STATE.md).
- [quick-items](quick-items/SCOPE.md): the promoted quick items, FFT session resume,
  and a noise-floor override, one per milestone, then a final check. Started
  2026-12-02; M1–M4 are done, M5–M11 are todo. State: [STATE.md](quick-items/STATE.md).

## Finished projects

Projects finished before 2026-12-22 (test-telemetry-infra through music-automata,
agent-doc-checks, auto-noise-floor, network-watcher) and their session records live in
the history of the retired `RGBMatrix_Agents` repository. Their lasting decisions are in
[`../decisions/`](../decisions/README.md), their measurements in
[`../benchmarks/`](../benchmarks/README.md), and their open items in the roadmap.

- flight-tracker (2026-12-26 to 2026-12-27): Flight Tracker, the flights near home on the
  panel from adsb.lol and adsbdb, with a phone page, list, radar, street map, and place
  search. Complete without its offline Pi step and the optional M5 (D-024). Records in
  git history at `c717233`; lasting decisions in ADR-0009 and ADR-0010; the program is
  described in [`../programs.md`](../programs.md#flight-tracker-details).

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
