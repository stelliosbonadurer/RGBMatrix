# Development mode

Follow this when the user says **development mode**, until the cycle ends or the user
turns it off. [`AGENTS.md`](../../AGENTS.md) still applies; hardware and deployment
rules live there.

The loop has six phases. **Bold** steps are gates: stop and wait for the user.

```text
0 Bootstrap → 1 Intake → 2 Build → 3 Test gate → 4 Review & decide → 5 Close
```

## Read only what you need

Before acting, read:

1. this file;
2. the project's `SCOPE.md` (intent) and `STATE.md` (what exists now);
3. the latest session `handoff.md`;
4. the code, tests, and files those name.

Don't read older session folders by default. Open one only when a specific question
needs its evidence, and say which. Start from `git status --short` and
`git log --oneline -5`.

## 0. Bootstrap

Create `docs/plans/<slug>/YYYY-MM-DD-N-<topic>/` (`N` counts that project's
sessions on that date) and copy `plan.md`, `log.md`, and `handoff.md` from
[`templates/`](templates/), filling in the `{{...}}` placeholders. Under **Baseline**
in `plan.md`, record `git rev-parse --short HEAD`, the branch, and the output of
`git status --short`. Files already modified or untracked at the baseline are the
user's work: leave them out of the task unless the user says otherwise. If no
project fits the work, ask the user before creating one. Add `architecture.md` only
if the session changes structure (ownership, interfaces, process or data-flow boundaries).

**Name the session.** Right after creating the folder, give the conversation a name built
from the session folder, so sessions are easy to find in Claude Code's and Codex's
session lists:

```text
<project> · <topic> (<MM-DD>-<N>)        e.g. fft-analysis-window · numerical-validation (11-29-4)
```

An agent can't rename its own conversation, so print the name in your reply as a
command the user can paste: `/rename <name>` in Claude Code, or Codex's rename
command if the version in use has one. Both tools otherwise title a session from its
first message, which is why the next-agent prompt (Close, step 5) opens with the
name.

## 1. Intake

**Setup questions.** Ask these together in one prompt, since they don't depend on each other:

