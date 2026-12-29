# Always-on network watcher: state

Updated: 2026-12-28. Baseline: `40bf860`, `main`. Committed as `8c6e196` and
running on the Pi, kept there by the user's decision.

The controller scans every 60 s from one thread, whatever is on the panel. The phone page
is `/network-watcher`; the panel display is opt-in. Network Watcher and Cellular Automata
only read the published snapshot. Decisions: [plan](2026-12-28-1-implementation/plan.md).
What was checked and what is left: [handoff](2026-12-28-1-implementation/handoff.md).

Next: show and stop the panel display on the Pi. The effect of scans on FFT
frame timing and audio is unmeasured and needs its own approved measurement plan.

Join alert (D-010): built and tested locally; its takeover has not been seen on the panel yet.
