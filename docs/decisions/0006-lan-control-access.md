# 0006: Visualization control is open on the trusted LAN

Status: Accepted 2026-11-23; revised 2026-12-27 by quick-items M5 (web control access)
Source: web-control-refactor D-013, D-036; quick-items D-025 to D-029 (user decisions)

## Context

The device is a single-user display on a home network. Pairing by boot code on every
phone was friction for the people standing next to it.

## Decision

- The shipped config sets `access.require_pairing: false`: anyone on the LAN can
  control visualizations. Cross-site mutations are refused (`Origin` must match
  `Host`).
- Every request's `Host` must name this controller (quick-items D-026, D-027): any IP
  literal, `localhost`, the system hostname and `<hostname>.local`, or a name in
  `access.allowed_hosts`. Anything else gets 421 before any route runs, reads
  included; a missing, empty, or repeated `Host` gets 400 (D-029). The captive-portal
  probes are exempt and redirect to `/setup` at the address the phone connected to. This is what stops a
  DNS-rebinding page, which sends its own name as both `Host` and `Origin`.
- Private reads (Flight Tracker's home file, `GET /api/v1/runtime`) stay open to LAN
  members (D-026). While `000000` is accepted, anyone on the LAN can pair, so making
  them paired-only would protect nothing.
- When pairing is on, the fixed code `000000` is also accepted
  (`TEMPORARY_FALLBACK_PAIRING_CODE` in `web_service.py`). It is permanent by user
  decision despite its name, and the pages must not mention it.
- Network administration still requires the admin bearer token.
- HTTP only: never expose port 8080 beyond a trusted LAN. HTTPS is not now (D-028): a
  local address has no certificate a phone trusts without an installed profile or a
  real domain. It stays the pending plan
  [Phone location over HTTPS](../roadmap.md#phone-location-over-https), which owns
  those choices; the `Host` allowlist works unchanged under it.

## Consequences

- LAN membership is the effective control boundary, for control and for private reads.
- A website open in a LAN phone's browser can't reach the controller by DNS rebinding.
- A name the router hands out (such as `raspberrypi.lan`) must be added to
  `access.allowed_hosts`, and a hostname change needs a service restart.
- Pairing for private reads, and a pairing screen, are worth adding only once `000000`
  goes.

## Evidence

[known-issues.md](../known-issues.md#web-service-and-network-control-limits).