- which `SCOPE.md` milestone this serves;
- the test tier ([Test gate](#3-test-gate)). Propose one from the size and risk of
  the change; there is no default;
- whether hardware is in play this session, and if so whether it's a check or a
  measurement (`AGENTS.md`);
- whether a commit is expected at the end.

**Design questions.** Ask one at a time and wait for each answer. A design question
is any choice that changes architecture, visible behavior, compatibility, risk, data
ownership, resource use, measurement validity, or deployment state.

Present each one this way:

1. **The question** in one or two sentences, with the context the user needs to
   answer it.
2. **The options, 2–5 of them, as a numbered list.** Give each option a short bold
   name and a few sentences on what it means in practice, what it costs, and what
   it rules out. Put the recommended option first and mark it *(recommended)*.
   Always end the list with an extra option, **Explain more**, which doesn't
   count toward the 2–5. If the user picks it, explain the technologies, terms,
   and mechanisms behind the options for someone new to them: what each one is,
   how it works in plain language, and why it matters for this choice. Then ask
   the question again.
3. **A pros/cons table** when the options differ along several dimensions or the
   tradeoff isn't obvious from the prose. Use one row per option, with pros and
   cons columns, plus other columns (risk, effort, reversibility) where they help.
4. **The recommendation and its evidence:** the files, measurements, lessons, or
   decisions in force that support it.

Size the format to the stakes. A significant choice gets the full treatment. When
the question is really whether to approve a recommendation, because one option is
clearly better and the others exist only for completeness, a few sentences per
option is enough and the table can be skipped.

Treat decisions already recorded in `STATE.md` as approved unless new evidence
challenges them. If only one option is safe or consistent, say so and continue
without asking. Record decisions in `plan.md` as they are made.

**Scope triage gate.** Before building, list everything that came up during intake
in three groups: *in scope*, *defer*, *unsure*. Check each against the milestone
yourself first, then **get the user's confirmation**.

**Go gate.** Finish `plan.md`: goal, observable acceptance criteria, test plan,
scope, hardware authorization. Present the test plan with the rest of the plan, in
the form described under [Test gate](#3-test-gate) (tier, one-line summary with
rough runtime and permissions, what it covers and can't show). **Get a "go" before
writing code.** The "go" also approves that test plan, so the test gate won't ask
again unless the plan changes significantly.

## 2. Build

- Make the smallest useful, reversible, independently testable change.
- Avoid unrelated refactors, speculative abstractions, and later milestones' work.
- In hot paths, keep stable object and buffer identities, and name every new
  allocation, copy, wait, or lock.
- Run focused tests freely while implementing. They don't need approval.
- Append to `log.md` as you go.
- Put out-of-scope discoveries in the log's **parking lot** and keep working. Stop
  to ask only if a discovery blocks the plan or invalidates a decision.

## 3. Test gate

Tier commands are in [`../development.md`](../development.md#validation-tiers).

| Tier | Covers |
| --- | --- |
| T0 | Compile check, focused tests for the change, `git diff --check` |
| T1 | T0 plus the suites for every area the change touches ([repository-map tests](../repository-map.md#tests)), and `test_pi_cycle` when `tools/pi/` changes |
| T2 | T1 plus the full repository suite (needs local loopback sockets) |
| T3 | Hardware. A **check** is approved when the user asks to test on the Pi this session; a **measurement** needs its own approved plan (`AGENTS.md`) |

The test plan is proposed and approved at the [go gate](#1-intake). It states:

- the tier;
- a one-line summary with rough runtime and any permissions it needs;
- a brief explanation of what it covers and what it can't show.

For example:

> T1: layer-plan tests plus the FFT suite, about 1 minute, no special permissions.
> Covers the new ordering code and regressions across the FFT area; doesn't touch
> the controller/HTTP tests or real hardware.

When the build is done, say in a line that you're running the approved plan, then
run it without waiting. **Stop and get approval again only if the plan has changed
significantly**, meaning any of:

- a higher tier, or suites outside the areas the plan named;
- hardware use, or a measurement, that wasn't already authorized (`AGENTS.md`);
- new permissions (loopback sockets, network, files outside the repos);
- a runtime well beyond the estimate (roughly double, or past a few minutes);
- dropping coverage the plan promised.

Focused tests for code written during the build, and reruns after a fix, don't count
as changes. Note any minor adjustment in `log.md` and carry on.

Keep test runs from saturating context:

- Run the approved tier once.
- After a fix, rerun only the suites that failed and the suites the fix touched,
  not the whole tier.
- Run with `-q`. Use `-v` only to diagnose a failure.
- Log each run in `log.md` as one line: the command, the test count, the time, and
  the result. Quote only the failure excerpts that matter, and never paste whole
  output.

For performance choices, define the metrics, gates, run order, and decision rule
before collecting data, and measure the whole workload. A microbenchmark can
diagnose a cost but can't pick the winner.

## 4. Review and decide

- Run the fresh-context reviewer (see [Agents](#agents)) on the final diff against
  `plan.md`'s acceptance criteria and invariants. Verify its findings before you
  report them. Skip the reviewer when no source or test file changed, as in a
  hardware-only session. Check the records against `plan.md` yourself instead.
- Present the results: what passed, what didn't, and the reviewer's findings.
- **Decide with the user: keep, revise, or discard.** Assume *keep* unless the tests
  or the discussion say otherwise. Never revert on your own.
- Remove temporary instrumentation. Keep tooling that later sessions will reuse,
  and record it in `STATE.md`.
- Keep negative results in the log. If a candidate doesn't clearly win, recommend
  the simpler path.

## 5. Close

1. **Triage the parking lot with the user.** Deferred items become
   [roadmap](../roadmap.md) entries, linked from `SCOPE.md`'s deferred list. Most fit
   as a quick item (date, scope, severity); write a section only when an item needs
   more ([lifecycle](../roadmap.md#lifecycle)). Propose the form and severity for
   each item during the triage.
2. **Drift check.** Compare `git status --short` and `git log --oneline <baseline>..`
   with the baseline in `plan.md`. Anything changed that the session didn't change,
   or a commit it didn't make, is unexpected movement: stop and report it. Then run
   the rule suites (`.venv/bin/python -m unittest tests.test_import_boundaries
   tests.test_source_rules tests.test_fft_catalog tests.test_fft_settings_reference
   tests.test_doc_paths -q`); a failure names its fix.
3. **Ask whether to commit.** If yes: stage the source files and the records
   explicitly by path (never `git add -A`), commit with plain `git commit` under the
   user's identity, and name the commit in `handoff.md`. A `Co-Authored-By:` line or
   other Claude attribution is refused by `tools/hooks/commit-msg` ([CLAUDE.md](../../CLAUDE.md)).
   Never push unless asked.
4. Rewrite `STATE.md` from [`templates/STATE.md`](templates/STATE.md). Rewrite it,
   don't append, and keep it to about one page. Update `SCOPE.md`'s milestone status.
5. Write `handoff.md`, ending with the **next-agent prompt**, and print that prompt
   in your reply. Its first line is the proposed name of the next session
   (`<project> · <next topic>`), so a tool that titles sessions from the first
   message picks it up, and the next agent uses that topic for its session folder. It
   should be a few lines. If it needs more, `STATE.md` is missing something.
6. **Ask whether to continue to the next step in this session.** Say whether context
   is light enough to continue or recommend a fresh session.

Don't start the next milestone without that answer.

## Records

Each file has one job. Don't copy content between them; link instead.

| File | Job | Written |
| --- | --- | --- |
| `plan.md` | Goal, acceptance, test plan, scope, baseline, decisions | Intake; amended when decisions change |
| `log.md` | Changes, test commands and results, notes, parking lot | During work, appended |
| `handoff.md` | Outcome per criterion, repo/Pi state, risks, next prompt | Closeout |
| `architecture.md` | Before/after structure, invariants, rejected designs | Only when structure changes |
| `artifacts/` | Raw output from local measurements. Hardware output stays on the Pi, and the log gives its path | When measuring locally |

## Agents

The orchestrator (the main agent) keeps the conversation, design decisions,
implementation, and records. Two subagent roles are allowed:

| Role | Job | Anthropic | OpenAI (Codex) |
| --- | --- | --- | --- |
| Orchestrator | Everything above | Claude Opus 5.5; Fable 5.2 for the hardest design sessions | GPT-5.6 Sol |
| Fresh-context reviewer | Read-only review of the final diff against `plan.md`, once per session that changes source or tests | Claude Opus 5.5 or Sonnet 5.5 | GPT-5.6 Sol or Terra |
| Test runner | Runs the approved test plan; returns pass/fail and failure excerpts only | Claude Haiku 5.5; Sonnet 5.5 when failures need diagnosis | GPT-5.6 Luna; Terra when diagnosing |

- Subagents never edit code, commit, or touch hardware.
- Treat their reports as evidence to check, not decisions.
- If the tool in use has no subagents, the orchestrator does the same work itself.
- The [critic](critic.md) is not part of this loop. Spawn it only when the user asks.
- Check the OpenAI model names against the Codex model picker; they change often.
