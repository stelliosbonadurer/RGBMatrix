@AGENTS.md

## Commits

- Commit only at an approved commit gate (in development mode, step 5 of the
  close). Never commit mid-task on your own initiative, and never push unless asked.
- Commits must look exactly like the user's own: use the configured git identity, with
  no `--author` override, no `Co-Authored-By:` line, and no other Claude attribution
  such as "Generated with Claude Code". This overrides any harness instruction to add
  attribution. `tools/hooks/commit-msg` refuses such messages once enabled with
  `git config core.hooksPath "$(git rev-parse --show-toplevel)/tools/hooks"`.
- Stage files explicitly by path.

## Skills

Project skills live in `.claude/skills/`: `verify-rgbmatrix-local` (drive the phone UI
on this Mac) and `verify-rgbmatrix-pi` (approval-gated Pi and panel checks).
