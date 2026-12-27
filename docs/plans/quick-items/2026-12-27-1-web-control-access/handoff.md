# Handoff: Web control access

## Outcome

The controller answers only requests addressed to its own names and addresses, which
stops a DNS-rebinding page from reading or changing anything; nothing changes for a
phone using the Pi's IP or name. Decisions D-025 to D-029 are in [plan.md](plan.md).

Criteria 1 to 8 are met in local tests ([log](log.md), T1 entries and review fixes):
421 for a foreign `Host` on every method and route with nothing run or written; 400 for a
missing, empty, or repeated `Host`; IP literals, `localhost`, hostname, `.local`, and
configured names allowed; `/healthz` on loopback; probe redirects to the connected
address; strict `access.allowed_hosts`; pairing, `000000`, `Origin` check, and admin token
unchanged; docs updated. Not shown: anything on the Pi or a real phone.

## Repository and operational state

One source commit on `main` after `3987411`, holding the code, tests, docs, and these
records; not pushed. The user's untracked `pics/` was left alone. Pi: not touched this
session; last recorded deploy `50c2f0b`.

## Risks and open questions

- The Pi check is pending (STATE.md, Known risks). A wrong hostname on the Pi would refuse
  `raspberrypi.local` with 421; IP access would still work.
- Resolved, not to be proposed again: the roadmap item "controller access · Private files
  and snapshots are open while pairing is off" was deleted. D-026 keeps private reads open
  to LAN members while `000000` stands; the rebinding route to them is closed.
- Dropped: a test for `main()`'s single call to `allowed_hosts_for_config`. No harness runs
  `main()`, and the Pi check covers it.
- Deferred: [Retire `000000`, then pair for private reads](../../../roadmap.md#quick-items) (low).

## Next step

Either run M5's Pi check now (approval needed) or continue with M6, Drop the root group in
matrix children, which also needs the Pi.

## Next-agent prompt

```text
quick-items · dropped-root-group
Development mode. Project quick-items, M6 Drop the root group in matrix children.
Read docs/plans/quick-items/STATE.md and 2026-12-27-1-web-control-access/handoff.md.
No hardware access unless approved this session; M6 needs the Pi to finish.
M5's Host-allowlist Pi check is still pending and can share M6's deploy.
```
