# RGB Matrix architecture

This document explains how the RGB Matrix project works, with a detailed reference
for the music visualizer. It is intended for people evaluating the repository,
building a similar system, or changing this one. Runtime behavior in the source code
is authoritative; the most important implementation links are included throughout.

## System at a glance

The project turns a Raspberry Pi 4 and a 64x64 HUB75 panel into a phone-controlled
display. Three independently useful parts cooperate:

1. **The control plane** in [`matrix_controller/`](../matrix_controller/) serves the
   phone UI, validates typed requests, stores scenes and saved layers, and owns exactly one
   visualization child process at a time.
2. **The network plane** in [`matrix_network/`](../matrix_network/) is a small
   privileged helper that manages known networks and the fallback setup access
   point through NetworkManager.
3. **The visualization processes** in [`my_programs/`](../my_programs/) own the LED
   panel. The main visualization is the modular FFT runtime in
   [`my_programs/fft_program/`](../my_programs/fft_program/).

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
[`matrix_controller/registry.py`](../matrix_controller/registry.py), and their
arguments come from typed definitions in
[`matrix_controller/definitions.py`](../matrix_controller/definitions.py). The API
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

The FFT child gets a private, per-run Unix socket and a random capability in its
environment. This channel is used for runtime snapshots and complete layer-structure
updates. Run IDs and revisions reject commands from stale browser tabs. Structure
changes are validated and compiled away from the render loop, then activated between
frames.

The HTTP control interface is designed for a trusted LAN. Visualization control is
open when `access.require_pairing` is `false` (the tracked configuration's current
setting), traffic is plain HTTP, and port 8080 must not be exposed to the internet.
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

- **Launch parameters** choose the audio endpoint and analysis-window length. A
  change requires a new child process.
- **The layer structure** chooses the output backend and all layers. It can be
  replaced while the child is running.
- **Shared matrix parameters** describe panel hardware and brightness. They are used
  by every visualization and also require a relaunch.

## FFT runtime architecture

The FFT runtime has one capture stream, one transform per audio block, and up to
eight ordered display layers. Layers can use different ranges, frequency spacing,
noise floors, weighting curves, level behavior, and themes. Layers with identical
projection settings share the same projected result; every layer still owns its own
auto-level envelope, smoothing, peaks, and renderer state.

| Responsibility | Source |
| --- | --- |
| Startup and render loop | [`main.py`](../my_programs/fft_program/main.py) |
| Audio capture, FFT worker, and latest-value transport | [`core/audio.py`](../my_programs/fft_program/core/audio.py) |
| Frequency-bin layout, normalization, floors, and weights | [`core/analysis_plan.py`](../my_programs/fft_program/core/analysis_plan.py) |
| Analyzer/projection ownership and reuse | [`core/analyzer_registry.py`](../my_programs/fft_program/core/analyzer_registry.py) |
| Complete layer contract and validation | [`core/layer_plan.py`](../my_programs/fft_program/core/layer_plan.py) |
| Auto level, gain, response, spread, smoothing, and peaks | [`core/scaling.py`](../my_programs/fft_program/core/scaling.py) |
| Structure validation and frame-boundary activation | [`structural_control.py`](../my_programs/fft_program/structural_control.py) |
| Direct and Pillow output paths | [`core/output.py`](../my_programs/fft_program/core/output.py) |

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

Each callback supplies one non-overlapping block of $N$ samples. USB input is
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
new information. The real time/frequency tradeoff is set by $N$: block duration is
$N/f_s$, analysis cadence is approximately $f_s/N$, and information resolution is
approximately $f_s/N$.

| Window $N$ | Block at 44.1 kHz | Analyses/s | Information resolution | Block at 48 kHz |
| ---: | ---: | ---: | ---: | ---: |
| 512 | 11.61 ms | 86.13 | 86.13 Hz | 10.67 ms |
| 1024 | 23.22 ms | 43.07 | 43.07 Hz | 21.33 ms |
| 2048 | 46.44 ms | 21.53 | 21.53 Hz | 42.67 ms |
| 4096 | 92.88 ms | 10.77 | 10.77 Hz | 85.33 ms |
| 8192 | 185.76 ms | 5.38 | 5.38 Hz | 170.67 ms |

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

### 5. Auto level, gain, response, and spread

