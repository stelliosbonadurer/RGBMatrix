# Web Service MVP Operations

Status: visualization control deployed and tested on 2026-10-16; network setup proxy
and minimal mobile setup page added on 2026-10-18; paired visualization launch forms
and versioned launch configuration added on 2026-10-21; live FFT control deployed on
2026-10-25, with service/API validation complete and audio-driven hardware validation
still pending. Bluetooth `audio_source` and FFT `structure.apply` added on 2026-11-21
and qualified on the Pi through November 22. On 2026-11-23 (web-control-refactor M1,
branch `webpage-refactor`, not yet deployed) `structure.set` replaced
`structure.apply`, the FFT live patch paths were removed, and `/api/v1/run` gained an
optional `structure`. On 2026-11-24 (M3, same branch, not deployed) the service
gained the preset store and the Bluetooth and audio-source API; the Bluetooth
D-Bus backend has not run on the Pi. Code facts below were last verified
against source `67fc61f` (`main`) on 2026-11-22, except the M3 sections, which match
the M3 commit. The deployment facts are as recorded
on the dates given; read the Pi with `pi_cycle.py status` before relying on them.

## Current Pi deployment

- Hostname: `raspberrypi`
- Address: `raspberrypi.local` over mDNS (DHCP addresses change; don't rely on one)
- Checkout: detached at a deployed commit, pushed from the Mac's `pi` remote
  (`ssh://<user>@raspberrypi.local/~/rgb_Matrix`, ref `deploy`). The
  pre-2026-11-20 running tree is branch `archive/pi-snapshot-20261120`.
- Application path: `/home/<user>/rgb_Matrix`
- Unit: `rgb-matrix-web@<user>.service`
- Listener: `0.0.0.0:8080`
- API token: `/home/<user>/.config/rgb-matrix-controller/api-token`
- Mutable state: `/var/lib/rgb-matrix-controller` (boot code; from M3 also
  `fft-presets.json`; the fft-live-fps M3 candidate adds
  `fft-frame-rate.jsonl` after its first completed FFT settings period)
- Private per-run control sockets: `/run/rgb-matrix-controller`
- Visualization interpreter:
  `/home/<user>/rpi-rgb-led-matrix/bindings/python/samples/fftdemo/.venv/bin/python3`

Verified on the Pi after the generated-launch/config deployment:

- all 87 hardware-free tests pass under `/usr/bin/python3`;
- the unit is both `enabled` and `active`;
- `system_info` remains running on the real matrix hardware;
- the terminal reader matches the stored boot code and service restarts preserve it;
- pairing exchange, scoped authorization, and logout pass end to end without logging
  the code or temporary token;
- `/healthz`, visualization listing, network status, and supervisor status return successfully;
- the service loads `config/matrix-controller.json` and publishes its 64x64,
  slowdown-2 defaults plus all 18 managed matrix parameters;
- the deployed browser assets contain the generated launch form and `/api/v1/run`
  client path;
- the deployed registry advertises FFT live-control support; its runtime directory is
  search-only (`0711`) so the matrix library's dropped child UID can reach a
  randomized, capability-authenticated endpoint without listing other runs;
- after the cross-UID transport fix, a real FFT launch on the Pi connected after
  privilege drop and returned revision `0` with 25 schema-driven controls; supervisor
  status reported `runtime_control.connected=true`;
- an authenticated finite `sorts`/`quick` launch reached the real native matrix path,
  used the configured native options, exited with code 0, and returned the supervisor
  to `idle`; `system_info` was then restored.

The FFT child was not launched during deployment validation because the configured
`iMM-6C` input was not present in the earlier audio-device check. The existing FFT
latency remains accepted; this is an audio-availability caveat, not a performance gate.

## What is implemented

The phone pages were rebuilt in web-control-refactor M4 (D-031–D-042). `/` shows
what's playing (with Stop), one row per program linking to its page, and the shared
matrix settings. `/programs/<visualization_id>` is one shared page for every
registered program, with its options and help text, a Launch/Terminate toggle, a
"Runs with" flag line, and a fixed bottom bar whose button launches with the draft
or, while the program runs, sends the update by relaunching. Fields are a local
draft; polling refreshes only status. Wi-Fi provisioning stays separate at `/setup`.
Evolvi Music uses the generic page until M5. The service provides:

- an explicit allowlist containing `system_info`, `fft`, `sorts`, `graph_traversal`,
  `cellular_automata`, `network_watcher`, and `flight_tracker`;
- typed parameter metadata and validation;
- list, status, run/switch, and stop endpoints;
- one supervised visualization process at a time;
- process-group SIGTERM with timeout/SIGKILL escalation;
- HttpOnly browser-session cookies plus bearer-token support for API clients; and
- a systemd unit template for boot startup.

At a real Pi boot, `boot_code.py` tags a random six-digit code with the kernel boot ID
in `/var/lib/rgb-matrix-controller/boot-pairing.json`. A web-service restart reuses
that code; the next full boot rotates it. The supervised `system_info` visualization
starts automatically and shows the actual SSID, bare `IP:port`, and code together
without labels. Only an overlong SSID or address scrolls within its own line. Starting
FFT or sorts replaces it through the existing exclusive supervisor, so only one
process owns GPIO.

The boot code exchanges for random four-hour visualization-only tokens and can pair
multiple devices during that boot. Temporary tokens cannot use network administration
routes, are capped/rate-limited in memory, and are all revoked when the service
restarts. Browsers receive the temporary token only as a host-only, HttpOnly,
`SameSite=Strict` cookie with a four-hour `Max-Age` and `Path=/`; JavaScript never
receives or stores the credential. Cookie-authenticated POST, PUT, and DELETE requests require an
exact `Origin`/`Host` match. Non-browser clients can still request and use a bearer
token. Tokens and codes never appear in URLs or request logs. Visualization launch
and parameter controls use the same API and validation contract as direct clients.

Open access for now (D-036): `access.require_pairing` in
`config/matrix-controller.json` is `false`, so every request counts as a paired
session for visualization control (`/run`, `/stop`, runtime, scenes and layers, Bluetooth,
matrix settings), and the pages have no pairing UI. The code default is `true`, and
the pairing manager, boot code, cookie, and routes below stay in place for a later
security update. `GET /api/v1/pairing/status` reports `pairing_required`. Network
administration still needs the admin token. In both modes, any POST, PUT, or
DELETE whose `Origin` header doesn't match its `Host` gets 403 ("cross-site requests
are refused"); requests without `Origin` (curl, scripts) are allowed.

Host allowlist (quick-items D-026, D-027, D-029): before any route runs, a request's
`Host` must be an IP literal (IPv4, or bracketed IPv6), `localhost`, the system
hostname, `<hostname>.local`, or a name in `access.allowed_hosts`. The port is
ignored, and case and a trailing dot don't matter. Anything else gets 421 Misdirected
Request, and a request with no `Host`, an empty one, or more than one gets 400. This
is what refuses a DNS-rebinding page, which sends its own name as both `Host` and
`Origin`. The captive-portal probes (`/generate_204`, `/hotspot-detect.html`, `/connecttest.txt`,
`/ncsi.txt`) answer any `Host` with a redirect to `/setup` at the address the client
connected to, such as `http://192.168.50.1:8080/setup` on the setup AP. Add a name your
router hands out (for example `raspberrypi.lan`), or the one mDNS falls back to after a
name clash on the LAN (`raspberrypi-2.local`), to the controller config:

```json
"access": {"require_pairing": false, "allowed_hosts": ["raspberrypi.lan"]}
```

At most 16 names, each letters, digits, `-` and `.` only (no port or wildcard). The
hostname is read once at startup with `socket.gethostname()`, so restart the service
after renaming the Pi. Transport stays plain HTTP (D-028,
[ADR-0006](../decisions/0006-lan-control-access.md)).

Fixed fallback code: the web service passes `000000`
(`TEMPORARY_FALLBACK_PAIRING_CODE`) as an additional accepted pairing code. The
boot-generated code also remains valid, and all normal attempt throttles and session
limits apply. The user decided on 2026-11-23 to keep it permanently and unmentioned
on the pages (web-control-refactor D-013). As a result, knowledge of the displayed
random code is not an access boundary; LAN membership is.

Read the same code locally without handling the permanent token:

```bash
cd ~/rgb_Matrix
python3 -m matrix_controller.boot_code
```

Pairing endpoints are `GET /api/v1/pairing/status` and POST operations `exchange` and
`logout` under `/api/v1/pairing/`.

The preset store and the Bluetooth API exist from web-control-refactor M3. The FFT
page edits layers, scenes, and saved layers (M5 slices 1–3) and pairs and manages Bluetooth phones in
its analyzer row (M5 slice 4, D-065). A program's config file (Graph Traversal's
colors first) is edited on its page since M4b. Portable
installation and container work remain deferred. Fallback Wi-Fi is a
separate privileged service documented in
[operations/network-fallback.md](network-fallback.md). For this MVP, changing a
parameter means calling `run` again; the supervisor stops the active process fully
before launching the replacement.

