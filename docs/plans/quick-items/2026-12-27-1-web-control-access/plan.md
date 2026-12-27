# Web control access

Project: [quick-items](../SCOPE.md) · Milestone: M5 Web control access
Session: `2026-12-27-1-web-control-access` · Started: 2026-12-27

## Goal

Stop a website open in a phone's browser from reaching the controller by DNS
rebinding, without changing anything for a person using the Pi by its address or
name. Record the access model and the transport decision.

## Acceptance criteria

1. A request whose `Host` is not on the allowlist gets 421 with a JSON error naming
   `access.allowed_hosts`, for every method (GET, POST, PUT, PATCH, DELETE) and every
   route: pages, static assets, the API, the private Flight Tracker file, `/setup`.
   Nothing runs, changes, or is read.
2. A request with no `Host` gets 400.
3. Allowed, with any port, any case, and a trailing dot: any IPv4 literal, any
   bracketed IPv6 literal, `localhost`, the system hostname, `<hostname>.local`, and
   each name in `access.allowed_hosts`.
4. `GET /healthz` at `127.0.0.1` still answers 200.
5. The captive-portal probes (`/generate_204`, `/hotspot-detect.html`,
   `/connecttest.txt`, `/ncsi.txt`) answer 302 whatever their `Host`, to an absolute
   `http://<the local address the client connected to>:<port>/setup`.
6. `access.allowed_hosts` is optional; the tracked config and the code default have no
   extra names. A non-list, a non-string, an empty name, a port, a wildcard, a
   character outside letters, digits, `-` and `.`, a name over 253 characters, or more
   than 16 names is refused at config load with a clear message.
7. Pairing, `000000`, the `Origin` check, and the admin token behave as before.
8. ADR-0006, `known-issues.md`, `docs/operations/web-service.md`, and `ARCHITECTURE.md`
   describe the allowlist, why private reads stay open on the LAN (D-026), and the
   transport decision (D-028); the 2026-12-27 controller-access roadmap item is closed.

## Test plan

T1: `test_web_service`, `test_controller_config`, `test_pairing`, `test_web_pages`,
plus the rule suites (`test_import_boundaries`, `test_source_rules`,
`test_fft_catalog`, `test_fft_settings_reference`, `test_doc_paths`), compile check and
`git diff --check`. About 1 to 2 minutes; needs loopback sockets and Node 22+. Covers
criteria 1 to 7 with real HTTP requests to a loopback server (raw sockets for a
foreign or missing `Host`) and config parsing. Can't show that a real phone gets
through by the Pi's LAN IP, `raspberrypi.local`, and the setup AP, or that the Pi's
`socket.gethostname()` is `raspberrypi`; that needs a Pi check, not authorized now.
No page changes, so no `verify-rgbmatrix-local` run.

## Scope

- **In:** the `Host` check in the handler's `parse_request`; the absolute probe
  redirect; `access.allowed_hosts` in `controller_config.py`; hostname names in
  `main()`; tests; the docs in criterion 8; the roadmap item's closure; STATE.md
  rewrite at close (also fixing the stale 12-22 handoff pointer and the missing Master
  Theorem removal).
- **Out:** pairing UI, removing `000000`, HTTPS, page changes,
  `tools/browser_demo/` (it calls `do_*` directly, skips `parse_request`, and keeps
  working unchanged).
- **Deferred** (to docs/roadmap.md at closeout): remove `000000`, add a pairing
  screen, and make private reads paired-only (quick item, low).

## Hardware and operations

None authorized.

## Baseline

`3987411` on `main`. `git status --short`:

```text
?? pics/
```

`pics/` is the user's untracked work and stays out of this session.

## Decisions

Setup answers (user, 2026-12-27): milestone M5; test tier T1; no hardware this session
for now (a Pi check, if wanted, is approved separately); commit at the end.

- D-025 — `000000` stays accepted. The user: "Leave 0s as override for now." D-013
  (web-control-refactor) and ADR-0006's fallback code are unchanged by M5.
- D-026 — Access model: open on the LAN with a `Host` allowlist on every request
  (user chose option 1). Pairing stays off (`require_pairing: false`, D-036). Every
  route, GETs included, refuses a `Host` not on the list, so a DNS-rebinding page can
  neither control the panel nor read private data. The captive-portal probes are exempt
  and redirect to an absolute setup URL. Private reads (Flight Tracker's home file,
  `/api/v1/runtime`) stay open to LAN members, because while `000000` is accepted
  (D-025) LAN membership is the boundary; the 2026-12-27 controller-access roadmap item
  closes with that reason. Rejected: pairing for private reads plus a pairing screen
  (no protection while `000000` works; revisit when it goes).
- D-027 — Allowlist contents (user chose option 1): any IPv4 or bracketed IPv6
  literal, `localhost`, the system hostname and `<hostname>.local` (read once at
  startup with `socket.gethostname()`), plus an optional `access.allowed_hosts` list
  in the controller config, empty by default. The port in `Host` is ignored, names
  compare case-insensitively with a trailing dot removed, and a request with no `Host`
  gets 400. Rejected: no config key (router names such as `raspberrypi.lan` would be
  refused); only the Pi's current interface addresses (fragile under DHCP and the
  setup AP, and no safer, since rebinding can't use an IP literal).
- D-028 — Secure transport: not now (user). M5 stays plain HTTP. HTTPS remains its own
  pending plan, [Phone location over HTTPS](../../../roadmap.md#phone-location-over-https)
  (flight-tracker D-021), which owns the certificate-trust and renewal choices. Reason
  recorded in ADR-0006: no certificate a phone trusts exists for a local address
  without a profile or a real domain. The allowlist works unchanged under HTTPS.
- D-029 — A refused `Host` gets 421 Misdirected Request (the server isn't
  configured for that name), not 403. A missing `Host` gets 400. The check lives in
  `parse_request`, so it runs before every `do_*` method. Proposed at scope triage;
  the user kept the plan as triaged.
