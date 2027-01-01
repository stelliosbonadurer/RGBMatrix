# Evolvi RGB architecture

This document explains how the Evolvi RGB project works, with a detailed reference
for the music visualizer. It is intended for people evaluating the repository,
building a similar system, or changing this one. Runtime behavior in the source code
is authoritative; the most important implementation links are included throughout.

## System at a glance

The project turns a Raspberry Pi 4 and a 64x64 HUB75 panel into a phone-controlled
display. Three independently useful parts cooperate:

1. **The control plane** in [`matrix_controller/`](matrix_controller/) serves the
   phone UI, validates typed requests, stores scenes and saved layers, and owns exactly one
   visualization child process at a time.
2. **The network plane** in [`matrix_network/`](matrix_network/) is a small
   privileged helper that manages known networks and the fallback setup access
   point through NetworkManager.
3. **The visualization processes** in [`my_programs/`](my_programs/) own the LED
   panel. The main visualization is the modular FFT runtime in
   [`my_programs/fft_program/`](my_programs/fft_program/).

```text
 phone browser
      |
      | HTTP :8080
      v
 matrix_controller (unprivileged web service)
      |                    |
      | fixed argv         | narrow Unix-socket requests
      v                    v
 one visualization     matrix_network (root helper)
 child process              |
      |                     v
      |               NetworkManager
      v
 rpi-rgb-led-matrix --> HUB75 panel
      ^
      |
 USB microphone or Bluetooth loopback --> FFT audio capture
```

The web service deliberately does not import the matrix, NumPy, or audio libraries.
Programs come from a reviewed allowlist in
[`matrix_controller/registry.py`](matrix_controller/registry.py), and their
arguments come from typed definitions in
[`matrix_controller/definitions.py`](matrix_controller/definitions.py). The API
cannot submit a script path, shell command, or arbitrary argument list.

## Process and privilege boundaries

`matrix_controller` normally runs as an unprivileged service account. It launches a
single allowlisted visualization under `sudo` because the native matrix driver needs
GPIO access. The supervisor owns the child's process group, stops the current program
before starting another, and escalates from `SIGTERM` to `SIGKILL` after a bounded
timeout.

`matrix_network` is a separate root service. The web service can ask it to perform a
small set of validated operations over a group-restricted Unix socket; it cannot run
`nmcli` or write Wi-Fi credentials itself. A GPIO recovery-button watcher has a
root-peer-only operation that is intentionally absent from the HTTP API.

The web service also watches the local network from one background thread, whatever is
on the panel. Network Watcher and Cellular Automata read its published snapshot and never
scan themselves.

The FFT child gets a private, per-run Unix socket and a random capability in its
environment. This channel is used for runtime snapshots and complete layer-structure
updates. Run IDs and revisions reject commands from stale browser tabs. Structure
changes are validated and compiled away from the render loop, then activated between
frames.

The HTTP control interface is designed for a trusted LAN. Visualization control is
open when `access.require_pairing` is `false` (the tracked configuration's current
setting), traffic is plain HTTP, and port 8080 must not be exposed to the internet.
Every request's `Host` must name the controller (an IP literal, `localhost`, the
hostname or its `.local` name, or `access.allowed_hosts`), which refuses DNS-rebinding
pages ([ADR-0006](docs/decisions/0006-lan-control-access.md)).
Network administration still requires the administrator token.

## Control flow

A normal phone launch follows this path:

1. The browser reads the visualization catalog and builds controls from the typed
   parameter metadata.
2. `POST /api/v1/run` is validated against that catalog. Shared matrix values come
   from the matrix settings store; the client cannot smuggle in extra arguments.
3. The supervisor stops the previous child, constructs a fixed argument vector, and
   launches the requested program.
4. For the FFT, the launch may include a complete initial layer structure. Later
   edits use the private runtime channel and do not restart the audio stream.
5. The visualization draws a back buffer and swaps it on vertical sync.

The FFT's configuration is split intentionally:

- **Launch parameters** choose the audio endpoint and the analysis window's length and method. A
  change requires a new child process.
- **The layer structure** chooses the output backend and all layers. It can be
  replaced while the child is running.
- **Shared matrix parameters** describe panel hardware and brightness. They are used
  by every visualization and also require a relaunch.

## FFT runtime architecture

The FFT runtime has one capture stream, one analysis that every layer
reads unless it chooses its own, and up to 16 ordered display layers. Layers can use different ranges, frequency spacing,
noise floors, weighting curves, level behavior, and themes. Layers with the same analysis
and projection settings share the same projected result; every layer still owns its own
auto-level envelope, smoothing, peaks, and renderer state.

Everything that is read from the sound, with its limits and how a layer gets it, is listed in
[docs/analyzers.md](docs/analyzers.md).

| Responsibility | Source |
| --- | --- |
| Startup and render loop | [`main.py`](my_programs/fft_program/main.py) |
| Audio capture, FFT worker, and latest-value transport | [`core/audio.py`](my_programs/fft_program/core/audio.py) |
| Frequency-bin layout, normalization, floors, and weights | [`core/analysis_plan.py`](my_programs/fft_program/core/analysis_plan.py) |
| Analyzer/projection ownership and reuse | [`core/analyzer_registry.py`](my_programs/fft_program/core/analyzer_registry.py) |
| Complete layer contract and validation | [`core/layer_plan.py`](my_programs/fft_program/core/layer_plan.py) |
| Rolling average, auto level, gain, response, smoothing, and peaks | [`core/scaling.py`](my_programs/fft_program/core/scaling.py) |
| Structure validation and frame-boundary activation | [`structural_control.py`](my_programs/fft_program/structural_control.py) |
| Direct and Pillow output paths | [`core/output.py`](my_programs/fft_program/core/output.py) |

### Threads and data movement

