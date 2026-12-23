# Cellular automata: longer explanations

Mapped and driven end to end by `journeys/ca-about.mjs` (cellular-automata
follow-up, 2026-12-18, D-056). Read-only: nothing is saved or launched.

## Sub-features

- `ca-about-how`: the "Automaton" field has a folded "How it works" that opens to
  the chosen automaton's explanation (`ca_about.js` `AUTOMATON_ABOUT`) and follows
  the picker while staying open.
- `ca-about-more`: every shown setting (not the matrix ones) has a folded "More";
  Start, Density, Palette, and Age mode change with the automaton.

## How to get to it (user POV)

- `/programs/cellular_automata`: under each field's help line, `details.field-more`
  with summary "How it works" (Automaton) or "More".

## Gotchas

- Every fold starts closed; a rules rerun redraws a fold's text only when it
  changes, so an open fold stays open.
- The restart line in Live controls ("restarted N times, seed S") needs a run that
  loops, which the Mac can't produce; it is covered by node tests only.
