# 0008: Agent docs, plans, and workflows live in this repository

Status: Accepted 2026-12-22 (supersedes the 2026-11-20 move of agent context into
the private `RGBMatrix_Agents` companion repository)

## Context

From 2026-11-20 the architecture notes, plans, session records, workflows, verify
skills, and devgit (a two-repository session and commit helper) lived in a
private companion repository. Agents had to read across two checkouts, and docs that
named source files drifted silently unless `devgit check` ran. Coding agents now load
`AGENTS.md` from the repository they work in, and durable docs are most useful beside
the code they describe.

## Decision

- All durable docs live here: [AGENTS.md](../../AGENTS.md) (map and rules),
  [ARCHITECTURE.md](../../ARCHITECTURE.md), and `docs/`. The verify skills are in
  `.claude/skills/`.
- This repository is public, so machine-specific values (addresses, MAC, usernames,
  home paths, evidence paths) are written as placeholders. Raw session logs and
  archived project records are not copied; they stay in the companion repository's
  history.
- `devgit` is retired. Its checks that still matter became repository mechanisms:
  - backticked source paths in the docs must exist: `tests/test_doc_paths.py`;
  - no Claude attribution in commit messages: the standalone `tools/hooks/commit-msg`;
  - the rule suites (`test_import_boundaries`, `test_source_rules`, `test_fft_catalog`,
    `test_fft_settings_reference`) run in every tier.
- Session records keep the same templates and are created by copying them; drift is
  checked with `git status` and `git diff` against the baseline commit in `plan.md`.

## Consequences

- Agents without the companion checkout have the full context.
- Per-session baselines are recorded by hand, not by a tool.
- Older records cite `RGBMatrix_Agents` paths and `devgit` commands; those citations
  are historical.
