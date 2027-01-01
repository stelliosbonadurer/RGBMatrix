# Development Workflow

## Environment assumptions

The target is a Raspberry Pi driving a HUB75 panel through the `rpi-rgb-led-matrix` native library, commonly with an Adafruit HAT/Bonnet. The FFT dependency file (`my_programs/fft_program/requirements.txt`) installs:

```text
numpy>=1.20.0
sounddevice>=0.4.0
Pillow>=9.0.0
```

`sounddevice` also requires a functioning PortAudio/input-device setup. `rgbmatrix`
must be built and installed separately. The `bluetooth` audio source also needs the
`deploy/bluetooth-audio` bridge installed on the Pi
([`my_programs/fft_program/docs/bluetooth_audio.md`](../my_programs/fft_program/docs/bluetooth_audio.md)). Repeatable portable provisioning is deferred.
Its plan wasn't carried over when the agent docs moved to this repository. Before
resuming that work, read its last version by running
`git show 6da4e64:docs_agents/plans/portable-deployment.md` in the source repository.

Imports in the FFT app are script-oriented. `main.py` adds both its own directory and
the repository root to `sys.path`. Internal modules use top-level names such as
`config`, `core`, and `themes`, and also import `matrix_controller.definitions` and
`matrix_controller.runtime_transport`. Running the file directly works; importing it
as a conventional package from the repository root may not. Tests reproduce the same
path setup.

## Mac test environment

Hardware-free tests run on the Mac in a project virtual environment that matches the
Pi's versions: Python 3.11, NumPy 1.24.2, and Pillow 9.4.0. The pins are in
`requirements-test.txt` at the repository root. Set it up once, from that root:

```bash
python3.11 -m venv .venv
.venv/bin/python -m pip install --only-binary=:all: -r requirements-test.txt
```

`--only-binary` makes the install fail if a prebuilt wheel is missing, instead of
trying to compile NumPy.

Before running a tier, run `source .venv/bin/activate` so that `python3` is the venv's
interpreter, or call `.venv/bin/python` directly. The Mac's own `python3` is Homebrew
3.14 with no NumPy, so the FFT tests fail at import without the venv. `.venv` is
ignored by git.

- Python 3.11 matches the Pi's 3.11.2, so code that needs 3.12 or later fails here
  first. The venv needs a 3.11 interpreter but not Homebrew's in particular.
- When the Pi's packages change, update the pins in `requirements-test.txt` and
  rerun the `pip install`.