Every layer processes its projected vector independently. Let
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

Column spread raises neighboring columns by a maximum operation:

$$
v_i=\max_{|j-i|\le r}\left(u_j\,q^{|j-i|}\right),
$$

where $r$ is `spread_radius` and $q$ is `spread_falloff`. Radius zero disables it.
Spread cannot lower the source column and does not affect the level tracked by auto
level.

### 6. Motion, peaks, and drawing

Rise/fall smoothing uses the same exponential fraction as auto level, with separate
time constants selected according to the sign of $v_i-h_i$:

$$
h_i \leftarrow h_i + \left(1-e^{-\Delta t/\tau}\right)(v_i-h_i).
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
defaults for users.

### FFT launch parameters

The shared `led_*` options are documented by the API and
[`matrix_controller/definitions.py`](../matrix_controller/definitions.py). The two
FFT-specific launch parameters are:

| Parameter | Values | Default | Effect |
| --- | --- | --- | --- |
| `audio_source` | `usb-mic`, `bluetooth` | `usb-mic` | Selects the capture endpoint. Bluetooth uses the deployed ALSA loopback bridge. An unavailable source fails before panel initialization; there is no silent fallback. |
| `analysis_window` | `512`, `1024`, `2048`, `4096`, `8192` | `512` | Real samples per Hann window and PortAudio callback. Larger values improve real frequency detail but increase latency and reduce analysis cadence. |

The transform size is currently 8192, the window type is Hann, the hop is exactly one
non-overlapping callback block, the sample rate comes from the selected device, and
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
| `layers` | Ordered bottom-to-top list, from zero through eight items. An empty list intentionally blanks the panel. |
| `layer_id` | Unique, trimmed, nonempty string of at most 64 characters. Keeping an ID across an update preserves that layer's envelope, smoothing, and peak state. |
| `layer_type` | `current-bars` is the only implemented type. |
| `analyzer_id` | `main-audio` is the launch-owned analyzer. |
| `visible` | Boolean. Invisible layers remain in the structure but are not rendered. |

The entire encoded launch structure is limited to 32 KiB. A raw structure replaces
the whole current layer list and backend; it is not a patch.

### Range and spectral projection

| Setting | Type and range | Default | What it changes |
| --- | --- | --- | --- |
| `min_freq` | number, 1-24000 Hz | `100` | Lower edge of the first bar. |
| `max_freq` | number, 1-24000 Hz | `6300` | Upper edge of the last bar. Must exceed `min_freq` and cannot exceed the device's Nyquist frequency $f_s/2$. |
| `frequency_scale` | `log` or `linear` | `log` | Uses equal frequency ratios or equal Hz widths for bar edges and curve positions. |
| `aggregation` | `mean`, `band_energy`, or `max` | `mean` | Combines all FFT bins assigned to each bar. |
| `noise_floor_dbfs` | number, -120 to -20 dBFS | `-65` | Base full-scale floor subtracted before weighting. Raising it hides more quiet input. |
| `floor_points` | 1-16 unique-position points | `[0, 0 dB]` | Shapes the floor across the range. Each point has `position` 0-1 and `offset_db` -30 to +30. |
| `weight_points` | 1-16 unique-position points | see below | Multiplies projected bars across the range. Each point has `position` 0-1 and `weight` 0-100. |

The default weighting points are:

```json
[
  {"position": 0.0, "weight": 0.45},
  {"position": 0.1, "weight": 0.752},
  {"position": 0.3, "weight": 2.019},
  {"position": 0.6, "weight": 4.888},
  {"position": 1.0, "weight": 10.0}
]
```

Points are sorted by position when accepted, duplicate positions are rejected, and
the curve is flat outside its first and last point. `min_freq`, `max_freq`,
`frequency_scale`, `aggregation`, `noise_floor_dbfs`, `floor_points`, and
`weight_points` together identify a projection. Layers with the same seven values
reuse one projection of the shared FFT.

### Level

