# Handoff: Setup wifi password

## Outcome

M4 is complete at `b91e258`. The local candidate, audit fixes, focused validation, and
the attended Pi check all passed. The user chose to keep it as the new deployed baseline.
See the [plan](plan.md) and `log.md` (in the RGBMatrix_Agents history).

1. **Met:** in setup-AP mode, `system_info` showed the three-word password clearly; in
   LAN mode it showed no password. The user confirmed no scrolling or overlap.
2. **Met:** the protected value is three four-letter lowercase words and is read before
   the native matrix privilege drop.
3. **Met:** the network-service restart migrated the legacy file atomically at 0600 and
   updated the NetworkManager AP profile to the same value.
4. **Met:** password-safe comparisons found zero occurrences in both status APIs, service
   journals, temporary status logs, process arguments, and process environments, before
   and after cleanup.
5. **Met:** LAN and setup-AP text remained stationary and readable on the physical panel.
6. **Met:** the AP layout fit on 64×64; the phone joined with the displayed password and
   `/setup` provisioned the home network successfully.

Focused validation passed 38/38 on the bytes in `b91e258`; direct JavaScript passed
198/198. T2 ran 960 tests before the final focused fixes with only the documented
`test_fft_audio_source` import-order error and 2 skips. M11 will run T2 on the final tree.

## Repository and operational state

- Source: clean `main` at `b91e258`, ahead of `origin/main` by 5; not pushed.
- Companion: M4 closeout records and the network operations guide are modified and await
  the user's separate commit decision. Nothing has been pushed.
- Pi: clean detached `b91e258`, web service and `/healthz` healthy, no throttle flags. The
  user kept this as the new baseline. The prior rollback point was `741a367`.
- Network: LAN on the home Wi-Fi through a newly promoted `rgb-matrix-wifi-*` profile;
  setup AP inactive; file and AP profile agree. The user launched FFT afterward (USB mic,
  analysis window 512), and that user-selected program was left running.
- Cleanup: all transient timers, logger services, and `/run` logs were removed. No backup
  or recovery archive was created.

## Risks and open questions

- The current Pi has no physical recovery button wired. A power cycle reconnects a known
  network; it does not request the setup AP. The check used the protected root-only local
  recovery operation with an attended, tested reconnect path.
- The first UUID-based test timer failed after its 15-minute delay. The retry used a
  name-based reconnect command that was tested successfully before the passing AP run.
- The temporary logger did not sample the short AP interval. The user's physical
  confirmation, the LAN-path timeout, and NetworkManager's promoted setup profile provide
  the acceptance evidence.

## Next step

Stop here. M5 (Web control access) needs its own development-mode intake and user choices;
do not start it from this session.

## Next-agent prompt

```text
quick-items · web-control-access
Development mode. Resume project quick-items, milestone 5 (Web control access).
Read plans/current/quick-items/STATE.md and the M4 handoff. M4 is complete and the Pi
baseline is b91e258. Run the M5 intake and wait for scope/test/hardware/commit answers;
do not access hardware or deploy without fresh authorization.
```
