# Roadmap and deferred work

Issues and ideas that are outside the active project. **Nothing here is approved
work, and this is not a queue.** The active projects are
[quick-items](plans/quick-items/SCOPE.md) and
[flight-tracker](plans/flight-tracker/SCOPE.md); their milestones are the approved work.

## Lifecycle

- **Defer** (with the user's agreement): add a dated entry under
  [Quick items](#quick-items) (one heading and up to three lines), or a section
  below when it needs evidence or a design discussion. Link it from the session
  `handoff.md` and the project's `SCOPE.md` deferred list.
- **Promote** (user approval): start a project in [`plans/`](plans/README.md), or add
  it to the active project through its scope change log, then delete the entry here.
- **Resolve or drop:** delete the entry. A dropped item gets a one-line reason in the
  closing session's `handoff.md` so it isn't proposed again; git history keeps the text.

Quick-item format, newest first:
`### YYYY-MM-DD · <scope> · <high|medium|low> · <title>`, then what was seen
(file:line or evidence), the smallest next step, and where it came from.

## FFT performance

Kept by the user (2026-12-02). Profile a multi-layer setup on the Pi first to see
which item dominates.

- **Cheaper bar mappings.** Each layer with its own range, scale, floor, weights, or
  aggregation adds a 64-bar Python loop per audio block (`_project_into` in
  `core/audio.py`). Two mappings missed the ~9.9 ms refresh on about 35% of frames,
  against about 8% for one shared mapping. Candidates: `reduceat` or contiguous bin
  views, keying mappings by range only, releasing the unused launch mapping.
- **Frame pacing.** Every frame ends in a fixed 5 ms sleep, and `SwapOnVSync` holds
  the GIL, so about half the swaps repeat content. Candidates: a shorter or adaptive
  sleep with a `nogil` swap. Same GIL contention as the mapping loop; plan them
  together.
- **`music-automata` drawing cost** (medium). Bars alone 117.6 swap FPS, automata
  alone 93.9, both 64.8 with the bars' result-age p95 at 27.6 ms (gate 23.2 ms). The
  layer draws one Python `SetPixel` per lit pixel (`core/music_automata.py`).
  Candidates: one bulk write of the lit pixels, or a reusable image. Profile first.
- **`pillow-bulk` accepts only `ocean`.** Worth extending only if bulk output still
  matters after the items above and the deprecation below.

Evidence: [pi-check-results.md](benchmarks/pi-check-results.md).

## Deprecate pillow-bulk

Medium. The user said on 2026-12-02 that `pillow-bulk` will be deprecated
([ADR-0004](decisions/0004-direct-backend-default.md)); how wasn't decided. It is named
in `core/layer_plan.py`, `core/runtime_graph.py`, `core/output.py`, `main.py`, the
generated `fft_catalog.json`, `tools/fft_layers.py`, `tools/pi/`, docs, and many tests,
and saved scenes can name it. Next: decide between hiding the choice and removing it,
and what saved records and Pi checks that name it should do. Removal leaves the
output lock (web-control-refactor D-061) and quick-items D-008 with nothing to do.

## Several FFT transforms

Kept by the user; do it after FFT performance. With one capture owner feeding several
transforms, each layer could pick its own window or update rate (a long window for
bass detail, a short one for treble). Never open a second `InputStream` for the same
device ([ADR-0003](decisions/0003-one-capture-one-transform.md)). Part of a later,
larger expansion of analyzers.

## 64 custom themes and the snapshot size

Low (64 themes), medium (message size). A running FFT's snapshot must fit one 64 KiB
control frame and carries every custom theme's stops twice (`badge` and
`copy_source`, `themes/registry.py`). Estimated at `df00618`: 32 themes of 8 colors
with two 4-color overflow lists is 54,617 bytes; 64 themes of 5 colors is 69,785 bytes
(too big). A themes file near its 48 KiB limit can exceed the frame at 32 themes; from
reading the code, the send then fails outside its error handling and closes the
control connection (not reproduced). Next: reproduce with a local child, then send
the stops once before raising the limit.

## Phone location over HTTPS

Pending plan, chosen by the user (flight-tracker D-021, 2026-12-27). Flight Tracker's
Home location would gain "Use my location", but browsers expose geolocation only on a
secure origin and the controller is plain HTTP on the LAN
([ADR-0006](decisions/0006-lan-control-access.md)). The user chose serving the
controller over HTTPS, over an iPhone Shortcut that saves the position through the home
file's API (no code, the agent's recommendation) and an HTTPS helper page that hands
the position back (an outside host).

- Needs a certificate the phone trusts: a self-signed or local CA installed as a
  profile on the phone, or a real domain with a DNS challenge. Decide which, and how it
  renews, before anything else.
- Touches every page and the service's listener, the cross-site check and pairing
  design (ADR-0006), the systemd unit, the `/setup` page used on the setup AP, `pi_cycle`'s
  `/healthz`, and the local verify skill. Plain HTTP may need to stay for the setup AP.
