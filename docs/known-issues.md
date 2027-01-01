# Known Issues and Traps

Re-check an item before relying on it, and update this file when a change fixes or
adds one. Deferred fixes that have a write-up link to the [roadmap](roadmap.md).

## FFT runtime: open defects

- **Test-order coupling.** `tests/test_fft_layer_plan.py` installs a bare
  `sounddevice` stub (hardening item 3 of the archived runtime-control hardening note);
  see the [roadmap quick item](roadmap.md#quick-items).

## FFT runtime: limits by design

- One capture per process. Never open a second `InputStream` for the same device. A layer's
  own analysis reads the same capture, at the same step
  ([ADR-0012](decisions/0012-analysis-per-layer.md)). The launch's analysis always runs,
  even when no layer reads it.
- Music automata's hit detection was tuned at a 512-sample window. Overlapping windows
  change less from one to the next, so long windows hide short hits. On the synthetic
  track (Mac), treble hits found of 149: 127 at 512, 110 at 1024, 104 at 2048, 9 at
  4096, 0 at 8192; the `separate` analysis method found 34 and 8 at the last two. Bass stays at 57–58
  of 58. Those runs and its tests use a 512-sample step, not the default 256. Not fixed: that layer is an exploratory step, and new analyzers should
  choose their own window.
- Four layer types: `current-bars`, `music-automata`, `clock`, and `album-art` (the
  last three `direct` only). Ranges are
  per-layer projection settings, not separate analyzers
  ([ADR-0003](decisions/0003-one-capture-one-transform.md)).
- Every FFT change goes through a whole `structure.set` document. Layers that keep
  their ID keep their level, bars, and peaks; there are no per-control live edits
  (responsive live editing was dropped 2026-12-02; [ADR-0005](decisions/0005-whole-structure-updates.md)). The
  `dynamic.reseed` and theme-cycle actions were dropped, and no layer setting replaces
  reseed.
- One non-finite FFT frame would leave a layer's auto-level envelope and bars NaN
  for good. This was true of the old scaler too. Since fft-level-controls M2 the
  NaN state also survives a `structure.set` that keeps the layer ID. No NaN source
  is known: the analyzer takes finite float32 audio through `rfft` and `abs`.
- A `--settings` JSON with retired sensitivity keys loads with a printed note:
  `low_freq_weight`/`high_freq_weight` become `weight_points` and
  `silence_threshold` is dropped (web-control-refactor D-022). One with the retired
  `scaling.sensitivity_scalar` or `overflow.multiplier` fails at startup with a
  `TypeError` naming the key (fft-level-controls M1); replace them with
  `scaling.gain` by hand.
- `main.py` gives NumPy's math library one thread, but a script that runs the analysis another way doesn't. Set
  `OPENBLAS_NUM_THREADS=1` before it imports NumPy, above all with several processes: on the Mac, six that rendered a layer
  on the drums hadn't finished one 14 s song each after six minutes, and with one thread each took seconds.
- In a `--telemetry-out` run, `analyzed_published_fraction` and `published_content_fps` count the
  primary default projection, which stays empty while no visible layer uses it. The live
  `published_content_fps` of the service counts every analysis that published bars. Unique FPS
  and result age follow the first visible bars layer's own range.
- Measured on the Pi (M7, 2026-11-22): two projections miss the ~9.9 ms refresh
  about 35% of frames, against about 8% for two layers on one projection. Swap FPS
  was 78.5 (`direct`) and 71.4 (`pillow-bulk`), below the 90 target; the user
  accepted it visually. A per-bar Python loop in the analysis was the main cost: at
  `5d579bf` three projections took 7.0 ms of every 11.6 ms block on the Pi, and three
  layers ran at 64 FPS against 84–92 for one. One call now combines all the bars
  (191 to 6 µs for three on the Mac); the Pi hasn't been measured since.
- With default weights (0.45→10) and the retired noise floor 0.3 (after weighting), a
  2–6.3 kHz projection rarely cleared the floor on noise-like content. Since
  fft-level-controls M3 the floor is −65 dBFS before weighting, which is higher than
  before for a projection's heavily weighted top end and lower for its bottom end.
  Not yet seen on the panel (M5).
- Every object in a runtime command is capped at 64 fields (`MAX_RUNTIME_CHANGES`,
  `matrix_controller/web_service.py`), and a layer's settings are one object, so
  the 53 `current-bars` settings count toward it. The 64 KiB launch structure
  (32 until 2026-12-30) is about as near: 16 layers at their longest use 62 KB, and each new
  setting adds up to about 0.5 KB. A running FFT's snapshot must fit a 128 KiB frame (64 KiB until
  2026-12-30): descriptions of the settings take about 40 KB of it, those layers 62 KB, and
  custom themes the rest ([roadmap](roadmap.md#send-descriptions-once-not-with-every-status)).
  `test_web_service`'s largest-structure test builds from the catalog and fails first
  when a new setting would cross the field cap or the 64 KiB launch structure.
- No audio source-loss detection or reopen. A dropped mic or phone can freeze or stop
  the FFT (source-loss handling was dropped 2026-12-02).
  There is never a silent fallback to another source.
- The callback reads `indata[:, settings.audio.channel]` from a one-channel stream,
  so `AudioSettings.channel > 0` indexes past the array.

## Stale or broken code outside the active path

- `bars_dual` is registered but reads `settings.dual`, which doesn't exist. Nothing
  selects it.
- `load_settings()` ignores unknown groups in old JSON files, including the removed
  `layers` group.
- `my_programs/fft_program/docs/configuration.md` and `troubleshooting.md` still
  mention `--visualizer`/`--list-visualizers`, and several pages have old
  defaults or theme names. Trust `main.py`, `matrix_app.py`, `settings.py`, and
  `runtime_control.py`.
- `tools/pi/pi_cycle.py measure-split` (and `tests/test_pi_cycle_measure.py`) is
  report-only tooling for the matrix-process split that was measured, rejected, and
  removed (`276dbaf`). Don't use it as a general measurement command.

## Entry-point and test traps

- The root launcher and the controller config use 64×64 and GPIO slowdown 2. Direct
  `main.py` falls back to `MatrixApp` defaults: 32 rows, 64 columns, slowdown 1. Pass
  matrix flags explicitly
  ([L-011](lessons.md#l-011-state-every-matrix-flag-entry-points-disagree-on-defaults)).
- `python -m unittest discover -s tests` reports one error,
  `test_fft_audio_source...test_portaudio_host_failure_is_a_public_bounded_error`.
  It's an import-order artifact of `sounddevice` stubs; the module passes alone.
  Treat any *other* failure as real.
- `main.py` catches initialization errors and exits 1. Runtime errors are printed and
  re-raised; the `finally` block still clears the matrix.

## Repository and deployment traps

- `.gitignore` excludes all of `rpi-rgb-led-matrix/`. Launcher results can include
  its samples, but a clean clone won't have it. Its `.so` files are AArch64 builds
  and prove nothing about another host or Python.
- `sorts`, `system_info`, and most standalone demos import upstream `samplebase` via
  path manipulation. Moving them or installing only this repository breaks imports.
- `docs_external/cheatsheet.txt` holds machine-specific addresses. Confirm the
  current host instead.
- Portable provisioning is deferred. There is no installer; the systemd units assume
  the current Pi's paths and existing passwordless `sudo -n`.
- Bluetooth input depends on the installed `deploy/bluetooth-audio` bridge and on
  desktop autologin for the PipeWire user session. Phone reconnect can take more
  than 15 s. See [`my_programs/fft_program/docs/bluetooth_audio.md`](../my_programs/fft_program/docs/bluetooth_audio.md).
- The Bluetooth loopback gives both sides one format, set by the first to open. The
  FFT captures `int32` to match the bridge's S32LE (D-074, `a513643`). Both orders
  work on the Pi: phone first (M5 slice 4), and FFT first right after a reboot with
  the sink not yet started (web-control-refactor M6, `fc70aff`).
- A PipeWire node in `error` stays there: the bridge sink failed once
  (`Start error: Invalid argument`) and refused every later stream until
  WirePlumber restarted. Restart it only with the loopback capture free (FFT
  stopped or on USB mic). WirePlumber probes each card at start, and a card whose
  capture FFT holds drops out of PipeWire until the next restart (the iMM-6C too,
  harmlessly: FFT reads it through ALSA). The same applies to rerunning the bridge
  installer. Recovery steps: `bluetooth_audio.md`, "Panel dark while the phone
  plays".
- Twice during the M5 slice 4 try, with a healthy sink, the phone's stream stopped at
  BlueZ transport `pending` and never started until Disconnect and Connect. Cause
  unknown.
- The Bluetooth list shows every paired BlueZ device as a phone (a paired mouse
  appears with Trust and Connect); the backend doesn't check device class or
  profiles.
- Dropped matrix children keep supplementary gid 0
  ([quick-items M6](plans/quick-items/SCOPE.md#m6-dropped-root-group)).

## Web-service and network-control limits

- HTTP only. Browser actions use a host-only HttpOnly cookie, API clients a bearer
  token, and both travel in plain text. Bind beyond loopback only on a trusted LAN
  and never expose port 8080 to the internet.
- `000000` is accepted as an extra pairing code (`TEMPORARY_FALLBACK_PAIRING_CODE`
  in `web_service.py`). It is permanent by user decision (web-control-refactor
  D-013, 2026-11-23), despite the constant's name, and the pages must not mention
  it. LAN membership is therefore the effective pairing boundary for visualization
  control; network administration still needs the admin token.
- Visualization control is open to anyone on the LAN while
  `access.require_pairing` is `false` (the shipped config, web-control-refactor
  D-036). So are the private reads, Flight Tracker's home file and
  `GET /api/v1/runtime`, which give the home location exactly (quick-items D-026).
  Cross-site mutations are refused (`Origin` must match `Host`), and every request's
  `Host` must name the controller ([ADR-0006](decisions/0006-lan-control-access.md)).
- A name other than an IP, `localhost`, the hostname, or `<hostname>.local` gets 421
  until it is added to `access.allowed_hosts`, for example a router's
  `raspberrypi.lan`. The hostname is read at startup, so a rename needs a restart.
- GET list/status/matrix-settings/program-file endpoints are unauthenticated by design.
- Matrix and process parameters are launch-time only. Changing one means another
  `run`, which fully stops the current child first. A matrix-settings save applies
  only at each program's next launch.
- `launch_rgbmatrix.py` reads the config file's `matrix` block, not the web matrix
  settings, so a CLI launch can use different panel values than a web launch. It
  also ignores saved program config overrides: a CLI Graph Traversal run uses the
  tracked colors.
- The web service can't start on the Mac as is: `boot_code` reads Linux's
  `/proc/sys/kernel/random/boot_id`. M4's browser check used a scratch launcher that
  substitutes a boot ID.
- The fallback AP and recovery button are installed on the current Pi, but an
  attended LAN-to-AP transition and real button press haven't been tested. There is
  no captive DNS; use the fixed setup URL.
- The recovery button uses BCM GPIO 19 because it's free under `adafruit-hat` and
  `adafruit-hat-pwm`. Other mappings or hardware need a pin-conflict review first.
- `adafruit-hat-pwm` exits at startup if `snd_bcm2835` is loaded, leaving the panel
  dark. `dtparam=audio=off` alone doesn't stop the module loading; the
  `deploy/onboard-audio-off` blacklist does. Nothing in the controller detects this
  ahead of launch.
- Registry matrix options cover the common launcher flags, not every upstream
  `SampleBase` flag.
- `/api/v1/status`'s `runtime_control.connected` is lazy: the supervisor accepts the
  child's control connection only on the first runtime request
  (`RuntimeControlServer._connection_or_accept`), so it reads `false` until someone
  asks, even while the child is serving. Don't wait on it; request the snapshot (the
  FFT page does, since `39925cf`).
- The FFT page's Bluetooth status (web-control-refactor M5 slice 4, D-065) is read
  once when the page opens, every 5 s while the analyzer row is open, and every 1 s
  while the pairing window is open. With the row closed, its summary ("*phone*
  streaming") can be stale until the row opens or the page reloads.
- The FFT page fetches the list of scenes and saved layers when it opens, after its own
  actions on them, when it is shown again, and when another tab of the same browser
  announces a change (D-062; fft-authoring-workflow D-037, D-040). It doesn't poll, so
  one saved, renamed, or deleted on another phone doesn't show while the page stays in
  view; acting on a stale entry answers 409 or 404, which the page reports.

## Testing gaps

The hardware-free suite uses fake processes, sockets,
canvases, backends, and `sounddevice` stubs. There is no CI, packaging metadata, or
automated hardware suite. Passing tests don't prove native imports, PortAudio, sudo,
systemd, privilege drop, GPIO timing, audio content, or panel output. Those are T3
only ([validation tiers](development.md#validation-tiers)).

The page JavaScript's pure rules (`js/model.js`, `js/programs/*.js`) have Node tests;
its DOM code (`program.js`, `fft_editor.js`, `fft_graph.js`,
`fft_preset_controls.js`, `fft_bluetooth_controls.js`, `file_editor.js`, `home.js`) has none and is checked only in a browser against the Pi
(web-control-refactor D-067).