```text
PortAudio callback
    copy newest mono block; increment generation; wake worker
              |
              v
analysis worker (no backlog)
    Hann window -> one 8192-point rFFT -> magnitude spectrum
    -> one projection for each distinct layer projection
    -> fixed two-slot latest-value transports
              |
              v
render thread
    process bounded control work between frames
    -> activate a staged layer plan
    -> lease each latest projection once
    -> per-layer level and motion processing
    -> draw visible layers bottom to top
    -> SwapOnVSync
```

The PortAudio callback does no FFT work. It publishes only the newest block, so slow
analysis cannot create an unbounded queue. The worker likewise analyzes only the
newest generation. The render thread reuses the newest complete analysis when it
draws faster than audio analysis. Each projection uses two preallocated `float32`
slots so the worker never overwrites a result while rendering is reading it.

## FFT signal path and equations

The notation below matches the implementation:

- $N$ is `analysis_window`, the number of real captured samples.
- $M$ is `fft_size`, currently 8192.
- $f_s$ is the audio device's native sample rate.
- $B$ is the panel width and therefore the number of bars (64 on the tested panel).
- $x[n]$ is a mono sample scaled to approximately $[-1,1]$.

### 1. Capture, window, and transform

Each analysis takes $H$ new samples (`analysis_step`, 256 by default) and covers the newest $N$, so
a window longer than $H$ overlaps the one before it. The `separate` method instead waits
for $N$ new samples ($H=N$ below). USB input is
captured as `float32`. The Bluetooth loopback is captured as `int32` and scaled into
the same `float32` range.

The block is multiplied by a Hann window:

$$
w[n] = \frac{1}{2}\left(1-\cos\frac{2\pi n}{N-1}\right),
\qquad y[n]=x[n]w[n].
$$

It is zero-padded to $M$ samples and transformed with a real DFT:

$$
X[k] = \sum_{n=0}^{N-1} y[n]e^{-j2\pi kn/M},
\qquad A[k]=|X[k]|,
\qquad f_k=\frac{k f_s}{M}.
$$

Zero-padding makes the sampled spectrum grid $f_s/M$ Hz apart, but it does not add
new information. The real time/frequency tradeoff is set by $N$: window duration is
$N/f_s$, analysis cadence is $f_s/H$ at every window, and information resolution is
approximately $f_s/N$.

| Window $N$ | Window at 44.1 kHz | Analyses/s, $H=256$ | Information resolution | Window at 48 kHz |
| ---: | ---: | ---: | ---: | ---: |
| 512 | 11.61 ms | 172.27 | 86.13 Hz | 10.67 ms |
| 1024 | 23.22 ms | 172.27 | 43.07 Hz | 21.33 ms |
| 2048 | 46.44 ms | 172.27 | 21.53 Hz | 42.67 ms |
| 4096 | 92.88 ms | 172.27 | 10.77 Hz | 85.33 ms |
| 8192 | 185.76 ms | 172.27 | 5.38 Hz | 170.67 ms |

### 2. Bar edges and FFT-bin membership

For a layer covering $f_{min}$ through $f_{max}$, `frequency_scale` determines the
$B+1$ edges. Linear spacing is

$$
e_i=f_{min}+\frac{i}{B}(f_{max}-f_{min}),
$$

while logarithmic spacing is

$$
e_i=f_{min}\left(\frac{f_{max}}{f_{min}}\right)^{i/B}.
$$

A third value, `notes`, divides nothing: 12 bars show the notes C to B, all octaves of the
range together ([ADR-0013](docs/decisions/0013-notes.md)). The rest of this section is about
the first two.

Bar $i$ owns every FFT bin whose center frequency is in the half-open interval
$[e_i,e_{i+1})$. A bar with no FFT-bin center in its interval is exactly zero. This
can happen in narrow low-frequency logarithmic bars; the editor hatches those bars.
Changing to linear spacing can help, but no spacing can create resolution that is
absent from the captured block.

The curve position for a bar is computed from its arithmetic frequency center
$c_i=(e_i+e_{i+1})/2$:

$$
p_i=\frac{c_i-f_{min}}{f_{max}-f_{min}}
$$

for linear spacing, or

$$
p_i=\frac{\log_{10}(c_i/f_{min})}{\log_{10}(f_{max}/f_{min})}
$$

for logarithmic spacing.

### 3. Aggregation and full-scale normalization

The magnitudes assigned to a bar form a set $K_i$. The `aggregation` setting selects
one raw value:

$$
R_i =
\begin{cases}
\frac{1}{|K_i|}\sum_{k\in K_i} A[k] & \texttt{mean} \\
\sqrt{\sum_{k\in K_i} A[k]^2} & \texttt{band_energy} \\
\max_{k\in K_i} A[k] & \texttt{max}.
\end{cases}
$$

An empty $K_i$ produces zero. `mean` and `max` use the full-scale factor

$$
s=\frac{2}{\sum_n w[n]},
$$

while `band_energy` uses

$$
s=\frac{2}{\sqrt{M\sum_n w[n]^2}}.
$$

These factors make a full-scale, bin-centered sine read 1.0 (0 dBFS) under the
conditions appropriate to each aggregation: a bar its peak fills for `mean`, a bar
containing its center bin for `max`, or a bar containing its windowed energy for
`band_energy`. Wide bars suppress a narrow tone under `mean`; `band_energy` naturally
gives more weight to bands that contain more energy; `max` ignores all but the
strongest bin.

### 4. Noise-floor and weighting curves

`floor_points` and `weight_points` are piecewise-linear curves over $p\in[0,1]$.
Interpolation is linear between adjacent points and constant beyond the first or
last point.

Let $o(p_i)$ be the interpolated floor offset in dB. The effective floor is

$$
F_i=\operatorname{clip}(\texttt{noise_floor_dbfs}+o(p_i),-120,-20).
$$

The equivalent raw magnitude floor is

$$
Q_i=\frac{10^{F_i/20}}{s}.
$$

