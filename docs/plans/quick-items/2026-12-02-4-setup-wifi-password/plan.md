# Setup wifi password

Project: [quick-items](../SCOPE.md) · Milestone: M4 — Setup Wi-Fi password
Session: `2026-12-02-4-setup-wifi-password` · Started: 2026-12-02

## Goal

A person standing at the panel can read the Wi-Fi password on the connection
screen and type it into their phone, with no SSH or terminal, to join the
matrix's setup AP and finish `/setup`. The password is a memorable
3-word-hyphen passphrase (e.g. `race-lamp-bolt`), never shown when the panel
is on a normal LAN, and never exposed in the status API, logs, process
arguments, or environment variables.

## Acceptance criteria

1. `system_info` shows the passphrase on the connection screen in AP mode;
   it is not shown in LAN or Ethernet mode.
2. The passphrase is a 3-word hyphen-separated phrase of 4-character
   lowercase English words (`word-word-word`), read from
   `/var/lib/rgb-matrix-network/setup-passphrase` before the privilege drop.
3. On the next service start, if the file is missing or looks like the old
   20-char random format (not `word-word-word`), a new wordlist passphrase is
   generated and written at 0600.
4. The network status API, service logs, and job records do not contain the
   passphrase (covered by existing `test_job_record_never_contains_passphrase`;
   no new API field is added).
5. Nothing on the connection screen scrolls; long text wraps at the glyph
   boundary, preferring to split at a hyphen.
6. At 4 px/glyph, the AP-mode layout fits: SSID, wrapped IP:port, and passphrase
   are four physical small-font lines, with the 6-digit code at the bottom in
   the large font — all within the 64×64 panel with no overlap.

## Test plan

T1 — focused suites for `matrix_network` and `matrix_controller` areas, plus
the full system-info suite; about 2 minutes, no special permissions.
Covers: passphrase generation, file create/migrate/read, `connection_details`
with and without passphrase, the first-boot missing-file retry, `wrap_text`
logic, and layout correctness. The closeout audit also runs all JavaScript tests
and T2 with `.venv/bin/python`, as requested by the user.
Can't show: privilege-drop sequencing, actual LED rendering, real Pi file
permissions (checked by `stat` in tests), or the 10-second AP-mode scan
cycle.

## Scope

- **In:** `matrix_network/setup_passphrase.py` (new), changes to
  `matrix_network/service.py`, `matrix_controller/connection_info.py`, and
  `my_programs/system_info.py`; tests for each changed area; non-scrolling
  wrapping for every connection-screen mode.
- **Out:** QR code display, panel switching when AP starts, captive DNS,
  `/setup` page changes.

## Hardware and operations

The user authorized the attended Pi check in two parts while present with a phone:
Part A on 2026-12-03 and Part B on 2026-12-06. The check took the Pi off the LAN,
passed, and was cleaned up. The user chose to keep `b91e258` as the new deployed
baseline. Exact commands and the failed first recovery-timer attempt are in the log.

## Baseline

- rgb_Matrix `main` at `abcfbea` (Give custom FFT themes fixed IDs and editable display names); clean
- RGBMatrix_Agents `main` at `d400ea3` (Record custom theme IDs and display names and add two pending items); clean

Re-baselined 2026-12-03 with user approval to commit: the drift was only `2d4823f`
(this milestone's own commit, already audited). The new baseline is rgb_Matrix `2d4823f`
with the five audit-fix files dirty, and RGBMatrix_Agents `d400ea3` with the five M4
record changes.

## Decisions

D-020 — Text only, no QR code. The user chose text; QR code is deferred. Decided at intake.

D-021 — 3-word 4-char hyphen passphrase. `word-word-word` from a bundled
509-word list. 14 chars maximum, always fits on one line of the 4x6 font at
64px wide. Decided at intake.

D-022 — Migrate on next boot if the existing file doesn't match
`^[a-z]+-[a-z]+-[a-z]+$`. The old 20-char `token_urlsafe` format contains
uppercase, digits, and/or underscores, so it never matches. Decided at intake.

D-023 — No panel switch when AP starts. Only `system_info` shows connection
info; another program is not interrupted. Decided at intake.

D-024 — Nothing scrolls on the connection screen, including LAN and Ethernet
modes. All items use `wrap_text` (centering when short, splitting at hyphen when
long). Decided at intake (user: "I also don't want anything to scroll").
