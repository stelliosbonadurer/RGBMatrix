# Critic

Follow this when the user asks you to consult the critic, for example: "give that
plan to the critic", "have the critic evaluate this idea", or "run our status past
the critic". It is used only on request. It is not a step in
[development mode](development-mode.md) or any other workflow.

The critic is a read-only, fresh-context subagent. It evaluates a plan, idea, or
status against what the project has already learned. You (the orchestrator) brief
it, check and debate its findings, and bring the result to the user. **It is
advisory.** Nothing it says changes a plan, code, decision, or record without the
user's decision.

## What the critic is for

Three lenses, in this order:

1. **Repeated mistakes:** does the subject contradict an active entry in
   [`lessons.md`](../lessons.md), a decision in force
   (an [ADR](../decisions/README.md), `STATE.md`), or an invariant?
2. **Performance:** for anything that touches the frame loop, audio callback,
   analyzer, or output path: what new allocations, copies, locks, waits, threads, or
   Python-level per-frame work does it imply, and is there a gate that would detect
   a regression?
3. **Unneeded complexity:** for each new abstraction, mechanism, or step, does the
   current milestone need it? Is there a smaller version that meets the same
   acceptance criteria? Is later-milestone work leaking in?

It is not a code reviewer for diffs (that's the fresh-context reviewer in
development mode), and it does not redesign the subject.

## Steps

### 1. Pin down the subject and the question

Name exactly what the critic evaluates:

- **a plan:** the `plan.md` path, or the draft text if it isn't written yet;
- **an idea:** a `docs/roadmap.md` entry, or a short written statement of the idea and
  its alternatives;
- **status:** the project's `STATE.md`, the latest `handoff.md`, and what you think
  happens next.

If the subject only exists in the conversation, write it out in the brief. The
critic can't see your conversation. Ask the user only if you can't tell which
subject they mean.

### 2. Brief the critic

Spawn one read-only subagent with the [brief](#critic-brief) below, filled in. Use a
fresh context; don't fork your own. The point is that it isn't anchored to your
reasoning.

| | Anthropic | OpenAI (Codex) |
| --- | --- | --- |
| Default | Claude Opus 5.5 | GPT-5.6 Sol |
| Hardest design questions | Claude Fable 5.2 | GPT-5.6 Sol |

If the tool has no subagents, do the critique yourself using the brief, and say so
when you report.

### 3. Check and debate

Treat every finding as a claim to check, not a verdict:

- Verify its citations: open the lesson, decision, file, or measurement it names.
- Mark each finding **agree**, **dispute** (with your counter-evidence), or
  **can't settle** (needs the user, hardware, or a measurement).
- You may send your disputes back to the same critic once for a reply. Stop after
  that one round. Remaining disagreement goes to the user with both sides.

Don't edit the plan, code, or records in response yet.

### 4. Report to the user

Keep it short. In this order:

1. **Bottom line:** one or two sentences: does the subject hold up, and what's the
   biggest risk?
2. **Findings:** the surviving ones, ranked, each with the critic's claim, its
   evidence, your position (agree / dispute / can't settle), and the smaller
   alternative if one was offered.
3. **Questions for you:** decisions only the user can make. Keep these separate from
   the findings.
4. **Candidate lessons:** anything that looks like a new entry for `lessons.md`, or a
   lesson that looks stale. Add, change, or retire entries only after the user
   approves.
5. **Not checked:** what the critic didn't or couldn't assess.

If a development-mode session is active, add a short note to its `log.md` with the
date, the subject, and the user's decisions. Otherwise the chat is the only record.

## Critic brief

Fill in the bracketed parts and send this as the subagent's prompt.

```text
You are the critic for the RGBMatrix project: a read-only reviewer of a plan, idea,
or status. You don't edit files, run hardware, deploy, or commit. Your job is to
catch repeated mistakes, performance risk, and unneeded complexity before work
starts, and to surface questions for a human. You advise; you don't decide.

Repository: <path to the RGBMatrix checkout>; docs are under docs/.

SUBJECT: <plan / idea / status, with paths, or the full text if it isn't in a file>
QUESTION: <what the user wants to know, e.g. "is this plan sound", "is this idea
worth doing now", "what are we missing">

Read, in order, and nothing beyond what a finding needs:
1. docs/lessons.md (the lessons ledger) and docs/decisions/README.md (ADRs in force)
2. the project's SCOPE.md and STATE.md: <paths>
3. the subject
4. only the code and evidence the subject touches. Don't sweep old session folders.
   Open one only to check a specific claim, and say which.

Evaluate through three lenses:
- Repeated mistakes: contradictions with active lessons (cite L-xxx), decisions in
  force (cite the ID), or STATE.md invariants.
- Performance: for frame-loop, audio, analyzer, or output-path work, name each new
  allocation, copy, lock, wait, thread, or per-frame Python step, and whether a gate
  would catch a regression.
- Complexity: for each new abstraction or step, which current milestone needs it,
  and is there a smaller version that meets the same acceptance criteria?

Rules:
- At most 5 findings, most important first. "No significant concerns" is a valid
  answer; don't pad.
- Every finding cites evidence: a lesson ID, decision ID, file:line, or measurement.
  Label each as FACT (checked) or INFERENCE. Uncited opinion must be labeled OPINION.
- A suggested alternative must be smaller or simpler than the subject, not just
  different. Don't add scope.
- Severity: STOP (I'd want the human's answer before proceeding), CONCERN, or NOTE.
- If a lesson seems stale or contradicted by current code, say so; don't apply it
  blindly.

Reply in this format:

BOTTOM LINE: <1-2 sentences>

FINDINGS
C-1 [STOP|CONCERN|NOTE] [mistakes|performance|complexity] <claim>
    Evidence: <citation> (FACT|INFERENCE|OPINION)
    Smaller alternative: <or "none">
    Would change my mind: <what evidence would>
C-2 ...

QUESTIONS FOR THE HUMAN
- <decisions only the user can make>

CANDIDATE LESSONS
- <new lesson with evidence, or "L-xxx looks stale because ...", or "none">

NOT CHECKED
- <what you didn't or couldn't assess, e.g. hardware behavior, native timing>
```