- `tests.test_web_pages` runs the page JavaScript tests (`tests/js/*.test.mjs`) with
  `node --test`; it needs Node 22 or newer (Homebrew's `node` on the Mac) and skips
  without it. Nothing else in the suite uses Node.
- The environment doesn't include `sounddevice` or `rgbmatrix`. The FFT tests that
  import the audio code install their own `sounddevice` stub, the others never import
  it, and no test imports the native binding. Real
  audio input, the matrix binding, GPIO timing, and the panel stay T3-only. The
  library versions match the Pi's, but the builds don't: the Pi's are AArch64 Linux
  builds.

### Local page smoke check

To look at the controller pages in a browser without the Pi, run the web service on
loopback with throwaway state. macOS has no `/proc/sys/kernel/random/boot_id`, so the
launcher line stubs the boot id; nothing in the source changes. From the repository
root, with `S` a new empty directory outside the repository (the
`verify-rgbmatrix-local` skill automates this):

```bash
S=$(mktemp -d)
RGBMATRIX_STATE_DIR=$S RGBMATRIX_RUNTIME_DIR=$S .venv/bin/python -c '
import sys, matrix_controller.boot_code as boot
boot.current_boot_id = lambda *_args: "local-smoke"   # macOS has no /proc boot_id
from matrix_controller import web_service
sys.argv = ["web_service", *sys.argv[1:]]
raise SystemExit(web_service.main())
' --config config/matrix-controller.json \
  --port 8765 --no-sudo --no-boot-display --boot-code-file $S/boot-code \
  --library-file $S/library.json --preset-file $S/presets.json --mood-file $S/moods.json --room-noise-file $S/room-noise.json --matrix-settings-file $S/matrix-settings.json \
  --song-recognition-file $S/song-recognition.json \
  --program-files-dir $S/program-files --frame-rate-log-file $S/fft-frame-rate.jsonl
```

`--config` loads the same file the Pi's systemd unit passes. Without it the service
silently uses built-in defaults: for example, the matrix settings show
`adafruit-hat` instead of the configured `adafruit-hat-pwm`.

Then open `http://127.0.0.1:8765/programs/fft`. Stop it with Ctrl+C and remove `$S`.
For scripted, repeatable runs with screenshots, use the `verify-rgbmatrix-local`
skill (`.claude/skills/verify-rgbmatrix-local/`), which wraps this launch.
Tried at `78f065b` (fft-analysis-window M4): `/healthz`, the FFT page and its
scripts, `/api/v1/status`, and `/api/v1/presets` answer 200, and
`/api/v1/visualizations` carries the `analysis_window` spec, so the stopped page can
draw its Analyzer row and scenes.

It shows only the stopped page: rendering, drafts, unsent changes, Restore defaults,
and scene save/load and layer save/add against the throwaway store. Don't press Launch: the Mac has no
`rgbmatrix` binding or audio input, so the child fails. Live values (running window,
sample rate, levels) and anything on the panel still need the Pi.

## Useful commands

List everything the launcher currently recognizes:

```bash
python3 launch_rgbmatrix.py --list
```

Inspect the exact launch command without sudo or hardware access:

```bash
python3 launch_rgbmatrix.py \
  --program my_programs.fft_program.main \
  --no-sudo \
  --dry-run
```

List the cellular-automata library (no panel needed), or print a launch (program
flags follow `--program` directly; the launcher passes unknown flags through, and a
`--` would reach the program and be refused):

```bash
python3 my_programs/cellular_automata/main.py --list-patterns
python3 launch_rgbmatrix.py --program my_programs.cellular_automata.main \
  --no-sudo --dry-run --automaton cyclic --seed 1
```

On the Pi, `--timing-out PATH` writes per-generation update, draw, and swap times
and a summary (p50, p95, max, generations per second) when the run ends;
`my_programs.cellular_automata.legacy_baseline` times the legacy Life script the same
way. The measurement procedure (never run yet) is the cellular-automata
[Pi test sheet](benchmarks/cellular-automata-pi-test-sheet.md).

Compile-check tracked Python code without importing hardware/audio modules:

```bash
python3 -m compileall -q launch_rgbmatrix.py matrix_controller matrix_network tools tests \
  my_programs/fft_program my_programs/dsa_visualizations my_programs/cellular_automata \
  my_programs/network_watcher my_programs/flight_tracker my_programs/*.py
```

Run the hardware-free contract, supervisor, and loopback HTTP tests:

```bash
python3 -m unittest discover -s tests -v
```

On a configured Pi, the normal launch is:

```bash
python3 launch_rgbmatrix.py --program my_programs.fft_program.main
```

Direct launch is also supported:

```bash
sudo -E python3 my_programs/fft_program/main.py \
  --led-rows=64 \
  --led-cols=64 \
  --led-gpio-mapping=adafruit-hat \
  --led-slowdown-gpio=2
```

`--list-themes` still imports NumPy and `sounddevice`, but exits before matrix
initialization. `--audio-source usb-mic|bluetooth` selects the input (default
`usb-mic`, which uses `AudioSettings.device`, currently `iMM-6C`).
There are no keyboard controls, so direct and supervised runs behave the same (the
old `--non-interactive` flag is gone). Set `RGBMATRIX_FFT_OUTPUT_PATH` to
`direct` (default) or `pillow-bulk` to pick the startup backend. There is no
`--visualizer`, `--list-visualizers`, or `--preset` flag.

For web-service/API commands and boot installation, use
[operations/web-service.md](operations/web-service.md).

## Quality (PWM) mode

The Bonnet has the GPIO4–GPIO18 anti-flicker jumper soldered (2026-11-23), so OE
can use the hardware PWM pulser. The switch is `matrix.led_gpio_mapping` in
`config/matrix-controller.json`: `adafruit-hat-pwm` (current) or `adafruit-hat`.
The controller, `pi_cycle check`, and `launch_rgbmatrix.py` all read it. With the
jumper in place, either value is electrically safe; the library sets GPIO 4 and 18
to inputs before choosing.

`adafruit-hat-pwm` needs the onboard audio driver absent: the library exits if
`snd_bcm2835` is in `/proc/modules` (`lib/gpio.cc:673`). The Pi has
`dtparam=audio=off` (backup `/boot/firmware/config.txt.bak-20261123`) and the
`deploy/onboard-audio-off` blacklist; the 3.5 mm jack is gone, USB mic, Loopback,
and HDMI are unaffected, and the USB mic is now ALSA card 2 (selected by name).
Switching back to `adafruit-hat` needs only the config change. Run
`deploy/onboard-audio-off/uninstall.sh` only after that.

## FFT layer configuration tool

`tools/fft_layers.py` configures the active FFT for exactly one
through eight `current-bars` layers through the public runtime snapshot and
`structure.set` HTTP action. It is a thin client of the same revision-checked
surface intended for the web UI; it does not construct a private startup plan.
`direct` is the default, while `pillow-bulk` remains an explicit choice.

Run it where the controller token file is available, normally on the Pi:

```bash
python3 tools/fft_layers.py --layers 4 --dry-run
python3 tools/fft_layers.py --layers 8 --backend pillow-bulk
```

The tool reads layer types, analyzer IDs, settings defaults and backend constraints,
backend choices, and the layer limit from the live snapshot. It sends one complete
document, which replaces the whole layer list atomically (first layer ID
`current-bars`, then `layer-2`, ...) and resets layer-owned presentation history. It never
prints the API token. `--base-url` and `--token-file` can target another authorized
controller without changing the request contract.

Every generated layer gets the same settings. For different ranges or presentation
per layer, post your own `structure.set` document with full settings for each layer.
Take the run ID, revision, current layers, and settings descriptor from
`GET /api/v1/runtime`. The document shape and transaction are in
[internals.md](internals.md#layers-projections-and-structure-changes); the
validator is `structure_document_to_definition()` in `structural_control.py`. A
launch can carry the same document as `structure` in `POST /api/v1/run`.

## FFT telemetry

`my_programs/fft_program/core/telemetry.py` records exact per-frame timings for one
bounded run of `main.py`. It is off unless `--telemetry-out` is given. When it is off,
the frame loop holds `None` and does no telemetry work or allocation. When it is on,
the program runs for the settle period plus the duration, then exits. Runtime-state
saves are skipped during the run. The flags, defaults, and validation are
`add_telemetry_arguments()` in `core/telemetry.py`.

The flags exist only on the FFT parser. The web controller doesn't offer them, and
the supervisor never passes them. Configuration errors exit with code 2 before state,
audio, or the matrix are touched.

The output backend still comes from `RGBMATRIX_FFT_OUTPUT_PATH` and is recorded as
`output_mode`. Commits before this change were configured by
`RGBMATRIX_FFT_STEP6_*` environment variables. Any such variable now aborts startup,
so use the flags on current commits. Write runtime output under `/run` on the Pi (see
T3 below).

The summary JSON is schema `rgbmatrix-fft-telemetry`, version 3. Version 2 was the
Step 6 recorder's version 1 output with the `schema` name added. Version 3 adds
`audio`, so the [Pi cycle](#pi-cycle-scripts) result-age gate can be stated in
audio blocks. The keys are pinned by `EXPECTED_KEY_TREE` in
`tests/test_fft_telemetry.py`.

The `.npz` and `.json` are published together, or neither is. A failed write
removes partial files, and `main.py` exits with an error after clearing the panel.

## Pi cycle scripts

`tools/pi/pi_cycle.py` deploys, checks, and restores a commit on the
Pi from the Mac. It uses the standard library only, so the system `python3` is
enough. Each command sends `tools/pi/remote.py` to the Pi's `python3 -` over SSH
stdin. Nothing is installed on the Pi, and the gates always come from the Mac's copy
of the tool.

```bash
python3 tools/pi/pi_cycle.py status            # pi-status: read-only
python3 tools/pi/pi_cycle.py deploy <sha>      # pi-deploy
python3 tools/pi/pi_cycle.py check <sha>       # pi-check, with the defaults below
python3 tools/pi/pi_cycle.py check <sha> --modes direct \
    --duration 30 --settle 5 --max-samples 100000
python3 tools/pi/pi_cycle.py check <sha> --analysis-window 2048
python3 tools/pi/pi_cycle.py check <sha> \
    --run-plan usb-mic:direct:60:512,usb-mic:direct:60:8192
python3 tools/pi/pi_cycle.py restore <ref>     # pi-restore
```

**Target.** The Pi is `--host`, else `RGBMATRIX_PI_HOST`, else the user@host (and
port) of the `pi` git remote. The checkout path is `--checkout`, else
`RGBMATRIX_PI_CHECKOUT`, else the remote's path, else `~/rgb_Matrix`. A relative path
is relative to the SSH user's home. `deploy` pushes to an `ssh://` URL built from that
same destination and path, so the repository it pushes to is the one it checks out.
No hostname is committed.

| Command | What it does |
| --- | --- |
| `status` | Read-only, with no sudo. Reports service state, `/healthz`, HEAD and whether it's detached, `git status --porcelain`, temperature, `get_throttled`, `system_info` processes, and the FFT venv's numpy and Pillow against `requirements-test.txt` (drift is flagged, not fatal). |
| `deploy <sha>` | Resolves the commit on the Mac and runs `git push <target> +<sha>:refs/heads/deploy`. This is a force push: `deploy` is a scratch ref that may move backward, and the Pi's reflog keeps its old value. On the Pi it refuses a dirty tree before stopping anything, then stops the service, runs `git checkout --detach`, and starts the service. SIGHUP/SIGTERM are ignored between the stop and the start. It waits up to 30 s for `/healthz` and prints the previous SHA. |
| `restore <ref>` | The same Pi-side checkout without a push. The ref is resolved on the Pi, so `archive/pi-snapshot-20261120` works. If the Pi is already at the ref but the service isn't active, it starts the service, so `restore <current sha>` also recovers a stopped service. |
| `check <sha>` | Resolves `<sha>` on the Mac, so `HEAD` or a branch name means the Mac's commit. It requires the Pi to be detached at that commit with a clean tree, and it doesn't deploy. The source id is the Pi's full HEAD. The FFT command is the controller's own `build_argv` from the checkout's `config/matrix-controller.json` (`sudo -n -E`, the venv python, LED flags, FFT defaults), with the `--telemetry-*` flags added. It stops the service and runs each mode in the foreground, in its own process group. A run that overruns gets SIGINT, then SIGTERM, then SIGKILL, sent to the whole group as the supervisor does. Afterward it always restarts the service and confirms `/healthz`, even after a failure, timeout, exception, SIGTERM/SIGHUP (further signals are ignored during the restart), or a dropped SSH session. The one exception: if `pgrep -af fft_program/main.py` still finds an FFT process, it leaves the service stopped and exits 3, so two programs never drive the panel. Then it evaluates the gates and prints a Markdown table. |

`check --run-plan source:mode:seconds[:window],...` runs a mixed sequence (for
example `usb-mic:direct:60,bluetooth:direct:90`) in place of `--modes` and
`--duration`, under one service stop.

**Launch structure** (music-automata D-021). `check --launch-structure FILE` launches
every run with that layer structure (the JSON a scene or `structure.set` uses),
through `RGB_MATRIX_LAUNCH_STRUCTURE`. The Mac refuses (exit 2) a file that isn't a
plain JSON object of at most 64 KiB compact. The structure is kept as
`launch-structure.json` in the evidence and named in the table header. A rejected
structure falls back to the default bars layer, so each run also has a
`launch_structure_applied` gate on the run log's "Applied the launch layer structure"
line. Telemetry's result age and unique FPS follow the result the frame shows: the first
visible bars layer's, on its own range, or without bars the first one the frame reads. A
scene with no visible layer has neither, so `result_age_p95` fails and means nothing.

**Analysis method and step.** `check --analysis-method separate` (or `overlapping`) and
`--analysis-step 256` (or `512`) replace the controller argv's values for every run, and
refuse a checkout without the option. A 256-sample step is held to the 512 step's limits:
47.5% of its analyses (as many a second as 95% at 512) and a result age under 23.22 ms.

**Analysis window** (fft-analysis-window D-017). `check --analysis-window N` replaces
the controller argv's `--analysis-window` value for every run; a run-plan entry's
fourth field overrides it for that run. A run with a window gets `-w<N>` in its label
(`usb-mic-direct-w8192`, then `-2` for a repeat). Before the service stops, `check`
refuses (exit 2) a window that isn't one of the Pi checkout's own `analysis_window`
choices (read with the argv), a checkout that has no such parameter (before
`631b8a2`), or an argv without the flag. Without a window, runs use the controller's
value (512 by default).

**Pacing.** `check --pacing fixed,adaptive` repeats all the runs once per value, in
order, under one service stop, with `RGBMATRIX_FFT_PACING` set and the value added to
each label (`direct-1-adaptive`). An adaptive run also has a `pacing_applied` gate on
the run log's "Adaptive pacing: refresh" line, so a checkout without it fails.

**Exit codes** are in the `pi_cycle.py` module docstring. Nothing rolls back
automatically. `deploy` prints `restore <previous>` for you to run
if you choose.

**Gates, per run** (the Step 3 gates):

- the process exits 0 within settle + duration + 90 s, without needing SIGKILL;
- the schema is `rgbmatrix-fft-telemetry` v3;
- the full duration completed (`valid` and `duration_complete`);
- `sample_count` > 0 and the `analysis_sequence` delta > 0;
- `analyzed_published_fraction` ≥ 0.95;
- `latency.result_age.p95_ms` < 2 × `hop_size` / `sample_rate`: 23.22 ms at
  44.1 kHz for every overlapping window, and two windows with the `separate` method. A commit from before overlapping windows reports no
  `hop_size`; its window is used, so 371.5 ms at 8192;
- `callback_rate` (fft-analysis-window D-018): callbacks per second,
  `audio_counter_deltas.sample_generation / measured_duration_seconds`, within 2% of
  `sample_rate / hop_size` (the window on older commits), so it works on every v3
  summary; a missing field fails it with a note. The counter and duration windows
  can differ by about one callback, so runs need about 50 expected callbacks (under 1 s
  at 512 samples, 10 s at an older commit's 8192) for that to stay well inside 2%; the default 30 s is enough;
- callback-status and worker-failure deltas are 0;
- `capacity_exhausted` is false;
- no current throttle bits, and no sticky bits set during the check. `results.md`
  shows the preflight value, because a sticky bit that was already set can't reveal a
  repeat event.

The table also shows each run's window (telemetry `block_size`), analyses per second
(`rates.published_content_fps`), callback Hz against the expected rate, CPU cores,
and the end-of-run temperature. CPU cores (D-019) are the run's process tree (the
`sudo` it starts and every descendant by parent PID, so a `use_pty` session is
still counted), read from `/proc/<pid>/stat` about once a second while it runs (no
sudo), averaged from the first sample to the last, settle included. This has run
only against a fake `/proc`; check it against `top` on the first real run. A run whose telemetry `block_size` isn't
its requested window gets a note.

**Window comparison** (D-008, D-019). When any run sets a window, `check` adds a
report-only section, also in the result JSON as `window_comparison`. Runs are grouped
by source and mode. Each group's reference is the mean swap and unique FPS of its 512
runs. A run passes when it passed every gate, ran at its requested window, and
reached 0.95 of both means. Per window the section lists the runs, whether all
passed their gates, the lowest swap and unique ratios, and a suggestion: keep (at
least two runs, all passing, and the response looks acceptable to you), "passed its
only run" (one passing run, as in the Bluetooth pass), or remove. A 512 run that
doesn't pass, including one below 0.95 of the mean, makes the group invalid, as does
a run whose window is unknown (no window requested and no summary); an invalid group
has no suggestions, and a group without a 512 run has no reference. The comparison
never edits the exposed choices and never changes the exit code.

A missing or unreadable summary fails its gates instead of crashing the check. If the
Mac side disconnects or you press Ctrl+C there, the Pi side finishes the run in
progress, skips the rest, restarts the service, and keeps the evidence.

**Evidence stays on the Pi.** Runs write under `/run/rgb-matrix-check-<stamp>/`,
which is owned by `daemon`, the user the FFT child drops to. Afterward that directory
is copied to `~/rgb-matrix-evidence/<stamp>-<sha7>/` and removed. The evidence
directory holds:

- per run: `<label>.json`, `<label>.npz`, and `<label>.log`;
- `argv.json`: the controller's base command plus the exact per-run argv;
- `env.json`: each run's environment overrides;
- `status-before.json` and `status-after.json`;
- `check.log`, `results.md`, and `SHA256SUMS`.

Evidence directories are never pruned automatically. The Mac only prints progress,
the table, and the evidence path.

**What the tests can't show.** `tests/test_pi_cycle.py` fakes SSH, sudo, systemd,
`vcgencmd`, and the FFT child. Real SSH, sudo policy, whether `daemon` can write to
the `/run` directory, signal relay through `sudo`, and real timing are first exercised
by a real `check`.

## Validation expectations

There is a standard-library unit suite for every active area, but no CI and no
hardware integration suite. Match validation to the change:

- Pure Python edits: run `compileall` and focused import/function checks where dependencies allow.
- Launcher edits: run `--list` plus representative `--dry-run` commands, including passthrough arguments.
- Registry/API edits: run all `tests/`; maintain strict types, unknown-field rejection,
  fixed argv construction, single-child ownership, and HTTP authorization tests.
- Settings edits: round-trip a temporary JSON file and verify nested dataclasses, tuple conversion, and omitted groups.
- Theme/visualizer edits: use a fake canvas with `Clear()` and `SetPixel()` (and `SetImage()` for `pillow-bulk`) and deterministic NumPy bar arrays; then test on the actual 64x64 panel.
- FFT graph, layer, projection, or structural edits: run the `test_fft_*` suite, and
  keep the frame-boundary rules (no request-thread mutation, one lease per projection,
  commit/rollback of prepared projections). A data-plane change needs a Pi check
  ([AGENTS.md](../AGENTS.md#hardware-and-deployment-safety) says which backends).
- Audio changes: test bin coverage at the target device's native sample rate and confirm behavior with silence and clipped input.
- Hardware option changes: verify on the Pi; desktop compilation cannot validate GPIO timing, privilege dropping, panel mapping, or native ABI compatibility.

Do not claim the full application was exercised unless a compatible `rgbmatrix` binding, audio input device, interactive TTY, and panel were actually present.

## Validation tiers

Development mode picks a tier at intake
([development mode](workflows/development-mode.md#3-test-gate)).
Run T0–T2 from the repository root with the
[Mac test environment](#mac-test-environment) active. Each tier includes the ones
above it.

**T0: focused.** Compile check, the test files for the change, and a whitespace check.

```bash
python3 -m compileall -q <touched packages or files>
python3 -m unittest tests/<focused_test_file>.py -v
git diff --check
```

**T1: every touched area.** Run the suites for each area the change touches, using
the [tests table](repository-map.md#tests) in the repository map, in one `-q` command.
Add `tests.test_pi_cycle` whenever `tools/pi/` changes, because no area pattern
includes it. A project's `STATE.md` names extra suites only if it needs ones the
table doesn't give. For example, an FFT change that also edits the Pi tooling:

```bash
python3 -m unittest discover -s tests -p 'test_fft_*.py' -q
python3 -m unittest tests.test_pi_cycle -q
```

A control-plane change names its modules on one line, for example
`python3 -m unittest tests.test_web_service tests.test_preset_store -q`. One
Unix-socket test skips under a sandbox; that is expected. The FFT pattern has one
known error (`test_fft_audio_source`, import order; see
[known issues](known-issues.md#entry-point-and-test-traps)).

**T2: full local.** Full compile and the whole suite (with the same known error and
two skips). About 15 controller/HTTP tests
bind loopback sockets, so they fail with permission errors in a sandbox that blocks
local networking. Allow loopback for this tier.

```bash
python3 -m compileall -q launch_rgbmatrix.py matrix_controller matrix_network tools tests \
  my_programs/fft_program my_programs/dsa_visualizations my_programs/cellular_automata \
  my_programs/network_watcher my_programs/flight_tracker my_programs/*.py
python3 -m unittest discover -s tests -v
```

**T3: hardware.** Raspberry Pi runs, either a check or a measurement
([AGENTS.md](../AGENTS.md#hardware-and-deployment-safety)). A check is `status`, `deploy <sha>`, then `check <sha>` with the
[Pi cycle scripts](#pi-cycle-scripts). `check` accepts telemetry schema v3 only, so
it needs a commit at or after `8c6bd7d`. For checks that `check` can't run, follow
the fallback in [AGENTS.md](../AGENTS.md#hardware-and-deployment-safety). Commits before the [FFT telemetry](#fft-telemetry)
flags need the hand invocation with `RGBMATRIX_FFT_STEP6_*` variables recorded in the
fft-modular-runtime Step 3 log (`RGBMatrix_Agents` history).

Re-running a tier after documentation-only edits isn't needed unless source, tests,
or the environment changed.

## Change patterns

These list the files that must move together. Tests for each area are named in
[repository-map.md](repository-map.md#tests).

**A settings field.**

1. Add it to the dataclass in `config/settings.py`; extend `load_settings()` if the
   group isn't handled.
2. If it's a per-layer setting, add it to `CURRENT_BARS_SETTING_NAMES`,
   `current_bars_settings_descriptor()`, `normalize_current_bars_settings()`, and
   `current_bars_settings_from_runtime()` in `core/layer_plan.py`. If it changes the
   projection, it also belongs in `_PROJECTION_SETTING_NAMES`
   (`core/analyzer_registry.py`) and the projection name lists in `layer_plan.py`.
   Raise `LayerSettingsError(..., field=name)` so errors carry the field path. If
   `pillow-bulk` can't honor it, add a fixed value to the descriptor's
   `backend_constraints`.
3. Update the user docs under `my_programs/fft_program/docs/`.

**A runtime control.** There are no live per-control paths (web-control-refactor
D-001). Make it a layer setting (above); clients change it with `structure.set`.

**A theme.** Steps are in [internals.md](internals.md#themes). Check standard,
gradient, overflow, and peak colors. If it's dynamic, check that
`dynamic_cycle_speed` and `dynamic_frozen` apply when the layer is compiled.

**A layer type.** Add a `LayerCapability` to the runtime capabilities, a settings
descriptor and validator, and a factory returning `LayerRuntimeComponents` for each
supported backend, then teach the compiler and `structure_document_to_definition()`
to accept it. Keep per-frame work to direct callables with no ID lookups, per-frame
validation, or boxing ([L-004](lessons.md#l-004-keep-bulk-data-as-arrays-validate-once-at-compile-time),
[L-007](lessons.md#l-007-generic-machinery-must-beat-the-direct-path-it-replaces)),
and gate it on the Pi early
([L-008](lessons.md#l-008-passing-tests-dont-prove-performance-gate-on-hardware-early)).

**Something new to read from the sound.** First see whether an existing reading gives it
([analyzers.md](analyzers.md#reading-one-from-a-layer)). Else compute it in the analysis worker, from the one
capture and the spectra in `SharedSpectra` (`core/layer_analysis.py`), only while a visible layer asks; never open a
second stream. Windows are a layer's setting (`WINDOW_SIZES` in `core/frequency_windows.py`); the step is common to all.
Add it to analyzers.md.

**A managed visualization.** Add `ParameterSpec`s in
`matrix_controller/definitions.py` (and to `application_parameters()`), a
`VisualizationSpec` in `registry.py`, defaults in `config/matrix-controller.json` if
any, and use `application_parameters()` in the program's own parser so CLI and API
stay aligned. The program must handle SIGTERM, run without a TTY, and clear the
panel on exit. Live control is opt-in (`supports_live_control`, plus a
`RuntimeControlClient` in the child). Any parameter change regenerates
`tests/fixtures/cli_flag_vectors.json` with
`python -m tests.test_web_pages --write-fixture`.

**A cellular automaton.** One engine runs all six (cellular-automata D-030); a new
one touches `rule_notation.AUTOMATA` and `check_start`, a rule in `rules.py` and its
kernel in `engine.py`, `config_file.AUTOMATON_STATES`, `palettes.py` (`BUILTIN`,
`AUTOMATON_ROLES`, `state_colors`), its parameters in `definitions.py`, the registry,
the page's copies (`ca_board.js`, `ca_palettes.js`, `disabledStarts`, pinned by
`test_web_pages`), `applyRules`, the editor (`ca_editor.js`), the Node tests'
hidden-field lists, and the `ca-*` journeys' automaton, start, and palette lists in
the `verify-rgbmatrix-local` skill. Keep the step allocation-free (tracemalloc tests
hold each automaton under 2 KB) and the controller's imports NumPy-free
(`test_import_boundaries`). Library or starter changes regenerate
`static/ca_patterns.json` with
`python -m tests.test_cellular_automata_patterns --write`.

## Repository hygiene

- Keep docs where [AGENTS.md](../AGENTS.md) maps them: `docs/` (developer, agent,
  operations), `my_programs/fft_program/docs/` (FFT user docs), `docs_external/`
  (hardware assets). The repository is public: write machine-specific values
  (addresses, MACs, usernames, home paths) as placeholders.
- Do not commit native build outputs or the ignored upstream driver checkout without an explicit repository-structure decision.
- Keep unrelated legacy scripts untouched unless the requested change targets them.
