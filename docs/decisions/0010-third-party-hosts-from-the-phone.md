# 0010: Third-party hosts are fetched by the phone, never the controller

Status: Accepted 2026-12-27
Source: flight-tracker D-016, D-017, D-022 (records at `c717233`)

## Context

Flight Tracker's page shows OpenStreetMap tiles and searches places through
Nominatim. The controller is a LAN service that must not depend on, or talk to, the
internet; every page ships a strict Content-Security-Policy.

## Decision

- The controller makes no internet request. A page that needs a third-party service
  has the phone fetch it.
- Only that program's page widens its CSP, by one named host per directive:
  `PROGRAM_PAGE_IMAGE_HOSTS` (`img-src`) and `PROGRAM_PAGE_CONNECT_HOSTS`
  (`connect-src`) in `matrix_controller/web_service.py`. A test keeps each host equal to
  the page module's own constant (`tests/test_web_pages.py`). Every other page keeps
  `PAGE_CONTENT_SECURITY_POLICY` as it is, and every page keeps
  `Referrer-Policy: no-referrer`.
- The request carries no credentials and only the controller's origin as Referer
  (`strict-origin-when-cross-origin`), follows the provider's usage policy (for
  Nominatim: only on an explicit search, one at a time, at least 1 s apart, cached), and
  the page shows the provider's attribution and, when the user types something that is
  sent, says where it goes.
- Optional views that load third-party content are off until the user switches them on.

## Consequences

- A free provider can change terms or block the app; each host is one constant plus
  its CSP entry (roadmap: configurable tile provider).
- What the user types into such a box leaves the LAN, from the phone.
- A new host for another page needs the same constant, CSP entry, and test.

## Evidence

`tests/test_web_pages.py`, `tests/test_web_service.py`, `tests/js/flight_tracker.test.mjs`;
real tiles and Nominatim answers seen in iPhone Safari on the Pi's page (2026-12-27,
[programs](../programs.md#flight-tracker-details)).
