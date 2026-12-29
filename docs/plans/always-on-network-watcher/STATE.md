# Always-on network watcher: state

Updated: 2026-12-29. Baseline: `40bf860`, `main`. The watcher is `8c6e196`; the join alert
is `43fe7e6` with its fix `ce1fbc0`. The Pi runs `ce1fbc0` with the alert on, by the user's
decision.

The controller scans every 60 s from one thread, whatever is on the panel. The phone page
is `/network-watcher`; the panel display is opt-in. Network Watcher and Cellular Automata
only read the published snapshot. Decisions: [plan](2026-12-28-1-implementation/plan.md).
What was checked and what is left: [handoff](2026-12-28-1-implementation/handoff.md).

Join alert (D-010): rehearsed on the Pi with a test card. Telemetry showed the card for about
15 s, then Music FFT back with all 4 layers. No real device has triggered it yet, and nobody
has reported how the card looks. Don't run `43fe7e6` with the alert on: it loses FFT's layers.

Next: let a real device join and watch the panel. The effect of scans on FFT frame timing and
audio is unmeasured and needs its own approved measurement plan.