## Code map

- `matrix_controller/schema.py`: immutable typed parameter and visualization contracts.
- `matrix_controller/controller_config.py`: strict versioned launch-default loader.
- `matrix_controller/definitions.py`: shared matrix, FFT, sorting, graph-traversal,
  cellular-automata, Network Watcher, and Flight Tracker definitions.
- `matrix_controller/registry.py`: explicit product allowlist; no hardware imports.
- `matrix_controller/boot_code.py`: boot-ID-scoped code persistence and terminal command.
- `matrix_controller/supervisor.py`: exclusive subprocess ownership/state machine and
  live-control proxy.
- `matrix_controller/runtime_transport.py`: per-run Unix-socket protocol, endpoint,
  child client, and `FrameBoundaryRuntimeBridge`.
- `matrix_controller/web_service.py`: standard-library HTTP and authentication layer.
- `matrix_controller/network_watch.py`: the background network observer.
- `matrix_controller/presets.py`: the FFT preset file (`PresetStore`).
- `matrix_controller/song_recognition.py`: the saved Song recognition switch
- `matrix_controller/matrix_settings.py`: the shared matrix settings file
  (`MatrixSettingsStore`, D-035).
- `matrix_controller/program_files.py`: program config overrides
  (`ProgramFileStore`, web-control-refactor D-039, D-043–D-047).
- `matrix_controller/state_files.py`: atomic 0600 replacement for the state files.
- `matrix_controller/static/`: `home.html`, `program.html`, `app.css`, and the ES
  modules under `js/` (`api`, `model` (pure logic), `ui`, `home`, `program`,
  `file_editor`, the FFT page's `fft_editor`, `fft_graph`, `scene_controls`, and
  `fft_bluetooth_controls`, its and the Colors page's `library_client` and `saved_item`, the Library's `library` and `panel` (what it puts on the panel), the old one's `fft_library`, the shared
  `fft_saved_assets` announcements,
  and the pure `programs/graph_traversal`, `programs/fft`, `programs/fft_layout`,
  `programs/library`, `programs/scenes`, `programs/scene_picture`, `programs/fft_presets`, `programs/fft_library`, and `programs/fft_bluetooth`), plus
  `fft_catalog.json` and the `library.html` page. Assets have literal routes in
  `STATIC_ASSETS`; HTML pages have explicit `do_GET` routes.
- `matrix_controller/bluetooth.py`: `BluetoothController` (pairing window, pending
  request, device actions), the source catalog, a fake backend, and the lazy
  dbus-python/GLib backend.
- `matrix_network/`: known-network policy, NetworkManager adapter, and privileged
  Unix-socket service.
- `matrix_controller/static/setup.html`: minimal phone Wi-Fi setup flow (unchanged
  by the M4 rebuild).