| Setting | Type and range | Default | What it changes |
| --- | --- | --- | --- |
| `gain` | number, 0.1-10 | `1.5` | Multiplies bar height before the response exponent. |
| `response_curve` | number, 0.25-4 | `1` | Exponent applied after gain. Below 1 lifts quieter bars; above 1 emphasizes louder bars. |
| `auto_level` | boolean | `true` | Uses the recent peak envelope as the level divisor. Off uses a fixed reference. |
| `auto_level_headroom` | number, 1-10 | `2` | Multiplies the auto-level divisor; higher values make bars shorter. Used only when auto level is on. |
| `auto_level_attack_seconds` | number, 0.01-30 s | `20` | Envelope time constant when input becomes louder. Lower adapts sooner. |
| `auto_level_release_seconds` | number, 0.01-30 s | `10` | Envelope time constant when input becomes quieter. Lower lifts a quiet passage sooner. |
| `auto_level_max_boost_db` | number, 0-120 dB | `68` | Caps how far auto level can raise quiet input. |

### Look and color

| Setting | Type and range | Default | What it changes |
| --- | --- | --- | --- |
| `theme` | registered theme name | `ocean` | Chooses bar, overflow, and peak colors. Built-ins are listed below; launch-time custom themes use their `my_*` IDs, which renaming a theme never changes. |
| `brightness` | number, 0.1-1.0 | `1` | Scales this layer's RGB colors, including peaks. It does not change height and is separate from panel LED brightness. |
| `gradient` | boolean | `false` | Uses a per-pixel vertical gradient instead of one color per bar. |
| `overflow` | boolean | `true` | Allows heights over 1 to wrap through overflow color bands instead of clamping at the top. |
| `bars` | boolean | `true` | Draws bars. Disable it for a peaks-only layer. |
| `full` | boolean | `false` | Lights every pixel and crossfades between theme colors around the bar height. |
| `spread_radius` | integer, 0-16 columns | `0` | Maximum distance over which a column can lift its neighbors. Zero disables spread. |
| `spread_falloff` | number, 0-1 | `0.5` | Height retained per column of spread distance. Used when radius is nonzero. |

Built-in themes are `autumn`, `dynamic`, `dynamic_lateral_gradient`, `forest`,
`ocean`, `rainbow`, `vice_city`, `vice_orange`, `vice_pink`, `vice_purple`,
`vice_skyline`, `vice_teal`, and `warm`. Custom theme definitions are loaded at
launch, not hot-reloaded. A saved layer that names a missing valid `my_*` theme falls
back to `ocean` at launch and reports that fallback in the runtime snapshot.

### Motion, peaks, and dynamic themes

| Setting | Type and range | Default | What it changes |
| --- | --- | --- | --- |
| `shadow_enabled` | boolean | `false` | Retains fading pixels behind shrinking bars. |
| `smoothing_rise_seconds` | number, 0-5 s | `0.2` | Time constant for movement toward a higher value; zero is immediate. |
| `smoothing_fall_seconds` | number, 0-5 s | `0.2` | Time constant for movement toward a lower value; zero is immediate. |
| `peak_enabled` | boolean | `false` | Draws one recent-maximum marker per column. |
| `peak_color_mode` | `white`, `bar`, `contrast`, or `peak` | `contrast` | Selects white, the bar color, a contrast color, or the theme's peak color. |
| `peak_hold_seconds` | number, 0-10 s | `0.09` | Time a marker stays at a newly reached height. |
| `peak_fall_rate` | number, 0-50 panel heights/s | `7` | Downward speed after the hold; zero never falls. |
| `dynamic_cycle_speed` | number, 0-5 | `0.06` | Color-cycle speed for `dynamic` themes; ignored by static themes. |
| `dynamic_frozen` | boolean | `false` | Pauses color cycling for `dynamic` themes. |

### `pillow-bulk` restrictions

`pillow-bulk` is a deliberately narrow alternative output path, not a feature-complete
replacement for `direct`. It requires a 64x64 matrix and fixes these settings:

- `theme: "ocean"`, `brightness: 1`, `gradient: false`;
- `overflow: true`, `bars: true`, `full: false`;
- `shadow_enabled: false`, `peak_enabled: false`; and
- `dynamic_cycle_speed: 0.06`, `dynamic_frozen: false`.

Use `direct` for normal operation and for any other combination.

### Direct-run settings file

`main.py --settings FILE` loads the dataclasses in
[`config/settings.py`](../my_programs/fft_program/config/settings.py). Managed phone
launches do not expose this file; most of its values become the initial layer and are
then represented by the public fields above. For completeness, its fields are:

