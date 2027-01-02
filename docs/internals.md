# Architecture

The system has three cooperating parts:

1. **Control plane** (`matrix_controller/`): a hardware-free HTTP service that owns
   one visualization child process at a time.
2. **Network plane** (`matrix_network/`): a separate root helper for Wi-Fi, Ethernet,
   and the fallback setup AP.
3. **Visualizations** (`my_programs/`): child processes that own the panel. The main
   one is the modular FFT runtime in `my_programs/fft_program/`.

## Control plane

`build_registry()` exposes exactly seven reviewed definitions: `system_info`, `fft`,
`sorts`, `graph_traversal`, `cellular_automata`, `network_watcher`, and `flight_tracker`. `ParameterSpec` normalizes
JSON/CLI values and builds fixed argument vectors. Each spec has the program's own
`parameters` and the 18 shared `matrix_parameters`; a launch never supplies the
latter, and `build_argv` takes their values from the matrix settings store
(web-control-refactor D-035). `VisualizationSupervisor` serializes lifecycle
operations under one lock and owns at most one child process group. The HTTP layer
parses requests, checks an HttpOnly browser session or bearer token for control
operations (or, with `access.require_pairing: false`, lets every request through,
D-036), refuses cross-site mutations, and delegates to the supervisor. Before any
route, `parse_request` refuses a `Host` that `host_allowlist.py` doesn't accept
(quick-items D-026).

