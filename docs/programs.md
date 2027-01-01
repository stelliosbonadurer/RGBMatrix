# Managed Visualization Inventory

## Performance status

On 2026-11-10 the user accepted FFT latency without a measured baseline. Since then,
FFT changes have been checked with the [Pi cycle](development.md#pi-cycle-scripts)
telemetry gates. Measured numbers are in [benchmarks](benchmarks/README.md); see also
[known issues](known-issues.md#fft-runtime-limits-by-design).

## Product allowlist

Only the following programs are exposed through `matrix_controller.Registry`:

| ID | Program | Service default | Required resources |
| --- | --- | --- | --- |
| `system_info` | `my_programs/system_info.py` | Active SSID, bare address, and boot pairing code | HUB75 matrix, `rgbmatrix`, controller/network status |
| `fft` | `my_programs/fft_program/main.py` | `usb-mic`, ocean theme, overflow on, `direct` backend | HUB75 matrix, `rgbmatrix`, NumPy, sounddevice, Pillow, a working input (`bluetooth` also needs the installed bridge) |
| `sorts` | `my_programs/visualize_sorts.py` | Continuous seeded random sorts | HUB75 matrix, `rgbmatrix`, upstream `samplebase.py` |
| `graph_traversal` | `my_programs/dsa_visualizations/graph_traversal.py` | Seeded, connected BFS on an acyclic planar graph | HUB75 matrix, `rgbmatrix` |
| `cellular_automata` | `my_programs/cellular_automata/main.py` | Life from a random board (30%, seed 0) at 10 generations/s, white | HUB75 matrix, `rgbmatrix`, NumPy |
| `network_watcher` | `my_programs/network_watcher/main.py` | Shows the controller's background scans; 30 s info card with a 7.5 s breathing border first | HUB75 matrix, `rgbmatrix`; the controller's scans need `ip` (iproute2) and an IPv4 network |
| `flight_tracker` | `my_programs/flight_tracker/main.py` | Flights within 15 km of the saved home, the nearest 5 taking turns for 5 s each, aviation units | HUB75 matrix, `rgbmatrix`, internet access (adsb.lol, adsbdb), a home location saved from the phone |

The broader discovery results from `launch_rgbmatrix.py` are developer conveniences,
not reviewed product entries. Do not automatically copy discovered files into the web
registry.

## Shared matrix launch parameters

Every managed visualization takes these CLI parameters. Since web-control-refactor
M4 (D-035) they are one shared set stored on the Pi and edited on the home page, not
per-program launch parameters; `/run` refuses them:

- `led_rows`
- `led_cols`
- `led_chain`
- `led_parallel`
- `led_pwm_bits`
- `led_brightness`
- `led_gpio_mapping`
- `led_slowdown_gpio`
- `led_scan_mode`
- `led_pwm_lsb_nanoseconds`
- `led_show_refresh`
- `led_no_hardware_pulse`
- `led_rgb_sequence`
- `led_pixel_mapper`
- `led_row_addr_type`
- `led_multiplexing`
- `led_panel_type`
- `led_no_drop_privs`

The supervisor passes all 18 explicitly on every launch, from
`matrix-settings.json` when one is saved, else from the checked-in
`config/matrix-controller.json`, which owns the service's normal 64x64,
`adafruit-hat-pwm`, slowdown-2 profile and the remaining native-driver defaults
(see [quality (PWM) mode](development.md#quality-pwm-mode)). The pages generate
controls for this contract; they don't maintain a second parameter list.

## FFT details

What it can read from the sound is listed in [analyzers.md](analyzers.md).

Managed application parameters:

- `audio_source`: `usb-mic` (default) or `bluetooth`. Device names, ALSA selectors,
  and phone identities never cross the API; `core/audio_source.py` resolves them
  privately and fails before matrix init if the source is unavailable.
- `analysis_window` (`--analysis-window`, fft-analysis-window D-001, D-002): an
  integer in samples, one of 512 (default), 1024, 2048, 4096, 8192 (`ParameterSpec`
  integer `choices`). The child sets `AudioSettings.block_size` from it, so it is the
  Hann window length. PortAudio blocks (`callback_size`) are 256 samples from the USB mic and 512 from
  Bluetooth at every window. A managed launch
  always passes it. A direct run without the flag uses a `--settings` file's
  `audio.block_size`, else 512 (D-009); `core/analysis_window.py` checks either
  against the same choices before matrix init.
- `analysis_method` (`--analysis-method`): `overlapping` (default) analyzes the newest
  window after every step; `separate` waits for a window of all-new samples. It
  sets `AudioSettings.analysis_method`, follows the window's rules for direct runs
  (`audio.analysis_method` in a settings file), and changes nothing when the step is
  as long as the window. `per_frequency` overlaps too, with long windows for bass and
  short ones for treble; it ignores `analysis_window`.
- `analysis_step` (`--analysis-step`): 256 (default) or 512 new samples between
  overlapping analyses. It sets `AudioSettings.max_hop_size`; separate windows ignore it.
- `window_cycles` (`--window-cycles`): 8, 16 (default), or 32 periods of a frequency in
  its window, for `per_frequency` only.

These are the only ones (web-control-refactor D-050): theme, gradient, and overflow
are settings of each layer in the structure, and `/run` refuses them by name.
Scenes and saved layers don't hold any of them (fft-analysis-window D-004).

`non_interactive` was removed in web-control-refactor M1 (D-017); there are no
keyboard controls.

The output backend is not a launch parameter. The supervisor doesn't set
`RGBMATRIX_FFT_OUTPUT_PATH`, so a managed launch starts on `direct` unless its launch
`structure` names another backend; otherwise switch at runtime with `structure.set`.

Direct CLI execution still supports `--settings` and `--list-themes`. `--settings` is
not web-exposed because accepting an arbitrary server-side path from HTTP would cross
the intended security boundary.

The FFT child has no per-control live controls (web-control-refactor D-001). Its
snapshot publishes the layer structure and a settings descriptor. Every change
(up to 16 ordered layers of the four types with their own settings, the shared colors, and the
backend) is one whole `structure.set` document, and a launch may carry the same
document as `structure`. The FFT page (`/programs/fft`, M5) and
`tools/fft_layers.py` build it; while FFT is stopped the page reads the descriptor
from the generated `static/fft_catalog.json` (D-049). Matrix flags, the audio source, and stream geometry stay
launch/restart settings.

Service-safety changes already present:

- no keyboard adapter, so there is no `termios`/TTY access;
- SIGTERM follows the Ctrl+C cleanup path;
- the FFT writes no state file; and
- the CLI's `--audio-source` definition shares the controller schema.

The configured default audio device is still `iMM-6C`. The service reports a failed
child if that device or PortAudio setup is unavailable; it does not guess another
input.

## Sorting details

Direct launch with no application mode preserves the numbered terminal menu when stdin
is a TTY. A non-TTY launch defaults to continuous random mode rather than blocking on
`input()`.

Managed parameters:

- `mode`: `single`, `all`, or `random`;
- `sort`: `insertion`, `selection`, `bubble`, or `quick` for single mode;
- `delay`: seconds per rendered sorting frame;
- `seed`: deterministic random-array seed; and
- `max_runs`: completed sorts before exit, with zero meaning continuous in `all` or
  `random` mode.

The visualizer now retains the back buffer returned by every VSync swap and clears the
current buffer during controlled exit. SIGTERM exits even if the interactive random
menu would otherwise catch Ctrl+C and return to its prompt.

This script still depends on the ignored upstream samples checkout for `samplebase.py`
and the native binding. Removing that layout dependency is saved for the portable
runtime/deployment work.

## Graph traversal details

The graph traversal visualization supports BFS, DFS, and Dijkstra. It places up to 32
nodes on the 64x64 panel, builds short straight-line edges without crossings, and
replays the same graph for a reproducible seed. Connected undirected and weakly
connected directed graphs begin with a Euclidean spanning tree. Strong directed graphs
begin with an oriented cycle. Additional short non-crossing edges are added only when
cycles are enabled. Directed edges use a configurable number of orange pixels
immediately before the destination node instead of arrowheads; the default is two.

`e=0` selects a dependent default: an undirected graph uses `n-1` with cycles
disabled and `ceil(1.5n)` with cycles enabled; a directed graph uses `ceil(1.5n)` and
orients acyclic edges according to a seeded topological order. A connected undirected
acyclic graph requires exactly `n-1` edges. Strictly planar graphs have the general
upper bound `3n-6`; strong directed connectivity requires cycles and at least `n`
edges. The application reports invalid combinations before matrix initialization.
Directed graphs default to `ensure_path=true`, which reserves and orients a viable
start-to-target path even when no overall connectivity guarantee is selected. A
strongly connected graph satisfies this automatically. The phone form exposes this
setting only for directed graphs and includes its one-edge minimum in the displayed
edge constraints.

Frames can advance by processed node or examined edge. The untouched opening frame and
completed frame are each held for `holding_period * frame_duration`, then the same
traversal replays. DFS colors every edge in a discovered cycle. Dijkstra maps unvisited
weights 1 through 9 from white to yellow, colors examined edges separately, and
highlights the final shortest path.
For undirected BFS and DFS, `animate_back_edges=false` suppresses the redundant reverse
examination of the edge that discovered the current node. Setting it to `true` animates
that check consistently in both algorithms; DFS does not misclassify the parent edge as
a cycle. The same setting applies to both sides of BFS/DFS split mode.
During Dijkstra, explored edges and the current predecessor tree use separate colors;
when relaxation replaces a predecessor, the old edge returns to the explored color.
Edges are rendered in state layers so the predecessor tree appears above overlapping
explored edges, with the currently examined edge and final path above the tree.
On the completed frame, only the shortest path remains highlighted; every other edge,
including non-path predecessor edges, returns to its white-to-yellow weight color.
Edges leading to already-settled nodes are not examined again because they cannot
improve a distance; this avoids a predecessor edge flashing as current a second time.
`traverse=components` performs an endpoint-free scan of the entire vertex set,
including isolated vertices. `component_type=weak` animates the stable outer-loop DFS
partition, while `component_type=strong` animates both passes of Kosaraju's algorithm
for directed graphs. Component colors appear as vertices are classified and remain
stable through the completed frame. The start and target have no special size, color,
or termination behavior in this mode; only the currently examined node temporarily
overrides its component color. The editable component palette contains a distinct
color for every possible node.
Ordinary nodes are one pixel while the start and target default to 2x2; both sizes are
configurable. Nodes retain their normal, start, or target color after processing; only
the currently processed node changes color. Rendering colors and sizes come from
`my_programs/dsa_visualizations/graph_traversal_config.json`, the default. The program
page's "Colors & rendering" section saves an override on the Pi that every web launch
receives in `RGB_MATRIX_PROGRAM_CONFIG`
([program config files](operations/web-service.md#program-config-files)); a
standalone run reads the tracked file.

The phone launch form conditionally shows undirected or directed connectivity controls
and recalculates the explicit `e` range plus the automatic value before launch. The
registry repeats those dependent checks server-side before replacing an active process.

`display_mode=bfs_dfs_split` generates one logical 32x64 graph and renders it into two
clipped viewports: BFS on the left and DFS on the right. Both algorithms receive the
same nodes, edges, directions, weights, start, and target. They advance once per shared
tick; when one finishes first, its completed frame remains visible until the other
finishes. The opening hold begins before either traversal and the final hold begins only
after both have completed.

`traverse=prim` and `traverse=kruskal` independently animate minimum spanning tree
construction on connected, undirected graphs. Prim grows from the start node; Kruskal
has no start or target semantics and rejects edges that would close a cycle. Both use
deterministic `(weight, edge_index)` tie-breaking. Accepted and rejected edges have
separate editable colors during construction. On completion, accepted tree edges stay
highlighted while every non-tree edge returns to its white-to-yellow weight color.
`display_mode=prim_kruskal_split` runs Prim on the left and Kruskal on the right using
the same logical 32x64 weighted graph and holds an early finisher until both minimum
trees are complete.

## Supervisor lifecycle

The state machine reports `idle`, `starting`, `running`, `stopping`, or `failed`.
Lifecycle mutations are serialized under one lock. A valid new `run` request performs
a complete process-group stop/reap before starting its child; an invalid switch is
rejected without stopping the current display.

Finite programs that exit with status zero return to `idle`. Unexpected nonzero exit
returns `failed` with a bounded summary. Calling stop is idempotent and acknowledges a
failure back to `idle` while retaining the last exit fields for diagnosis.

## Deliberately deferred

- automatic resume after reboot;
- registration of other project/upstream demos;
- portable installer and other Pi compatibility work;
- container evaluation; and
- TLS or a stronger local pairing transport.

## Cellular automata details

Six automata in one program (cellular-automata M1–M9; decisions in the project's
records, `RGBMatrix_Agents` history). Managed application
parameters, from `matrix_controller/definitions.py`; each only applies to the
automata named, and the page hides the rest:

- `automaton`: `life` (default), `brians-brain`, `cyclic`, `wireworld`,
  `langtons-ant`, `elementary`.
- `start`: `random` (default; Wireworld has none), `library` (Life only),
  `starter` (Wireworld only), `one-cell` (elementary only), or `saved`.
  `rule_notation.check_start` refuses the rest in the registry and the child.
- `pattern`: one of the 42 Life library ids (`classic/*`, then the jslife files that
  fit 64x64), default `classic/glider`; the list is data in `definitions.py`, pinned
  to `build_index()` by a test, so the controller never scans the `.lif` files.
  `starter`: `clock` (default), `diode`, `or-gate`. `saved_pattern`: a name in the
  program file, tagged with the chosen automaton.
- Life: `rule` is `pattern` (the pattern's own rule; Life for random), five presets,
  or `custom` with `custom_rule` (B/S, checked by the NumPy-free
  `rule_notation.parse_counts`).
- Cyclic: `cyclic_colors` 3–16 (12), `cyclic_threshold` 1–8 (1, at most the
  neighborhood size), `cyclic_neighborhood` `von-neumann` (default) or `moore`.
- Langton's Ant: `ant_rule` 2–16 of L/R/N/U (`RL`), `ant_count` 1–16 (1); ant 1
  starts in the middle facing up, the seed places the others.
- Elementary: `elementary_rule` 0–255 (30); the newest row is the bottom one and
  older rows scroll up.
- `density` 1–99 (30), `seed` 0–2³²−1 (0), `speed` 1–30 generations/s (10).
- `palette`: every automaton's built-ins (Life `white` `green` `amber` `ember`;
  Brian's Brain `electric` `flame` `neon`; cyclic `rainbow` `ocean` `sunset`;
  Wireworld `classic` `copper` `circuit`; ant `mono` `heat` `aurora`; elementary
  `snow` `phosphor` `rose`) plus `custom`; the registry refuses another automaton's.
  `age_mode` (Life and Brian's Brain) colors cells by age with fading trails.

**Program file** `config` ("Patterns and colors"): saved patterns (RLE, tagged by
automaton; Langton's ants as `#ant x y N|E|S|W` lines; 1-D patterns one row) and
Custom palettes per automaton, validated by `config_file.validate_document` before
each save. Tracked default: `my_programs/cellular_automata/config/ca_config.json`.

The page module `static/js/programs/cellular_automata.js` shows only the fields the
chosen automaton, start, and rule use, and adds a New seed button beside `seed`
through `program.js`'s `fieldActions` hook. A managed launch always passes a seed,
so the same settings repeat the same run. Run directly without `--seed`, the
program picks one and prints it.

Live controls (cellular-automata M3–M5, D-017 to D-028). The registry entry has
`supports_live_control`, and the run reuses the generic runtime routes without
changing them.
- **Child.** `live.py`'s `LiveControl` answers `snapshot` with `state`:
  `generation`, `paused`, `reason` (`user` or `still`), `steps_back`, `edited`,
  `rule` (notation), `palette`, `age_mode`, `automaton`, `states`, `seed` (the
  random start's current seed, else null), and `restarts`. Actions:
  `pause`, `play`, `step_forward`, `step_back`, `get_frame`, `set_frame`,
  `set_palette`. The render loop applies them through a
  `FrameBoundaryRuntimeBridge`, and waits are sliced to 20 ms so a reply beats the
  supervisor's 1 s timeout at any speed.
- **Frames.** A frame is 32 strings of 128 hex digits (`frame_codec`, up to 16
  states) plus `ants` for Langton's Ant, inside the relay's limits (strings ≤ 256,
  lists ≤ 32). Pause and step replies carry the frame when asked (`frame: true`).
- **Rules.** Steps and frame edits are refused while playing. A still board (board
  and ants unchanged) pauses with reason `still`; Play or a step from it advances
  one generation and pauses again. `set_frame` alone enforces `expected_revision`
  (`revision_conflict`); an edit is a new history entry at the same generation and
  discards the generations after it. For the 1-D rules, only the newest row may
  change. `set_palette` works playing or paused and leaves the revision unchanged.
- **Sampler.** `stats` is refused, so the FFT frame-rate sampler stops asking.
- **Restarts (D-055).** A random start (every automaton but cyclic, whose spirals
  are themselves a loop) restarts while playing when its board empties or
  `cycles.CycleWatch` sees a loop of 2–333 generations play three times in a row.
  The new board is a history entry (not `edited`), so Step back reaches the loop;
  each seed is `cycles.next_seed(first seed, restart number)`, so a seed replays
  its restarts too. A non-empty still board still pauses. The watch costs about
  6 µs per generation on the Mac, counted in the step time.
- **Direct runs.** Without the runtime environment, a still board holds.
- **Page.** `createLivePanel`, added through `program.js`'s hook of the same name,
  draws "Live controls" above Options while this program runs and polls the
  snapshot on the 1.5 s page poll only while playing. A paused frame loads into the
  pattern editor (`ca_editor.js`); "Play from here" or Step forward sends the edit
  first.

## Network Watcher details

The controller watches the network all the time, whatever is on the panel
(always-on-network-watcher, [history](history.md#programs-and-control-2026-12-02-to-12-29)); this program and
Cellular Automata only display what it finds. Other decision numbers are the older
network-watcher project's (`RGBMatrix_Agents` history).
Controller config (`network_watcher` in `config/matrix-controller.json`): `enabled`,
`scan_interval` 30–3600 s (60), `forget_minutes` 1–1440 (10).
Program parameters: `pulse_seconds` 0–30 (7.5; 0 skips the
breathing border), `alert_hold_seconds` 3–300 (30),
`alert_for` `all` (default) or `iphones`, `time_zone` `America/Denver` (default), another listed zone, or `system`, the Pi's own (London).

- **Observer** (`matrix_controller/network_watch.py`). One thread in the web service,
  from start to stop, starting a scan every 60 s and never two at once. It alone writes
  the history. It publishes a snapshot file in the runtime directory, whose path reaches
  programs in `RGB_MATRIX_NETWORK_WATCH_SNAPSHOT`. A failed scan is reported and the next
  one retries; after 3 minutes (or 3 intervals) without a good scan the data is stale.
- **Join alert** (`matrix_controller/arrival_alert.py`). The Network page's "Alert on Pi
  when a device joins network" (off by default, saved in the state directory's
  `network-watch-settings.json`) replaces the running program with Network Watcher for
  the arrival's card, 5 s breathing and 10 s still, then relaunches it with the same
  options, Evolvi Music with its live layers. A launch or stop made meanwhile wins. Other
  programs start over, so an edited or paused Cellular Automata board is lost; with
  `scan_network` on it shows arrivals itself and isn't replaced.
- **Panel side** (`snapshot.py`). A thread reads that file once a second; frames only
  use the cached copy. The first read is the baseline, so opening the display never
  replays old arrivals. Missing, stale, or bad data shows NETWORK SERVICE UNAVAILABLE. A
  direct run without the variable shows the same and never scans.
- **Page.** `/network-watcher`, also at `/programs/network_watcher`, reads the observer,
  so it works with any program or none, and opening it launches nothing. "Show on panel"
  launches with the default options; `/programs/network_watcher/display` has the options.

- **Scan.** Runs as the web service's user, without root or extra packages: one empty UDP datagram
  per address, sent twice, makes the kernel ARP it, and 7 s later `ip -j -s neigh` says who
  answered. The default route's subnet, or the Pi's /24 when it is wider.
  Probes go out 32 to a socket: datagrams waiting for ARP fill a send buffer at about
  224, and one socket silently skipped the last 30 addresses. Refused probes now show
  as a scan problem on the page and in the log.
- **Count.** Includes the Pi, the router, and any device seen within
  `forget_minutes`. Devices are keyed by MAC, so a phone that changes its private
  MAC counts as a new device.
- **Identity** (`identity.py`). DNS and mDNS names, mDNS service records (model, maker,
  friendly name), and whether TCP 62078, Apple's device-sync port, accepts a connection.
  That port with no better name or model gives "iPhone or iPad", which counts as an
  iPhone. The page can mark a device as an iPhone by hand.
- **Home screen.** The Wi-Fi name (`iwgetid`, else the subnet), the count, the time, then the
  last device to connect or disconnect, by type, and when (D-014). A departure is timed at the device's last answer, not
  when `forget_minutes` ran out, and is saved with the history. Only a ring of dots in
  the corner moves, while a scan runs (D-015).
- **Alerts.** Deliberately discreet (D-012): an info card on black whose blue border
  breathes slowly, then rests. No flashing. Shown for a device never seen before, or back after `forget_minutes` unseen. The
  first two scans after the service starts are the baseline and never alert. With `alert_for=iphones`, a
  device recognized within 5 minutes of arriving still alerts.
- **Behind another program** (`background.py`, D-016, D-017, D-019). Cellular Automata's
  `scan_network` (off by default) shows the controller's results: `popup_seconds` 2–15 (5)
  and `time_zone`. The
  automaton freezes during a pop-up, and the count stays in yellow in the corner. Results
  pop up at most every 5 minutes (`QUIET_SECONDS`), but an arrival does at once.
  The fonts must load before matrix init.
- **History** (`history.py`). `/var/lib/rgb-matrix-controller/network-watcher/devices.json`,
  owned by the web service's user. Saved on every change, every 5 minutes, and on stop. A
  history it can't read is never overwritten; the page says devices aren't being saved.
  Earlier versions left it owned by `daemon`: the systemd unit's `ExecStartPre` runs
  `tools/prepare_network_watch_history.py`, which changes only the owner and mode.
- **API and live control.** `GET /api/v1/network-watcher` carries up to 45 devices and 15
  away ones (iPhones first), the last 20 events, and scan state; marking an iPhone goes to
  the observer too. The running display takes only `test_alert`; it refuses
  `mark_iphone` and `stats`.
- **Seen on the Pi (2026-12-19/20, `3f8865d`, when the program itself scanned; the
  observer has not run there yet).** Scanning and saving as `daemon`, six
  devices identified, history kept across a restart, Test alert, marking an iPhone, and
  a real arrival all worked. With `forget_minutes` 1, iPhones were logged leaving and
  returning after 80 s and 140 s, so 1 minute is too short. Behind Cellular Automata,
  Brian's Brain at 15 generations/s froze 5 s per pop-up and resumed; the 5-minute
  pop-up limit is proved by tests only.

## Flight Tracker details

Decision numbers are the flight-tracker project's (complete 2026-12-27; its records are in
git history at `c717233`). Lasting ones are [ADR-0009](decisions/0009-private-program-files.md)
and [ADR-0010](decisions/0010-third-party-hosts-from-the-phone.md).
Parameters: `radius_km` 1–450 (15), `min_altitude_ft` and `max_altitude_ft` 0–60000
(0 and 60000 mean no limit), `show_ground`, `hide_unknown_routes`, `max_flights` 1–10
(5), `display_seconds` 3, 5, 10 or 20 (5), `units` (D-014), and `time_zone`.

- **Data.** Positions from adsb.lol's `/v2/point` every 10 s; routes, airline names and
  IATA flight numbers from adsbdb, at most 4 lookups a poll, cached in memory. Requests
  carry home rounded to 0.1° and the radius plus 8 km, so the exact location never
  leaves the Pi (D-006, D-007). Only `fetch.py` touches the network.
- **Home location** (`home.py`, D-013, D-018). The program's `home` file,
  `{"latitude", "longitude"}`, is saved on the Pi by the phone page. It is the one
  private program file: its `GET` needs control access, as the live snapshot does.
  With `access.require_pairing` off, as the tracked `config/matrix-controller.json`
  ships, every request has control access, so anyone on the LAN can read both; a
  rebinding page can't, because of the `Host` allowlist (quick-items D-026). A managed launch receives it in
  `RGB_MATRIX_PROGRAM_CONFIG`, never in argv or `GET /api/v1/status`. The tracked
  default, `my_programs/flight_tracker/config/home.json`, holds no location; a run
  without a home shows SET HOME and fetches nothing. A direct run's `--lat` and `--lon`
  win over the file.
- **Panel.** A flight card, the quiet clock when nothing matches, offline once the data
  is over 60 s old, connecting before the first poll, and set home.
- **Units.** `aviation` (ft, kt, nm, ft/min), `imperial` (ft, mph, mi, ft/min), or
  `metric` (m, km/h, km, m/s) on the card, the clock's WITHIN line, and the phone's
  list. The filters stay in km and ft.
- **Live control** (`live.py`). `snapshot` holds the flights passing the filters,
  nearest first, at most 20, each as the card's text with whether it takes turns and
  its offset as a fraction of the radius; the data's age, the last errors, the screen;
  and, for the street map, the request circle and home's offset from its centre. No
  aircraft or home coordinates. `stats` and commands are refused.
- **Page** (`static/js/programs/flight_tracker.js`). The flight list, a radar plot, and
  an opt-in street map on OpenStreetMap tiles (D-016, D-017). The street map is a fixed
  view of the request circle, at most 9 tiles, loaded with
  `referrerpolicy="strict-origin-when-cross-origin"` and shown with "© OpenStreetMap
  contributors". Only this page's CSP adds `https://tile.openstreetmap.org` to
  `img-src`. The phone remembers only that the street map is on.
- **Finding home** (D-022, D-023). The Home location section has a "Find by name"
  search: on Search or Enter the phone asks OpenStreetMap's Nominatim
  (`/search?format=jsonv2&limit=5`) and lists up to 5 places with the ODbL
  attribution; choosing one fills Latitude and Longitude rounded to 5 decimals, which
  Launch or Send update saves like typed values. Under Nominatim's usage policy it
  never searches while typing, sends one request at a time at least 1 s apart, and
  answers a repeated query from the page's memory; the gap and the memory are per page,
  so a reload or a second phone starts afresh. What is typed goes to
  openstreetmap.org, and the page says so. The two boxes ask for the full keyboard,
  because the iPhone's decimal keypad has no minus key; every number box with a negative
  minimum does (`numberInputMode` in `static/js/model.js`), the FFT page's Base floor too. Using the phone's own location
  needs HTTPS ([roadmap](roadmap.md#phone-location-over-https)).
- **Seen on the Pi** (`50c2f0b`, 2026-12-27). A direct run with `--lat`/`--lon` drew
  readable cards and cleared on SIGTERM; a phone launch found home by name, ran as
  `daemon` with no coordinates in argv, and drew live cards, the clock with Min altitude
  60000, and the phone's list, radar plot, and street map. The offline screen has not
  been seen on the panel, after an internet cut or on the setup AP ([roadmap](roadmap.md#2026-12-27--flight-tracker--low--offline-screen-not-yet-seen-on-the-pi)).
