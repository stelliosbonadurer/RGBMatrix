# Handoff: Pi check, docs, closeout

## Outcome

Paused after step 2 of the [hardware plan](plan.md#hardware-and-operations) (user,
2026-12-27), for M3b Find home ([D-021](plan.md#decisions)); see the [log](log.md).

- 1 Deploy: met (`86d6a8e`, previous `7b194d4`, healthy).
- 2 Direct run: met (cards readable, blank at 60 s, exit 0). The first attempt failed only
  because plain `sudo` resets HOME and the font lookup needs it (parked).
- 3–7: not started. 8 Records: the M4 docs and the skill recipe wait for the resumed check.

## Repository and operational state

The records are committed with M3b. The Pi is on `86d6a8e`, healthy, no rule or `/run`
output left; the run logs are in
`~/rgb-matrix-evidence/20261227T193340Z-86d6a8e-flight-tracker-direct/` on the Pi (keep
until M4 closes). The service was not returned to Music FFT by this session.

## Risks and open questions

Parked here, triaged at M4's closeout: offline on the setup AP; the font lookup's HOME
dependency under sudo.

## Next step

Resume M4 from step 3 on the M3b commit; the next-agent prompt is in
[the M3b handoff](../2026-12-27-3-find-home/handoff.md#next-agent-prompt).
