# Roadmap and deferred work

Everything that is left, in one place. What is done is in [history.md](history.md). **Nothing here is approved
work, and this is not a queue.** The user's next project is the [new Music automata](#music-automata-from-the-ground-up).

## Lifecycle

- **Defer** (with the user's agreement): add a dated entry under
  [Quick items](#quick-items) (one heading and up to three lines), or a section
  below when it needs evidence or a design discussion. Link it from the session
  `handoff.md` and the project's `SCOPE.md` deferred list.
- **Promote** (user approval): start a project in [`plans/`](plans/README.md), or add
  it to an active project through its scope change log, then delete the entry here.
- **Resolve or drop:** delete the entry. A dropped item gets a line in
  [Considered and dropped](history.md#considered-and-dropped), so it isn't proposed again.

Quick-item format, newest first:
`### YYYY-MM-DD · <scope> · <high|medium|low> · <title>`, then what was seen
(file:line or evidence), the smallest next step, and where it came from.

## FFT performance

Kept by the user (2026-12-02). Profile a multi-layer setup on the Pi first to see
which item dominates.

- **`pillow-bulk` accepts only `ocean`.** Worth extending only if bulk output still
  matters after the deprecation below. How Music automata draws is [its own item](#music-automata-from-the-ground-up).

Cheaper bar mappings and frame pacing were done on 2026-12-30
([measurements](benchmarks/2026-12-30-multi-layer-frame-rate.md)). Evidence for the rest:
[pi-check-results.md](benchmarks/pi-check-results.md).

## Deprecate pillow-bulk

Medium. The user said on 2026-12-02 that `pillow-bulk` will be deprecated
([ADR-0004](decisions/0004-direct-backend-default.md)); how wasn't decided. It is named
in `core/layer_plan.py`, `core/runtime_graph.py`, `core/output.py`, `main.py`, the
generated `fft_catalog.json`, `tools/fft_layers.py`, `tools/pi/`, docs, and many tests,
and saved scenes can name it. Next: decide between hiding the choice and removing it,
and what saved records and Pi checks that name it should do. Removal leaves the
output lock (web-control-refactor D-061) and quick-items D-008 with nothing to do.

## Music automata from the ground up

The user's next project (2026-12-31), not designed yet: a new music automata, not a repair of the present one, which was an
exploratory step and may serve as inspiration. It can build on [what Evolvi Music hears](analyzers.md).

What is known of the present layer (`core/music_automata.py`):

- Three Brian's Brain colonies, for bass, mid, and treble. A band's level sets the colony's speed and a trickle of new cells, and a hit
  spawns a burst. Cells die out a while after the sound stops.
- Its hits are its own, tuned on made sound with a 512 window; long windows lose the treble ones
  ([known issues](known-issues.md#fft-runtime-limits-by-design)). A bass note counts like a kick. It knows nothing of the
  beat, the notes, big moments, or the drums apart from the rest, which all came later.
- **Drawing is slow:** one Python `SetPixel` for each lit pixel. Bars alone 117.6 swap FPS, automata alone 93.9, both 64.8
  ([measurement](benchmarks/pi-check-results.md)). One bulk write, or a reusable image as the album art has, are the candidates.
- The page doesn't check a speed, life, or burst minimum above its maximum; only the runtime refuses it. Its colors are a named
  list, and it has no part in the Mood Colors.

To settle first: what should drive it, and so whether [drum hits](#more-to-hear-in-the-sound) come before it; and whether the present layer
goes or stays beside it, as saved scenes may have one.

## More to hear in the sound

What [analyzers.md](analyzers.md) lists as not available. The research is from 2026-12-27 (`docs/plans/` at `22b545a`, in the
audio analysis proposal), with sources and alternatives for each.

- **Drum hits for any layer:** kick, snare, and hi-hat as events with a strength, for automata, particles, or a pulse. The split
  already works out how much of each band is drums, 172 times a second, so hits from that may cost little; not tried. Publish a
  running count and strength sum, as `core/music_signals.py` does, so that a slow reader misses none. The songs with separate
  tracks that scored the split can score it too.
- **Chord and key names:** compare the 12 notes with major and minor patterns and smooth over time; stable names would take half a second to
  two. Overtones and drums blur dense mixes.
- **Pitch of a melody:** well-defined only for one dominant voice (YIN and its kin). A held sounds layer over its range covers part of it.
- **Waveform, flatness** (tone or noise), **bandwidth:** cheap, from sound or spectra that are there. Add one when a layer needs it.
- **A step of its own for a layer**, as it has a window of its own. All share the Analyzer's now.

## Colors and themes

Built from the user's ideas of 2026-12-30 ([history](history.md#evolvi-music-sound-and-colors-2026-12-27-to-12-31)). Left:

- **Fades and rotation counted in beats.** The pulse on the beat was to be seen on the panel first. Drift speed could follow the tempo too.
- **Saved themes without a restart, and making a theme live on the panel.** Custom themes load only at launch. Both need a small new command and an addition
  to [ADR-0016](decisions/0016-color-map-steering.md). Live would change only layers with a Mood Color, and end when the page closes.
- **A simpler page for everyday use** (the user's wish), which would send the same steering commands.
- **Allowed colors** (the user's idea, not settled): arcs of the wheel to stay within or keep out of. They would limit targets, drift, and jumps, never an exact theme.
- **Smaller ideas:** the bars' bottom color follows the bass and their top the high notes; each Mood Color has a shade of its own; loud passages also move the light a
  little, as a color at full strength can't get bolder.
- **`notes_chord` looks like a rainbow** on frequency bars, with the places where colors meet moving. The user left it for now.

To respect: shared settings belong beside the layers, as a bars layer already uses 53 of its 64 settings. Themes that run up and across can't blend, and dip through dark. Color on the beat moves hue, not brightness, and
large changes stay under three a second, for photosensitive viewers.

## Library refactor

The user will rework the FFT Library page once the analyzers and automatic colors have settled
(2026-12-31). Known then: it is still titled "FFT Library", and it shows sample swatches for
the shared colors instead of what they are now.

## Send descriptions once, not with every status

The user's request (2026-12-30): find a better way to exchange information, because sending
every setting's and theme's description each time is a waste. A running FFT's snapshot is
mostly text that can't change while it runs: 39 KB of capabilities (labels, help, choices,
theme badges) beside about 1 to 3 KB for each layer. Custom themes add their stops twice
(`badge` and `copy_source`, `themes/registry.py`), which is what holds them at 32.

- Idea, not decided: split the snapshot in two. The capabilities get a version (a hash), are
  fetched once, and are kept by the service and the page; the snapshot then carries only the
  layers, the revision, and that version. The page fetches them again when it changes.
- `static/fft_catalog.json` already holds the built-in descriptions, but the running
  program may be another version or have other custom themes, so it can't simply replace them.
- Touches `my_programs/fft_program/runtime_control.py`, the service's runtime API, the page,
  and `tools/fft_layers.py`, which all build from the snapshot
  ([ADR-0005](decisions/0005-whole-structure-updates.md)).
- Until then the frame is 128 KiB (raised from 64 on 2026-12-30). 16 layers at their
  longest (62 KB) or 32 large custom themes (55 KB) fit, but not both; 16 ordinary layers
  (21 KB) fit with those themes. From reading the code, a
  snapshot over the frame closes the control connection (not reproduced).
- Next: measure how often each part is sent and who reads it, then choose.

## Asked for by the user, not built

Milestones M6 to M10 of the quick-items project (2026-12-02), moved here when its records were consolidated on 2027-01-01. Each can go by itself, and all but the
colors and the defaults need the Pi to finish. Longer notes: `git show 22b545a:docs/plans/quick-items/SCOPE.md`.

- **Resume the last Evolvi Music session.** After a stop, another program, or a reboot, a launch from any phone brings back what last ran: layers, output, sound source, and
  analysis settings. Default stays one tap away. The controller should own the file, as the child can't write there. Save only what the program accepted, or a refused
  launch or a missing theme's stand-in replaces the real session. Recommended: fill the page by itself, don't start by itself after a reboot, and leave a launch through the API as it is.
- **No noise floor, set in the Analyzer.** The user's words: "override noise floor as 0/no floor". It subtracts exactly 0 whatever the layers say (their own setting stops at
  -120 dBFS), never changes their values, and the page says so plainly. To settle: for Bluetooth only or both sources, and a launch setting or a live one.
- **Drop the root group in matrix programs.** The native `drop_privs` never calls `setgroups`, so children keep group 0. Call `os.setgroups` with only the
  needed groups before the matrix is made, in each place that makes one; the sorts and `system_info` go through the upstream `samplebase.py`. Evolvi Music opens
  the sound after the drop, so it needs `audio`.
- **Sorting colors in a file**, edited on its page as Graph Traversal's are. They are `COLORS` in `my_programs/sorts.py`, with the base color written again in
  `visualize_sorts.py`. The default file must draw the same pixels.
- **One file for the layer defaults**, in `config/`, as it can't import `core/`. They are now in `config/settings.py`, `core/layer_plan.py`, `core/analysis_plan.py`,
  `core/scaling.py`, and `config/weighting.py`. The generated catalog must come out the same, and any mismatch is reported, not settled silently.

## Not yet seen on the Pi

- **A real device joining** the network, which should show its card within about a minute and then bring the previous program back. Only a rehearsal with a test card has run. To
  try it, reconnect a phone that has been off Wi-Fi for over 10 minutes. What the scans do to Evolvi Music's timing was seen once, not measured.
- **The setup network with the `Host` check** (`40bf860`): a phone on it opening `/setup`, and the captive probe's redirect.
- **The recovery button:** none is wired.
- **Old evidence** that can go once the above has worked: `~/rgb-matrix-evidence/20261228-8c6e196-network-watch/` and `20261229-join-alert/`.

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

### 2026-12-27 · controller access · low · Retire `000000`, then pair for private reads
`TEMPORARY_FALLBACK_PAIRING_CODE` in `matrix_controller/web_service.py` lets anyone on the LAN pair, so pairing guards nothing and Flight Tracker's home file and `GET /api/v1/runtime` stay open to LAN members ([ADR-0006](decisions/0006-lan-control-access.md)). Next, only once the user drops `000000`: a pairing screen on the pages (`static/js/api.js` refuses today) and private reads paired-only even with open control. From quick-items M5 (2026-12-27-1, D-025, D-026).

### 2026-12-27 · flight tracker · low · Offline screen not yet seen on the Pi
The offline screen (data over 60 s old) is tested on the Mac only: M4 skipped its Pi step by the user's decision, and the setup-AP case (LAN lost) was never planned. Next: the temporary nftables rule from flight-tracker D-019 (reject non-loopback output from uid 1, a `systemd-run` safety timer), about 90 s. From flight-tracker M4 (2026-12-27-4).

### 2026-12-27 · programs · low · Font lookup needs HOME to survive sudo
The font lookups in `my_programs/flight_tracker/panel.py`, `my_programs/network_watcher/panel.py`, and `my_programs/system_info.py` look for `~/rpi-rgb-led-matrix/fonts` with `Path.home()`; plain `sudo` resets HOME to `/root`, so a direct run without `-E` fails to load fonts. Managed launches and the launcher use `sudo -E`. Next: resolve the fonts from the binding's path or the checkout instead of HOME. From flight-tracker M4 (2026-12-27-2).

### 2026-12-27 · controller pages · low · Decimal comma is refused in number boxes
In comma locales the iPhone's decimal keypad types `51,5`, which `parseValue` in `static/js/model.js` refuses (`Number`), on every float box. Next: accept a single comma as the decimal separator in `parseValue`, with a test. From flight-tracker M3b (2026-12-27-3).

### 2026-12-27 · fft page · low · Floor-point Offset boxes have no minus key on iPhone
The floor-point Offset (dB) boxes (`entry()` in `static/js/fft_editor.js`, `offset_db` minimum −100) hardcode `inputMode: 'decimal'`, so an iPhone can't type a value below 0. Next: use `numberInputMode` from `static/js/model.js` there. From flight-tracker M3b review (2026-12-27-3).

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
