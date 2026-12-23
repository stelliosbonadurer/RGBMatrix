# 0006: Visualization control is open on the trusted LAN

Status: Accepted 2026-11-23; to be revisited by quick-items M5 (web control access)
Source: web-control-refactor D-013, D-036 (user decisions)

## Context

The device is a single-user display on a home network. Pairing by boot code on every
phone was friction for the people standing next to it.

## Decision

- The shipped config sets `access.require_pairing: false`: anyone on the LAN can
  control visualizations. Only cross-site requests are refused (`Origin` must match
  `Host`).
- When pairing is on, the fixed code `000000` is also accepted
  (`TEMPORARY_FALLBACK_PAIRING_CODE` in `web_service.py`). It is permanent by user
  decision despite its name, and the pages must not mention it.
- Network administration still requires the admin bearer token.
- HTTP only: never expose port 8080 beyond a trusted LAN.

## Consequences

- LAN membership is the effective control boundary.
- A DNS-rebinding page passes the `Origin`/`Host` check, because `Host` isn't
  allowlisted. The fix (a `Host` allowlist, a recorded transport-security decision) is
  quick-items M5.

## Evidence

[known-issues.md](../known-issues.md#web-service-and-network-control-limits).