`NetworkWatchService` (`network_watch.py`) is the service's one long-lived background
job: a thread that scans the network every 60 s whatever program runs. Panel programs read
the snapshot file it publishes; the FFT has no part in it. See
[programs.md](programs.md#network-watcher-details).

```text
launch HTTP -> typed allowlist -> exclusive subprocess supervisor -> child process
live HTTP ---------------------> private per-run Unix socket ------> FFT listener thread
                                                                     |
                                                 FrameBoundaryRuntimeBridge (bounded queue)
                                                                     |
                                               render thread, between frames:
                                               StructuralRuntimeCoordinator (structure.set) / FftRuntimeController (snapshot)
```

Launch parameters are restart/switch operations. Only FFT sets
`supports_live_control=True`. For it, the supervisor creates a high-entropy socket
path under a search-only (`0711`) runtime directory plus a 256-bit one-run
capability, and passes both only in the child's environment. That lets the child
connect after the native library drops it to the `daemon` UID. The service proxies
bounded JSON requests (`GET /api/v1/runtime`, `POST /api/v1/runtime/actions`). FFT's
only command is the `structure.set` action; `PATCH /api/v1/runtime` was removed
(web-control-refactor D-051). Run IDs and state revisions reject stale browser
commands. A launch (`POST /api/v1/run`) for a live-control program may carry an
initial `structure`; the supervisor checks only its JSON shape and size (64 KiB) and
passes it to the child in `RGB_MATRIX_LAUNCH_STRUCTURE`. Launch-only visualizations get a fixed "unsupported" snapshot without a
socket wait. A program with a registered config file (Graph Traversal; FFT's custom themes) gets the
override saved on the Pi in `RGB_MATRIX_PROGRAM_CONFIG`, set only by the supervisor
from `ProgramFileStore` (`program_files.py`); without a usable override it reads its
tracked file
([program config files](operations/web-service.md#program-config-files)). The service never invokes a shell or the developer launcher.

Two more services live in the web process (web-control-refactor M3). `LibraryStore`
(`library.py`) keeps the saved scenes, layers, and moods, with the links between them, in one
JSON file in the state directory ([ADR-0033](decisions/0033-one-library-with-links.md)). It gets
its bounds from the caller, and the pages know what the links mean (`programs/library.js`).
`BluetoothController` (`bluetooth.py`) owns the
pairing window, the one pending pairing request, and device actions over a narrow
backend. The real backend reaches BlueZ over dbus-python with a GLib loop on one
worker thread, and reports itself unavailable instead of failing the service.
Routes and rules:
[operations/web-service.md](operations/web-service.md#library).

`config/matrix-controller.json` is the versioned administrator source for runtime,
boot, shared matrix, and per-visualization defaults. `controller_config.py` rejects
unknown structure and validates values through the same `ParameterSpec` objects the
API uses. Service CLI flags override runtime config, and a validated web launch
overrides parameter defaults for that run. The file can't select scripts, command
prefixes, or arbitrary arguments.

## Network plane and pairing

`matrix_network` is separate from visualization supervision. A root systemd service
owns NetworkManager changes and exposes a group-restricted Unix socket. The
unprivileged HTTP process validates request structure and forwards narrow requests.
`NetworkController` holds policy and state transitions. `NetworkManagerBackend` uses
shell-free `nmcli` for non-secret operations and system D-Bus for passwords.
Candidate Wi-Fi profiles are created in one D-Bus transaction and promoted only after
association plus local IPv4.

```text
phone -> HTTP :8080 -> unprivileged web service -> Unix socket -> root helper
                                                               -> NetworkManager
physical button -> root GPIO watcher -> root-peer-only Unix operation -> root helper
```

AP and LAN are exclusive on the single-radio target. Neither the web nor the
visualization service waits for `network-online.target`. The GPIO watcher monitors
BCM GPIO 19 with `gpiomon`, needs a five-second hold, and is authenticated by
`SO_PEERCRED`, so HTTP can't forward the physical-only operation. Details:
[operations/network-fallback.md](operations/network-fallback.md).

Pairing: the web service compares the saved kernel boot ID with the current one and
rotates the six-digit code only on a real boot. Then it starts `system_info` through
the same supervisor. `PairingManager` exchanges the code for random four-hour
visualization-only tokens, with per-client/global attempt limits and session caps.
Restarting the web service revokes sessions but keeps the boot's code. Details:
[operations/web-service.md](operations/web-service.md).

## FFT runtime: module ownership

All paths are under `my_programs/fft_program/`. Imports are script-style (`config`,
`core`, `themes` as top-level names); `main.py` adds both its own directory and the
repository root to `sys.path`.

| Layer | Module | Owns |
| --- | --- | --- |
| Declarative graph | `core/runtime_graph.py` | `RuntimeDefinition` (analyzers, ordered layers, output backend), `RuntimeCapabilities`, and `compile_runtime_graph()`: validation, frozen settings, canonical analyzer keys, at most `MAX_RUNTIME_LAYERS = 16`. Creates no runtime objects. |
| Analysis math | `core/analysis_plan.py` | `StandardAnalysisCandidate` → immutable `StandardAnalysisPlan` (Hann window, bin indices spaced by the layer's `frequency_scale`, weights) once the sample rate is known. |
| Capture + FFT | `core/audio.py` | `AudioProcessor`: the one `InputStream`, the analysis worker, and its projections (`AudioProjection` views, each with a two-slot latest-value transport and a `LevelMeter`). |
| Level meter | `core/level_meter.py` | `LevelMeter`: one projection's pre-floor peak and running sum since the last `levels` read, armed for 2 s by each read; `level_bars()` converts to dBFS (fft-frequency-projection D-016). |
| Analyzer ownership | `core/analyzer_registry.py` | `AnalyzerRegistry`: one capture/transform owner, deduplicated per-layer projection views, and the `PreparedProjectionPlan` commit/rollback transaction. Not consulted per frame. |
| Layer execution | `core/layer_plan.py` | `current-bars` layer type, settings descriptor and normalization, `compile_current_bars_layer_plan()`, `OrderedLayerPlan` (frame execution), `ActiveLayerPlan` (frame-boundary swap). |
| Layer types | `core/layer_types.py`, `core/notes_layer.py`, `core/music_automata.py`, `core/clock_layer.py`, `core/album_art_layer.py` | `PRODUCTION_LAYER_TYPES` and `production_runtime_capabilities()` (the snapshot's catalog); `notes`: a grid or a staff that goes by the hits of a reading of its own, or a bars layer's own bars, direct backend only; `music-automata`: factions of cells fed by a reading of its own, of the 12 notes or of one range for each faction, direct backend only; `clock`: the time of day, laid out only when its text changes and replayed as `SetPixel` calls, direct backend only; `album-art`: the playing song's cover, direct backend only. |
| Output backends | `core/output.py` + `visualizers/` | `direct` (`BarsUnifiedVisualizer`, then `draw_peaks`: native `DrawLine` for bars of one color and gradients that run one way, as the theme's `gradient_axis` says; `SetPixel` for the rest, for bars with shadows, and on any other canvas) or `pillow-bulk` (one reusable Pillow image, one `SetImage` per frame). Chosen by `RGBMATRIX_FFT_OUTPUT_PATH` at startup or by a structure document's `output_backend`. |
| Particles | `core/particles.py` | `ParticleField`: a bars layer's optional particles, stepped in `prepare` from the smoothed bars in fixed buffers and drawn last, `direct` only. None is built with `particles_enabled` off. `ParticlePool`: one per plan; settles contacts among the visible layers with `particle_interact` on, after the last of them has moved. With `particle_radius` above 1, `_pile` settles balls in Python instead, for the layer or its whole pool, from lists made each frame. |
| Scaling | `core/scaling.py` | `ScalingProcessor`: auto level, gain, rise/fall smoothing, peaks, all in seconds. One per layer. |
| Run protocol | `runtime_control.py` | `FftRuntimeController`: run identity, revision, the snapshot, and `stats()`. Rejects every patch and every action other than `structure.set`. No live per-control state. |
| Live frame counters | `core/frame_rate.py` | `FrameRateCounter`: always-on swap, unique-content, and slowest-interval counters for the `stats` operation. `StructuralRuntimeCoordinator` answers `stats` on the listener thread, never through the bridge (fft-live-fps D-007–D-009), and `levels` the same way. |
| Structure changes | `structural_control.py` | `structure_document_to_definition()` (whole-document validation) and `StructuralRuntimeCoordinator` for `structure.set` and the launch structure. |
| Shared colors | `core/shared_colors.py`, `color_steering.py` | The document's `colors` and one `SharedColors` per plan; the commands that move the color map, checked on the listener thread and applied between frames, and the report of where they are. |
| Audio source | `core/audio_source.py` | Maps the public `audio_source` (`usb-mic`, `bluetooth`) to a private device selector and validates it before matrix init. |
| Telemetry | `core/telemetry.py` | Opt-in bounded per-frame recorder (`--telemetry-*`). See [development.md](development.md#fft-telemetry). |
| Hardware | `core/matrix_app.py` | Matrix CLI flags and the `rgbmatrix` import. |
| Seams | `core/interfaces.py` | `AudioCapture`, `MagnitudeAnalyzer`, `FrameRenderer` protocols (typing only). |

## FFT startup

`main.py`, in order:

1. Builds `MatrixApp`, adds shared-contract flags from
   `matrix_controller.definitions.application_parameters("fft")` (only
   `--audio-source` since web-control-refactor D-050), plus `--list-themes` and the
   telemetry flags.
2. Validates telemetry (exit 2 on bad flags) and reads the output backend from
   `RGBMATRIX_FFT_OUTPUT_PATH` (default `direct`).
3. Loads `Settings` (defaults or `--settings FILE`), then calls
   `resolve_audio_source()`. An unavailable or ambiguous source exits *before* the
   matrix is touched, with no fallback to another device.
4. Initializes the matrix. Nothing is restored from an earlier run; there is no
   state file.
5. Builds the default `RuntimeDefinition`: one analyzer `main-audio`
   (`standard-fft-magnitudes`) and one layer `current-bars` on the selected backend,
   whose settings come from `Settings` (defaults or the `--settings` file).
   Then it compiles that graph, creates the `AnalyzerRegistry` with an
   `AudioProcessor` factory, compiles the layer plan (which builds every layer's own
   visualizer, theme, and scaler), and wraps it in `ActiveLayerPlan`.
6. Builds `FftRuntimeController`, a `FrameBoundaryRuntimeBridge(max_pending=32,
   response_timeout=0.75)` (default `started_grace=0.2`), and the
   `StructuralRuntimeCoordinator`. The controller gives `structure.set` a bounded
   5 s transport timeout; other runtime actions keep the generic 1 s timeout.
7. Enters `ShutdownSignalHandler` (SIGTERM → `KeyboardInterrupt`) and the registry's
   capture context (audio setup, so the sample rate is known). If
   `RGB_MATRIX_LAUNCH_STRUCTURE` is set, it applies that document through the
   `structure.set` validator and compiler before the first frame, after swapping an
   unregistered `my_*` theme for `ocean` (fft-themes D-013, reported as
   `structure.theme_fallbacks`). An invalid one leaves the default layer and sets
   `structure.launch_error`. It then starts the
   runtime-control listener thread when the supervisor supplied an endpoint.

There are no keyboard controls. Teardown always closes the bridge, joins the
listener, writes telemetry when on, and clears the matrix.

## FFT per-frame path

```text
sounddevice callback (PortAudio thread)
    -> copy one mono block, bump generation, wake worker        [no FFT work]
analysis worker thread ("fft-analysis")
    -> newest generation only (older ones are counted as skipped)
    -> Hann window -> rfft(n=8192) -> |X|                        [exactly once per generation;
                                                                  per_frequency: once per window size]
    -> for each projection view: (mean of the bar's bins − the bar's floor, clipped at 0)
         × weight × 2/Σwindow                                  [full-scale units, fft-level-controls M3]
    -> publish each view into its own fixed two-slot transport
render thread (main loop)
    -> structural_controller.process_pending(max_items=4)       [control work between frames]
    -> frame_plan = active_layer_plan.begin_frame()             [promote a staged plan]
    -> frame_plan.prepare_frame(): for each analyzer group, lease once,
         each visible layer runs its own ScalingProcessor, release
    -> frame_plan.draw_frame(canvas): backend begin, layers bottom→top, backend end
    -> SwapOnVSync(); [telemetry record]; frame_counter.record_swap(seq)
    -> AdaptivePacer.pause()    [fixed pacing: sleep(settings.audio.sleep_delay = 5 ms)]
```

The sleep is the audio threads' one sure window, because `SwapOnVSync` holds the GIL
until the refresh. `core/pacing.py` sizes it (`RGBMATRIX_FFT_PACING=fixed` goes back to
5 ms every frame): it times the panel's refresh with a few swaps at launch, then sleeps
as long as it can while the frame, going by the third longest of the last 32, is ready
1 ms before a refresh, and never less than 1 ms. The last 24 frames at a speed decide how many
refreshes a frame takes: one more when 18 of them missed, one fewer when 18 would have fit
that, so a short surge costs only its own frames. A faster speed is a trial until 18 of its
first 24 frames fit; after one that fails the next waits 1 s, then twice as long each
time, up to 24 s. A scene up to 1.5 ms too long is tried as well, after 3 s, as late wake-ups can
make it look longer than it is
([measurements](benchmarks/2026-12-30-multi-layer-frame-rate.md)). If the swaps
show no steady refresh it keeps the fixed sleep and prints "Adaptive pacing off".

Properties that the tests and lessons depend on:

- The callback never runs FFT or allocates per sample
  ([L-003](lessons.md#l-003-no-per-sample-python-work-in-the-audio-callback)).
- There is no queue or backlog anywhere in the data path. The worker coalesces
  wakeups, and the renderer reuses the latest result when no new one exists.
- Each view's transport has two preallocated `float32` slots. The worker fills an
  inactive, unleased slot and publishes it under a short lock. The renderer leases the
  published slot through scaling, so it can't be rewritten mid-read. Projection
  additions and removals are published as a new versioned worker state; results from
  an older epoch are rejected. The primary projection's plan never changes after
  setup (`AudioProcessor` has no in-place mutators).
- With one view, the worker runs the original single-projection path. With several,
  it computes one spectrum and projects it into each claimed view. It fills only views that
  something reads: a hidden layer gets an idle one of its own, and the primary one is idle while
  no visible layer uses it (`show_primary`). An idle view is filled only while its level meter is
  read, and with nothing to fill the launch's analysis doesn't run. A view that is shown again
  starts empty and gets the newest window without waiting for the next hop.
- A layer with its own analysis gets a `LayerAnalysisRunner` (`core/layer_analysis.py`), run
  after the launch's results are published. The callback keeps up to 8192 samples of block
  references for it (no copy) and, while there is one, wakes the worker for every block.
  Analyses of the same block share FFTs by window size (`SharedSpectra`), so a tick runs at
  most five. A new view gets its first result with the next block. A hidden layer's own
  analysis runs only while its meter is armed.
- A layer that listens to the drums or the held sounds (`sound_part`) always has an analysis of its
  own, also with the shared windows. `SoundParts` (`core/sound_parts.py`) hears the newest 2048 and 512
  samples once every 256 for all of them, from the layers' FFTs when they are made already and else from
  unpadded ones. The bins that a layer's bars read are multiplied by its gains. Its slot is twice as long: the part's bars, then the whole sound's, which
  auto level needs ([ADR-0024](decisions/0024-drums-and-held-sounds.md)).
- `prepare_frame()` returns `None` (skip draw, sleep 1 ms) only until every analyzer
  group has its first result.

PortAudio delivers 256-sample blocks from the USB mic, and blocks as long as the analysis
step from Bluetooth. The callback keeps references to those that fill the analysis window, and the
worker joins them in one fixed buffer. It hands over a window after every
analysis step (256 new samples by default), so longer windows overlap; with the `separate` analysis method, only when all
its samples are new. `sample_generation` counts those hand-overs. The window (512 samples by default) is
zero-padded to an 8192-point FFT. Zero-padding refines
the frequency grid but adds no information. Bar edges divide the active range by the
layer's `frequency_scale`: `log` (`logspace`, the default) or `linear` (`linspace`);
the user picks it and nothing switches it (fft-frequency-projection D-001, D-019).
Each bar's weight comes from the layer's `weight_points` curve (1–16
`{position, weight}` points; position 0–1 along the range under the same scale,
linear between points and flat beyond them) evaluated at the bar's center. Each
bar's floor is `noise_floor_dbfs` plus the `floor_points` offset curve (1–16
`{position, offset_db}` points, ±100 dB, same position rules) at the same center
position, clamped to −120…−20 dBFS (fft-frequency-projection D-015; offsets widened from ±30 dB
by auto-noise-floor D-008). The compiler
stores it once as the plan's read-only float32 `bar_floor`, in raw units, and the
worker subtracts that array before the weights (D-030); the default single 0 dB
point reproduces the old scalar floor bit for bit. Just before that subtraction, an
armed `LevelMeter` takes the bars (`np.maximum` and `np.add` into its own float32
buffers, under its lock); unarmed, it costs one attribute check (D-016). The
`levels` operation reads one layer's projection meter on the listener thread and
converts with the plan's `spectrum_scale`, so readings are in the floor's dBFS.
`core.analysis_plan.projection_layout()` is the one formula for edges, FFT-bin
membership, positions, and weights; `floor_curve_dbfs()` evaluates the floor at those
positions. The compiler uses it, and the snapshot's
`structure.bin_layout` names its inputs and rules for the M5 bin graph
(web-control-refactor D-019–D-023). The page redraws each layer's bars with a
JavaScript copy, `static/js/programs/fft_layout.js`, which a Node test pins to
`tests/fixtures/projection_layout_vectors.json`; a formula change updates both. The
graph's detail view, ticks, and point Hz follow the layer's scale, while its range
strip stays a log 20 Hz–Nyquist overview (fft-frequency-projection D-026). Switching
a layer's scale on the page rewrites its weight points in the draft so each keeps
its Hz (`convertPoints`, D-014, D-028), and its floor points the same way; the runtime
reads positions as sent. Under Noise floor, a floor graph shares the detail view's bar
columns and draws each bar's floor in dBFS, with draggable floor points and a tab for
the base (D-031; it replaced the one-handle floor lane). While it is open on a live
run, the page polls `GET /api/v1/runtime/levels` and draws each bar's mean as a
column and its peak as a tick (D-033), but only while the draft's range, scale, and
aggregation match the running layer's (D-032). Each points list has a "Restore
default" button that writes the descriptor default into that list alone, converted
from log on a linear layer like a scale switch (`fft.restoredPoints`, D-018), and
greys out while the list already equals it (D-035). The default
layer's startup range is zoom preset 0, 100–6300 Hz (`zoom_mode=True`; presets are
100–6300, 80–1950, and 60–14000 Hz). Zoom presets are startup configuration only;
nothing cycles them at runtime.

### Noise-floor calibration

The pure estimator is `calibratedFloorCurve` in `static/js/programs/fft_layout.js`: per
displayed bar, the 90th percentile of its window means plus
`NOISE_CALIBRATION_MARGIN_DB` (5 dB, D-011), clamped to the floor axis; empty bars are
interpolated and narrow dips lifted; then a greedy fit of at most 16 floor points
(within 1 dB under, 1.5 dB over) and a base at the targets' median (D-004–D-007). It
reads raw pre-floor levels (D-002). The thresholds are estimates. With the Pi's
microphone in one quiet room, 2 % of the peak readings were over the calibrated curve
([measurement](benchmarks/pi-check-results.md#drums-and-held-sounds)). Two buttons use it,
each for `NOISE_CALIBRATION_SECONDS` (10 s):

- **Calibrate noise floor**, a box of its own on the Layers page
  ([ADR-0030](decisions/0030-one-noise-floor-calibration.md); `static/js/fft_noise_floor.js`, rules in
  `static/js/programs/fft_room.js`), does all running layers with `noise_floor_from` at `room`, hidden ones too, and sends their floors at once. It polls
  `GET /api/v1/runtime/noise`, which reads each projection's meter once, however many layers
  share it, and the room's level in 60 bands of its own (`AudioProcessor.read_room`), a `band_energy` projection
  made at the first read and idle 2 s after the last. Then it sends one `structure.set` made from
  the running snapshot with only the floors changed, so the draft's other changes stay unsent,
  and saves the room (`matrix_controller/room_noise.py`). Frequency Bars get a curve; Notes and Music Automata
  one number, from the loudest of what they hear. A background that changed meanwhile gives a warning, as with Calibrate layer.
- **Calibrate layer**, in the Noise floor section of a bars layer with its own floor, reads the `levels` meter and writes an
  **unsent draft** to fine-tune (auto-noise-floor D-001). It needs an exact running-layer mapping.

A layer's floor is From the room or My own
([ADR-0031](decisions/0031-noise-floor-from-the-room.md)). `fitRoomFloors` in `static/js/fft_editor.js` runs before each redraw and
writes the draft's floors From the room: `roomFloor` takes the floor of a running layer that `hearing` says hears
the same, or `estimatedFloor` works one out from the saved room. The program ignores `noise_floor_from`.

Because several new floor projections can make the next `structure.set` slow, that action
alone gets the 5 s transport timeout and 4 s transaction deadline (D-010).

## Layers, projections, and structure changes

A layer is a `LayerDefinition(layer_id, layer_type, analyzer_id, visible, settings)`.
What a layer can read from the sound is listed in [analyzers.md](analyzers.md).
Five layer types are registered (`core/layer_types.py`), each with the `label` that the pages show
(Frequency Bars, Notes, Music Automata, Clock, Album Art): `current-bars`, described
here; `notes` (the 12 notes as a grid of letters, bars, or a music staff, `direct` only; [ADR-0032](decisions/0032-notes-layer-type.md)); `music-automata` (factions of cells on one board that the 12 notes or frequency ranges feed, `direct` only;
[ADR-0025](decisions/0025-music-automata-factions.md), [ADR-0026](decisions/0026-automata-frequency-ranges.md), [ADR-0027](decisions/0027-automata-bursts.md), [ADR-0028](decisions/0028-automata-on-the-beat.md), [ADR-0029](decisions/0029-automata-gravity.md)); `clock` (the time of day, `direct` only; it
leases `main-audio` because a layer must name an analyzer, and ignores the result); and
`album-art` (the playing song's cover, `direct` only, below). `current-bars` settings (see
`current_bars_settings_descriptor()`) cover presentation (theme, gradient, overflow,
shadows, peaks, smoothing, dynamic-theme speed/freeze, particles), the layer's analysis
(`sound_part`, `sound_part_strength`, `analysis_method`, `analysis_window`, `window_cycles`), and the projection: `min_freq`,
`max_freq`, `frequency_scale`, `noise_floor_dbfs`, `floor_points`, `aggregation`,
`weight_points`. Every descriptor field carries `help`, a
short `label`, and a `group` from the descriptor's ordered `groups` list; a field
that applies only sometimes carries `shown_when` (`{"field", "values"}`), for
example peak color while `peak_enabled` is on (web-control-refactor D-053).

`album-art` layers and album themes share one `SongFinder` per `AudioProcessor` (`core/song_finder.py`).
It works only while the Song recognition switch allows it (below) and a visible layer's `prepare` calls `want()` each frame: a hidden or
removed layer stops the listening, frees the kept sound, and ends the helper within 5 s.
Its thread has `AudioProcessor.keep_recent` hold references to the last 12 s of captured
blocks (one `deque.append` in the callback, no copy), reads the level four times a
second, and lets `LookupSchedule` choose when to ask: 6 s into a new sound, again after
a gap, and once a minute, backing off after misses and refusals. The sound goes over a
pipe to `core/song_helper.py`, a separate low-priority process with ShazamIO, which
answers with the song and a 64x64 cover ([ADR-0011](decisions/0011-song-lookups-from-the-pi.md)).
The helper runs from `/opt/rgb-matrix-album-art` (`deploy/album-art/install.sh`;
`RGBMATRIX_ALBUM_ART_PYTHON` names another interpreter), gets its source as an argument
because the `daemon` account can't read the checkout, and gets none of the run's
environment. The layer makes one Pillow image per cover and draws it with one `SetImage`.
With `new_only` it stops drawing `new_seconds` after the cover's `album_at`, the time the
finder last found a cover with different pixels.

The switch is saved by the controller (`matrix_controller/song_recognition.py`, off by
default). A launch gets it in `RGB_MATRIX_SONG_RECOGNITION`; a running FFT gets it in the
`song_recognition` runtime operation, which the listener thread answers with the finder's
status. Without it, a direct run looks nothing up. A lookup under way when it goes off
finishes and its answer is dropped.

Identities are deliberately separate (fft-modular-runtime M7 D-001/D-002):

- **capture**: device, rate, channels, dtype, and block size (the window; callbacks deliver
  `callback_size`, 256 samples from the USB mic and 512 from Bluetooth). Exactly one per process;
  never open a second `InputStream` for the same device.
- **transform**: Hann, `block_size`, `fft_size`. The launch has exactly one
  (`AnalyzerRegistry` rejects a second); a layer's own analysis adds its window's, on the same
  capture ([ADR-0012](decisions/0012-analysis-per-layer.md)).
- **notes**: a projection whose `frequency_scale` is `notes` reads the 12 notes (`core/notes.py`,
  [ADR-0013](decisions/0013-notes.md)) instead of dividing its range, and with `keys` every key from C2 up. For the bare values,
  ask for 12 columns, or one for each key. Neither is a choice of a bars layer.
- **projection**: the seven range/weight settings above and the analysis they read. These
  are per-layer, not analyzers. Equivalent projections deduplicate to one `AudioProjection`. The
  primary projection always exists and is never removed.

`OrderedLayerPlan` groups visible layers by projection. Each projection is leased
once per frame no matter how many layers read it. Every layer owns its own
`ScalingProcessor`, visualizer instance, theme, and peaks, so layers don't share
temporal state. When a `structure.set` keeps a layer ID, `ActiveLayerPlan.begin_frame`
copies that layer's auto-level envelope, bars, peaks, hold timers, particles, and theme rotation into the new
plan's layer as it promotes it on the render thread (fft-level-controls D-007,
D-028); a new ID starts fresh.

`structure.set` takes the whole desired structure (web-control-refactor D-015). The
HTTP body of `POST /api/v1/runtime/actions` is `{"run_id": R, "expected_revision": N,
"action": "structure.set", "args": {"output_backend": ..., "colors": {...}, "layers":
[{"layer_id", "layer_type", "analyzer_id", "visible", "settings"}, ...]}}`. The
service forwards it to the child as `{"expected_revision": N, "command":
{"operation": "action", "action": "structure.set", "args": {...}}}`. Snapshot layers
have exactly the document's layer fields, so a client can send them back unchanged.
Every field is required but `colors`, the shared colors, which is the defaults when left out
([ADR-0015](decisions/0015-shared-colors.md)). Layer IDs are unique trimmed strings of at most 64
characters, and there are at most 16 layers (an empty list blanks the panel). Each
layer's `settings` is the complete `current-bars` object. The transaction:

1. **capture** (render thread): check the revision and take the active definition.
2. **compile** (listener thread, off the frame path): validate the document with
   `structure_document_to_definition()`, compile the graph, open a
   `PreparedProjectionPlan`, and compile the layer plan.
3. **activate** (render thread): re-check the revision, swap the plan, commit the
   projection transaction (drop unused views), clear any `launch_error`, and bump
   the revision.

Errors name a path: `structure.layers[i].settings.<field>` for a settings field
(`LayerSettingsError.field`), and `structure.layers[i].settings` for a
sample-rate failure such as Nyquist (`LayerPlanCompilationError.layer_id`).

One 4 s deadline bounds all three steps, inside the controller's structure-specific
5 s transport timeout. Rollback ownership is exclusive (D-018).
The listener rolls back step 2's projections for a validation or compile failure, or
for an activation the render thread never claimed (the bridge cancels unstarted items
under its lock). Once the render thread claims an activation, it alone owns rollback.
It rolls back a failure before the swap, such as a revision conflict, and never rolls
back after the swap, when the candidate's projections are live. If the deadline expires while the render thread is
inside `activate`, the bridge waits `started_grace` (0.2 s) for the real outcome.
After that, the client gets a `timeout`, nothing is rolled back, and the next
transaction gets `busy` until the activation finishes. Only one structural request
may be in flight; another gets `busy`.

The same validator and compiler run once at launch for
`RGB_MATRIX_LAUNCH_STRUCTURE` (D-016), on the render thread before the first frame
and before the listener starts. A failure leaves the default layer and publishes
`{code, message, path}` as `structure.launch_error`. Launch only, a layer theme that
looks like a custom theme (`my_*`) but isn't registered becomes `ocean` first (a rotation leaves it out instead) and is
listed as `{path, layer_id, theme}` in `structure.theme_fallbacks`
(`structural_control.launch_theme_fallbacks`, fft-themes D-013); a live
`structure.set` still refuses it. The next successful `structure.set` clears both.

- `pillow-bulk` forces every layer to `ocean`, overflow on, and no gradient, shadows,
  peaks, or full mode; a document that violates it is rejected with the field path.
- Structure is held only in the running child. A restart without a launch structure
  rebuilds one `current-bars` on the backend from `RGBMATRIX_FFT_OUTPUT_PATH`.

Snapshots (`GET /api/v1/runtime`) contain `protocol_version`, `run_id`,
`visualization_id`, `revision`, `connected`, and `structure`. There are no legacy
`controls` or `state`. `structure` is the active definition (the analyzers with
their launch settings, such as source, sample rate, block size, and FFT size, then
the layers and the shared `colors`), `available_analyzer_ids`, `capabilities` (layer types, the
settings descriptor, `colors` with the shared colors' own descriptor, backend constraints, `actions: ["structure.set"]`, and `limits`),
`bin_layout` (`sample_rate`, `fft_size`, `num_bars`, and the named spacing, bar
center, bar membership, and curve rules of `projection_layout()`), and
`launch_error` and `theme_fallbacks` when there are any. `tools/fft_layers.py` and the web UI must build
from that snapshot, not from hardcoded copies.

## Scaling

`ScalingProcessor.process(bars, now)` returns normalized bars, smoothed bars, and
peak positions, all preallocated arrays reused every call. Each layer's settings
(fft-level-controls M2):

- `auto_level` (default on): one asymmetric envelope on the square of each frame's
  largest raw bar, rising with `auto_level_attack_seconds` (20) and falling with
  `auto_level_release_seconds` (10); scale = `sqrt(envelope) × auto_level_headroom`
  (2), at least 0.05 (D-014, D-024, D-025). Off: scale is the constant 0.3 (D-015).
  The envelope tracks either way (D-027).
- `gain` (0.1–10, default 1.5) multiplies: `bars × gain / scale`, in every draw mode
  and for peaks; overflow is on/off only (D-001, D-002, D-021).
- `smoothing_rise_seconds`/`smoothing_fall_seconds` are time constants (both default
  to 0.2 s);
  `peak_hold_seconds` and `peak_fall_rate` (panel heights per second) time the peaks
  (D-023).

Each call turns every time constant into `1 − exp(−dt/τ)` from the monotonic-clock
interval since the layer's previous call, clamped to 0.25 s; a fresh layer's first
call advances 1/86 s (D-008, D-026). A peak marker that re-catches a slowly falling
bar does so only on a call, so that cycle's phase depends on the call rate.

## Rendering (`direct` backend)

`BarsUnifiedVisualizer` owns standard versus overflow bars, uniform versus per-pixel
gradient, bars on/off (peaks-only), shadows, and full-screen crossfade mode.
`visualizers/peaks.py` draws the peak overlay with the layer's own theme. The old
debug gradient and legacy layered mode no longer exist.

## Themes

Themes implement `BaseTheme.get_color()` and may override overflow and peak colors.
Dynamic themes add speed, reseed, and freeze. `get_theme()` returns a new instance
each call, and dynamic state lives on that instance, so each layer animates
independently. The seven original themes are hand-coded in `themes/gradients.py`.
Newer themes are data: `themes/color_stops.py` turns a validated definition (color
stops on the `height` or `column` axis, plus optional per-overflow-layer stops) into
a `ColorStopTheme` subclass, and each instance builds 256-entry lookup tables with
the brightness boost applied, so a pixel costs a clamp and a lookup (fft-themes
D-004). The boost is each layer's `brightness` (0.1–1.0), passed to `get_theme` when
the layer's presentation is compiled. `BaseTheme.get_peak_color` scales the `white`
and `contrast` peaks by it too (fft-frequency-projection D-017). Pillow-bulk fixes
it at 1.0, because it paints every layer from one table compiled from layer 0's
theme (D-038). The color-stop built-ins (six `vice_*` and five Default themes) live in
`themes/palettes.py`.
Themes whose colors change while they show extend `LiveTheme` (`themes/live.py`): the
presentation calls `update(colors, now)` each frame, and the theme swaps its 64-entry
tables whole, fading in 0.05 s steps when it has a fade. The four `album*` themes
(`themes/album.py`) follow the playing song: the presentation also calls `SongFinder.want()`,
and the finder's thread works the colors out once per song (`core/album_palette.py`).
`notes` and `notes_chord` (`themes/notes.py`) follow one `NoteColors` per plan
(`core/note_colors.py`), which leases a 12-column notes projection of its own at most 30
times a second; the registry keeps that projection while a visible layer uses it, and
`adopt_state` carries the colors over an edit ([ADR-0014](decisions/0014-color-from-notes.md)).
A layer with `rotation_enabled` gets a `RotatingTheme` (`themes/rotation.py`) in place of its
theme. Its `Rotation` counts, by the layer's clock or by the cover the `SongFinder` holds, and
between changes the object hands every call straight to the theme that shows. During a fade
two themes with the same `gradient_axis` blend, and any others dip through dark, so there is
always one axis to draw lines along. A change that comes during a fade waits for its end. `adopt_state` keeps
the place and the fade over an edit, unless the layer's Theme itself changed.
The four `display_*` themes stand for parts of the document's `colors`
([ADR-0015](decisions/0015-shared-colors.md)). Each compiled plan has one `SharedColors`
(`core/shared_colors.py`), with one `Rotation` that its layers share and one `PartSource`
(`themes/parts.py`) per theme. A layer's Color 1 is its own instance of the theme; Colors 2 to 4
take their tables from the source, which turns the theme's colors round the wheel once, or again at
most every 0.05 s for a theme that moves.
With `source` set to `map` the one source is the `ColorMap` (`themes/color_map.py`,
[ADR-0016](decisions/0016-color-map-steering.md)), which gives all four. It holds a `State`, the moves
of the bars' two colors, of the turns of Colors 2 to 4 (`themes/harmony.py`), of the bottom's dimming, and
of the blend's three places,
which `color_steering.py` replaces between frames for a `colors` operation; `OrderedLayerPlan`
hands it to the next plan in `adopt_state_from`, whether or not a layer shows it.
The map's `shift` is the music's ([ADR-0017](decisions/0017-music-moves-the-colors.md)). With an influence
set, the plan's one `ColorMotion` (`core/color_motion.py`) leases a 16-column projection of the launch's
spectrum at most 60 times a second and replaces the shift when the change can be seen; the map then works its colors
out again, one of the four a frame, and the overflow layers' only when a bar overflows. With no influence, or no visible layer with a part, the projection isn't there,
unless a rotation goes on at big moments: the same `ColorMotion` counts them (`Moments`), and `Rotation` compares the count.
Each effect comes back or stays ([ADR-0018](decisions/0018-big-moments-and-staying.md)). A big moment that stays turns the
`State` itself (`turned_round`). `State.placed` counts the colors someone picked, and what had stayed starts again from there.
With the beat's pulse on, or big moments that wait for a beat, `ColorMotion` also has a `BeatClock`
([ADR-0021](decisions/0021-beat.md)). It asks the capture's one `BeatTracker` (`core/beat_tracker.py`) for the beat,
which keeps that running in the analysis worker, and counts on between two results. The pulse is part of the map's shift, but
not of `ColorMotion.steady`, which the page gets.
`ColorMotion` also adds the angle of a `ColorDrift` ([ADR-0022](decisions/0022-colors-wander-or-jump.md)), which needs no sound.
Adding a theme means defining it (a class, or a `color_stop_theme(...)` in
`palettes.py`) and registering it in `themes/registry.py`; `test_fft_catalog` then
prints the command that regenerates the page catalog. Only the FFT process validates theme names (`core/layer_plan.py`); the
controller holds no theme list. Custom `my_*` themes are FFT's program config file
(`themes/custom.py`, fft-themes M2): FFT registers them at startup from
`RGB_MATRIX_PROGRAM_CONFIG` or `config/custom_themes.json`, and the web service checks
saved files with the same parser, importing it as `my_programs.fft_program.themes.custom`
(the themes package uses relative imports, D-007). They are loaded at launch only. A
custom theme registers under its ID (`name`); its optional `display_name` is checked by
the parser but not registered, so the child and its snapshot only ever use the ID and the
pages read names from the saved file (quick-items D-016, D-019).

## State and configuration

1. Dataclass defaults in `config/settings.py`.
2. Optional startup JSON via `--settings` (direct CLI only; not web-exposed).
3. Optionally, a launch structure (`RGB_MATRIX_LAUNCH_STRUCTURE`, set only by the
   supervisor from `POST /api/v1/run`).

Nothing is persisted by the FFT child. `runtime_state.json`, the keyboard controls,
and `silence_threshold` were removed in web-control-refactor M1 (D-011). Saved
configurations are scenes in the web service (M3): a stored layer `structure` with no
analyzer settings (fft-analysis-window D-004). The FFT page loads one into its draft, reconciled with the current
descriptor (missing settings take defaults, removed ones are dropped; D-064), and
sends it as an ordinary launch or `structure.set`, so the child stays strict.

Layer settings, bounds, and defaults live in `core/layer_plan.py`
(`current_bars_settings_descriptor()`, `normalize_current_bars_settings()`). The FFT
page renders the descriptor from the snapshot while FFT runs, and from
`matrix_controller/static/fft_catalog.json` while it is stopped (web-control-refactor
D-049). That file has the snapshot's `structure` shape (analyzer facts with the
sample rate assumed at 44.1 kHz, the default layer, the capabilities) and is
generated from this code; `tests/test_fft_catalog.py` fails when it is stale. To
change a layer setting, follow the
[settings-field change pattern](development.md#change-patterns).

## Hardware boundary

Renderers need only `Clear()`, `SetPixel()`, and (for `pillow-bulk`) `SetImage()`, so
the tests use fake canvases. The native binding isn't on PyPI and must be built for
the Pi's Python.