Let $W(p_i)$ be the interpolated frequency weight. The projected, nonnegative bar
value in full-scale units is

$$
z_i=\max(R_i-Q_i,0)\,s\,W(p_i).
$$

The floor is deliberately subtracted before weighting: raising a weight cannot make
below-floor room noise reappear. Layout, interpolated values, normalization, and raw
floors are compiled once when a structure is accepted, not recomputed every frame.

### 5. Rolling average, auto level, gain, and response

Every layer processes its projected vector independently. With `average_window` $w$ on,
each bar first becomes a centered weighted average across the columns, mixed with the bar
itself by `average_strength` $q$:

$$
z_i \leftarrow (1-q)\,z_i + q\,\frac{\sum_j k_{j-i}\,z_j}{\sum_j k_{j-i}},
\qquad k_d=\tfrac12+\tfrac12\cos\frac{2\pi d}{w+1},\quad |d|\le\tfrac{w-1}{2}.
$$

Both sums take only the columns on the panel, so bars don't sink at its edges. Auto level
reads the averaged bars, so the panel stays as full. Let
$L_t=(\max_i z_i)^2$. The auto-level envelope uses an asymmetric exponential step:

$$
\alpha(\Delta t,\tau)=1-e^{-\Delta t/\tau},
\qquad E_t=E_{t-1}+\alpha(L_t-E_{t-1}).
$$

`auto_level_attack_seconds` supplies $\tau$ when $L_t>E_{t-1}$;
`auto_level_release_seconds` supplies it otherwise. With auto level enabled, the
divisor is

$$
D_t=\max\left(\sqrt{E_t}\,\texttt{headroom},
10^{-\texttt{max_boost_db}/20}\right).
$$

With it disabled, the implementation uses the fixed full-scale reference
$0.3/127.75\approx0.002348$. The envelope keeps tracking so turning auto level back
on does not start from stale state.

Gain and the response curve then produce

$$
u_i=\left(z_i\frac{\texttt{gain}}{D_t}\right)^{\texttt{response_curve}}.
$$

### 6. Motion, peaks, and drawing

Rise/fall smoothing uses the same exponential fraction as auto level, with separate
time constants selected according to the sign of $u_i-h_i$:

$$
h_i \leftarrow h_i + \left(1-e^{-\Delta t/\tau}\right)(u_i-h_i).
$$

A zero time constant means an immediate step. Time steps are clamped to 0.25 s after
a stall, and a new layer's first update uses 1/86 s. Peak markers follow the smoothed
height, hold for `peak_hold_seconds`, then fall at `peak_fall_rate` panel heights per
second.