- `my_programs/system_info.py`: supervised boot instructions rendered on the panel.
- `deploy/systemd/rgb-matrix-web@.service`: boot service template.
- `deploy/systemd/rgb-matrix-network@.service`: root network-helper template.
- `tests/`: registry, supervisor, and loopback HTTP tests using fake processes.
- `config/matrix-controller.json`: access (pairing switch, extra host names), runtime,
  boot, matrix, and visualization defaults.

The web service never calls `launch_rgbmatrix.py`, accepts a script path, or uses a
shell. The interactive launcher remains useful for a developer, while the public API
can execute only commands assembled from the reviewed registry.

## API

Read-only endpoints:

```text
GET /healthz
GET /api/v1/visualizations
GET /api/v1/status
GET /api/v1/matrix-settings
GET /api/v1/programs/{visualization_id}/files/{name}
GET /  and  GET /programs/{visualization_id}   (pages; unknown IDs are 404)
GET /library                                   (the Library page)
GET /fft-library                               (the old one, for what was saved before; its data needs pairing)
GET /network-watcher                           (devices on the network; its data needs pairing)
```

`/api/v1/visualizations` lists each program's own options, without the `led_*`
settings, and each parameter carries `cli_flag`, `negative_cli_flag`, and
`true_cli_value` so the pages can show the exact flags. Each entry also lists its
`files` (`[{name, label}]`, see [Program config files](#program-config-files)).
`/api/v1/status` also reports `matrix_settings` (the values the current run was
launched with, `{}` when idle), `program_files` (`{name: revision}` the run started
with; `{}` when idle or for a program without files), and `last_visualization_id`
(kept after a stop or failure).

`/api/v1/status` and the stop reply also carry `frame_rate` (fft-live-fps M2, source
`3f9a24b`): `null` unless a live-control child is running and has answered `stats`;
otherwise `state` (`measuring` for 4 s after a launch or revision change, then
`live`), `run_id`, `revision`, `age_seconds` (since the last reply, computed per
request), `window_seconds`, `swap_fps`, `unique_content_fps`,
`published_content_fps`, `fresh_share`, `latest_swap_fps`, `window_min_swap_fps`,
`window_max_swap_fps`, `slowest_frame_ms`, and `latest_slowest_frame_ms` (rates and
slowest are null while measuring). `matrix_controller/frame_rate.py`'s
`FrameRateSampler` thread, started by `web_service.main`, fills it from `stats`
every ~2 s over a ~10 s window. It is the only `stats` caller:
`supervisor.runtime_request` refuses `"stats"`, and `runtime_stats()` returns
`RuntimeNotReady` at once while the child hasn't connected, so it never waits on
`accept` under the supervisor lock.

### FFT frame-rate period log

The same `FrameRateSampler` owns the M3 settings-period log (D-004/D-005). Its
default path is `$RGBMATRIX_STATE_DIR/fft-frame-rate.jsonl`; the service accepts
`--frame-rate-log-file` for diagnostics. It attempts one full runtime snapshot when
the first `stats` reply identifies a new `(run_id, revision)`, never on ordinary 2 s
samples, and writes one version-1 JSON object when that observed period ends. The
record contains:

- the run/revision, UTC first/last-observation timestamps, conservative observed
  duration, and a `short` marker below 30 s;
- launch parameters plus the reloadable `{output_backend, layers}`
  `structure.set` document;
- visible-layer and distinct-projection counts, output backend, audio source, the
  D-005 matrix-settings subset, and the checkout's full source commit;
- the three post-settle whole-period mean rates, min/max sampled rolling swap-FPS
  averages, measured span, and the largest accepted post-settle frame interval;
  fields are null when a short period supplies too little evidence; and
- Pi temperature in Celsius and the raw `vcgencmd get_throttled` bit field at the
  observed start/end, each null when unreadable.

The log is mode 0600 and keeps the newest complete records within approximately
1 MiB. Crossing the cap atomically replaces it with the newest records that fit;
a partial tail from an interrupted append is discarded on the next write. A failed
or revision-mismatched one-shot snapshot is not retried: the period is retained with
`structure: null` and a bounded `snapshot_error`. Snapshot, probe, or write failures
never stop the sampler or web service.

### FPS period history API and page

The private JSONL file is never a static asset or general file-serving target.
`FrameRateHistory` reads at most the newest 1 MiB from its configured fixed path,
keeps only complete version-1 `fft_frame_rate_period` records, and constructs a new
public object from an explicit field allowlist. It does not return the full settings
structure, environment samples, snapshot errors, raw lines, parser details, the
state-file path, or unknown future fields.

`GET /api/v1/telemetry/frame-rate-periods?limit=N` is a public trusted-LAN read,
like status and matrix settings. It returns newest first; `limit` defaults to 50 and
must be one integer from 1 through 100. A missing log is an empty successful history.
Incomplete, malformed, unsupported, or invalid records are omitted and counted only
as `ignored_records`; other read failures return a generic 503. `/telemetry` renders
the curated records as mobile summary cards and rereads only on initial load or the
page's Refresh button.

State-changing endpoints accept the paired browser cookie. Direct API clients use
`Authorization: Bearer TOKEN`. With `access.require_pairing: false` neither is
needed:

```text
POST /api/v1/run
POST /api/v1/stop
```

Paired live-control endpoints are also authenticated:

```text
GET  /api/v1/runtime
GET  /api/v1/runtime/levels?run_id=…&layer_id=…
GET  /api/v1/runtime/noise?run_id=…
GET  /api/v1/runtime/colors
POST /api/v1/runtime/colors
POST /api/v1/runtime/actions
```

Only FFT currently advertises `supports_live_control`. The child owns its current
state and control schema; the web service forwards typed, bounded requests over a
private per-run Unix socket. Changes apply between frames. Every mutation uses the
active `run_id`, may include `expected_revision`, and returns a fresh snapshot.
`system_info`, `sorts`, and `graph_traversal` return an unsupported
snapshot without waiting on a socket.

There is no `PATCH /api/v1/runtime`: it was removed with FFT's patch branch
(web-control-refactor D-051), and the server answers 501. The only `PATCH` route is
the preset category edit below (fft-authoring-workflow D-029); every other path still
answers 501. `POST
/api/v1/runtime/actions` runs named actions. FFT's only action
is `structure.set`, which takes the complete layer structure and backend. The
snapshot's `structure` key describes the layers, analyzer settings, capabilities,
and `bin_layout`, plus `launch_error` when a launch structure was rejected and
`theme_fallbacks` when a launch layer's missing custom theme became `ocean`. Document
shape:
[internals.md](../internals.md#layers-projections-and-structure-changes).

`GET /api/v1/runtime/levels` (fft-frequency-projection D-016) returns one running
layer's level window, `{layer_id, frames, bars}`, with each bar's pre-floor
`{peak, mean}` in dBFS (0.1 dB, at least −120) or `null` for an empty bar. Each read
starts a new window and keeps the child's meter armed for 2 s; the first read after
a pause has `frames: 0`. Both query parameters are required, once each (400
otherwise). `supervisor.runtime_levels()` refuses at once with `not_ready` (503)
while the child hasn't connected, like `runtime_stats()`; an unknown layer is
`invalid_value` (400, `path: layer_id`). The FFT page polls it every 250 ms only
while a layer's floor graph is open, the run is live, and the page is visible.

`GET /api/v1/runtime/noise` ([ADR-0030](../decisions/0030-one-noise-floor-calibration.md)) returns what
the room and every layer hear now: `{room: [[hz, dB in 1 Hz], …], layers: {layer_id: [mean | null, …]}}`, with the same
pre-floor means as the route above, and hidden layers too. It arms the meters for 2 s as well, so the first read after
a pause has nothing. `run_id` is required. The Layers page polls it every 250 ms while it calibrates.

`/api/v1/runtime/colors` ([ADR-0016](../decisions/0016-color-map-steering.md)) reads where
the color map's colors are (GET), or steers them with one command (POST `{run_id, command}`)
and answers the same. It changes no revision. Commands, with exactly these fields:

| `do` | Other fields | Effect |
| --- | --- | --- |
| `go` | `look`, `seconds`, `way` | Move whatever differs to this look |
| `nudge` | `point`, `kind`, `seconds`, `way` | `warmer`, `cooler`, `softer`, `bolder`, or `surprise` |
| `shuffle` | `look`, `kind`, `seconds`, `way` | To colors by chance: `scheme` keeps the scheme of `look`, `random` takes any |
| `home` | `seconds`, `way` | Back to the document's look |
| `preview` | `look` | Move nothing; answer with this look's part colors |
| `freeze` | `on` | Hold the music's shift where it is, or let it go on ([ADR-0017](../decisions/0017-music-moves-the-colors.md)) |

The answer also has the music's part: `shift` (`hue` in degrees, `strength` as a part of it), `shown`, the
part colors with that shift or null without one, `heard` (`loudness` in dB and `tone` in octaves against the
last seconds, or null when nothing is read), `moment` (seconds since the last big moment, or null), `mood` (the one
it went to, or null), and `frozen`.

A `look` has the fields `points`, `top`, `top_distance`, `scheme`, `distance`, `complement`,
and `angles` of the structure's `colors`, all of them. `point` is `bottom`, `top`, or `both`,
and matters only when `top` is `free`; `way` is `around`, `dip`, or `cut`; `seconds` is 0-600.
The reply has `source`, `look` (where it is going), `home`, `picked` (the look that someone last chose: a big moment that
stays, wandering, and jumping move `look` but not this), the moves `bottom`, `top`, and
`turns` (each `from`, `to`, `way`, `seconds`, `elapsed`), `preview` (the parts' colors at the
look), `run_id`, and `revision`. While the colors come from a theme, moving them is an
`invalid_value` (400). The Colors page polls it once a second while it is visible.

Example run body:

```json
{
  "visualization_id": "fft",
  "parameters": {
    "audio_source": "bluetooth"
  }
}
```

`led_*` names are refused in `parameters` with a 400 that names them (D-035): every
launch, the boot display included, takes them from the matrix settings.

For FFT the body may also carry `"structure": {"output_backend": ..., "layers":
[...]}`, the same document `structure.set` takes. The web service bounds its JSON
shape, and the supervisor checks its size (64 KiB) before stopping the current
program. Only the child validates its contents. If they are invalid, the FFT runs
its default layer and reports the problem as `structure.launch_error`. The run body
accepts only `visualization_id`, `parameters`, and `structure`.

Omitted values receive manifest defaults. Unknown names, wrong JSON types, values
outside ranges, and unknown visualization IDs are rejected. Starting a new ID or
calling `run` with new values is the switch operation.

### Presets

Paired sessions can save, load, edit, and delete FFT scenes and saved layers
(web-control-refactor D-008, D-025). The store, routes, kinds, error codes, and code
call both **presets**: kind `preset` is a **scene** (a whole page) and kind `layer` is
a **saved layer**. Everything a person reads says scene and layer, including the
`error` messages, which the pages show (quick-items D-001, D-002). There are no
built-in records in the store (D-024); the FFT page's "Default" scene is built from the
catalog (D-070).

```text
GET    /api/v1/presets               {presets: [{preset_id, name, description, kind, category, revision}], limits}
POST   /api/v1/presets               {name, description?, kind?, category?, structure} -> 201, revision 1
GET    /api/v1/presets/{preset_id}   {preset_id, name, description, kind, category, revision, structure}
PUT    /api/v1/presets/{preset_id}   {expected_revision, name, description?, category?, structure}
PATCH  /api/v1/presets/{preset_id}   {expected_revision, category} -> the updated record
DELETE /api/v1/presets/{preset_id}   {expected_revision}
GET    /api/v1/fft-library           {presets: {presets: [full records], limits} | {error, code},
                                      themes: <fft/themes program-file snapshot> | {error, code}}
```

- A record's `structure` (layers and output backend) is what `POST /api/v1/run`
  accepts as `structure`. It holds no analyzer settings (fft-analysis-window
  D-004): the audio source and analysis window are launch `parameters` only. The FFT
  page loads a scene into its draft and sends it with Launch, Send update, or
  Relaunch with changes (D-063), and a saved layer is only ever added to a
  draft. A one-layer scene is an ordinary scene (D-070). The Add panel lists only `layer` records and never reads a
  scene (quick-items D-003). Updating a saved layer is a `GET`, then a `PUT` at the revision
  the page last had; the page keeps the record's name, description, category, and inner
  layer name (quick-items D-004 to D-007).
  Since fft-analysis-window M3 (`78f065b`) no page save sends `parameters`, and
  loading a scene or the built-in Default keeps the draft's source and window
  (D-004, D-014). The M2 commit `631b8a2` alone fails page saves (D-011).
- A create or replace that contains `parameters` (even `{}`) is refused
  (`invalid_preset`). `structure` gets the launch bounds (`validate_launch_structure`:
  an object, the nesting and item caps, 64 KiB). Layer contents are checked only at
  launch, by the child.
- Each stored record keeps a `parameters` object, written as `{}`, because earlier
  versions require the field (fft-analysis-window D-012). A record saved before
  D-004 may hold values there: it still loads, the values are never returned, and
  the next `PUT` or `PATCH` of that record replaces them with `{}`. The file stays version 1.
- Names are 1–64 characters after trimming, with no control characters, and unique
  ignoring case. At most 32 records. `PUT` replaces the whole record and increments
  its revision; leaving out `description` clears it.
- `description` (D-071) is optional: at most 200 characters after trimming, line
  breaks allowed, no other control characters. Replies always carry it (`""` for
  none); the file stores it only when it isn't empty, so a store without
  descriptions keeps the pre-D-071 layout. `limits` has `max_description_length`.
- `kind` (fft-authoring-workflow D-013, D-029) is `preset` (default) or `layer`, set
  only by `POST`; a `layer` record holds exactly one layer (D-030). `PUT` keeps the
  stored kind and refuses a body with `kind`. Kinds share one store, name uniqueness,
  and the 32-record limit. A record without `kind` is a scene, whatever its
  layer count.
- `category` (D-014, D-030) is 1–40 code points after trimming ` \t\r\n\f\v` (the
  custom-theme rule), with no control characters; the default is `uncategorized`.
  `PUT` replaces it whole: leaving it out resets it. `PATCH` changes only the
  category at `expected_revision`, increments the revision, keeps the name,
  description, kind, and structure, and doesn't re-check the structure. `limits` has
  `max_category_length`.
- D-028: the file stores `kind` only for `layer` and `category` only when it isn't
  exactly `uncategorized`, so a store of default records keeps the pre-M6 layout. A
  stored default (`"kind": "preset"`, `"category": "uncategorized"`) or a
  non-canonical category makes the store unavailable.
- `GET /api/v1/network-watcher` needs a paired session and returns the background network
  observer's state, whatever program runs. `POST /api/v1/network-watcher/actions` takes
  `{action: "mark_iphone", args: {mac, iphone}}` (404 for an unknown device)
  or `{action: "alert_on_join", args: {enabled}}`.
  `POST /api/v1/network-watcher/panel/stop` takes `{run_id}` and stops the panel display
  only if that Network Watcher run is still the active program, else 409.
- `GET /api/v1/fft-library` (D-031) needs a paired session and returns every full
  record plus the `fft`/`themes` program-file snapshot (revision, `source`,
  `document`, `error`) in one response, one locked read per store. A store that is
  unusable or not configured is reported in its own section; the other section still
  comes back and nothing is written. Built-in theme metadata stays in
  `/static/fft_catalog.json`. The `/fft-library` page (fft-authoring-workflow M7)
  reads it with the catalog, recategorizes scenes and layers with `PATCH`, deletes with
  `DELETE`, and changes custom themes with a whole-document `PUT` of the themes file.
- Errors are `{error, code}`: `invalid_preset` and `limit_exceeded` (400),
  `preset_not_found` (404), `name_conflict` (409), `revision_conflict` (409, with
  `current_revision`), and `preset_store_unavailable` (503).
- Storage: `$RGBMATRIX_STATE_DIR/fft-presets.json` (`--preset-file` overrides it),
  `{version: 1, presets: [...]}`, mode 0600. Every operation re-reads the file under
  one lock and replaces it atomically. A corrupt or unknown-version file makes every
  preset route return 503 and is never rewritten; fix or move it by hand. Code before
  `presets.py` learned descriptions (`092cc2f` and earlier) treats a stored
  description as an invalid record, so a rollback past it answers 503 until rolled
  forward; nothing is lost. The same holds for a stored `kind` or `category` and code
  before fft-authoring-workflow M6.

### Matrix settings

The 18 `led_*` values are shared by every program and stored on the Pi
(web-control-refactor D-035). The home page edits them.

```text
GET /api/v1/matrix-settings   {revision, source, values, config_values, error, parameters, common}
PUT /api/v1/matrix-settings   {expected_revision, values}   (all 18 values) -> the same document
```

- Without a file, `values` are the config's `matrix` block over the code defaults
  (`source: "config"`, revision 0). The first save writes revision 1.
- `PUT` replaces all 18 values at `expected_revision`; a mismatch is 409
  `revision_conflict` with `current_revision`. Bad values are 400
  `invalid_matrix_settings`. `GET` is public; `PUT` needs control access.
- A save applies at each program's next launch. A running program keeps the values
  in its `status.matrix_settings`; the pages say when they differ from the stored
  ones.
- Storage: `$RGBMATRIX_STATE_DIR/matrix-settings.json` (`--matrix-settings-file`),
  `{version: 1, revision, values}`, mode 0600, replaced atomically. An unreadable or
  invalid file is reported in `error` (revision `null`). Launches then use the config
  values, `PUT` answers 503 `matrix_settings_unavailable`, and the file is never
  rewritten; fix or remove it by hand.
- `launch_rgbmatrix.py` still reads the config file's `matrix` block, not this file.
  `pi_cycle check` builds its FFT argv from this file when the checkout has it.

### Song recognition

Whether Evolvi Music may look up the playing song ([ADR-0011](../decisions/0011-song-lookups-from-the-pi.md)).
Off until someone turns it on, on the Evolvi Music page under Analyzer.

```text
GET /api/v1/song-recognition              -> {enabled, state}
PUT /api/v1/song-recognition   {enabled}  -> {enabled, state}
```

- Both need control access. A change applies to a running Evolvi Music at once, and both
  send it the saved value, so a run that was starting catches up at the page's next read.
- `state` is `not_running`, `starting`, `unknown`, `off` (nothing visible uses it),
  `listening`, `found`, `limited` (Shazam refuses for now), `error`, `unavailable`
  (ShazamIO isn't installed), or `stopped`. Song names are never sent.
- Storage: `$RGBMATRIX_STATE_DIR/song-recognition.json` (`--song-recognition-file`),
  `{version: 1, enabled}`, mode 0600. A missing or unreadable file means off.
- `pi_cycle check` follows the saved switch.

### Library

Every saved scene, layer, and mood, with the links between them (the [Library refactor](../plans/library-refactor/design.md)). The Layers and
Colors pages save here, and the Library page shows it. The presets and moods below are only on the old page.

```text
GET    /api/v1/library               -> {revision, scenes, layers, moods}
POST   /api/v1/library/{kind}        {expected_revision, name, folder?, ...content} -> {revision, item}
PATCH  /api/v1/library/{kind}/{id}   {expected_revision, name?, folder?, ...content?} -> {revision, item}
DELETE /api/v1/library/{kind}/{id}   {expected_revision} -> {revision, deleted}
POST   /api/v1/library/restore       {expected_revision} -> {revision}
GET    /api/v1/library/panel         -> {run_id, scene, layers: {name: id}, mood, library_revision}
PUT    /api/v1/library/panel         {run_id, scene, layers, mood} -> the same as GET
```

- `kind` is `scenes`, `layers`, or `moods`. The content is, for a layer, `layer_type` and `settings`; for a mood, `colors` and `moods`, the IDs its big
  moments go to; for a scene, `description?`, `output_backend`, `layers` as `{name, visible, from, own}`, and `mood` as `{from, own}` or null.
- A link with only `from` follows the saved item, one with both is an edited one, and one with only `own` is in this scene alone.
- All need control access. Every change is for the whole library's revision; a mismatch is 409 `revision_conflict` with `current_revision`. A taken name is 409
  `name_conflict`, a bad request 400 `invalid_library_item`, and an unknown ID 404 `not_found`.
- Deleting a layer or mood gives the scenes that followed it a version of their own, in the same write. A mood that is gone also leaves the `moods` of others.
- `restore` puts back what the last delete took, with its ID and every link to it. It answers 409 `nothing_to_restore` once anything else was saved or the
  service restarted.
- At most 64 of each kind. A layer has at most 8 KB, a mood 4 KB, a scene 64 KB. The running FFT checks the values when they are sent to it.
- Storage: `$RGBMATRIX_STATE_DIR/library.json` (`--library-file`), `{version: 1, revision, scenes, layers, moods}`, mode 0600, replaced atomically. A file that
  can't be used answers 503 `library_unavailable` and is never rewritten; fix or move it by hand.
- The panel's links say which saved items the running FFT came from. They are for one `run_id`, and are kept in memory, as the FFT ends with the service.
  The pages ask for them every 2 s, and read the library again when `library_revision` isn't the one they have.
- A scene's own version that is the same as the saved one becomes a link that follows it.

### Moods

The display's shared colors and how the music moves them, saved without layers
([ADR-0019](../decisions/0019-moods.md)). Only the old Library page reads them now; the Colors page uses the library above.

```text
GET /api/v1/moods                               -> {revision, moods: [{name, colors}]}
PUT /api/v1/moods   {expected_revision, moods}  -> the same document
```

- Both need control access. `PUT` replaces the whole list; a mismatch is 409 `revision_conflict` with
  `current_revision`. At most 32 moods, each with a name of its own. Bad ones are 400 `invalid_mood`.
- `colors` is bounded here, and its values are checked by the running FFT when the page loads one.
- Storage: `$RGBMATRIX_STATE_DIR/fft-moods.json` (`--mood-file`), `{version: 1, revision, moods}`, mode 0600,
  replaced atomically. A file that can't be used answers 503 `mood_store_unavailable` and is
  never rewritten; fix or move it by hand.

### Room noise

The noise of the room, as the last "Calibrate noise floor" heard it, for each audio source
([ADR-0030](../decisions/0030-one-noise-floor-calibration.md)). Layers added later start with a floor made from it.

```text
GET /api/v1/room-noise                     -> {rooms: {usb-mic: {bands: [[hz, dB in 1 Hz], …], measured_at}}}
PUT /api/v1/room-noise   {source, bands}   -> the same document; bands null forgets that room
```

- Both need control access. The last `PUT` wins; there is no revision.
- Storage: `$RGBMATRIX_STATE_DIR/fft-room-noise.json` (`--room-noise-file`), mode 0600, replaced atomically.
  A file that can't be used counts as none, and the next calibration replaces it. Levels only; no sound is saved.

### Program config files

A program may register one config file (a `ProgramFileSpec`, defined in `schema.py`
and registered in `registry.py`; web-control-refactor D-039). Four programs do: the
two below, Cellular Automata (described with [that program](../programs.md)), and
Flight Tracker's private home file (below the API).

- Graph Traversal: `render`, its `graph_traversal_config.json` (3 sizes, 16 named
  colors, 32 component colors). The program page edits it in a "Colors & rendering"
  section that is part of the page's one draft.
- FFT: `themes` ("Custom themes"), `my_programs/fft_program/config/custom_themes.json`
  (`{"themes": []}`), checked by `themes/custom.parse_custom_themes` (fft-themes M2,
  D-008/D-009/D-012). It has no generic `fields`: the FFT program module supplies a
  section of links, which `program.js` draws in place of the generic one. The themes
  are made and changed on the Color Driver page (`/color-driver`, `theme_maker.js`, rules in
  `programs/theme_maker.js`), one theme at a time, and an unusable saved file is removed
  there. Launch and Send update never save them (D-014). A theme's
  `name` is its permanent ID, made by the page for a new theme; the optional
  `display_name` is what the pages show and may repeat (quick-items D-016 to D-018), so a
  rename is one ordinary themes `PUT` and no scene or layer changes. Saved
  IDs join the page's Theme choices at once; while FFT runs, a layer using a
  `my_*` theme after the themes were saved makes Send update a relaunch (D-018).

```text
GET    /api/v1/programs/{id}/files/{name}   {program_id, name, label, revision, source, document, default, error, fields}
PUT    /api/v1/programs/{id}/files/{name}   {expected_revision, document} -> the same document
DELETE /api/v1/programs/{id}/files/{name}   (body optional, JSON if sent; only while error is set)
```

- The tracked file is the default (`source: "default"`, revision 0) and is never
  written. A save stores an override; restoring the default is a save of `default`,
  so revisions keep rising (D-047).
- The program's own parser (`parse_render_config`) is the only check; its message
  names the field (400 `invalid_program_file`). The API and editor also require
  exactly 32 component colors (D-045); the program alone accepts any non-empty list.
  `fields` is an editor descriptor the page alone reads; `test_program_files` pins it
  to the loader. A stale revision is 409 `revision_conflict` with
  `current_revision`; an unknown program or file is 404. `GET` is public; `PUT` and
  `DELETE` need control access and pass the cross-site check.
- Launch: for every launch of a program with a file, from any client, the supervisor
  reads revision and document in one locked call, strips any inherited
  `RGB_MATRIX_PROGRAM_CONFIG`, and sets it to the compact document only for a usable
  override (D-043). The child never reads the state directory. `graph_traversal.py`
  parses the variable with the same parser, else reads its tracked file, so
  standalone runs are unchanged. `/run` itself is unchanged; the page sends `PUT`
  (only when the section changed), then `/run` (D-044).
- Storage: `$RGBMATRIX_STATE_DIR/program-files/<id>.<name>.json`
  (`--program-files-dir`), `{version: 1, revision, document}`, mode 0600, replaced
  atomically. A file that can't be read or no longer parses is reported in `error`
  (revision `null`); launches use the tracked default (status revision `null`), `PUT`
  answers 503 `program_file_unavailable`, and the file is never rewritten. `DELETE`
  removes it (409 `program_file_usable` otherwise); the revision restarts at 0.
- `launch_rgbmatrix.py` ignores the override.
- Private (flight-tracker D-013): Flight Tracker's `home` file, `{latitude, longitude}`
  in degrees (both `null` for no home), checked by `my_programs/flight_tracker/home.py`.
  A `ProgramFileSpec` with `private=True` answers `GET` with 401 without control
  access, like `PUT` and `DELETE`; every other program file's `GET` stays public.
  With `access.require_pairing` off (the tracked config's setting, D-036) every
  request has control access, so the file is readable from anywhere on the LAN, but not
  from a rebinding page (quick-items D-026). The
  generic editor shows its `decimal` fields, where `nullable` makes an empty box `null`.
- Page policy: every page gets `PAGE_CONTENT_SECURITY_POLICY` and
  `Referrer-Policy: no-referrer`, except that `/programs/flight_tracker` adds
  `https://tile.openstreetmap.org` to `img-src` (`PROGRAM_PAGE_IMAGE_HOSTS`, D-017) for
  its opt-in street map and `https://nominatim.openstreetmap.org` to `connect-src`
  (`PROGRAM_PAGE_CONNECT_HOSTS`, D-022) for its place search. Those tile images and the
  search request set their own `strict-origin-when-cross-origin` referrer policy, as
  OSM's policies ask, so the controller's origin is the only Referer they carry. The
  phone makes these requests; the controller makes none.

### Bluetooth and audio sources

Paired sessions can run every Bluetooth operation; network administration stays
admin-only (D-026). BlueZ runs inside the web service (D-027).

```text
GET  /api/v1/bluetooth          adapter, window, pending_request, devices
POST /api/v1/bluetooth/actions  {action, device_id?, request_id?, confirm?} -> status
GET  /api/v1/audio/sources      sources, active_source
```

Actions: `window.open`, `window.close`, `request.confirm` and `request.reject`
(with `request_id`), and `device.trust`, `device.untrust`, `device.connect`,
`device.disconnect`, and `device.forget` (with `device_id`; forget also needs
`confirm: true`).

- The pairing window is off by default and lasts 120 s. Opening it again while it's
  open doesn't extend it. While it's open the adapter is discoverable and pairable,
  and the service's `DisplayYesNo` agent is the default agent. Closing it turns
  discoverability off and puts back the `Pairable` value and both BlueZ timeouts the
  window found, because BlueZ stores the timeouts and the desktop panel shares the
  adapter. If the service stops mid-window, BlueZ's own 120 s timeouts end it.
- A phone's confirmation request becomes the one `pending_request`, with its six-digit
  `code` and name, for the page to confirm or reject (D-028). Requests outside the
  window, or while another is pending, are rejected, and closing the window rejects a
  pending one. The agent refuses PIN and passkey entry and profile connections from
  an untrusted device, so trust stays explicit. It is registered only while the
  window is open; outside it, any agent the Pi already had answers.
- `devices` lists paired devices only, plus the pending request's device, each with
  `device_id`, `name`, `paired`, `trusted`, `connected`, and `streaming` (an active
  media transport; web-control-refactor D-073). A `device_id` is an HMAC of the
  address under a per-process key, so IDs change when the service restarts (D-030).
- `adapter` is `{powered, discoverable, pairable, name}`; `name` is the Pi's own
  Bluetooth alias, cleaned like a phone name (no control characters, at most 64,
  never an address), or `null` (D-073). The FFT page shows it as what to pick on the
  phone. No address, and no code outside the pending request,
  appears in a response or error.
- Errors are `{error, code}`: `invalid_request` and `confirmation_required` (400),
  `device_not_found` (404), `stale_request` (409), `bluetooth_failed` (502, with a
  short BlueZ error token; 500 with a fixed message for an unexpected internal
  error), and `bluetooth_unavailable` (503).
- If dbus-python or GLib is missing, or the bus or adapter can't be reached,
  `GET /api/v1/bluetooth` returns 200 with `available: false` and a `reason`, and
  actions return 503. Nothing touches D-Bus until the first Bluetooth request.
- Sources (D-029): `usb-mic` reports `availability: "checked_at_launch"`. `bluetooth`
  reports `bridge_present` (card 10 Loopback in `/proc/asound/cards`) and
  `connected`/`streaming` over paired devices (`null` when BlueZ can't be reached).
  `active_source` is the running FFT's `audio_source`, or `null`. Selecting a source
  is the `audio_source` launch parameter; there is no switch endpoint.

## Local development

Run on loopback without a token or hardware launch:

```bash
python3 -m matrix_controller.web_service
```

Run with the same launch defaults used by the Pi service:

```bash
python3 -m matrix_controller.web_service \
  --config config/matrix-controller.json \
  --host 127.0.0.1
```

Inspect definitions and status:

```bash
curl http://127.0.0.1:8080/api/v1/visualizations
curl http://127.0.0.1:8080/api/v1/status
```

Do not call `run` on a laptop unless intentionally testing a child startup failure;
the registered programs require Pi hardware/native dependencies.

Run hardware-free tests:

```bash
python3 -m unittest discover -s tests -v
```

The HTTP tests bind an ephemeral loopback port. All subprocess and matrix behavior in
the tests is fake; passing them does not validate GPIO, panel timing, audio, sudo, or
the native binding.

## Pi foreground smoke test

The current known Pi environment uses the virtual-environment interpreter below.
From a checkout at `~/rgb_Matrix`:

```bash
mkdir -p ~/.config/rgb-matrix-controller
python3 -c 'import secrets; print(secrets.token_urlsafe(32))' \
  > ~/.config/rgb-matrix-controller/api-token
chmod 600 ~/.config/rgb-matrix-controller/api-token

RGBMATRIX_STATE_DIR="$HOME/.local/state/rgb-matrix-controller" \
python3 -m matrix_controller.web_service \
  --config config/matrix-controller.json \
  --host 0.0.0.0 \
  --port 8080 \
  --token-file "$HOME/.config/rgb-matrix-controller/api-token"
```

Before configuring sudo, verify `sudo -n true` succeeds for the service account. The
MVP intentionally does not install or broaden sudoers policy. If non-interactive sudo
is unavailable, stop and decide the hardware privilege boundary rather than running
the HTTP server itself as root.

From another device, read the token locally from the Pi and use it as follows:

```bash
curl http://PI_ADDRESS:8080/api/v1/visualizations

curl -X POST http://PI_ADDRESS:8080/api/v1/run \
  -H "Authorization: Bearer TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"visualization_id":"fft","parameters":{"theme":"ocean"}}'

curl -X POST http://PI_ADDRESS:8080/api/v1/stop \
  -H "Authorization: Bearer TOKEN"
```

The FFT has no keyboard controls, so it never touches terminal state.
Sorting defaults to continuous random mode under the service. Use `mode=single` and a
named `sort` for a finite run.

## Enable at boot

The checked-in unit assumes:

- repository: `/home/USER/rgb_Matrix`;
- control service interpreter: `/usr/bin/python3`;
- controller config: `/home/USER/rgb_Matrix/config/matrix-controller.json`;
- API token: `/home/USER/.config/rgb-matrix-controller/api-token`; and
- passwordless non-interactive sudo already works for `USER`.

Review and adjust the unit if any path differs, then install it:

```bash
sudo install -m 0644 deploy/systemd/rgb-matrix-web@.service \
  /etc/systemd/system/rgb-matrix-web@.service
sudo systemctl daemon-reload
sudo systemctl enable --now "rgb-matrix-web@$USER.service"
systemctl status "rgb-matrix-web@$USER.service"
journalctl -u "rgb-matrix-web@$USER.service" -f
```

The unit uses `network.target`, not `network-online.target`: control and visualization
startup must not wait indefinitely for internet connectivity. `KillMode=control-group`
is a second line of defense if the service exits before normal child teardown.

`ExecStartPre` runs `tools/prepare_network_watch_history.py` as root to give the saved
network-device history to the service user; it was owned by `daemon` before the
controller did the scanning. Its failure doesn't stop the service. A Pi with an older
installed unit needs the unit reinstalled as above, because a deploy updates only the
checkout. Until then scanning works but the Network page says devices aren't being saved.
To turn scanning off, set `network_watcher.enabled` to `false` in the controller config
and restart the service.

## Operational cautions

- Binding beyond loopback is refused unless a token is configured.
- HTTP is currently unencrypted. Use only on a trusted local network; do not forward
  port 8080 from a router. A later pairing/UI phase should improve credential UX.
- The token protects POST actions but can be observed by anyone able to sniff plain
  HTTP on the LAN. TLS or another secure local pairing transport is future work.
- The API reports exit codes but intentionally does not buffer arbitrary child output.
  Inspect journald for application logs.
- A successful one-shot sorting run naturally returns the supervisor to `idle`.
- `audio_source=usb-mic` resolves to `AudioSettings.device` (`iMM-6C`), and
  `bluetooth` to the loopback bridge. A missing or ambiguous device fails the child
  before matrix init; there is no fallback.
- The supplied unit is a deployment template, not a portable installer. That work is
  deliberately deferred.