- Then the button is small: `navigator.geolocation.getCurrentPosition` filling the two
  boxes, as the place search does. It would be its own project, with an ADR.

## Flight Tracker extras

Ideas from flight-tracker's optional M5, not started when the project closed
(flight-tracker D-003, D-024, 2026-12-27). Each would be approved on its own.

- **Follow a flight** by callsign or registration (adsb.lol `/v2/callsign`, `/v2/reg`),
  shown wherever it is in the world, not only near home.
- **Sleep schedule:** dim or blank the panel between two times.
- **Radar view on the panel:** a square map of the aircraft around home as an
  alternative screen (the phone page already has one, `static/js/programs/flight_tracker.js`).

## Quick items

### 2026-12-27 · flight tracker · low · Offline screen not yet seen on the Pi
The offline screen (data over 60 s old) is tested on the Mac only: M4 skipped its Pi step by the user's decision, and the setup-AP case (LAN lost) was never planned. Next: the temporary nftables rule from flight-tracker D-019 (reject non-loopback output from uid 1, a `systemd-run` safety timer), about 90 s. From flight-tracker M4 (2026-12-27-4).

### 2026-12-27 · programs · low · Font lookup needs HOME to survive sudo
The font lookups in `my_programs/flight_tracker/panel.py`, `my_programs/network_watcher/panel.py`, and `my_programs/system_info.py` look for `~/rpi-rgb-led-matrix/fonts` with `Path.home()`; plain `sudo` resets HOME to `/root`, so a direct run without `-E` fails to load fonts. Managed launches and the launcher use `sudo -E`. Next: resolve the fonts from the binding's path or the checkout instead of HOME. From flight-tracker M4 (2026-12-27-2).

### 2026-12-27 · controller pages · low · Decimal comma is refused in number boxes
In comma locales the iPhone's decimal keypad types `51,5`, which `parseValue` in `static/js/model.js` refuses (`Number`), on every float box. Next: accept a single comma as the decimal separator in `parseValue`, with a test. From flight-tracker M3b (2026-12-27-3).

### 2026-12-27 · fft page · low · Floor-point Offset boxes have no minus key on iPhone
The floor-point Offset (dB) boxes (`entry()` in `static/js/fft_editor.js`, `offset_db` minimum −100) hardcode `inputMode: 'decimal'`, so an iPhone can't type a value below 0. Next: use `numberInputMode` from `static/js/model.js` there. From flight-tracker M3b review (2026-12-27-3).

### 2026-12-27 · controller access · medium · Private files and snapshots are open while pairing is off
With `access.require_pairing` false (the tracked `config/matrix-controller.json`, D-036), `_is_control_authorized` in `matrix_controller/web_service.py` passes every request, so any LAN client can read Flight Tracker's private home file and `GET /api/v1/runtime`, whose `circle` and `home_km` give home exactly. Next: settle it with the security update D-036 defers (pair the phone, or keep private reads paired-only even with open control). From flight-tracker M3 review (2026-12-27-1).

### 2026-12-27 · flight tracker page · low · Half-filled home is refused only at Launch
Filling one of Latitude and Longitude passes the page; the Pi's `home.py` refuses it with a 400 at Launch, which the page shows. Next: an `applyRules` check in `static/js/programs/flight_tracker.js` naming the empty field. From flight-tracker M3 review (2026-12-27-1).

### 2026-12-27 · flight tracker page · low · Configurable map tile provider
The street map's tile URL is one constant (`TILE_TEMPLATE` in `static/js/programs/flight_tracker.js`, matched by `PROGRAM_PAGE_IMAGE_HOSTS`); OSM's tile policy recommends not hard-coding it. Next: only if OSM blocks the page or another style is wanted, make host and template one controller setting. From flight-tracker M3 (2026-12-27-1).

### 2026-12-27 · tools · low · Flight Tracker in the local verify map
`.claude/skills/verify-rgbmatrix-local/features/` has no Flight Tracker entry; M3's journey (Home save through Launch with `/api/v1/run` stubbed, live data and OSM tiles answered in the browser) was one-off. Next: add a feature file and a maintained journey from the approach in the M3 log. From flight-tracker M3 (2026-12-27-1).

### 2026-12-27 · network watcher · low · Cleanup signal gaps
`my_programs/network_watcher/main.py` installs its SIGTERM handler before `try`, so a SIGTERM in that instant exits without clearing the panel, and it sets SIGINT to ignored during cleanup without restoring it. Next: install the handler inside `try` and restore both handlers, as `my_programs/flight_tracker/main.py` does. From flight-tracker M2 (2026-12-26-2).

### 2026-12-26 · flight tracker · medium · Wrong routes from adsbdb
adsbdb's route data is fixed per callsign, and 2 of 8 routes in the M1 live probes were wrong (a flight landing at the probed airport listed between two others; `routes.py`). Next: after M2, see how often it shows; a plausibility check (does the position, and the climb or descent near home, fit the origin or destination?) could hide or flag it. From flight-tracker M1 (2026-12-26-1).