The default `direct` renderer maps $h_i$ to pixels with
`int(h_i * panel_height)`. Standard bars clamp $h_i$ to $[0,1]`; overflow bars may
exceed 1 and wrap through theme colors while still showing at most one panel-height
of pixels. Visible layers draw in structure order, bottom to top, then the canvas is
swapped on vertical sync.

## Complete FFT parameter reference

The tables below describe the supported public contract. Every layer-settings field
is required in a raw `structure.set` document; the phone UI and scene loader fill in
defaults for users. The layer-setting tables, from "Range & weighting"
through "Dynamic theme", are generated from `current_bars_settings_descriptor()`
in [`core/layer_plan.py`](my_programs/fft_program/core/layer_plan.py). Edit the
descriptor, then run `python -m tests.test_fft_settings_reference --write`.

### FFT launch parameters

The shared `led_*` options are documented by the API and
[`matrix_controller/definitions.py`](matrix_controller/definitions.py). The five
FFT-specific launch parameters are:

| Parameter | Values | Default | Effect |
| --- | --- | --- | --- |
| `audio_source` | `usb-mic`, `bluetooth` | `usb-mic` | Selects the capture endpoint. Bluetooth uses the deployed ALSA loopback bridge. An unavailable source fails before panel initialization; there is no silent fallback. |
| `analysis_window` | `512`, `1024`, `2048`, `4096`, `8192` | `512` | Real samples per Hann window. Larger values improve real frequency detail but increase latency. The analysis method sets the analysis cadence. |
| `analysis_method` | `overlapping`, `separate`, `per_frequency` | `overlapping` | Overlapping windows are analyzed after every step of new samples, so the cadence is the same at every length. Separate windows wait for all-new samples, so the cadence is $f_s/N$. The two are identical when the step equals the window. `per_frequency` overlaps and gives each frequency its own window length, blending five FFTs. |
| `analysis_step` | `256`, `512` | `256` | New samples $H$ between overlapping analyses. A shorter step raises the analysis cadence and its cost, not the resolution. |
| `window_cycles` | `8`, `16`, `32` | `16` | With `per_frequency`, $N(f)$ is this many periods of $f$, within 512-8192 samples, so resolution is about $f/16$ at the default. |

The transform size is currently 8192, the window type is Hann, the
USB mic delivers 256 samples per callback and Bluetooth 512, the sample rate comes from the selected device, and
the number of bars is the matrix width. These are implementation properties, not
live layer parameters.

The FFT also receives the shared matrix launch parameters below. The code defaults
are shown; the tracked deployment configuration selects `adafruit-hat-pwm` instead
of the `led_gpio_mapping` code default.

| Parameter | Type or choices | Code default | Purpose |
| --- | --- | --- | --- |
| `led_rows` | integer, 1-256 | `64` | Rows per panel. |
| `led_cols` | integer, 1-256 | `64` | Columns per panel. |
| `led_chain` | integer, 1-16 | `1` | Daisy-chained panels. |
| `led_parallel` | integer, 1-3 | `1` | Parallel panel chains. |
| `led_pwm_bits` | integer, 1-11 | `11` | PWM color depth. |
| `led_brightness` | integer, 1-100 | `100` | Whole-panel output brightness percentage. |
| `led_gpio_mapping` | `regular`, `regular-pi1`, `adafruit-hat`, `adafruit-hat-pwm` | `adafruit-hat` | Native driver pin mapping. |
| `led_slowdown_gpio` | integer, 0-5 | `2` | GPIO timing slowdown. |
| `led_scan_mode` | `0` progressive or `1` interlaced | `1` | Panel scan mode. |
| `led_pwm_lsb_nanoseconds` | integer, 10-1000 | `130` | PWM least-significant-bit duration. |
| `led_show_refresh` | boolean | `false` | Prints native panel refresh rate. |
| `led_no_hardware_pulse` | boolean | `false` | Disables hardware-assisted GPIO pulses. |
| `led_rgb_sequence` | `RGB`, `RBG`, `GRB`, `GBR`, `BRG`, `BGR` | `RGB` | Physical channel order. |
| `led_pixel_mapper` | string, at most 128 characters | empty | Native pixel-mapper chain, such as `Rotate:90`. |
| `led_row_addr_type` | integer, 0-4 | `0` | Native row-addressing strategy. |
| `led_multiplexing` | integer, 0-17 | `0` | Native multiplexing mapper. |
| `led_panel_type` | string, at most 64 characters | empty | Optional chipset name such as `FM6126A`. |
| `led_no_drop_privs` | boolean | `false` | Keeps root privileges after native matrix initialization. |

### Structure and layer identity

The complete live document has this shape:

```json
{
  "output_backend": "direct",
  "colors": {
    "source": "theme", "theme": "ocean",
    "scheme": "neighbors", "distance": 50, "complement": false, "angles": [-50, 50, 180],
    "points": [{"hue": 250, "strength": 1, "light": 1}], "top": "same", "top_distance": 50,
    "top_white": 1, "blend": [0, 0.5, 1], "own_blends": [null, null, null, null], "bottom_dim": 0,
    "music_influence": 0, "music_loudness": true, "music_loudness_returns": true,
    "music_tone": true, "music_hue": "tone", "music_tone_returns": true,
    "music_moments": false, "music_moments_to": "turn", "music_moods": [], "music_moments_return": true,
    "music_return_seconds": 15.0,
    "rotation_enabled": false, "rotation_themes": [], "rotation_change": "time",
    "rotation_seconds": 60, "rotation_fade_seconds": 2
  },
  "layers": [
    {
      "layer_id": "main",
      "layer_type": "current-bars",
      "analyzer_id": "main-audio",
      "visible": true,
      "settings": { "...": "all fields from the tables below" }
    }
  ]
}
```

| Field | Contract |
| --- | --- |
| `output_backend` | `direct` (default and general-purpose) or `pillow-bulk` (restricted 64x64 comparison path). |
| `colors` | Optional; the shared colors for layers whose theme is `display_color_1`, `display_color_2`, `display_color_3`, or `display_color_4`, shown as Color 1 to Color 4 ([ADR-0015](docs/decisions/0015-shared-colors.md)). Left out, it is the defaults shown above; given, every field is required but `top_white`, `bottom_dim`, `blend`, `own_blends`, and the `music_` ones, which older scenes lack. `source` is `theme` or `map`. `theme` is any theme but those four. `scheme` is `family`, `neighbors`, `opposite`, `triad`, `tetrad`, or `free`; `distance` (-90 to 90) is how many degrees apart its hues lie, `complement` adds the opposite to `neighbors` and `triad`, and `angles` are Colors 2 to 4's for `free` (-180 to 180). The color map starts at `points`: one for the bottom of the bars, and a second for the top only when `top` is `free`, each a `hue` of 0-360 (OKLab's), a `strength` of 0-1, and a `light` of 0.4-1. Otherwise `top` is `same`, `white`, `neighbors`, `triad`, or `opposite`, with `top_distance`. `top_white` (0-1) is how far a white top goes from the bottom's color to white. `blend` has three places up the bars that never go down, 0-1: up to the first is only the bottom's color, at the second half of each, and from the third only the top's. `own_blends` has the same for Colors 1 to 4 each, or null for a color that is linked and has `blend`. `bottom_dim` (0-0.6) darkens the bottom of the bars. `drift` is `off`, `wander`, at `drift_speed` (1-60 degrees a second), or `jump`, every `drift_jump_seconds` (1-300) or, with `drift_jump_random`, after a random time up to that ([ADR-0022](docs/decisions/0022-colors-wander-or-jump.md)). `music_influence` (0-1) is how far the music shifts the map's colors, and `music_loudness` (strength), `music_tone` (hue, by `music_hue`: `tone` or `notes`), and `music_moments` (big moments) are by what; `music_moments_to` is what those do: `turn`, `scheme` or `random` (new colors by chance, fitting the scheme or any), or `moods`, which goes to one of `music_moods`, up to 8 looks with a `name` each ([ADR-0020](docs/decisions/0020-big-moments-to-new-colors.md)); `music_loudness_returns`, `music_tone_returns`, and `music_moments_return` say whether the colors come back or stay, and `music_return_seconds` (3-60) how long coming back takes; `music_beat` lets the beat move them, by `music_beat_amount` (0-1) and by what `music_beat_moves` says, `hue` or `strength`, `music_beat_delay_ms` (-200 to 200) moves the beat in time, and with `music_moments_on_beat` big moments wait for one ([ADR-0021](docs/decisions/0021-beat.md)) ([ADR-0017](docs/decisions/0017-music-moves-the-colors.md), [ADR-0018](docs/decisions/0018-big-moments-and-staying.md)). `POST /api/v1/runtime/colors` moves all but the source and theme while it runs ([ADR-0016](docs/decisions/0016-color-map-steering.md)). The rotation fields work as a layer's do, with a theme. |
| `layers` | Ordered bottom-to-top list, from zero through 16 items. An empty list intentionally blanks the panel. |
| `layer_id` | Unique, trimmed, nonempty string of at most 64 characters. Keeping an ID across an update preserves that layer's envelope, smoothing, peak, and particle state. |
| `layer_type` | `current-bars` (spectrum bars, the tables below), `music-automata` (factions of cells that the 12 notes or frequency ranges feed, `direct` only; [ADR-0025](docs/decisions/0025-music-automata-factions.md)), `clock` (the time of day, `direct` only), or `album-art` (the cover of the song playing, found through Shazam, `direct` only; [ADR-0011](docs/decisions/0011-song-lookups-from-the-pi.md)). The snapshot's `capabilities` lists the types; `core/layer_types.py` registers them. |
| `analyzer_id` | `main-audio` (the launch-owned FFT analyzer) for every layer type; `clock` and `album-art` ignore its result. `music-signals` is still offered, but no type takes it. |
| `visible` | Boolean. Invisible layers remain in the structure but are not rendered. |

The entire encoded launch structure is limited to 64 KiB. A raw structure replaces
the whole current layer list and backend; it is not a patch.

### Analysis

A bars layer reads the Analyzer section's analysis or its own, on the same capture and
step ([ADR-0012](docs/decisions/0012-analysis-per-layer.md)). It can also show only the drums or only the
held sounds of either ([ADR-0024](docs/decisions/0024-drums-and-held-sounds.md)). Changing these is a live update.

<!-- BEGIN GENERATED fft-settings:analysis -->
| Setting | Type and range | Default | What it changes |
| --- | --- | --- | --- |
| `sound_part` | `everything`, `drums`, or `held` | `everything` | Which part of the music this layer shows. The split is a good guess: some of the other part always gets through. It works best with a window of 2048. |
| `sound_part_strength` | number, 0-1 (page: 0-100 %) | `0.5` | More keeps the other part out better, but also takes more from the part you want. 0 % is the whole sound. Used only when `sound_part` is not `everything`. |
| `analysis_method` | `shared`, `overlapping`, `separate`, or `per_frequency` | `shared` | How this layer listens. It changes live, without a relaunch. The source and step stay the Analyzer section's. |
| `analysis_window` | `512`, `1024`, `2048`, `4096`, or `8192` | `1024` | Shorter reacts faster; longer tells nearby notes apart better. Background noise reads differently between windows, so the noise floor may need adjusting. For a layer that snaps to hits, lower Rise too: it usually slows the bars more than the window does. Used only when `analysis_method` is `overlapping` or `separate`. |
| `window_cycles` | `8`, `16`, or `32` | `16` | How many periods of a frequency its window holds. More tells nearby notes apart better but reacts later. Used only when `analysis_method` is `per_frequency`. |
<!-- END GENERATED fft-settings:analysis -->

### Range & weighting

<!-- BEGIN GENERATED fft-settings:range -->
| Setting | Type and range | Default | What it changes |
| --- | --- | --- | --- |
| `min_freq` | number, 1-24000 | `100` | Lowest frequency in Hz shown by the leftmost bar. |
| `max_freq` | number, 1-24000 | `6300` | Highest frequency in Hz shown by the rightmost bar. It must be above Min Hz and at most half the sample rate. |
| `frequency_scale` | `log`, `linear`, or `notes` | `log` | How the bars divide the range. Weighting and floor points are placed along the log or linear scale; Notes uses neither. |
| `noise_floor_from` | `room` or `own` | `room` | Changing the floor by hand makes it My own. |
| `noise_floor_dbfs` | number, -120 to -20 | `-65` | Level subtracted from every bar before weighting, in dB below full scale. Raise it (toward -20) if bars move with no audio; lower it (toward -120) to show quieter sound. The floor points shape it per bar; Calibrate noise floor sets both from the room. |
| `floor_points` | 1-16 points | `[{"position": 0.0, "offset_db": 0.0}]` | Noise floor curve: each bar's floor is the base floor plus the offset at its position, linear between points and flat beyond the first and last, kept between -120 and -20 dBFS. One point at 0 dB is a flat floor. Points are sorted by position, and two points can't share one. Each point has `position` 0-1 and `offset_db` -100 to 100. Used only when `frequency_scale` is `log` or `linear`. |
| `aggregation` | `mean`, `band_energy`, or `max` | `mean` | How the FFT bins in one bar combine: mean (their average), band_energy (their total energy, so wide treble bars read higher), or max (the loudest bin). Each reads a full-scale tone as 0 dBFS in a bar that holds the tone. Used only when `frequency_scale` is `log` or `linear`. |
| `weight_points` | 1-16 points | see below | Frequency weighting curve: linear between points, flat beyond the first and last. Points are sorted by position, and two points can't share one. Each point has `position` 0-1 and `weight` 0-100. Used only when `frequency_scale` is `log` or `linear`. |

The default `weight_points` are:

```json
[
  {"position": 0.0, "weight": 0.45},
  {"position": 0.1, "weight": 0.752},
  {"position": 0.3, "weight": 2.019},
  {"position": 0.6, "weight": 4.888},
  {"position": 1.0, "weight": 10.0}
]
```
<!-- END GENERATED fft-settings:range -->

`min_freq`, `max_freq`, `frequency_scale`, `aggregation`, `noise_floor_dbfs`,
`floor_points`, and `weight_points` together identify a projection. Layers with the
same seven values reuse one projection of the shared FFT.

### Level

<!-- BEGIN GENERATED fft-settings:level -->
| Setting | Type and range | Default | What it changes |
| --- | --- | --- | --- |
| `auto_level` | boolean | `true` | On: bar height follows the music's recent loudness. Off: a fixed reference, so quiet music stays short and loud music tall; set the size with Gain. |
| `auto_level_headroom` | number, 1-10 | `2` | Room above the recent loudness before a bar reaches full height. Higher gives shorter bars and fewer that fill the panel. Used only when `auto_level` is `true`. |
| `auto_level_attack_seconds` | number, 0.01-30 | `20` | Time constant for adapting to louder music, in seconds. Lower reins in a sudden loud passage sooner; higher lets it fill the panel longer. Used only when `auto_level` is `true`. |
| `auto_level_release_seconds` | number, 0.01-30 | `10` | Time constant for adapting to quieter music, in seconds. Lower brings a quiet passage back up sooner; higher keeps it short longer. Used only when `auto_level` is `true`. |
| `auto_level_max_boost_db` | number, 0-120 | `68` | Most auto level may raise quiet music, in dB. Higher keeps quiet passages tall; lower lets them stay short. Used only when `auto_level` is `true`. |
| `gain` | number, 0.1-10 | `1.5` | Multiplies bar height after auto level: 2 is twice as tall, 0.5 half. With overflow on, taller bars wrap into the next color. |
| `response_curve` | number, 0.25-4 | `1` | Shapes bar height after auto level and gain (height = level ^ curve). Below 1 lifts quiet bars toward loud ones; above 1 makes loud bars stand out more. 1 is linear. |
<!-- END GENERATED fft-settings:level -->

Auto level divides each bar by the recent peak envelope, and `auto_level_headroom`
multiplies that divisor. With auto level off, a fixed reference is the divisor. Attack and
release keep tracking the envelope while auto level is off, so the level is ready
when it is switched back on.

### Look

<!-- BEGIN GENERATED fft-settings:look -->
| Setting | Type and range | Default | What it changes |
| --- | --- | --- | --- |
| `theme` | one of the choices below | `ocean` | Color theme for this layer: it sets the bar, overflow, and peak colors. The Mood Colors match other layers that use them; the Colors page sets them. |
| `brightness` | number, 0.1-1 (page: 10-100 %) | `1` | Scales this layer's colors, peaks included. It doesn't change bar height. 100 % is the theme's own colors; the panel's LED brightness still applies on top. |
| `rotation_enabled` | boolean | `false` | Move through several themes: the Theme above first, then the list in order, then again. A theme of the particles' own doesn't rotate. Used only when `theme` is not `display_color_1`, `display_color_2`, `display_color_3`, or `display_color_4`. |
| `rotation_themes` | list of up to 8 different themes | `[]` | Up to 8 themes that follow, in this order. With none, the Theme stays. Used only when `rotation_enabled` is `true`. |
| `rotation_change` | `time`, `song`, `time_or_song`, `moment`, or `time_or_moment` | `time` | What moves to the next theme. New songs need Song recognition, a switch under Analyzer, and are noticed several seconds after they start. A big moment is when the music gets much louder at once, or the bass comes back. Used only when `rotation_enabled` is `true`. |
| `rotation_seconds` | number, 5-3600 | `60` | Seconds from one change to the next, the fade included. Used only when `rotation_change` is `time`, `time_or_song`, or `time_or_moment`. |
| `rotation_fade_seconds` | number, 0-10 | `2` | Seconds a change takes; 0 changes at once. Themes whose colors run the same way, up the bars or across them, blend. Others dim to dark and back. Used only when `rotation_enabled` is `true`. |
| `gradient` | boolean | `false` | On: each pixel gets its own color along the bar. Off: one color per bar. |
| `overflow` | boolean | `true` | On: loud bars wrap past the top in layered colors. Off: bars stop at the top. |
| `bars` | boolean | `true` | Draw the bars. Turn off to show only the peak markers. |
| `full` | boolean | `false` | Light the whole column, crossfading at the bar height. |
| `average_window` | one of the choices below | `off` | Smooths the shape across the panel: each bar becomes the average of the columns around it, and the nearest count most. This is how many columns, the bar itself included. Wider is smoother, with less detail. |
| `average_strength` | number, 0-1 (page: 0-100 %) | `1` | How much of each bar is the average. 100 % is all of it; 50 % is half the average and half the bar itself, so single peaks still stand out. Used only when `average_window` is not `off`. |

The `theme` choices are `album`, `album_contrast`, `album_skyline`, `album_vivid`, `amethyst`, `aurora`, `autumn`, `blossom`, `display_color_1`, `display_color_2`, `display_color_3`, `display_color_4`, `dynamic`, `dynamic_lateral_gradient`, `forest`, `moonlight`, `notes`, `notes_chord`, `notes_each`, `ocean`, `rainbow`, `vice_city`, `vice_orange`, `vice_pink`, `vice_purple`, `vice_skyline`, `vice_teal`, `vu_meter`, and `warm`.

The `average_window` choices are `off`, `3`, `5`, `7`, `9`, `11`, `13`, `17`, `21`, `25`, and `33`.
<!-- END GENERATED fft-settings:look -->

Besides the built-in choices above, a layer can name a custom theme by its `my_*` ID,
which renaming a theme never changes. Custom theme
definitions are loaded at launch, not hot-reloaded. A saved layer that names a missing
valid `my_*` theme falls back to `ocean` at launch and reports that fallback in the
runtime snapshot.

### Peaks

<!-- BEGIN GENERATED fft-settings:peaks -->
| Setting | Type and range | Default | What it changes |
| --- | --- | --- | --- |
| `peak_enabled` | boolean | `false` | Show a marker that holds at each bar's recent peak. |
| `peak_color_mode` | `white`, `bar`, `contrast`, or `peak` | `contrast` | Peak marker color: white, the bar's color, a contrasting color, or the theme's peak color. Used only when `peak_enabled` is `true`. |
| `peak_hold_seconds` | number, 0-10 | `0.09` | Seconds a peak marker stays put before falling. Higher holds longer. Used only when `peak_enabled` is `true`. |
| `peak_fall_rate` | number, 0-50 | `7` | How fast a peak marker drops after its hold, in panel heights per second. Higher falls faster; 0 never falls. Used only when `peak_enabled` is `true`. |
<!-- END GENERATED fft-settings:peaks -->

### Motion

<!-- BEGIN GENERATED fft-settings:motion -->
| Setting | Type and range | Default | What it changes |
| --- | --- | --- | --- |
| `shadow_enabled` | boolean | `false` | Let pixels fade out over a few frames instead of switching off. |
| `smoothing_rise_seconds` | number, 0-5 | `0.2` | Time constant for bars rising toward a louder value, in seconds. Lower is snappier; 0 is instant. |
| `smoothing_fall_seconds` | number, 0-5 | `0.2` | Time constant for bars falling toward a quieter value, in seconds. Higher leaves a longer tail; 0 is instant. |
<!-- END GENERATED fft-settings:motion -->

### Dynamic theme

<!-- BEGIN GENERATED fft-settings:dynamic -->
| Setting | Type and range | Default | What it changes |
| --- | --- | --- | --- |
| `dynamic_cycle_speed` | number, 0-5 | `0.06` | Color cycling speed for the dynamic themes; ignored by other themes. Used only when `theme` is `dynamic` or `dynamic_lateral_gradient`, or `rotation_themes` lists one. |
| `dynamic_frozen` | boolean | `false` | Pause color cycling for the dynamic themes. Used only when `theme` is `dynamic` or `dynamic_lateral_gradient`, or `rotation_themes` lists one. |
<!-- END GENERATED fft-settings:dynamic -->

### Particles

<!-- BEGIN GENERATED fft-settings:particles -->
| Setting | Type and range | Default | What it changes |
| --- | --- | --- | --- |
| `particles_enabled` | boolean | `false` | Loose particles on top of the bars: rising bars throw them, and they fall, bounce, and slide downhill. |
| `particle_count` | integer, 1-128 | `48` | How many particles there are. 64 would cover a flat panel one deep. Used only when `particles_enabled` is `true`. |
| `particle_radius` | integer, 1-15 | `1` | 1 is a single pixel. More makes balls that rest across the bars, pile up, and roll off each other: 3 is 5 pixels across, 15 is 29. Use fewer of bigger ones. Used only when `particles_enabled` is `true`. |
| `particle_color` | `white`, `bar`, `contrast`, `peak`, or `theme` | `white` | White, the layer theme's color at the particle's height (bar), the opposite of that color (contrast), the theme's top color (peak), or a theme of the particles' own (theme). Used only when `particles_enabled` is `true`. |
| `particle_theme` | one of the choices below | `ocean` | Color theme for the particles alone: each takes its color at the particle's height. Used only when `particle_color` is `theme`. |
| `particle_gravity` | number, 0.2-20 | `3` | How hard particles are pulled down, in panel heights per second squared. Low floats; high snaps back to the bars. Used only when `particles_enabled` is `true`. |
| `particle_kick` | number, 0-4 | `0.6` | How much of a rising bar's speed its particles leave with. 1 is the bar's own speed, higher throws them further, 0 only lifts them. Used only when `particles_enabled` is `true`. |
| `particle_bounce` | number, 0-0.95 | `0.1` | Speed kept after landing or hitting a side. 0 lands dead; 0.95 keeps bouncing. Used only when `particles_enabled` is `true`. |
| `particle_slide` | number, 0-4 | `1` | How strongly resting particles run downhill to shorter bars. 0 keeps them where they land. Used only when `particles_enabled` is `true`. |
| `particle_scatter` | number, 0-2 | `0.4` | Random sideways speed added when a bar throws a particle, as a share of the bar's speed. 0 throws straight up. Used only when `particles_enabled` is `true`. |
| `particle_fade_seconds` | number, 0-30 | `1` | Particles that have settled this long fade out, and come back when a rising bar throws them. 0 keeps them where they settle. Used only when `particles_enabled` is `true`. |
| `particle_interact` | boolean | `false` | These particles bounce off and stack on each other and those of every other visible layer that has this on. They still stand on and are thrown by this layer's bars only. Used only when `particles_enabled` is `true`. |

The `particle_theme` choices are `album`, `album_contrast`, `album_skyline`, `album_vivid`, `amethyst`, `aurora`, `autumn`, `blossom`, `display_color_1`, `display_color_2`, `display_color_3`, `display_color_4`, `dynamic`, `dynamic_lateral_gradient`, `forest`, `moonlight`, `notes`, `notes_chord`, `notes_each`, `ocean`, `rainbow`, `vice_city`, `vice_orange`, `vice_pink`, `vice_purple`, `vice_skyline`, `vice_teal`, `vu_meter`, and `warm`.
<!-- END GENERATED fft-settings:particles -->

Particles follow the bars as presented, so they move the same with `bars` off. They are
drawn over the bars and peak markers.

### `pillow-bulk` restrictions

`pillow-bulk` is a deliberately narrow alternative output path, not a feature-complete
replacement for `direct`. It requires a 64x64 matrix and fixes these settings:

- `theme: "ocean"`, `brightness: 1`, `gradient: false`;
- `overflow: true`, `bars: true`, `full: false`;
- `shadow_enabled: false`, `peak_enabled: false`, `particles_enabled: false`; and
- `dynamic_cycle_speed: 0.06`, `dynamic_frozen: false`.

Use `direct` for normal operation and for any other combination.

### Direct-run settings file

`main.py --settings FILE` loads the dataclasses in
[`config/settings.py`](my_programs/fft_program/config/settings.py). Managed phone
launches do not expose this file; most of its values become the initial layer and are
then represented by the public fields above. For completeness, its fields are:

| Object | Fields and defaults | Runtime relationship |
| --- | --- | --- |
| `audio` | `device: "iMM-6C"`; `block_size: 512`; `analysis_method: "overlapping"`; `max_hop_size: 256`; `window_cycles: 16`; `usb_block_size: 256`; `usb_latency: 0.0175`; `fft_size: 8192`; `channel: 0`; `sleep_delay: 0.005` | The source resolver uses `device` for USB, `block_size` becomes the analysis window, `analysis_method` its method, `max_hop_size` becomes the analysis step, `usb_block_size` and `usb_latency` open the USB mic, `fft_size` is the zero-pad/transform size, `channel` selects the captured channel, and `sleep_delay` is the render-loop delay when `RGBMATRIX_FFT_PACING=fixed` or no steady refresh is found. A direct `block_size` must still be one of the five supported analysis-window choices, and `fft_size >= block_size`. |
| `audio` runtime fields | `source_id: "usb-mic"`; `resolved_device: null`; `resolved_sample_rate: null`; `capture_channels: 1`; `capture_dtype: "float32"`; `capture_block_size: 512`; `capture_latency: null` | Startup overwrites these from `audio_source` and the detected device. Bluetooth resolves to mono `int32`; USB resolves to mono `float32`. They are runtime records, not useful user overrides. |
| `frequency` | `min_freq: 60`; `max_freq: 14000`; `zoom_mode: true`; `frequency_scale: "log"`; `zoom_presets: [[100,6300],[80,1950],[60,14000]]`; `zoom_preset_index: 0` | These select the initial layer projection. With the defaults, zoom preset zero makes the actual initial range 100-6300 Hz. Every live layer later owns its range and scale. The preset-cycling methods are not exposed as runtime controls. |
| `overflow` | `enabled: true`; `color_2: [0,50,255]`; `color_3: [255,255,255]` | `enabled` becomes the layer's `overflow`. The two color tuples are retained legacy fields; active renderers obtain overflow colors from the selected theme. |
| `peak` | `enabled: false`; `hold_seconds: 0.09`; `fall_rate: 7`; `color_mode: "contrast"` | Become `peak_enabled`, `peak_hold_seconds`, `peak_fall_rate`, and `peak_color_mode`. |
| `color` | `theme: "ocean"`; `brightness_boost: 1` | Become `theme` and per-layer `brightness`. |
| `sensitivity` | `noise_floor_dbfs: -65`; `aggregation: "mean"`; default `weight_points`; one zero-offset `floor_points` point | Become the corresponding projection fields. |
| `scaling` | `auto_level: true`; `headroom: 2`; `attack_seconds: 20`; `release_seconds: 10`; `gain: 1.5`; `max_boost_db: 68`; `response_curve: 1` | Become the seven public level fields. |
| `smoothing` | `rise_seconds: 0.2`; `fall_seconds: 0.2`; `average_window: "off"`; `average_strength: 1` | Become the four public smoothing and rolling-average fields. |
| `shadow` | `enabled: false`; `decay_amount: 0.4`; `decay_interval: 3` | `enabled` becomes `shadow_enabled`. Decay amount and frame interval remain launch-wide settings-file values and are not live controls. |

The settings loader supports the active fields above, but a raw layer structure is
the stable live-control contract. The retired raw `noise_floor` field is rejected
because it has no exact dBFS conversion; old low/high weighting pairs are converted
to weighting points.

## Runtime updates and failure behavior

A structure update is transactional:

1. The child checks the expected revision and snapshots the active definition.
2. The listener thread validates every field, prepares any new projection views, and
   compiles a complete layer plan.
3. The render thread claims the candidate between frames, adopts state for surviving
   layer IDs, and swaps the whole plan.
4. Projection changes commit only after activation; a validation, compilation, or
   activation failure rolls the candidate back and leaves the old structure active.

Launch parameters cannot be altered by a structure update. Changing the audio source,
analysis window, or matrix settings relaunches the child. The FFT keeps no hidden
runtime state across a relaunch; reusable user configuration lives in scenes, saved layers, and
custom-theme files owned by the web service.

## Network fallback

The network helper prefers a local Ethernet connection, otherwise a saved Wi-Fi
profile. When neither is available it creates `Evolvi-RGB-XXXX` at
`192.168.50.1/24`; the setup page is `http://192.168.50.1:8080/setup`. Wi-Fi
credentials go directly to NetworkManager over D-Bus and are not placed in command
arguments or HTTP logs. A candidate profile is promoted only after association and a
local IPv4 address; a failed attempt is deleted and the setup access point is
restored.

