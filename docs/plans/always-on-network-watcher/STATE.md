# Always-on network watcher: state

Updated: 2026-12-28. Baseline: `40bf860`, `main`. Built and tested locally; not
committed, not deployed.

The controller scans every 60 s from one thread, whatever is on the panel. The phone page
is `/network-watcher`; the panel display is opt-in. Network Watcher and Cellular Automata
only read the published snapshot. Decisions: [plan](2026-12-28-1-implementation/plan.md).
What was checked and what is left: [handoff](2026-12-28-1-implementation/handoff.md).

Next: the user's commit decision, then an approved Pi check. The effect of scans on FFT
frame timing and audio is unmeasured and needs its own approved measurement plan.