### 2026-12-22 · fft runtime, pi tools · medium · Telemetry follows only the bars result
Telemetry's frame sequence and result age, and the live content FPS, come from the bars analyzer's lease (`main.py`, `core/audio.py` `last_acquired_analysis_*`). With only a `music-automata` layer the age is time since boot and unique FPS ~0, so `pi_cycle check` fails `result_age_p95`. Next: take sequence and age from the result each frame reads, or skip the gate when no bars layer draws. From music-automata Pi check.

### 2026-12-22 · fft page · low · Page doesn't check an automata min above its max
`crossFieldErrors` (`fft.js`) checks only the bars Hz range; a `music-automata` speed, life, or burst min above its max shows only when the runtime refuses it at send. Next: a per-descriptor cross-field rule (e.g. a `not_above` hint on `*_min` fields).

### 2026-12-22 · fft page · low · Color-picker field type
`music-automata` colors are a named list (D-017). A `color` descriptor type with the browser picker would allow any color; touches `ui.js` `createField`, `fft.js`, saved layers and scenes. Only if named colors prove too limiting.

### 2026-12-22 · tests · low · Audio-source test fails only in the full FFT run
`test_fft_audio_source...test_portaudio_host_failure_is_a_public_bounded_error` errors under `discover -p 'test_fft_*.py'` and passes alone: test-order dependence, likely a shared `sounddevice` stub. Next: find which earlier suite leaves the stub in place ([known issues](known-issues.md#entry-point-and-test-traps)).

### 2026-12-18 · branding · low · Rebrand to Evolvi RGB beyond the visible name
The visible rebrand is done. Still `rgb-matrix`: env vars, `launch_rgbmatrix.py`, session header and cookie, phone storage keys (need a migration), systemd units, `/var/lib` and `/run` paths, the Bluetooth loopback label, the Pi checkout, the repository, and skills. Next: decide which layers to rename; Pi layers need their own plan.

### 2026-12-18 · cellular-automata pi · medium · Speed measurement never ran
Gate: p95 ≤ 33.3 ms and ≥ 29.5 generations/s per automaton at speed 30, plus the restart watch. Use `main.py --timing-out` and `legacy_baseline.py` ([development.md](development.md#useful-commands)). Next: approve a measurement plan and run it on the current base.

### 2026-12-16 · cellular-automata · low · Program ideas
Each is a small, independent idea from the cellular-automata project: elementary rules default to a one-cell start; several ant moves per generation (`RL`'s highway takes 5.5 min at 30/s); turmites with internal states; Live panel disabled while a launch is pending and kept on one failed status read; ×10 step buttons (a `count` on step actions); keyboard shortcuts for the transport; change speed while running (`set_speed` action); friendlier pattern names; a live board on the phone while playing (measure the cost first); cycle detection or a generation limit; history beyond 1,000 generations (keyframes plus replay).

### 2026-12-16 · controller runtime · low · A partial runtime environment crashes a direct run
`RuntimeControlClient.from_environment()` raises when only some `RGB_MATRIX_RUNTIME_*`/`RGB_MATRIX_RUN_ID` variables are set; cellular automata and FFT call it before their try blocks. Only a hand-set environment hits it. Next: catch it and run without live control, with a printed note.

### 2026-12-16 · pi tools · low · `pi_cycle` run for programs other than FFT
`check` covers only FFT, so other programs' Pi checks stop the service, run in the foreground, and restart it by hand. Next: `run <sha> --program <id> --duration N` doing that sequence with output under `/run`.

### 2026-12-16 · tests · low · Widen the source rules
`tests/test_source_rules.py` misses `asyncio.start_server`, `socketserver.UDPServer` (also `xmlrpc.server`, `wsgiref`, `urlopen`) in `matrix_network/`, and a shell reached through `["sh", "-c", ...]`, `os.exec*`/`spawn*`, or `pty.spawn`. Any `create_connection`/`create_server` attribute in `matrix_network/` is flagged, so a future `nmcli.create_connection()` helper would trip it.

### 2026-12-16 · docs · low · Doc checks: links, anchors, ambiguous names
`tests/test_doc_paths.py` passes a bare name like `registry.py` if any file has that name, and nothing checks relative links and `#anchors`. Next: flag ambiguous bare names, and add a link and anchor check beside the path check.

### 2026-12-16 · tools · low · Pick the T1 suites from the changed paths
T1 suites are chosen by hand from the [tests table](repository-map.md#tests). Next: a script mapping changed paths to the table's prefixes and printing one `-q` command.

### 2026-12-02 · fft runtime, fft page · low · Separate IDs for layers inside scenes
`layer_id` is also the displayed layer name, so renaming a layer and sending resets its running state (`core/layer_plan.py`). Next: decide whether layers get a fixed ID and a display name, as custom themes did (quick-items D-016).