Because the tested Pi has one Wi-Fi radio, setup-AP mode and normal Wi-Fi association
are mutually exclusive. The helper does not periodically tear down the setup AP to
retry networks; an administrator requests a retry explicitly through the
authenticated `POST /api/v1/network/retry-known` API.

## Repository map

| Path | Role |
| --- | --- |
| [`matrix_controller/`](matrix_controller/) | HTTP service, program catalog, supervisor, scenes and saved layers, Bluetooth, pairing, and phone UI |
| [`matrix_network/`](matrix_network/) | Privileged NetworkManager policy and recovery-button service |
| [`my_programs/fft_program/`](my_programs/fft_program/) | Audio capture, FFT analysis, layer planning, themes, and rendering |
| [`my_programs/dsa_visualizations/`](my_programs/dsa_visualizations/) | Graph traversal visualization |
| [`my_programs/cellular_automata/`](my_programs/cellular_automata/) | Six wrapping automata with live controls and a pattern editor |
| [`my_programs/network_watcher/`](my_programs/network_watcher/) | LAN device count and arrival cards |
| [`my_programs/flight_tracker/`](my_programs/flight_tracker/) | Nearby flights from adsb.lol, one card at a time, with a phone list and map |
| [`config/`](config/) | Tracked controller, launch, and matrix defaults |
| [`deploy/`](deploy/) | systemd units, Bluetooth bridge, and audio deployment helpers |
| [`tools/`](tools/) | FFT structure tool and Pi deploy/check utilities |
| [`tests/`](tests/) | Hardware-free Python and browser-logic tests |
| [`docs/`](docs/) | Developer and operations docs, decisions, benchmarks, plans ([index](AGENTS.md)) |

Most tests use fake audio, processes, sockets, and canvases. They validate contracts
and numerics, but they cannot prove PortAudio device behavior, GPIO timing, native
driver behavior, RF transitions, or the appearance of the physical panel. Those
properties require a bounded Raspberry Pi check.
