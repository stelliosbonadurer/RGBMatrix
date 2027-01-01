# Evolvi RGB

A Raspberry Pi that drives a 64×64 RGB LED panel, controlled from your phone. Its main
program is a real-time music visualizer that listens through a USB microphone or to a
phone streaming over Bluetooth. There are also teaching visualizations for sorting
algorithms and graph traversal.

Open the Pi's web page on your phone, pick a program, adjust it, and send it to the
panel. You don't need a keyboard, SSH, or a monitor.

No Pi or panel? [Evolvi Studio](#evolvi-studio-run-it-on-a-computer) runs the same code
on a computer.

## Features

- **Evolvi Music visualizer.** One audio capture and one FFT per audio block, drawn as up
  to 16 stacked layers. Each layer has its own frequency range, weighting curve,
  noise floor, and color theme.
- **Phone control page.** Each program has its own page with edit-then-submit
  controls, a shared matrix settings panel (brightness, GPIO mapping, and so on), and
  a "now playing" view.
- **FFT layer editor.** For each layer, the page shows a bin graph with draggable
  weighting points. It highlights bars too narrow to hold an FFT bin, which would stay
  dark.
- **Scenes and layers stored on the Pi.** Save the whole page as a scene and load it
  from any phone, or save one layer and add it to any scene.
- **Bluetooth audio.** Pair a phone from the FFT page and the visualizer follows the
  music it plays. The Pi only listens to the stream; it doesn't play it back as a
  speaker.
- **Wi-Fi setup and fallback.** If the Pi can't reach a known network, it opens its own
  setup Wi-Fi (`Evolvi-RGB-XXXX`) with a provisioning page. Holding a physical button
  for five seconds brings up the setup Wi-Fi on demand.
- **Boot display.** At startup the panel shows the network name, the controller
  address, and a pairing code.
- **Evolvi Studio.** A desktop app that shows the panel's picture on a computer screen and
  compares two ways of analyzing the same sound.

## Evolvi Studio: run it on a computer

Evolvi Studio runs this repository's own code without a Pi or a panel. You need Python
3.11 or newer and a browser:

```bash
git clone https://github.com/stelliosbonadurer/RGBMatrix.git
cd RGBMatrix
python3 studio/start.py        # macOS and Linux
py studio\start.py             # Windows
```

You can also double-click `Evolvi Studio.command` (macOS) or `Evolvi Studio.bat` (Windows)
in the `studio` folder. If NumPy or Pillow is missing, the first start installs both in
`studio/.venv`, so it needs internet. The app opens in a window of its own if Chrome, Edge,
Brave, or Chromium is installed, and otherwise in your usual browser. Close its pages to
end it.

It has two parts:

- **Screen** shows what the panel would show, with the phone's control pages beside it.
  1. Press **Play the demo track** or **Use the microphone**. Under **Sound** you can also
     choose an audio file, or the computer's own sound where the browser can share it.
  2. Change layers and colors in the controls, then press **Send update**, as on the phone.
     **‹ Programs** leads to sorting, graph traversal, cellular automata, and the flight
     tracker.
  3. Under **Mixels**, choose how many squares the picture has: 16 to 512 a side, or **Fill
     the screen**. **Shape** draws them as circles, squares with gaps, or flush squares.
  4. For a TV or projector, press **Detach picture**, drag the new window there, and
     double-click it for full screen. Keep the main window open.
- **Lab** runs one recording through two analyzer setups, A and B.
  1. Use the test track, open an audio file, or record.
  2. For A and B, choose the analysis, the layer's settings, and the version of the code:
     this folder, a worktree, a branch, or one of the last 25 commits.
  3. Click the timeline to stop anywhere. Each side shows its picture, the sound in its
     buffer, its spectrum, its bars, and the hits it detected.
  4. **A against B**, at the bottom, compares their hits and the time each analysis takes.

It has only been tried on macOS so far. Song recognition, Network Watcher, and the Pi's own
settings aren't in it, and colors on a screen differ from those on LEDs. The
[Studio's README](studio/README.md) has the details, and explains how to build it as a
website.

## Hardware

Parts used in the tested build:

| Part | Product | Notes |
| --- | --- | --- |
| Computer | Raspberry Pi 4 | Runs the controller, audio analysis, and matrix driver |
| LED panel | [Adafruit 64×64 RGB LED Matrix, 3 mm pitch](https://www.adafruit.com/product/4732) | 192×192 mm HUB75 panel |
| Matrix interface | [Adafruit RGB Matrix Bonnet for Raspberry Pi](https://www.adafruit.com/product/3211) | Uses the `adafruit-hat-pwm` mapping with the PWM jumper |
| Power supply | [Adafruit 5 V 10 A switching power supply](https://www.adafruit.com/product/658) | Powers the LED matrix |
| Audio input | [Dayton Audio iMM-6C calibrated measurement microphone](https://www.amazon.com/Dayton-Audio-iMM-6C-Calibrated-Measurement/dp/B0CMV914QV) | USB microphone used by the tested build; a phone over Bluetooth is also supported through the Pi's loopback |
| Recovery button (optional) | Normally-open momentary button | Connect between GPIO 19 (pin 35) and ground (pin 39) |

Other panel sizes and HATs that
[`rpi-rgb-led-matrix`](https://github.com/hzeller/rpi-rgb-led-matrix) supports should
work after you change the `matrix` block in
[`config/matrix-controller.json`](config/matrix-controller.json), but only the setup
above has been tested.

## How it fits together

```text
 phone browser ──HTTP :8080──▶ matrix_controller (web service, no hardware access)
                                  │  launches exactly one allowlisted program at a time
                                  ▼
                               program child (sudo) ──▶ rpi-rgb-led-matrix ──▶ panel
                                  ▲
                 USB mic / Bluetooth loopback ──▶ FFT capture

 matrix_network (root helper) ── NetworkManager: known Wi-Fi, Ethernet, setup AP
```

- [`matrix_controller/`](matrix_controller/) is a standard-library HTTP service with
  the phone pages. It runs a single allowlisted program at a time and passes FFT
  layer changes to the running program over a private per-run Unix socket. The
  program applies each change between frames.
- [`matrix_network/`](matrix_network/) is a separate root-owned helper for Wi-Fi,
  Ethernet, and the setup access point. The web service reaches it over a local
  socket.
- [`my_programs/fft_program/`](my_programs/fft_program/) is the modular music
  visualizer: capture, a shared FFT, per-layer bar mappings, themes, and two output
  backends.
- [`my_programs/dsa_visualizations/`](my_programs/dsa_visualizations/) holds the
  graph-traversal visualization.
  [`my_programs/visualize_sorts.py`](my_programs/visualize_sorts.py) holds the
  sorting animations.
- [`my_programs/cellular_automata/`](my_programs/cellular_automata/) runs six
  wrapping automata with live controls and a pattern editor;
  [`my_programs/network_watcher/`](my_programs/network_watcher/) shows LAN arrivals that
  the web service watches for in the background;
  [`my_programs/flight_tracker/`](my_programs/flight_tracker/) shows the flights near home.

The [architecture guide](ARCHITECTURE.md) goes deeper into the process
and privilege boundaries, runtime update protocol, FFT equations, and every FFT
parameter. Developer and operations docs, design decisions, and benchmarks are under
[`docs/`](docs/); [AGENTS.md](AGENTS.md) maps them.

## How the music visualizer works

The audio callback publishes the newest mono block without doing analysis. A worker
multiplies it by a Hann window, zero-pads it to 8192 samples, and computes one real
FFT. There is no growing audio queue: if analysis falls behind, older blocks are
skipped in favor of the newest one.

For captured samples $x[n]$, the worker computes

$$
X[k] = \sum_{n=0}^{N-1} x[n]w[n]e^{-j2\pi kn/8192},
\qquad f_k=\frac{k f_s}{8192},
$$

where $N$ is the selected analysis window, $w[n]$ is a Hann window, and $f_s$ is the
audio device's sample rate. The choices for $N$ are 512, 1024, 2048, 4096, and 8192
samples. Larger windows resolve closer frequencies but react later: at 44.1 kHz,
512 samples span 11.6 ms while 8192 span 185.8 ms. Longer windows overlap by default, so
every choice updates once per 256 new samples (or 512, by the analysis step setting); the `separate` method waits for a whole new window. Zero-padding makes a smoother
frequency grid; it does not replace the information provided by a longer window.

A layer can also listen to only the drums or only the held sounds. A small network that learned the
difference from songs with separate tracks then says how much of each part of the spectrum to keep.
Give such a layer a window of 2048 samples of its own: it splits best
([how to set it up](docs/guides/fft-math.md#a-drums-layer-and-a-held-sounds-layer)).

Beside the spectrum, it follows the 12 notes, loudness and tone, big moments such as a drop, and the beat and tempo.
[What Evolvi Music can hear](docs/analyzers.md) lists them all, with their limits.

Each layer divides its own `min_freq`-to-`max_freq` range into one bar per panel
column. `log` spacing gives equal frequency ratios (similar musical intervals), while
`linear` spacing gives equal Hz widths. A bar combines its FFT bins with `mean`,
`band_energy`, or `max`, subtracts a per-bar dBFS floor, clips at zero, and applies a
piecewise-linear frequency weight:

$$
z_i=\max(R_i-Q_i,0)\,s\,W_i.
$$

$R_i$ is the selected aggregation, $Q_i$ is the raw magnitude corresponding to the
layer's floor curve, $s$ is the aggregation's full-scale normalization, and $W_i$ is
the weighting curve. The normalization is chosen so a full-scale reference tone reads
1.0 (0 dBFS) under the aggregation's documented conditions.

Each layer then applies an optional rolling average across the columns, auto level, gain, a response
exponent, rise/fall smoothing, and peak motion before drawing. The core height equation
is

$$
h_i=\left(z_i\frac{\texttt{gain}}{\texttt{level divisor}}\right)^{\texttt{response curve}}.
$$

Auto level derives its divisor from an attack/release envelope of the loudest bar;
all time controls are in seconds, so their behavior is largely independent of render
rate. Layers with the same range, spacing, floor, aggregation, and weighting share
one projection of the spectrum, but keep independent level, motion, peak, and theme
state.

The FFT controls fall into these groups:

| Group | Main parameters |
| --- | --- |
| Launch | `audio_source`, `analysis_window`, `analysis_method`, `analysis_step`, `window_cycles` |
| Analysis of a layer | `analysis_method`, `analysis_window`, `window_cycles`, `sound_part`, `sound_part_strength` |
| Range and projection | `min_freq`, `max_freq`, `frequency_scale`, `aggregation`, `noise_floor_dbfs`, `floor_points`, `weight_points` |
| Level | `gain`, `response_curve`, `auto_level`, headroom, attack, release, maximum boost |
| Look | theme, layer brightness, gradient, overflow, bars/full mode, rolling average across the columns |
| Motion and peaks | shadows, rise/fall smoothing, peak enable/color/hold/fall, dynamic-theme speed/freeze |

The [complete parameter reference and equations](ARCHITECTURE.md#complete-fft-parameter-reference)
lists every field, type, bound, default, backend restriction, and the exact signal
path.

## Programs

| Program | ID | What it shows |
| --- | --- | --- |
| Connection info | `system_info` | Wi-Fi name, controller address, and pairing code. Shown at boot. |
| Evolvi Music | `fft` | Layered spectrum bars, colors that follow the music, album art, and a clock, from the mic or a Bluetooth phone |
| Sorting algorithms | `sorts` | Animated sorts, one at a time or in a random loop |
| Graph traversal | `graph_traversal` | BFS, DFS, Dijkstra, components, and Prim/Kruskal on a seeded planar graph |
| Cellular automata | `cellular_automata` | Life-like rules, Brian's Brain, Wireworld, Langton's Ant, and more, with a board editor on the phone |
| Network Watcher | `network_watcher` | How many devices are on the network, and a card when one joins |
| Flight Tracker | `flight_tracker` | The flights near home, one at a time |

## Setting up a Pi

The Pi needs some one-time setup by hand; there's no installer for the whole thing
yet. This is the path used for the tested Pi.

1. **Build the matrix library.** Clone and build
   [`rpi-rgb-led-matrix`](https://github.com/hzeller/rpi-rgb-led-matrix) and its
   Python binding, following its README. Install the binding into a virtual
   environment, then install the FFT dependencies into that same environment:

   ```bash
   pip install -r my_programs/fft_program/requirements.txt   # numpy, sounddevice, Pillow
   ```

2. **Clone this repository** to `~/rgb_Matrix`.

3. **Point the config at your interpreter.** In
   [`config/matrix-controller.json`](config/matrix-controller.json), set
   `runtime.python_executable` to the virtual environment's `python3`, and adjust the
   `matrix` block if your panel or HAT differs.

4. **Allow non-interactive sudo.** Programs run under `sudo` so the matrix library
   can reach the GPIO, so `sudo -n true` must succeed for the service account. The
   web service itself never runs as root.

5. **Create an API token.** It guards network administration:

   ```bash
   mkdir -p ~/.config/rgb-matrix-controller
   python3 -c 'import secrets; print(secrets.token_urlsafe(32))' \
     > ~/.config/rgb-matrix-controller/api-token
   chmod 600 ~/.config/rgb-matrix-controller/api-token
   ```

6. **Install the services.** Review the paths in
   [`deploy/systemd/`](deploy/systemd/) first, then:

   ```bash
   sudo install -m 0644 deploy/systemd/rgb-matrix-web@.service /etc/systemd/system/
   sudo systemctl daemon-reload
   sudo systemctl enable --now "rgb-matrix-web@$USER.service"
   ```

   Install the network helper and recovery button units from the same folder the same
   way, if you want the Wi-Fi fallback and the button.

7. **Optional: Bluetooth audio.** Run `deploy/bluetooth-audio/install.sh` as the
   desktop (autologin) user. See
   [`my_programs/fft_program/docs/bluetooth_audio.md`](my_programs/fft_program/docs/bluetooth_audio.md)
   for what it installs and how to pair a phone.

Then open `http://raspberrypi.local:8080` from a phone on the same network.

## Using it

- **Home page:** shows what's running, the list of programs, and the shared matrix
  settings.
- **A program page** (`/programs/<id>`): edit the settings and press **Send update**.
  Nothing reaches the panel until you submit.
- **FFT page:** add, reorder, hide, or edit layers. Drag the points on a layer's graph
  to shape its weighting. **Calibrate noise floor** listens to the quiet room for 10 seconds
  and sets the noise floor of every layer, also of those you add or load later, unless a
  layer has its own. Save or
  load scenes, and save or add layers. Under **Analyzer**, pair a Bluetooth phone and
  switch between the mic and Bluetooth.
- **No known network:** join the `Evolvi-RGB-XXXX` Wi-Fi and open
  `http://192.168.50.1:8080/setup`. Its password is in
  `/var/lib/rgb-matrix-network/setup-passphrase` on the Pi.

To run something by hand on the Pi, use the launcher. It applies the matrix flags from
the config:

```bash
python3 launch_rgbmatrix.py --list
python3 launch_rgbmatrix.py --program my_programs.fft_program.main
```

> **Security note.** Visualization control is currently open to anyone who can reach
> port 8080. Traffic is plain HTTP, and only network administration needs the API
> token. Use the Pi on a network you trust, and never forward port 8080 from your
> router.

## Development

All tests run without hardware, so you can run them on a laptop. The test environment
uses the Pi's versions: Python 3.11, NumPy 1.24.2, and Pillow 9.4.0.

```bash
python3.11 -m venv .venv
.venv/bin/python -m pip install --only-binary=:all: -r requirements-test.txt
.venv/bin/python -m unittest discover -s tests
```

The page JavaScript tests need Node 22 or newer and are skipped without it. The tests
fake the audio, subprocesses, and the matrix, so passing them says nothing about
GPIO timing, the panel, or real audio. Check those on the Pi.

The web service can run locally on loopback for page work, but it reads Linux's
kernel boot id, so on macOS use the [local page smoke check](docs/development.md#local-page-smoke-check)
(or the `verify-rgbmatrix-local` skill in `.claude/skills/`), which stubs it. Pages
load; launching a program fails without the Pi's native libraries.

[`tools/pi/pi_cycle.py`](tools/pi/pi_cycle.py) deploys a commit to the Pi and checks
it from the laptop over SSH (`status`, `deploy`, `check`, `restore`).
[`tools/fft_layers.py`](tools/fft_layers.py) sends layer structures to a running
FFT.

## Repository layout

| Path | Contents |
| --- | --- |
| `matrix_controller/` | Web service, supervisor, pairing, scenes and layers, Bluetooth, phone pages (`static/`) |
| `matrix_network/` | Root network helper and recovery-button watcher |
| `my_programs/fft_program/` | The music visualizer and its docs (`docs/`) |
| `my_programs/dsa_visualizations/` | Graph traversal |
| `my_programs/cellular_automata/`, `my_programs/network_watcher/`, `my_programs/flight_tracker/` | Cellular automata, the LAN device watcher, and the flight tracker |
| `studio/` | Evolvi Studio, the desktop app and website that run the panel's code on a computer |
| `my_programs/` (other files) | Sorting and older standalone experiments |
| `config/` | Launch defaults and matrix settings |
| `deploy/` | systemd units, the Bluetooth audio bridge, onboard-audio settings |
| `ARCHITECTURE.md` | System architecture, FFT math, and the complete FFT parameter reference |
| `docs/` | Development, operations, decisions, benchmarks, and [what has been done](docs/history.md) ([AGENTS.md](AGENTS.md) is the map) |
| `tools/` | Pi deploy/check cycle and the FFT layer tool |
| `tests/` | Hardware-free Python and page JavaScript tests |
| `rpi-rgb-led-matrix/` | A local checkout of the matrix library, ignored by git |
