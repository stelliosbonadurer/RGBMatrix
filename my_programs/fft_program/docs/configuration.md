# Configuration Guide

All settings are defined in `config/settings.py` as dataclasses. You can modify defaults there or override via JSON settings file.

## Command Line Arguments

### Matrix Configuration

| Argument | Description | Default |
| `--led-rows` | Panel height in pixels | 32 |
| `--led-cols` | Panel width in pixels | 64 |
| `--led-chain` | Number of daisy-chained panels | 1 |
| `--led-parallel` | Parallel chains (Pi 2/3/4: 1-3) | 1 |
| `--led-gpio-mapping` | Hardware mapping (`adafruit-hat`, `regular`) | regular |
| `--led-slowdown-gpio` | GPIO timing (0-4, higher = slower) | 1 |
| `--led-brightness` | Brightness 1-100% | 100 |
| `--led-pwm-bits` | PWM bits 1-11 (color depth) | 11 |
| `--led-row-addr-type` | Row addressing mode (0-4) | 0 |
| `--led-multiplexing` | Multiplexing type (0-8) | 0 |

### Application Arguments

| Argument | Description |
| `--audio-source` | Audio input: `usb-mic` (default) or `bluetooth` |
| `--analysis-window` | Samples per analysis: `512` (default), `1024`, `2048`, `4096`, or `8192`; see [Analysis window](#analysis-window) |
| `--analysis-method` | `overlapping` (default), `separate`, or `per_frequency`; see [Analysis method](#analysis-method) |
| `--analysis-step` | New samples between overlapping analyses: `256` (default) or `512`; see [Analysis step](#analysis-step) |
| `--window-cycles` | `8`, `16` (default), or `32`; see [Window per frequency](#window-per-frequency) |
| `--settings` | Path to JSON settings file |
| `--list-themes` | Show available themes and exit |

## Settings Categories

### AudioSettings

```python
device: str = 'iMM-6C'      # Audio device name
block_size: int = 512       # Real samples per analysis (~11.6 ms at 44.1 kHz)
analysis_method: str = 'overlapping'  # or 'separate': how one window follows another
max_hop_size: int = 256     # New samples per overlapping analysis
usb_block_size: int = 256   # USB mic samples per callback: 128, 256, or 512
usb_latency: float = 0.0175 # Seconds of latency asked of PortAudio for the USB mic
fft_size: int = 8192        # Zero-pad size (higher = better freq resolution)
channel: int = 0            # Audio channel to use
sleep_delay: float = 0.004  # Frame delay in seconds
```

**Tips:**

- Find your device name with `python -c "import sounddevice; print(sounddevice.query_devices())"`
- Increase `fft_size` for larger matrices (more frequency bins)
- `sleep_delay` applies only with `RGBMATRIX_FFT_PACING=fixed`, or when the panel shows no steady refresh; otherwise the pause is sized to each frame
- Set `block_size` through the analysis window below; it accepts only the window
  choices

### Analysis window

The analysis window is how many real audio samples each FFT analysis looks at:
`AudioSettings.block_size`. The same number is the Hann window length. The FFT page sets it in the Analyzer section (Analysis window),
and the controller always launches with `--analysis-window <n>`. The choices are
512 (default), 1024, 2048, 4096, and 8192. A direct run uses `--analysis-window` when
given, otherwise the `--settings` file's `audio.block_size`, otherwise 512. Either
value must be one of the choices, or the program stops before it takes the panel.

The window is a launch setting. Changing it on a running FFT relaunches the program
(the page lists "the analysis window changed" as a reason); if the relaunch fails,
the program reports that it stopped and nothing pretends the new window is running.
Saved scenes and layers don't store it or the audio source: loading a scene keeps both.

A longer window reacts later: a sudden 1 kHz tone reaches half its height in about half
the window's length. How often the results update depends on the
[analysis method](#analysis-method).

| Window | ms of sound at 44.1 kHz | Detail ≈ fs/N | ms at 48 kHz |
|---:|---:|---:|---:|
| 512 | 11.61 | 86.1 Hz | 10.67 |
| 1024 | 23.22 | 43.1 Hz | 21.33 |
| 2048 | 46.44 | 21.5 Hz | 42.67 |
| 4096 | 92.88 | 10.8 Hz | 85.33 |
| 8192 | 185.76 | 5.4 Hz | 170.67 |

The Pi check's result-age gate allows two hops (`hop_size`, the new samples per
analysis): 23.2 ms at 44.1 kHz at every overlapping window, two whole windows with
separate ones. It counts from when a result is ready, so it doesn't include the window's lag.

What stays the same at every window: the transform is always 8192 points, so the
FFT bins, each layer's bars and frequency range, the weighting and floor curves'
positions, and the number of empty bars don't move. Filling a shorter window with
zeros up to 8192 points smooths the spectrum but adds no frequency detail. Bars
render every frame whatever the window; between analyses they re-read the newest
one, and rise, fall, attack, release, and peak hold and fall keep their meanings in
seconds.

What changes: a full-scale sine centred on an FFT bin still reads 1.0 (0 dBFS) at
every window and with every aggregation, in a bar that holds it: one that bin fills
for `mean`, any bar containing it for `max`, and one holding the tone's whole main
lobe for `band_energy`. The noise floor and level meter use the same dBFS at every
window. Other readings differ, and nothing compensates
automatically. Measured with seeded input and flat weights, from 512 to 8192
(`tests/test_fft_window_numerics.py`):

| Input | `mean` | `max` | `band_energy` |
|---|---|---|---|
| White noise | about −3.0 dB per doubling (−12 dB at 8192) | about −2.2 dB per doubling (−8.7 dB) | flat in power; average level about +0.6 dB |
| Tone halfway between two FFT bins, two-bin bar | −0.005 dB at 512, down to −1.42 dB at 8192 | same as `mean` | 0 dB in a bar that holds the whole tone |
| Bin-centred tone in a wide (60-bin) bar | about −6 dB per doubling (−5.4 dB at 512, −29.5 dB at 8192) | 0 dB | 0 dB |

So a `mean` or `max` floor curve tuned at one window may need adjusting at another,
and under `mean` a longer window darkens tones in wide bars faster than it darkens
noise. `band_energy` noise stays where it was.

### Analysis method

The method (`AudioSettings.analysis_method`, `--analysis-method`, or Analysis method in
the FFT page's Analyzer section) says how one window follows another.

- **Overlapping** (default): every step of new samples is analyzed together with the
  older samples that fill the window. Every window length gives 172 results a second at
  44.1 kHz with the default 256-sample step. The
  first results after a launch treat the time before it as silence.
- **Separate**: samples are collected until a whole window is new, then analyzed once.
  No sample is used twice, so a longer window updates less often.

| Window | Overlapping, results/s at 44.1 kHz | Separate |
|---:|---:|---:|
| 512 | 172 | 86.1 |
| 1024 | 172 | 43.1 |
| 2048 | 172 | 21.5 |
| 4096 | 172 | 10.8 |
| 8192 | 172 | 5.4 |

With a 512-sample step the overlapping column is 86.1, and at a 512-sample window the two
methods are then the same analysis.

Separate windows were the only method before 2026-12-30, with one difference: PortAudio
then delivered the whole window in one callback, and at 2048 samples the USB mic lost
about two thirds of its sound that way
([Pi results](../../../docs/benchmarks/pi-check-results.md)). Changing the method
relaunches the program, and scenes don't store it, like the window.

### Window per frequency

With one window for every bar, a long one tells bass notes apart but smears treble hits,
and a short one does the opposite. The `per_frequency` method gives each frequency a
window that holds the same number of its periods (`AudioSettings.window_cycles`,
`--window-cycles`, or Detail against speed in the Analyzer section), from 8192 samples
down to 512:

| Cycles | 8192 samples up to | 512 samples from |
|---:|---:|---:|
| 8 | 43 Hz | 689 Hz |
| 16 (default) | 86 Hz | 1.38 kHz |
| 32 | 172 Hz | 2.76 kHz |

(At 44.1 kHz.) Between sizes, two are blended, so there is no jump from bar to bar. A
steady full-scale tone reads the same at every frequency. Background noise reads higher
where windows are shorter, by up to 12 dB with mean or max, so a noise floor tuned at a
long window may need raising in the treble. Each analysis runs five FFTs, for all layers
together, and the analysis window setting isn't used.

### Analysis step

The step (`AudioSettings.max_hop_size`, `--analysis-step`, or Analysis step in the
Analyzer section) is how much new sound arrives between overlapping analyses: 256
samples (default, 172 results a second at 44.1 kHz) or 512 (86.1). A shorter step
updates the picture more often and doubles the analysis work. It changes neither the
frequency detail nor how long a window holds older sound, and separate windows ignore it.
The panel shows at most one result per frame, so some of the 172 are never seen. The Pi
check holds a 256 step to the 512 step's limits. Changing it relaunches the program.

### Analysis per layer

A bars layer reads the analysis above unless its **Analysis** section says otherwise. It can
pick overlapping or separate windows with a length of its own, or a window per frequency with
its own detail. The change is live and is saved with the layer. The source and the analysis
step stay the Analyzer section's.

For a layer that follows a solo, pick a 512 or 1024 window, set the range to the
instrument's, and lower **Rise**: at its default of 0.2 s it slows the bars more than the
window does. Background noise reads differently between windows, so check the noise floor
after changing one. Layers share the FFTs of windows they have in common, so an analysis
never runs more than five.

### Notes

Set **Bars show** to **Notes (C to B)** in a bars layer's Range & weighting section. Its 12
bars are the notes of the scale, each adding up that note in every octave between Min Hz
and Max Hz. Themes, peaks, particles, and levels work as usual.

- It listens with overlapping 8192-sample windows unless the layer's Analysis section says
  otherwise. Shorter windows react faster but mix up neighboring notes, and so does a window
  per frequency.
- For guitar, a range of about 80 to 2000 Hz keeps the notes and drops much of the rest.
- A note's overtones light other notes a little, the fifth above it most. Drums light all of
  them. Below about 200 Hz two neighboring notes at once can run together.
- Only the base noise floor applies: raise it if bars move in a quiet room.

### USB mic blocks

The USB mic delivers 256 samples per callback, with a latency that gives the driver a
1024-sample buffer. One callback makes a 256-sample step, and two make a 512-sample one,
whose results and rate are the same as with 512-sample callbacks; they only arrive more
evenly. In 512-sample blocks this mic's sound comes in pairs, and the first of a pair is
usually too late to be shown. A smaller buffer lost sound under load
([Pi results](../../../docs/benchmarks/pi-check-results.md)). Bluetooth keeps
PortAudio's default latency, with callbacks as long as the step; its driver still
delivers 512 samples at a time, so a 256-sample step may look no smoother there. Only a `--settings` file changes these.

### FrequencySettings

```python
min_freq: int = 60          # Full range minimum Hz
max_freq: int = 14000       # Full range maximum Hz
zoom_mode: bool = True      # Use zoom range instead
zoom_min_freq: int = 100    # Zoom minimum Hz
zoom_max_freq: int = 6300   # Zoom maximum Hz
frequency_scale: str = 'log' # How bars divide the range: 'log' or 'linear'
```

`frequency_scale` is the launch layer's scale; at runtime each layer has its own
(Bars show on the FFT page). `log` (the default) gives each bar the
same musical interval, so bass bars are narrow and treble bars wide. `linear` gives
each bar the same number of Hz. The program never picks or switches the scale for
you. A narrow log range can have bars with no FFT bin in them, because the bass bars
are narrower than one bin. The FFT page's graph hatches those bars, and they stay
dark. Linear spacing is the remedy: linear 20–500 Hz at 44.1 kHz, FFT 8192, and 64
bars has no empty bars. Very narrow ranges are still too fine on either scale
(linear 100–200 Hz leaves 45 empty). The rolling average can lift an empty bar toward its
neighbors, but there is no fill or overlap setting. The scale picks the layer's
projection, like the range.

When you switch a layer's scale on the FFT page, each weighting and floor point keeps
its frequency in Hz and gets a new position on the new scale, so the curve stays over
the same frequencies. The end points (positions 0 and 1) don't move. A settings file
or saved scene or layer without `frequency_scale` gets `log`, which is the old behavior. A
`structure.set` document must list every layer setting, so the runtime refuses one
without it; the FFT page fills it in before sending.

**Tips:**

- `zoom_mode=True` focuses on a narrower, more interesting range
- For bass-heavy music: lower `zoom_min_freq` to 40-60 Hz
- For acoustic/voice: 80-8000 Hz works well
- For electronic: 40-12000 Hz captures full range

### SensitivitySettings

```python
noise_floor_dbfs: float = -65.0  # Subtracted before weighting, in dBFS
aggregation: str = 'mean'        # How a bar's FFT bins combine: mean, band_energy, max
weight_points: list = [    # Frequency weighting curve
    {"position": 0.0, "weight": 0.45},
    {"position": 0.1, "weight": 0.752},
    {"position": 0.3, "weight": 2.019},
    {"position": 0.6, "weight": 4.888},
    {"position": 1.0, "weight": 10.0},
]
floor_points: list = [     # Noise floor curve: dB offsets from noise_floor_dbfs
    {"position": 0.0, "offset_db": 0.0},
]
```

These are the startup values for the default layer and the analyzer. At runtime each
layer carries its own `noise_floor_dbfs`, `floor_points`, `aggregation`, and
`weight_points` in its structure settings. These pick the layer's projection: layers that differ in any of
them (or in range) each cost one projection of the shared spectrum.

Bars are measured in full-scale units, where a full-scale sine reads 1.0 (0 dBFS), so
a bin-centred sine in a bar that holds it reads the same at any `block_size` or
`fft_size` (noise, off-bin tones, and tones in wide `mean` bars don't; see
[Analysis window](#analysis-window)). `noise_floor_dbfs` (−120 to −20)
is subtracted from each bar's level before the weighting curve multiplies it, so one
floor cuts quiet bass and quiet treble alike. A bar below the floor is dark. The
default −65 dBFS was kept after an in-room check on the Pi (not a silence
measurement); it keeps white noise at −60 dBFS RMS dark at block 512.

`aggregation` sets how the FFT bins inside one bar combine into its level. Each method
has its own full-scale constant, computed when the layer is compiled, so a full-scale
sine still reads 1.0 and the floor keeps its dBFS meaning:

| Method | Bar level | Full-scale constant | Reads a full-scale tone as 1.0 |
| --- | --- | --- | --- |
| `mean` (default) | average of the bins' magnitudes | `2 / Σ window` | in a bar no wider than the tone's peak |
| `band_energy` | `sqrt(Σ magnitude²)` | `2 / sqrt(fft_size × Σ window²)` | in a bar wide enough to hold the tone's whole main lobe |
| `max` | the loudest bin | `2 / Σ window` | in any bar holding the tone's centre bin |

So with the same weighting curve, `mean` reads a tone lower in wide treble bars and
`band_energy` reads it lower in narrow bass bars (about −11 dB at the default
100–6300 Hz range, block 512), because the Hann window spreads a tone over several
narrow bars. None of the three changes with `fft_size`. At the default −65 dBFS
floor, white noise at −60 dBFS RMS stays dark with every method. A settings file
with another value fails to load.

The retired `noise_floor` (raw units, subtracted after weighting) has no exact dBFS
equivalent, so a settings file that still has it fails to load with a message naming
`noise_floor_dbfs`. A saved scene or layer that has it loads with −65 dBFS, and the FFT page's
note names the dropped key.

`weight_points` has 1–16 points. `position` runs from 0 (the layer's `min_freq`) to
1 (its `max_freq`), spaced by the layer's `frequency_scale`, and `weight` (0–100) multiplies
the bars there. Between points the weight is linear in position; beyond the first
and last point it stays flat. Points are sorted by position, and two points can't
share a position. Each bar takes the curve's value at its center, and the weights are
computed once when a layer is compiled, so they cost nothing per frame.

The default approximates the retired `low_freq_weight=0.45`/`high_freq_weight=10.0`
curve (`low + (high - low) * position ** 1.5`) within 9% at every bar. A settings file
that still has `low_freq_weight` or `high_freq_weight` is converted the same way, by
sampling that curve at positions 0, 0.1, 0.3, 0.6, and 1, with a printed note. If
the file also has `weight_points`, those win and the old keys are ignored. The removed
`silence_threshold` setting is dropped with a note.

`floor_points` shapes the floor per bar. It has 1–16 points with the same position
rules as `weight_points`, each with an `offset_db` from −100 to +100. A bar's floor is
`noise_floor_dbfs` plus the curve's offset at the bar's position, linear between
points and flat beyond the first and last, kept between −120 and −20 dBFS. Positions
are spaced by the layer's frequency scale, like the weighting points. The default, one
point at 0 dB, is a flat floor at `noise_floor_dbfs`, so a settings file, scene,
or saved layer without `floor_points` behaves as before. The per-bar floor is computed once
when a layer is compiled. On the FFT page the floor graph under Noise floor draws each
bar's floor in dBFS: drag the tab on the left to move `noise_floor_dbfs` and the
points to shape the curve. For example, raise the treble end if wide treble bars
flicker with room noise while the bass stays clean.

While FFT runs, the floor graph also shows a live level meter for the open layer,
in the same dBFS as the floor and measured before the floor is subtracted. Each bar
gets a column for its recent mean and a tick for its recent peak. Play the room's
quiet noise and draw the floor just above the columns. The meter shows only while the
layer's range, scale, and aggregation in the draft match the running layer;
otherwise a note says why. It polls only while a layer's floor graph is open, the
run is live, and the page is visible.

Three buttons above the weighting graph replace all of its points; the one that the
curve equals is lit:

- **Default:** the same as a new layer gets, on the layer's current scale.
- **Flat:** every bar at 1.
- **Balanced:** lifts the treble by as much as music usually falls there, which is little
  up to 1.6 kHz and more above, and more for `mean` and `max` than for `band_energy`
  ([measured](../../../docs/benchmarks/2026-12-31-music-slope.md)). The middle of the range
  is at 1. It fits the range, scale, and aggregation at that moment.

Under them, ▲ moves the curve up 3 dB and a twentieth of the range to the left, and ▼ down
and to the right. What leaves the range is cut off, and the other end stays level. ▼ after
▲ gives exactly the same curve again, until another edit.

The floor points have a Restore default button, which is greyed out when the curve
already equals the default. All of them leave every other setting alone, and Discard
undoes them like any other draft edit.

**Tips:**

- Raise `noise_floor_dbfs` (toward −20) if you see dancing bars with no audio
- Raise the weight of the last points if treble is too quiet
- Lower the weight of the first points if bass dominates everything

### ScalingSettings

```python
auto_level: bool = True       # Off: divide by a fixed reference (0.3) instead
headroom: float = 2.0         # Scale = level x headroom; higher = shorter bars
attack_seconds: float = 20.0  # Time constant for adapting to louder audio
release_seconds: float = 10.0 # Time constant for adapting to quieter audio
gain: float = 1.5             # Multiplies bar height (2 = twice as tall)
max_boost_db: float = 68.0    # Most auto level may raise quiet input, in dB
response_curve: float = 1.0   # Height = level ** curve after gain; 1 is linear
```

`response_curve` (0.25–4) raises each bar's height, after auto level and gain, to that
power. Below 1 lifts quiet bars toward loud ones (0.5 turns a quarter-height bar into
half height); above 1 makes loud bars stand out more (2 turns half height into a
quarter). Gain and the curve combine, so gain `g` then curve `γ` scales a bar by
`g^γ`. At exactly 1 the curve is skipped.

Auto level divides each bar by `sqrt(envelope) × headroom` but never by less than
`10^(−max_boost_db/20)` (in full-scale units), so it lifts quiet music by at most
`max_boost_db` dB. The default rounds the retired `min_scale` of 0.05 (68.1 dB at block 512).
With auto level off the divisor is the retired 0.3 converted to full-scale units at
block 512 (about −52.6 dBFS), so bars look as they did at the default block size.

These, `SmoothingSettings`, and the peak timing are the startup values for the
default layer. Each layer carries its own copies in its structure settings
(`auto_level`, `auto_level_headroom`, `auto_level_attack_seconds`,
`auto_level_release_seconds`, `auto_level_max_boost_db`, `gain`, `response_curve`,
`smoothing_rise_seconds`, `smoothing_fall_seconds`, `average_window`, `average_strength`,
`peak_hold_seconds`, `peak_fall_rate`), and the FFT page can copy any one of them to
every layer. None of them splits a projection.

The retired keys `use_fixed_scale`, `use_rolling_rms_scale`,
`use_rolling_max_scale`, `fixed_scale_max`, `rolling_window_seconds`,
`headroom_multiplier`, `attack_speed`, `decay_speed`, `min_scale`, and
`initial_scale` make a settings file fail to load, because their per-call meanings
have no exact seconds equivalent. Remove them, or use the new keys.

`gain` is the startup value for the default layer; each layer carries its own `gain`
(0.1–10) in its structure settings. It replaces the retired `sensitivity_scalar`
(which divided, so higher was shorter) and `overflow.multiplier` (which applied only
to overflow drawing). A settings file that still has either key fails to load;
replace them with `gain = multiplier / sensitivity_scalar` for overflow layers, or
`1 / sensitivity_scalar` otherwise.

**Tips:**

- Lower `attack_seconds` (for example 1) if a sudden loud passage stays pegged too long
- Lower `release_seconds` if bars stay short too long after a loud passage
- Lower `headroom` for taller bars relative to the recent level, raise it for shorter
- Raise `gain` for taller bars (and more overflow), lower it for shorter ones
- Turn `auto_level` off for a fixed reference: quiet music stays short, loud music tall

### SmoothingSettings

```python
rise_seconds: float = 0.2    # Time constant toward a louder value (0 = instant)
fall_seconds: float = 0.2    # Time constant toward a quieter value (0 = instant)
average_window: str = "off"   # Columns in the rolling average, an odd number as text
average_strength: float = 1.0 # How much of a bar is the average (0-1)
```

The rolling average runs first, before auto level. Each bar becomes the average of the
columns around it, `average_window` of them (3 to 33, always odd, so the bar is in the
middle). The nearest columns count most (Hann weights), so with 3 a lone full-height bar
becomes ¼, ½, ¼. `average_strength` mixes that with the bar itself. Auto level then reads
the averaged bars, so the panel stays as full, and peak markers follow them. At the
panel's edges only the columns that are there count.

It took the place of `spread_radius` and `spread_falloff`, which lifted a bar's neighbors
and never lowered anything; a settings file with those fails to load.

The retired `rise` and `fall` were per-call fractions; a settings file with them
fails to load.

**Tips:**

- Lower `rise_seconds` = snappier response to beats
- Higher `fall_seconds` = smoother, more flowing decay
- Set `average_window` to `"5"` or `"9"` for a smoother outline; lower `average_strength` to
  keep single peaks

### OverflowSettings

```python
enabled: bool = True                    # Enable overflow mode
color_2: Tuple[int,int,int] = (0,150,255)   # 3rd layer color
color_3: Tuple[int,int,int] = (255,0,255)   # 4th+ layer color
```

**Tips:**

- Enable for loud electronic music, disable for quieter acoustic
- Raise the layer's `gain` for more dramatic overflow effects

### PeakSettings

```python
enabled: bool = False       # Show peak indicators
hold_seconds: float = 0.09  # Seconds to hold at peak
fall_rate: float = 7.0      # Fall after the hold, in panel heights per second
color_mode: str = 'contrast' # 'white', 'bar', 'contrast', 'peak'
```

The retired `fall_speed` and `hold_frames` were per-call values; a settings file with
them fails to load.

### ColorSettings

```python
theme: str = 'ocean'          # Theme name
brightness_boost: float = 1.0 # The launch layer's brightness, 0.1 to 1.0
```

Each layer has its own `brightness`, 0.1 to 1.0 (default 1.0), shown on the FFT page
as "Layer brightness (%)" from 10 to 100 % in 5 % steps. It scales the layer's colors
when its theme is built, peaks and shadows included, and doesn't change bar height or
how layers share a bar mapping. At 1.0 the colors are the theme's own; the panel-wide
`--led-brightness` still applies on top. It dims only: `brightness_boost` sets the
launch layer's value, and a settings file with a value above 1.0 fails to launch
rather than being clamped. A scene or layer saved without `brightness` loads at 1.0. The
`pillow-bulk` backend fixes it at 1.0, because it paints every layer from one color
table.

## Using a JSON Settings File

Create a JSON file with your settings:

```json
{
  "audio": {
    "device": "iMM-6C",
    "sleep_delay": 0.004
  },
  "frequency": {
    "zoom_mode": true,
    "zoom_min_freq": 80,
    "zoom_max_freq": 8000
  },
  "color": {
    "theme": "warm",
    "brightness_boost": 1.0
  },
  "scaling": {
    "headroom": 2.0
  }
}
```

Then run with:

```bash
sudo python main.py --settings=my_settings.json --led-rows=64 ...
```

## Saved Scenes and Layers

The web control service stores named FFT scenes and layers on the Pi. A **scene** is
a whole page to load: a name, a description, every layer, and the output backend. A
**saved layer** holds exactly one layer to add to a page. The page also offers a
built-in Default scene (one layer and the default output). Neither holds analyzer
settings: loading a scene, or Default, keeps the current audio source and analysis
window, and changing those is done in the Analyzer section. A record saved by an
older version may still store `parameters` such as an audio source; they are ignored
and dropped the next time that record is replaced or recategorized.

The stored data and the API still say preset for both: a scene has the kind `preset`,
a saved layer has the kind `layer`, and the routes are under `/api/v1/presets`. The
kind is set when the record is saved and never changes. Scenes and saved layers share
one list of names and one 32-record limit. Categories are free text (1–40 characters
after trimming) shared by both kinds and stored with the spelling you enter. A record
saved before kinds and categories existed is a scene in `uncategorized`, even when it
has one layer. See the controller's web-service operations guide for the
`/api/v1/presets` and `/api/v1/fft-library` contracts.

On the Evolvi Music page:

- The **Scenes** panel's picker lists Default first, then each scene category as its
  own group that opens and closes on its own. Pick a scene, then **Load** it; ⋯ edits
  its name, description, and category, or deletes it. **Save as new…** and
  **Save to _name_** save the whole page as a scene; **Save to** keeps the scene's
  category, and if the category was changed on another device it reports the conflict
  instead of saving.
- **Save layer…** in an open layer saves just that layer: as a new saved layer, or over
  one you choose in **Save to**. The list puts the saved layer this layer came from first,
  and the button names what it updates. An update replaces the layer's values and output
  and keeps the record's name, description, category, and the layer name inside it.
  - If the saved layer changed since you last had it here, nothing is saved and your
    edits stay; choose it again to replace the newer version. If it was deleted, nothing
    is saved and the form says so.
  - A layer remembers where it came from until it is removed, the page reloads, a scene
    is loaded, or the page shows layers sent from elsewhere.
  - While the output fixes some of the layer's settings, it can't update a saved layer.
- Saved layers are never loaded over the page. **Add a saved layer…** in the Layers
  header lists them in their categories, each with **Add**, which puts it on top, and a
  ⋯ menu (edit name, description, and category, or delete).
- **Add a saved layer…** never offers layers inside a scene. To reuse one, load the
  scene, use **Save layer…** on the layer, then load the scene you were working on and
  add the saved layer. Loading replaces the page's layers and output, so save unsent
  edits as a scene first.
- Every save and edit form has a **Category** field that suggests the categories
  already in use; leave it empty for Uncategorized. Groups match regardless of
  letter case. Which groups are open is remembered by this browser only.
- A scene with one layer is still a scene.

### FFT Library

The bar at the top of the Evolvi Music pages has **Layers** (the main page), **Colors** (the
Color Driver), and **Library**, which opens `/fft-library`. With unsent edits, the main page
asks before leaving. The library
lists, each in categories that open and close on their own:

- **Scenes**: the built-in Default, then every saved scene;
- **Layers**: every saved layer;
- **Themes**: every built-in and custom theme with its badge. A custom theme also shows
  its ID, because names may repeat.

A scene or layer card shows its category, description, output, and layers (top first, each
with its theme badge). Opening a layer lists its settings in the editor's three
sections, only those that apply to its values; **changed** marks a value that
differs from the default. A theme card shows its category, axis, color stops, and
overflow colors; a built-in drawn by code shows its badge instead of a color list.

Saved scenes, saved layers, and custom themes have **Change category…** and
**Delete…**; Default and built-in themes are read-only. Each change uses the record's
current revision: if it was changed or deleted elsewhere first, the library says so,
re-reads, and changes nothing. Deleting a scene also clears this browser's
remembered loaded scene when it is that one. Deleting a custom theme first lists
the scenes and saved layers whose layers use it; they are kept and switch to
the default theme when loaded, and a running Evolvi Music keeps the theme until it next
launches. When the saved scenes and layers or the custom-themes file can't be read, that section
shows why and offers no changes. An unusable custom-themes file can be removed on
the Color Driver page; an unusable scene and layer store is never overwritten and must be
repaired operationally.

The two pages keep up with each other: a change saved on one is announced to the
other open tabs of this browser. The library re-reads either saved section; Music
FFT re-reads scenes and layers, and its existing poll follows custom-theme file changes. Each
page also re-reads when it is shown again. The Evolvi Music page never changes its
draft for this; its open categories are remembered apart from the library's.

## Multiple Standard Views

The legacy `LayeredVisualizerSettings` and `LayerConfig` configuration has been
removed. Older JSON files may still contain a `layers` group; it is ignored rather
than activating a compatibility path.

Future multi-view support will configure multiple instances of the standard
analyzer/scaler/drawing path. No multi-view configuration schema is accepted yet.
