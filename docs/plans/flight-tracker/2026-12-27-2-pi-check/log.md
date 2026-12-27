# Log: Pi check, docs, closeout

<!-- Append short entries as work happens: what changed (files and why), exact test
commands with results, measurements, failed approaches that matter. Raw output
goes in artifacts/ with a link here. Don't restate plan.md. -->

## Parking lot

<!-- Out-of-scope discoveries, one line each. Triaged with the user at closeout. -->
- Offline on the setup AP (LAN lost, not internet): deferred at scope triage (user, 2026-12-27).
- Font lookup depends on HOME surviving sudo: `flight_tracker/panel.py`, `network_watcher/panel.py`,
  and `system_info.py` find `~/rpi-rgb-led-matrix/fonts` via `Path.home()`, so a direct run with plain
  `sudo` (no `-E`) fails to load fonts. Managed launches and the launcher use `-E`. Low.
- Home by city name (user request mid-check): the user chose an online lookup from the phone
  (OSM Nominatim) over a bundled city list or pasted coordinates. A new milestone after M4,
  with its own intake: the typed text goes to a third party, Nominatim forbids
  search-as-you-type (1 request/s, attribution), the page CSP needs `connect-src` for the
  host, and the page's referrer policy must satisfy its usage policy.
- Home from the phone's location (user request mid-check): impossible while the controller
  is plain HTTP (browsers expose geolocation only on secure origins; ADR-0006). Roadmap,
  tied to serving the controller over HTTPS.

## Entries

- Bootstrap: `python3 tools/pi/pi_cycle.py status` — exit 0: web service active, `/healthz`
  ok, detached at `7b194d4`, clean tree, 55.5 °C, throttled `0x0`, packages match pins,
  `system_info` 0 processes (Music FFT running, per the user).
- Read-only SSH probe: `/usr/sbin/nft` present, no `iptables`; `daemon` is uid 1; Debian 12
  (bookworm), kernel 6.12.25+rpt-rpi-v8. Informed D-019.
- Intake: T0 + rule suites; T3 check approved; previous program Music FFT; commit at the
  gate. D-019 (nftables rule), D-020 (direct run at Heathrow). Scope confirmed with the
  setup-AP case deferred; go given.

- `python3 tools/pi/pi_cycle.py deploy 86d6a8e` — exit 0: previous `7b194d4`, current
  `86d6a8e`, healthz ok. `status` after — exit 0: active, healthz ok, `86d6a8e` detached,
  clean tree, 54.5 °C, throttled `0x0`, packages match pins, boot display up.
- Managed child argv (read from the running `system_info` child): `sudo -n -E
  ~/rpi-rgb-led-matrix/bindings/python/samples/fftdemo/.venv/bin/python3 <script>` plus
  `--led-rows 64 --led-cols 64 --led-chain 1 --led-parallel 1 --led-pwm-bits 11
  --led-brightness 100 --led-gpio-mapping adafruit-hat-pwm --led-slowdown-gpio 2
  --led-scan-mode 1 --led-pwm-lsb-nanoseconds 130 --led-rgb-sequence RGB
  --led-pixel-mapper '' --led-row-addr-type 0 --led-multiplexing 0 --led-panel-type ''`.
- Direct run attempt 1 (D-020): service stopped (exit 0, inactive); `sudo -n timeout
  --preserve-status -k 10 -s TERM 60 <venv python> main.py <matrix flags> --lat 51.47
  --lon -0.45` — exit 1 after 1 s: `Couldn't load font
  ~/rgb_Matrix/rpi-rgb-led-matrix/fonts/4x6.bdf`. Cause: the command, not the program.
  Plain `sudo` resets HOME to `/root`, so `load_fonts`' second candidate
  (`Path.home()/rpi-rgb-led-matrix/fonts`) misses and it falls back to the first; the
  supervisor and `launch_rgbmatrix.py` both use `sudo -E`. Service restarted (exit 0,
  active). Log kept as `/run/ft-check/direct-attempt1.log`.
- Direct run attempt 2: the same with `sudo -n -E` — exit 0 after 60 s (SIGTERM from
  `timeout`, relayed through sudo; `--preserve-status` gives the program's own 0). Log:
  `Flight tracker: within 15 km, 5 flights at most, 5 s each`, `Flight tracker: stopped`,
  no traceback. No Flight Tracker process afterwards (`ps`; a `pgrep -f` "still running"
  line matched the SSH shell's own command line). Service started (exit 0, active), boot
  display back. Panel: pending the user's report.
- Direct run, panel (user): cards appeared and were readable; the panel went blank at
  60 s. Criterion 2 met.
- Step 3 not started: the user couldn't enter the home by hand and asked for city search
  and automatic phone location first. M4 paused after step 2 (user, 2026-12-27).
- Pause cleanup: the two run logs copied to
  `~/rgb-matrix-evidence/20261227T193340Z-86d6a8e-flight-tracker-direct/` on the Pi;
  `/run/ft-check` removed. `status`: active, healthz ok, `86d6a8e` detached, clean tree,
  throttled `0x0`, `system_info` 0 processes. No nftables rule was ever added. Pi stays
  on `86d6a8e` while M4 is paused (rollback point `7b194d4`).
