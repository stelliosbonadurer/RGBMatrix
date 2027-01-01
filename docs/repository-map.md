# Repository Map

Paths are relative to the repository root. Stable boundaries and entry points; the
source is authoritative for anything finer.

## Active entry points

| Path | Role | Notes |
| --- | --- | --- |
| `python3 -m matrix_controller.web_service` | Managed HTTP API and phone UI | Creates/reuses the boot code, launches connection info, controls the seven-entry allowlist, and proxies FFT live control. |
| `python3 -m matrix_controller.boot_code` | Pairing code reader | Prints the six-digit code shown on the matrix for the current boot. |
| `python3 -m matrix_network.service` | Privileged network helper | NetworkManager known-network/fallback-AP policy behind a local Unix socket. Run by systemd as root. |
| `python3 -m matrix_network.recovery_input` | Physical recovery watcher | `gpiomon` plus a five-second GPIO 19 hold requests the setup AP. Run by systemd as root. |
| `my_programs/fft_program/main.py` | Evolvi Music (`fft`) | The modular audio visualizer: shared capture and FFT, ordered layers, two output backends, live and structural control. |
| `my_programs/visualize_sorts.py` | Sorting (`sorts`) | Terminal menu on a TTY; `single`, `all`, `random` service modes. |
| `my_programs/dsa_visualizations/graph_traversal.py` | Graph traversal (`graph_traversal`) | BFS/DFS/Dijkstra, components, Prim/Kruskal, split views, on a seeded planar graph. |
| `my_programs/system_info.py` | Connection info (`system_info`) | Boot display: SSID, controller address, pairing code. Replaced by any other launch. |
| `launch_rgbmatrix.py` | Developer launcher | Discovers runnable files under `my_programs/` and the local upstream samples. Trusted terminal use only; never a web execution surface. |
| `tools/fft_layers.py` | FFT layer tool | Sets 1–8 identical `current-bars` layers and the backend through `structure.set`. See [development.md](development.md#fft-layer-configuration-tool). |
| `tools/beats.py` | Beat learning and scoring | On the Mac, with `ffmpeg` and folders of recordings with marked beats, which aren't in the repository: `learn` writes `core/beat_table.py`, `score` says how many beats are right. |
| `tools/sound_parts.py` | Drums and held sounds, learning and scoring | On the Mac, with `ffmpeg` and songs with separate tracks, which aren't in the repository: `learn` (needs PyTorch) writes `core/sound_parts_table.py`, `score` says how much of each part the program shows. |
| `tools/pi/pi_cycle.py` | Pi cycle (Mac side) | `status`, `deploy`, `check`, `restore`, and the leftover `measure-split`. `tools/pi/remote.py` is its Pi half, sent over SSH stdin. See [development.md](development.md#pi-cycle-scripts). |
| `my_programs/cellular_automata/main.py` | Cellular automata (`cellular_automata`) | Six automata on one wrapping NumPy engine with a 1,000-generation history: Life-like rules (presets and B/S), Brian's Brain, the cyclic automaton, Wireworld, Langton's Ant and turmites, and the 1-D elementary rules. Starts: random, the Life library, Wireworld starters, one cell (1-D), or a saved pattern. Palettes, Custom colors, age mode. A still board holds (direct run) or pauses (managed run); a random start that empties or loops restarts with a derived seed (not cyclic). Managed runs take pause, play, step, frame edits, and palette changes from the page through `live.py` and the runtime bridge. Options come from `application_parameters("cellular_automata")`; `--list-patterns` and `--timing-out` are CLI-only. Package layout: [below](#cellular-automata-package). |
| `my_programs/cellular_automata/legacy_baseline.py` | Life perf baseline | Times the legacy `update_grid` + `draw_grid` on the panel with the same seeded board and timing JSON as `--timing-out`. |
| `my_programs/network_watcher/main.py` | Network Watcher (`network_watcher`) | Device count on the panel, with a quiet info card when one arrives. `discovery.py` (ARP sweep), `names.py` (DNS, mDNS), `identity.py` (device type, iPhones), `history.py` (saved devices), `tracker.py` (joins, departures), and `watcher.py` (one scan's work) run in the web service through `matrix_controller/network_watch.py`. On the panel: `snapshot.py` (reads the published observations), `alerts.py`, `render.py` (layouts), `live.py` (phone), `background.py` (pop-ups over Cellular Automata); only `main.py` and `panel.py` touch the panel. Page side: `static/js/network_watch.js`, `static/js/network_watch_model.js`, and the wording in `static/js/programs/network_watcher.js`. |
| `my_programs/flight_tracker/main.py` | Flight Tracker (`flight_tracker`) | The flights near home, one card at a time. `fetch.py` (the only network code), `adsb.py` (positions), `routes.py` (adsbdb routes), `filters.py`, `poller.py` (poll thread, snapshot), `geo.py`, `home.py` (the saved home; the one module the controller imports), `render.py` (screens, units), `display.py` (screen choice, rotation), `live.py` (phone), `probe.py` (one live poll as a table); only `main.py` and `panel.py` touch the panel. Page side: `static/js/programs/flight_tracker.js`. |
| `my_programs/legacy_scripts/` | Old scripts (`fft_sandbox.py`, `fft_matrix.py`, `fft_terminal.py`, `gameoflife.py`) | Reference only, with their own constants; still listed by the launcher as `my_programs.legacy_scripts.*`. Not the modular application. |

The normal developer launch is:

```bash
python3 launch_rgbmatrix.py --program my_programs.fft_program.main
```

The launcher defaults to `sudo -E` and injects every matrix flag from the `matrix`
section of `config/matrix-controller.json` (or `--config <path>`), the same argv the
controller builds. `--led-rows`, `--led-cols`, `--led-gpio-mapping`, and
`--led-slowdown-gpio` override one value for a launch; an invalid config stops the
launch. Use `--no-sudo`, `--no-led-defaults`, or trailing arguments as needed. Python
selection order: `--python`, `RGBMATRIX_PYTHON`, one of two historical
`fftdemo/.venv` paths, then the launcher's own interpreter.

## FFT package

Runtime flow and ownership: [internals.md](internals.md#fft-runtime-module-ownership). What it can hear: [analyzers.md](analyzers.md).

```text
my_programs/fft_program/
├── main.py                 startup, launch structure, frame loop, teardown (no keys, no state file)
├── runtime_control.py      FftRuntimeController: run identity, revision, snapshot; rejects patches
├── structural_control.py   structure.set document validation and StructuralRuntimeCoordinator
├── requirements.txt        numpy, sounddevice, Pillow (Pi runtime)
├── config/
│   ├── settings.py         Settings dataclasses, defaults, partial JSON loader
│   └── weighting.py        weight-point helpers
├── core/
│   ├── runtime_graph.py    declarative analyzer/layer/backend graph and compiler
│   ├── analysis_plan.py    immutable FFT window, bin, and weight plans
│   ├── audio.py            AudioProcessor: one stream, analysis worker, projection views
│   ├── level_meter.py      per-projection pre-floor level meter for the `levels` operation
│   ├── audio_source.py     public usb-mic/bluetooth IDs to private device selectors
│   ├── analyzer_registry.py one capture/transform owner and deduplicated projections
│   ├── layer_plan.py       LayerType, current-bars, OrderedLayerPlan, ActiveLayerPlan
│   ├── shared_colors.py    the document's `colors`: settings, checks, and the plan's one rotation
│   ├── setting_checks.py   checks that layers and shared colors use alike
│   ├── layer_types.py      PRODUCTION_LAYER_TYPES (current-bars, notes, music-automata, clock, album-art), production capabilities
│   ├── frequency_windows.py  the per_frequency method: five FFTs blended by frequency
│   ├── notes.py            the 12 notes, or each key, in a spectrum, for any reader
│   ├── color_drift.py      the colors wander or jump by themselves
│   ├── sound_parts.py      tells drums from held sounds, for the layers that listen to one of them
│   ├── sound_parts_table.py generated: the numbers it learned (`tools/sound_parts.py learn`)
│   ├── beat_tracker.py     the tempo and the beat of the sound, and the clock that counts them
│   ├── beat_table.py       generated: what sound does at each place in a beat (`tools/beats.py learn`)
│   ├── layer_analysis.py   a bars layer's own analysis: its settings, and FFTs shared by size
│   ├── music_signals.py    music-signals analyzer, which no layer uses now: detector, signal catalog, SIGNAL_LAYOUT
│   ├── notes_layer.py      notes layer type: a grid of letters, bars, or a music staff
│   ├── picture_painter.py  puts a layer's own picture on the panel
│   ├── music_automata.py   music-automata layer type: factions of cells that notes or frequency ranges feed
│   ├── faction_board.py    its board: Game of Life or Brian's Brain, with factions and a time to live
│   ├── level_hits.py       when a note or a range gets suddenly louder
│   ├── bands.py            the level of a few chosen frequency ranges
│   ├── burst_bank.py       what Music automata save up for a burst, and the drums that set it off
│   ├── beat_steps.py       when their generations come, in time with the beat
│   ├── theme_feed.py       gives a layer's themes the song, the notes, and the Mood Colors
│   ├── clock_layer.py      clock layer type: time of day with format, zone, size, and placement
│   ├── album_art_layer.py  album-art layer type: the playing song's cover, one SetImage per frame
│   ├── album_palette.py    the album themes' colors, from one cover (OKLab clusters)
│   ├── color_motion.py     how the music shifts the color map: loudness, tone or notes, big moments, the beat
│   ├── note_colors.py      the note themes' colors, from one 12-value notes reading per plan
│   ├── song_finder.py      when to look a song up, the finder thread, and the helper process's owner
│   ├── song_helper.py      the helper process: ShazamIO and the cover download, run from /opt's Python
│   ├── output.py           backend names, RGBMATRIX_FFT_OUTPUT_PATH, pillow-bulk output
│   ├── pacing.py           how long to pause between frames, RGBMATRIX_FFT_PACING
│   ├── particles.py        particles that a current-bars layer's bars throw and carry
│   ├── scaling.py          normalization, smoothing, peaks (one per layer)
│   ├── telemetry.py        opt-in bounded frame telemetry (--telemetry-*)
│   ├── interfaces.py       typing protocols for capture, analyzer, renderer
│   └── matrix_app.py       matrix CLI flags and the rgbmatrix import
├── themes/
│   ├── base.py             theme interface and peak colors
│   ├── gradients.py        the seven original hand-coded themes
│   ├── color_stops.py      data-driven color-stop theme type (lookup table per instance)
│   ├── palettes.py         color-stop built-ins: six vice_* and five Default themes
│   ├── rotation.py         theme rotation, a layer's or the shared one: when it changes, and the fade
│   ├── parts.py            Colors 1 to 4 of the shared colors, worked out from one theme
│   ├── harmony.py          the schemes: where the parts' hues and the bars' top color lie
│   ├── color_map.py        the color map: its look, how it moves, and the theme it gives
│   ├── oklab.py            OKLab colors without NumPy
│   ├── custom.py           custom my_* themes from the program config file (parser + loader)
│   └── registry.py         name-to-theme registry (new instance per lookup)
├── visualizers/
│   ├── base.py             shared theme/shadow state
│   ├── bars_unified.py     the only renderer in use ("bars")
│   ├── lines.py            native one-color lines for the panel's canvas
│   ├── peaks.py            peak overlay
│   ├── bars_dual.py        registered but broken (known issues)
│   └── registry.py         visualizer registry
├── utils/colors.py         unused color helpers
└── docs/                   user docs; some pages are stale (known issues)
```

## Managed control package

```text
matrix_controller/
├── controller_config.py  strict versioned launch-default loader
├── schema.py             immutable parameter/visualization contracts and validation
├── definitions.py        matrix, FFT, sorts, graph traversal, cellular automata, network watcher parameters
├── registry.py           explicit seven-entry product allowlist
├── supervisor.py         one-child state machine, process-group teardown, runtime proxy
├── runtime_transport.py  per-run Unix-socket protocol, client, FrameBoundaryRuntimeBridge
├── frame_rate.py        live sampler, private period writer, bounded public history reader
├── boot_code.py          boot-ID-scoped six-digit code and terminal reader
├── pairing.py            code exchange and temporary control sessions
├── host_allowlist.py     Host names the HTTP service answers to (DNS-rebinding guard)
├── presets.py            FFT scene and saved-layer (preset) file: atomic, revisioned, validators injected
├── matrix_settings.py    shared led_* settings file: atomic, revisioned, config fallback
├── song_recognition.py   the saved Song recognition switch, and its status for the page
├── library.py            the saved scenes, layers, and moods with their links, and the panel's links
├── moods.py              the saved moods: the display's colors and their movement, without layers
├── room_noise.py         the noise of the room, for each audio source, that new layers' floors are made from
├── program_files.py      program config overrides (Graph Traversal colors, FFT custom themes, cellular-automata patterns and colors): revisioned, never rewritten when unusable
├── state_files.py        atomic 0600 replacement shared by the state files
├── bluetooth.py          pairing window, agent policy, device actions, source catalog, D-Bus backend
├── connection_info.py    text/layout helpers for system_info
├── arrival_alert.py      shows a joining device over the running program, then puts it back
├── network_watch.py      background network observer: one scan thread, history, published snapshot
├── web_service.py        authenticated standard-library HTTP API and network proxy
└── static/
    ├── home.html               now playing, program list, shared matrix settings
    ├── program.html            one page for every program (/programs/<id>)
    ├── telemetry.html          read-only FPS-period history (/telemetry)
    ├── color_driver.html      Colors: steer and save the Mood Colors, or make a theme (/color-driver)
    ├── library.html            Library: saved scenes, layers, and moods, and the themes (/library)
    ├── fft_library.html        the old one, for what was saved before (/fft-library)
    ├── network_watch.html      devices on the network, panel display controls (/network-watcher)
    ├── app.css                 the one stylesheet
    ├── fft_catalog.json        FFT layer catalog for the page while FFT is stopped
    │                           (generated by tests/test_fft_catalog.py, D-049)
    ├── ca_patterns.json        cellular-automata library and starter patterns for the page
    │                           (generated by tests/test_cellular_automata_patterns.py --write)
    ├── js/                     ES modules; each file's header comment says what it
    │                           owns. Pure rules (model, telemetry_model, programs/*)
    │                           have Node tests; the DOM modules don't
    └── setup.html              Wi-Fi provisioning page
```

`config/matrix-controller.json` supplies the service's interpreter, sudo mode, stop
timeout, boot visualization, matrix defaults, and per-visualization defaults. It is
validated before the listener or any child starts.

`matrix_network/` holds the privileged state machine (`controller.py`), the
NetworkManager backend (`backend.py`, `nmcli.py`, `dbus_secrets.py`), the
Unix-socket service and client, data models, and the isolated GPIO recovery watcher.
It must not absorb visualization launching or open a network listener.

## DSA visualization package

`my_programs/dsa_visualizations/` holds hardware-testable teaching visualizations.

- Graph traversal: `graph_model.py` (planar graph generation and step-by-step
  algorithm state), `graph_rendering.py` (pixels, and `parse_render_config` for
  `graph_traversal_config.json` or the web override), `graph_traversal.py` (entry).
- `native_matrix.py`: the thin native output adapter that graph traversal, cellular
  automata, and Network Watcher share.

## Cellular automata package

`my_programs/cellular_automata/` (cellular-automata project, M1–M9). Only `main.py`
and `legacy_baseline.py` touch the panel; the rest import no `rgbmatrix`. The
controller imports only the NumPy-free modules (`rule_notation`, `rle_text`,
`config_file`, `palettes`), pinned by `test_import_boundaries`.

```text
my_programs/cellular_automata/
├── main.py             entry: arguments, start resolution, Runner (step, draw, swap, hold), pacing
├── engine.py           Engine: one wrapping step over preallocated buffers, a kernel per automaton,
│                       still detection, step back, edits (allocation-free hot path)
├── rules.py            the six rules and their lookup tables (NumPy)
├── rule_notation.py    notation, presets, AUTOMATA, check_start (NumPy-free; the controller's check)
├── cycles.py           CycleWatch (loops played three times) and next_seed, for random-start restarts
├── history.py          HistoryRing: the last 1,000 boards, ages, and ants, preallocated
├── live.py             LiveControl: runtime snapshot and actions at the frame boundary
├── frame_codec.py      a board as 32 strings of 128 hex digits for the relay (D-022)
├── palettes.py         built-in palettes per automaton, Custom colors, age colors (NumPy-free)
├── render.py           Clear/Fill, then one SetPixel per lit cell
├── config_file.py      the program file: saved patterns and Custom palettes (NumPy-free)
├── config/ca_config.json  tracked default of that file
├── rle.py, rle_text.py RLE parsing (rle_text is the NumPy-free scan the controller shares)
├── library.py          the Life library index (classics + jslife files that fit), starting boards and ants
├── classics.py         classic Life patterns as RLE
├── starters.py         Wireworld starter circuits (clock, diode, OR gate)
├── timing.py           --timing-out recorder for the Pi measurement
└── legacy_baseline.py  times the legacy gameoflife update + draw (M1 baseline)
```

The page side is `static/js/programs/cellular_automata.js` (fields, live controls),
`ca_editor.js` (the pattern editor), `ca_about.js` (the "How it works" and "More"
explanations folded under each field, through `applyRules`' `details`), and the pure `ca_board.js` (board model, RLE,
frame codec) and `ca_palettes.js` (palette copies), pinned to the Python by
`test_web_pages`. Adding an automaton touches the files listed in
[development.md](development.md#change-patterns).

## Deployment assets

- `deploy/systemd/`: `rgb-matrix-web@`, `rgb-matrix-network@`, and
  `rgb-matrix-recovery-button@` unit templates. Installation is manual.
- `deploy/bluetooth-audio/`: `install.sh`/`uninstall.sh` and the files they place
  (`snd-aloop` on card 10, WirePlumber Lua). Procedure:
  [`my_programs/fft_program/docs/bluetooth_audio.md`](../my_programs/fft_program/docs/bluetooth_audio.md).
- `deploy/album-art/`: `install.sh`/`uninstall.sh` and the pinned packages of the
  album-art layer's helper, in their own environment under `/opt`.
- `deploy/onboard-audio-off/`: `install.sh`/`uninstall.sh` placing
  `/etc/modprobe.d/rgb-matrix-onboard-audio-off.conf` (`blacklist snd_bcm2835`),
  required by the `adafruit-hat-pwm` mapping. See
  [quality (PWM) mode](development.md#quality-pwm-mode).
- `requirements-test.txt`: Mac test pins matching the Pi.

## Tests

`tests/` is one flat standard-library `unittest` directory, with no hardware. Name
prefixes map to areas:

| Prefix | Area |
| --- | --- |
| `test_fft_*` | FFT runtime: graph, analysis plan, analyzer registry, audio source, layer plan, layer tool, output path, pipeline interfaces, runtime and structural control, telemetry, themes (`test_fft_themes`, original themes pinned by `fixtures/theme_baseline_vectors.json`), the page's generated catalog (`test_fft_catalog`), the generated setting tables in `ARCHITECTURE.md` (`test_fft_settings_reference`), and the analysis window's numerical contract (`test_fft_window_numerics`; the 512 path pinned to `79dbe52` by `fixtures/analysis_window_golden.json`, written only by `tests/fft_window_golden.py` from that commit) |
| `test_library`, `test_moods`, `test_room_noise`, `test_registry`, `test_supervisor`, `test_runtime_transport`, `test_frame_rate_sampler`, `test_web_service`, `test_controller_config`, `test_host_allowlist`, `test_pairing`, `test_boot_code`, `test_system_info`, `test_preset_store`, `test_matrix_settings`, `test_song_recognition`, `test_program_files`, `test_bluetooth_control` | Control plane |
| `test_web_pages` (+ `tests/js/*.test.mjs`, `fixtures/cli_flag_vectors.json`, `fixtures/projection_layout_vectors.json`) | Page assets and their JavaScript; runs `node --test`, skipped without Node 22+ |
| `test_network_*`, `test_nmcli`, `test_dbus_secrets`, `test_recovery_input` | Network plane |
| `test_pi_cycle`, `test_pi_cycle_measure` | Pi cycle harness |
| `test_import_boundaries` | Imports across the control plane, FFT, DSA, cellular-automata, and network-watcher packages |
| `test_source_rules` | No shell in `matrix_controller/`, `matrix_network/`, or `tools/`, and no internet socket in `matrix_network/` |
| `test_doc_paths` | Every backticked source path in `AGENTS.md`, `ARCHITECTURE.md`, `README.md`, `docs/`, and the FFT user docs names a file in the repository |
| `test_cellular_automata_*` | Cellular automata, ten modules: Life rules, wrapping, history, still boards, a cross-check against the legacy `update_grid` (`_engine`); RLE parser, classics, library index with the 34-file count pinned, the page's pattern menus (`_patterns`); arguments, rule choice, argv round trip, hold, pacing, timing, launcher listing (`_main`); live controls, auto-pause, a real-socket run at speeds 1 and 30 (`_live`); frame codec, edits, saved patterns (`_editing`); palettes, Custom colors, age mode (`_palettes`); Brian's Brain and cyclic (`_automata`), Wireworld (`_wireworld`), Langton's Ant (`_ant`), the 1-D rules (`_elementary`). Page tests: `tests/js/cellular_automata*.test.mjs` |
| `test_network_watcher` | Network Watcher: neighbor parsing, presence, joins and departures, mDNS packets, layouts, alerts, live snapshot, background pop-ups |
| `test_network_watcher_snapshot`, `test_network_watch_service`, `test_network_watch_api`, `test_network_watch_migration`, `test_arrival_alert` | The background observer: cadence, recovery, shutdown, history and its ownership change, the published snapshot and its panel reader, HTTP routes, startup order |
| `test_flight_tracker` | Flight Tracker: request rounding, distances, adsb.lol parsing, adsbdb routes and cache, filters, poller backoff and snapshot, the probe, the panel screens, units and their fit, card rotation and the offline rule, the launch flags and registry entry, the Home file, the phone snapshot, and `main.py` against a fake `rgbmatrix` and runtime; `urlopen` is blocked, so no test reaches the network. The private Home file over HTTP and the page's CSP are in `test_web_service`; the page module in `tests/js/flight_tracker.test.mjs` |
| `test_graph_traversal`, `test_sort_modes`, `test_launcher`, `test_bluetooth_audio_deploy` | Other programs and deploy assets |

## Other areas

- `my_programs/*.py`: standalone demos. The old FFT experiments moved to
  `my_programs/legacy_scripts/` (fft-level-controls D-036). Most depend on upstream
  `samplebase.py`.
  The `.md`/`.txt` files beside them are personal notes.
- `gameoflife_patterns/jslife/`: 700 `.lif` data files; the 34 that fit 64×64 form
  the cellular-automata library (the files themselves stay unchanged).
- `docs_external/`: hardware reference PDF and image.
- `rpi-rgb-led-matrix/`: the ignored upstream checkout
  ([known issues](known-issues.md#repository-and-deployment-traps)).
- `docs/`: developer, operations, and agent docs ([AGENTS.md](../AGENTS.md) is the map).
- [`docs/case-studies/`](case-studies/README.md): write-ups of single changes, with the math and measurements.
- `.claude/skills/`: the `verify-rgbmatrix-local` and `verify-rgbmatrix-pi` skills.

## Generated and local state

- The FFT child writes no state. The controller service sets
  `RGBMATRIX_STATE_DIR=/var/lib/rgb-matrix-controller` for its boot code, stores,
  and the capped FFT settings-period log (`fft-frame-rate.jsonl`, created when the
  first observed period ends). An old `runtime_state.json` there is unused.
- `RGBMATRIX_RUNTIME_DIR=/run/rgb-matrix-controller` holds per-run control sockets.