| Object | Fields and defaults | Runtime relationship |
| --- | --- | --- |
| `audio` | `device: "iMM-6C"`; `block_size: 512`; `fft_size: 8192`; `channel: 0`; `sleep_delay: 0.005` | The source resolver uses `device` for USB, `block_size` becomes the analysis window, `fft_size` is the zero-pad/transform size, `channel` selects the captured channel, and `sleep_delay` is the render-loop delay. A direct `block_size` must still be one of the five supported analysis-window choices, and `fft_size >= block_size`. |
| `audio` runtime fields | `source_id: "usb-mic"`; `resolved_device: null`; `resolved_sample_rate: null`; `capture_channels: 1`; `capture_dtype: "float32"` | Startup overwrites these from `audio_source` and the detected device. Bluetooth resolves to mono `int32`; USB resolves to mono `float32`. They are runtime records, not useful user overrides. |
| `frequency` | `min_freq: 60`; `max_freq: 14000`; `zoom_mode: true`; `frequency_scale: "log"`; `zoom_presets: [[100,6300],[80,1950],[60,14000]]`; `zoom_preset_index: 0` | These select the initial layer projection. With the defaults, zoom preset zero makes the actual initial range 100-6300 Hz. Every live layer later owns its range and scale. The preset-cycling methods are not exposed as runtime controls. |
| `overflow` | `enabled: true`; `color_2: [0,50,255]`; `color_3: [255,255,255]` | `enabled` becomes the layer's `overflow`. The two color tuples are retained legacy fields; active renderers obtain overflow colors from the selected theme. |
| `peak` | `enabled: false`; `hold_seconds: 0.09`; `fall_rate: 7`; `color_mode: "contrast"` | Become `peak_enabled`, `peak_hold_seconds`, `peak_fall_rate`, and `peak_color_mode`. |
| `color` | `theme: "ocean"`; `brightness_boost: 1` | Become `theme` and per-layer `brightness`. |
| `sensitivity` | `noise_floor_dbfs: -65`; `aggregation: "mean"`; default `weight_points`; one zero-offset `floor_points` point | Become the corresponding projection fields. |
| `scaling` | `auto_level: true`; `headroom: 2`; `attack_seconds: 20`; `release_seconds: 10`; `gain: 1.5`; `max_boost_db: 68`; `response_curve: 1` | Become the seven public level fields. |
| `smoothing` | `rise_seconds: 0.2`; `fall_seconds: 0.2`; `spread_radius: 0`; `spread_falloff: 0.5` | Become the four public smoothing/spread fields. |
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
profile. When neither is available it creates `RGB-Matrix-XXXX` at
`192.168.50.1/24`; the setup page is `http://192.168.50.1:8080/setup`. Wi-Fi
credentials go directly to NetworkManager over D-Bus and are not placed in command
arguments or HTTP logs. A candidate profile is promoted only after association and a
local IPv4 address; a failed attempt is deleted and the setup access point is
restored.

Because the tested Pi has one Wi-Fi radio, setup-AP mode and normal Wi-Fi association
are mutually exclusive. The helper does not periodically tear down the setup AP to
retry networks; the user explicitly requests a retry from the setup page.

## Repository map

| Path | Role |
| --- | --- |
| [`matrix_controller/`](../matrix_controller/) | HTTP service, program catalog, supervisor, scenes and saved layers, Bluetooth, pairing, and phone UI |
| [`matrix_network/`](../matrix_network/) | Privileged NetworkManager policy and recovery-button service |
| [`my_programs/fft_program/`](../my_programs/fft_program/) | Audio capture, FFT analysis, layer planning, themes, and rendering |
| [`my_programs/dsa_visualizations/`](../my_programs/dsa_visualizations/) | Graph traversal and Master Theorem visualizations |
| [`config/`](../config/) | Tracked controller, launch, and matrix defaults |
| [`deploy/`](../deploy/) | systemd units, Bluetooth bridge, and audio deployment helpers |
| [`tools/`](../tools/) | FFT structure tool and Pi deploy/check utilities |
| [`tests/`](../tests/) | Hardware-free Python and browser-logic tests |

Most tests use fake audio, processes, sockets, and canvases. They validate contracts
and numerics, but they cannot prove PortAudio device behavior, GPIO timing, native
driver behavior, RF transitions, or the appearance of the physical panel. Those
properties require a bounded Raspberry Pi check.
