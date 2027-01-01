# FFT Math for the Evolvi RGB Music Visualizer

This guide explains how microphone samples become columns on the RGB matrix, what
each FFT control changes, and which apparent improvements add information versus
only changing presentation.

The most important idea is that the visualizer has several different coordinate
systems and time scales:

1. the microphone samples sound in **time**;
2. the FFT samples that block on a **frequency grid**;
3. a projection groups FFT coordinates into **display bars**;
4. level and motion controls turn those measurements into **visible height over
   time**; and
5. themes turn height into **pixels and color**.

Changing a control in one stage cannot undo a limit created by an earlier stage.
For example, averaging a tall bar with its neighbors can make the display look
fuller, but it cannot create frequency detail that was absent from the captured
audio window.

## Implementation status

Written while the frequency-projection project was being designed (2026-11) and
updated on 2026-12-31. The runtime is authoritative; for exact current contracts and
defaults see the generated tables in [ARCHITECTURE.md](../../ARCHITECTURE.md). This guide covers the path from sound to
bars. Everything else that is read from the sound, such as the beat, is in [analyzers.md](../analyzers.md).

| Capability | Status |
| --- | --- |
| Logarithmic frequency bars | Implemented; the default |
| Linear frequency bars | Implemented: per-layer `frequency_scale` |
| The 12 notes in place of frequencies | Implemented: the Notes layer type (ADR-0013, ADR-0032) |
| Overlapping windows, and a window per frequency | Implemented: `analysis_method`, for all layers or one (ADR-0012) |
| Automatic choice between log and linear | Deliberately not implemented |
| Rolling average across the columns (`average_window`, `average_strength`) | Implemented: before auto level (ADR-0023) |
| Column spread (max of the neighbors) | Removed 2026-12-31; the rolling average took its place |
| Only the drums or only the held sounds (`sound_part`) | Implemented: per layer, best with a 2048 window (ADR-0024) |
| A separately named overlap option | Dropped (fft-frequency-projection D-012) |
| Per-bar noise floor curve and room calibration | Implemented: `floor_points`, Calibrate noise floor and Calibrate layer |

Sections below that discuss overlap describe design options that were considered,
not controls the program has.

## The complete signal path

```mermaid
flowchart LR
    A[Audio source] -->|sample rate Fs| B[Capture M real samples]
    B --> C[Hann window]
    C --> D[Zero-pad to N]
    D --> E[Real FFT]
    E --> F[Magnitude spectrum]
    F --> S[Drums or held sounds<br/>optional]
    S --> G[Frequency bars<br/>range + scale]
    G --> H[Aggregation<br/>mean / energy / max]
    H --> I[dBFS floor]
    I --> J[Frequency weighting]
    J --> M[Rolling average]
    M --> K[Auto level + gain]
    K --> L[Response curve]
    L --> N[Rise/fall smoothing]
    N --> O[Peaks + shadows]
    O --> P[Theme + drawing]
```

The controls fall naturally into four groups:

| Group | Controls | What they change |
| --- | --- | --- |
| Capture and transform | sample rate, block size, FFT size, Hann window | What frequency information exists and how often it is refreshed |
| Projection | min/max Hz, linear/log scale, aggregation, floor, weighting | What each horizontal bar measures |
| Level and motion | rolling average, auto level, headroom, attack/release, gain, response curve, smoothing, peaks | How measured values become moving heights |
| Drawing | bars/full mode, overflow, gradient, shadows, theme | How those heights become pixels; these do not add spectral information |

## Symbols and current dimensions

The current standard configuration is:

| Quantity | Symbol | Current value | Meaning |
| --- | --- | ---: | --- |
| Sample rate | \(F_s\) | usually 44,100 samples/s | Samples captured each second |
| Real capture length | \(M\) | 512 samples | Actual microphone samples in one analysis block |
| FFT length | \(N\) | 8,192 samples | Transform length after zero-padding |
| Positive-frequency coefficients | \(N/2+1\) | 4,097 | DC through Nyquist |
| FFT-grid spacing | \(\Delta f=F_s/N\) | about 5.383 Hz | Spacing between calculated FFT coordinates |
| Real block duration | \(T=M/F_s\) | about 11.61 ms | Time represented by one captured block |
| Display bars | \(B\) | 64 | One bar per matrix column |

The audio device supplies the actual sample rate at launch. A Bluetooth or future
device may report a different rate, so the page's pre-launch calculation is an
assumption until the stream opens.

## Layer controls at a glance

These are the new-layer defaults as of 2026-12-22. Later sections derive their
behavior and interactions.

| Stage | UI control | Default | Primary job |
| --- | --- | ---: | --- |
| Analysis | Listen to | Everything | Show the whole sound, only the drums, or only the held sounds |
| Analysis | Split strength | 50 % | How much of the other part is cut |
| Projection | Min Hz | 100 Hz | Left edge of the layer's spectrum |
| Projection | Max Hz | 6,300 Hz | Right edge; cannot exceed Nyquist |
| Projection | Frequency scale | `log` | Equal frequency ratios or equal hertz per bar |
| Projection | Bar aggregation | `mean` | Combine the FFT coordinates inside one bar |
| Projection | Noise floor | −65 dBFS | Reject quiet measurements before weighting |
| Projection | Weighting points | about 0.45→10 | Apply a frequency-dependent multiplier |
| Level | Auto level | on | Normalize against the layer's recent frame maximum |
| Level | Headroom | 2 | Leave space above the tracked level |
| Level | Auto-level attack | 20 s | Adapt the reference toward louder input |
| Level | Auto-level release | 10 s | Adapt the reference toward quieter input |
| Level | Max auto boost | 68 dB | Bound how far quiet input can be raised |
| Level | Gain | 1.5 | Multiply bar height after the level reference |
| Level | Response curve | 1.0 | Shape contrast between quiet and loud bars |
| Spatial presentation | Rolling average | off | Average each bar with the columns around it |
| Spatial presentation | Average strength | 100 % | How much of a bar is that average |
| Motion | Rise | 0.2 s | Smooth individual bars moving upward |
| Motion | Fall | 0.2 s | Smooth individual bars moving downward |
| Peaks | Peak markers | off | Track recent smoothed-bar maxima |
| Peaks | Peak hold | 0.09 s | Pause a marker before it falls |
| Peaks | Peak fall | 7 heights/s | Marker descent speed after its hold |
| Drawing | Theme | `ocean` | Map height/column position to color |
| Drawing | Gradient | off | Choose per-pixel rather than per-bar color |
| Drawing | Overflow | on | Wrap values above one panel height |
| Drawing | Bars | on | Draw filled bars; off permits peaks-only output |
| Drawing | Full columns | off | Crossfade colors across fully lit columns |
| Drawing | Shadows | off | Retain a fading pixel trail |
| Dynamic theme | Cycle speed | 0.06 | Animate supported dynamic colors |
| Dynamic theme | Frozen | false | Pause dynamic color motion |

---

# Part I: from sound to an FFT spectrum

## 1. Sampling and the Nyquist–Shannon theorem

The microphone produces samples \(x[n]\) at \(F_s\) samples per second. The
Nyquist frequency is:

\[
f_{\mathrm{Nyquist}}=\frac{F_s}{2}
\]

At 44.1 kHz, Nyquist is 22,050 Hz. The layer's `max_freq` cannot exceed it.

The **Nyquist–Shannon sampling theorem** says that a band-limited signal can be
reconstructed from samples when the sample rate is greater than twice the highest
frequency present. Frequencies above Nyquist fold, or **alias**, into lower
frequencies unless an anti-alias filter removes them before sampling.

```text
original frequency:      0 -------- Nyquist -------- Fs
sampled interpretation:             \______________/
                                      folds downward
```

This is why changing the sample rate is not a free way to obtain finer bass bins.
At a 1,024 Hz sample rate, the grid could be very fine, but Nyquist would be only
512 Hz: nearly all ordinary music content above bass would be discarded or would
alias unless properly filtered.

### Sample-rate tradeoff

- Higher \(F_s\): captures higher frequencies, but the same FFT length has wider
  coefficient spacing.
- Lower \(F_s\): denser low-frequency coordinates for the same \(N\), but a lower
  Nyquist limit and usually a need for explicit filtering/resampling.
- A specialized bass analyzer commonly captures at the normal device rate, applies
  a low-pass filter, and then decimates a shared copy. It does not normally force
  the physical audio device to an unusual rate.

## 2. The real captured window controls time-frequency detail

One analysis uses \(M=512\) real samples, covering:

\[
T=\frac{M}{F_s}=\frac{512}{44100}\approx 0.01161\ \text{s}
\]

A useful first scale for independent frequency detail is:

\[
\Delta f_{\mathrm{window}}\approx\frac{F_s}{M}
=\frac{44100}{512}\approx86.13\ \text{Hz}
\]

This is not the same as the 5.383 Hz zero-padded FFT grid. The 11.61 ms block does
not suddenly contain 5.383 Hz independent detail just because zeros are appended.

```text
real samples:  |<----------- 512 samples / 11.61 ms ----------->|
FFT input:     | real audio | zero | zero | ... | zero          |
               |<---------------- 8,192 samples ---------------->|

information:   comes from this part ^
grid density:  is calculated across the entire padded length --------^
```

The broader principle is the **time-frequency uncertainty tradeoff**: a short
window reacts quickly but cannot sharply separate nearby frequencies; a long
window separates frequencies better but mixes sound across a longer time and adds
latency.

| Change | Benefit | Cost |
| --- | --- | --- |
| Increase real block length \(M\) | Better true frequency separation | More latency; slower reaction; more work |
| Decrease \(M\) | Faster reaction | Broader, less independent spectral features |
| Increase only FFT length \(N\) | Denser, smoother frequency grid | More FFT work; no new captured information |

Layers that listen to only the drums or only the held sounds need both: detail in frequency to part a kick from a bass note,
and in time to part a hit from the notes around it. On 50 songs, \(M=2048\) (46 ms) split best of the five sizes, with 1024 and 4096 close
([ADR-0024](../decisions/0024-drums-and-held-sounds.md#evidence)).

## 3. Why the Hann window exists

The FFT treats its input block as one period of a repeating signal. If the first
and last samples do not meet smoothly, that artificial edge spreads energy across
many coefficients. This is **spectral leakage**.

The visualizer multiplies the real samples by a Hann window:

\[
w[n]=\frac12-\frac12\cos\left(\frac{2\pi n}{M-1}\right),
\qquad 0\le n<M
\]

```text
weight
1.0                 .-''''-.
                  .'        '.
0.5             .'            '.
              .'                '.
0.0  _______.'____________________'._______ time
       start                           end
```

The window reduces the artificial discontinuity by tapering both ends toward zero.
The tradeoff is a wider spectral peak: nearby tones blur together more than with a
rectangular window, while distant leakage is much lower.

The **convolution theorem** explains this tradeoff. Multiplying the signal by a
window in time corresponds to convolving its spectrum with the window's spectrum.
The Hann window's lower sidelobes reduce distant leakage, while its wider main lobe
spreads a tone across nearby FFT coordinates.

## 4. The discrete Fourier transform

After windowing and zero-padding, the transform is:

\[
X[k]=\sum_{n=0}^{N-1}x_w[n]e^{-j2\pi kn/N}
\]

where \(x_w[n]=x[n]w[n]\) for the real captured portion and zero afterward.

The frequency represented by coefficient \(k\) is:

\[
f_k=k\frac{F_s}{N}
\]

At 44.1 kHz with \(N=8192\):

\[
\Delta f=\frac{F_s}{N}=5.38330078125\ \text{Hz}
\]

The grid therefore begins:

```text
k:       0       1        2        3        4       ...     4096
f_k:   0 Hz   5.383   10.767   16.150   21.533      ...   22050 Hz
```

Because the input is real, negative-frequency coefficients are conjugate copies of
the positive-frequency side. `rfft` returns only \(N/2+1=4097\) coefficients.
The visualizer uses their magnitudes \(|X[k]|\).

## 5. Grid spacing versus true resolution

These two quantities answer different questions:

```text
FFT coordinate spacing  Fs/N = 5.383 Hz
    "Where do we evaluate the zero-padded spectrum?"

Real-window scale       Fs/M = 86.13 Hz
    "How much independent time-frequency information was captured?"
```

Adjacent zero-padded coefficients are highly correlated. Increasing \(N\) can
remove mathematically empty display bars by placing more coordinates inside them,
but if \(M\) is unchanged those bars are not independent measurements.

## 6. Full-scale normalization and coherent gain

The Hann window reduces the amplitude of a tone. For a sine of amplitude \(A\)
centered on an FFT coordinate, its raw positive-frequency peak is approximately:

\[
|X[k]|=A\frac{\sum_n w[n]}{2}
\]

For `mean` and `max`, the visualizer compensates with:

\[
C_{\mathrm{peak}}=\frac{2}{\sum_n w[n]}
\]

so a full-scale, bin-centered sine can read 1.0 before weighting when the selected
bar isolates that peak.

For `band_energy`, the normalization follows **Parseval's theorem**, which relates
time-domain energy to the sum of squared Fourier magnitudes:

\[
\sum_n |x[n]|^2=\frac{1}{N}\sum_k |X[k]|^2
\]

The project's positive-frequency band-energy scale is:

\[
C_{\mathrm{energy}}=
\frac{2}{\sqrt{N\sum_n w[n]^2}}
\]

The different aggregation modes therefore share a full-scale reference without
pretending that mean, maximum, and total band energy are the same statistic.

---

# Part II: from FFT coordinates to horizontal bars

## 7. Frequency range and bar edges

A layer selects `min_freq` \(f_{\min}\), `max_freq` \(f_{\max}\), and \(B=64\)
display bars. It needs \(B+1\) edges.

### Logarithmic scale — current and default

\[
e_i=f_{\min}
\left(\frac{f_{\max}}{f_{\min}}\right)^{i/B},
\qquad i=0,\ldots,B
\]

Every bar spans the same frequency **ratio**. The ratio from one edge to the next
is:

\[
r=\left(\frac{f_{\max}}{f_{\min}}\right)^{1/B}
\]

This suits music because octaves are ratios: 100–200 Hz is one octave, as is
1,000–2,000 Hz. Equal-tempered semitones use the ratio \(2^{1/12}\).

### Linear scale

\[
e_i=f_{\min}+\frac{i}{B}(f_{\max}-f_{\min})
\]

Every bar spans the same number of hertz. This is useful for narrow technical
ranges and low-frequency views where logarithmic bars near the left edge become
smaller than the FFT grid spacing.

### Visual comparison: 20–500 Hz

```text
linear edges — equal Hz width
20 |----|----|----|----|----|----|----|----| 500
      each of 64 bars is 7.5 Hz wide

log edges — equal frequency ratio
20 |||||||||||||||--|--|---|----|------|--------| 500
     many narrow bass bars        wider upper bars
```

Neither scale is universally correct:

| Goal | Usually useful | Reason |
| --- | --- | --- |
| Broad musical spectrum | Log | Similar horizontal space per octave |
| Narrow bass inspection | Linear | Equal Hz widths avoid extremely narrow left bars |
| Identify a tone by frequency difference | Linear | Horizontal distance means a constant number of hertz |
| Follow pitch or musical intervals | Log | Horizontal distance means a constant ratio |

The control is manual. The program never chooses a scale from the selected range.

## 8. Bin membership and empty bars

Bar \(i\) currently contains every FFT coordinate satisfying the half-open rule:

\[
e_i\le f_k<e_{i+1}
\]

Ignoring the Nyquist boundary, its coordinate count can be understood as:

\[
C_i=
\left\lceil\frac{e_{i+1}}{\Delta f}\right\rceil-
\left\lceil\frac{e_i}{\Delta f}\right\rceil
\]

If \(C_i=0\), the bar is empty and its raw value stays zero.

With 44.1 kHz, an 8,192-point FFT, and 64 bars:

| Range and scale | Narrowest bar | Empty source bars |
| --- | ---: | ---: |
| 1–500 Hz, log | about 0.102 Hz | 32 |
| 20–500 Hz, log | about 1.032 Hz | 17 |
| 20–500 Hz, linear | 7.5 Hz | 0 |
| 100–6,300 Hz, log | about 6.69 Hz | 0 |

This is why lowering the minimum toward zero can make a log projection worse. The
ratio \(f_{\max}/f_{\min}\) grows, so many columns are spent on tiny intervals at
the left.

### Why zero cannot start a log range

Logarithms require a positive input:

\[
\log(0)\ \text{is undefined}
\]

The current layer settings therefore require `min_freq >= 1`. The DC coefficient at
0 Hz represents constant offset rather than musical pitch and is not included by a
positive frequency range.

## 9. Bar centers and weighting positions

The current bar center is the arithmetic midpoint of its edges:

\[
c_i=\frac{e_i+e_{i+1}}{2}
\]

On the current log scale, its normalized weighting position is:

\[
p_i=
\frac{\log_{10}(c_i/f_{\min})}
     {\log_{10}(f_{\max}/f_{\min})}
\]

so position 0 means the layer's minimum and 1 means its maximum. Linear
mode uses the selected scale consistently: linear edges, linear graph geometry, and
linear normalized positions. A point's numeric position remains between 0 and 1,
but changing scale changes which approximate frequency that position means.

```text
position:  0.0---------0.25---------0.5---------0.75---------1.0
log Hz:    min----small ratios grow---------------------------max
linear Hz: min--------equal Hz steps--------------------------max
```

## 10. Aggregating FFT coordinates inside a bar

Let \(S_i\) be the FFT-coordinate indices inside bar \(i\), and let \(m_k=|X[k]|\).
The layer offers three statistics.

### Mean

\[
a_i=\frac{1}{|S_i|}\sum_{k\in S_i}m_k
\]

- Stable for broadband content.
- A narrow tone can be diluted when its bar contains many quiet coefficients.
- Bars with different coordinate counts are more comparable than raw sums, but wide
  bars can still behave differently because the signal and leakage are not uniform.

### Maximum

\[
a_i=\max_{k\in S_i}m_k
\]

- Makes a distinct tone visible even inside a wide bar.
- Sensitive to one noisy or leaking coefficient.
- Does not reward a band merely for containing more moderate-energy coefficients.

### Band energy

\[
a_i=\sqrt{\sum_{k\in S_i}m_k^2}
\]

- Represents total energy collected by the bar.
- Good for broad noise-like or percussion content.
- Wide high-frequency log bars contain more coordinates and can read higher because
  they genuinely collect more spectral energy.

```text
FFT magnitudes in one bar:  [0.1, 0.2, 0.9, 0.2]

mean        = 0.35
max         = 0.90
band energy = sqrt(0.01 + 0.04 + 0.81 + 0.04) = 0.949
```

Empty bars produce zero in all three modes.

## 11. dBFS noise floor

After aggregation is calibrated to full-scale units, a dBFS floor is converted to
linear amplitude:

\[
F=10^{L_{\mathrm{floor}}/20}
\]

At the current default of \(-65\) dBFS:

\[
F=10^{-65/20}\approx0.0005623
\]

The conceptual operation is:

\[
b_i=\max(0,\ C a_i-F)
\]

where \(C\) is the aggregation's full-scale calibration.

- Raising the floor toward \(-20\) rejects more quiet content.
- Lowering it toward \(-120\) allows quieter content and more room noise through.
- The floor is subtracted **before frequency weighting**. A large weight cannot
  resurrect a value that the floor already reduced to zero.

The use of 20 rather than 10 in the dB conversion is because these values are
amplitude-like. Power ratios use \(10\log_{10}\); amplitude ratios use
\(20\log_{10}\).

## 12. Frequency weighting curve

Weight points are pairs \((p,w)\), where \(p\) is the normalized position and
\(w\) is a multiplier. Between neighboring points, the multiplier is linearly
interpolated; before the first and after the last point, the endpoint multiplier is
held constant.

\[
y_i=b_i\,W(p_i)
\]

```text
weight
10 |                                      o
   |                                _____/
 5 |                         o_____/
   |              o________/
 1 |____o________/
 0 +------------------------------------------------ position
      0                 0.5                              1
```

Weighting is commonly used to compensate for microphone response, room response,
the visual dominance of bass, or the desire to emphasize harmonics. It is not a
noise gate and does not change which FFT coordinates belong to a bar.

### Important interaction: scale and weighting

A position is relative to the selected frequency scale. With the scale
control, the same point at position 0.5 means:

\[
f_{0.5,\mathrm{linear}}=\frac{f_{\min}+f_{\max}}{2}
\]

but approximately:

\[
f_{0.5,\mathrm{log}}=\sqrt{f_{\min}f_{\max}}
\]

For 20–500 Hz, those are 260 Hz and 100 Hz respectively. Switching scales while
keeping point positions therefore keeps the curve's visual shape, not its former
absolute-Hz landmarks.

---

# Part III: from measured bars to visible motion

## 13. Auto level

Auto level follows the largest projected bar in each frame. Let:

\[
q_t=\max_i y_i
\]

The runtime tracks an envelope of squared peak level. For elapsed time \(\Delta t\)
and selected time constant \(\tau\):

\[
\alpha=1-e^{-\Delta t/\tau}
\]

\[
E_t=E_{t-1}+\alpha(q_t^2-E_{t-1})
\]

It uses the attack time constant when the new level is louder and the release time
constant when it is quieter. The divisor is:

\[
D_t=\max\left(\sqrt{E_t}\,H,\ 10^{-G_{\max}/20}\right)
\]

where:

- \(H\) is `auto_level_headroom`;
- \(G_{\max}\) is `auto_level_max_boost_db`.

The normalized value after gain is:

\[
z_i=y_i\frac{g}{D_t}
\]

where \(g\) is `gain`.

### How the controls interact

| Control | Increase it | Visible consequence |
| --- | --- | --- |
| Gain | Multiplies every normalized bar | Taller bars; more overflow |
| Headroom | Increases the auto-level divisor | Shorter bars; fewer full-height hits |
| Auto-level attack | Slows adaptation to a louder passage | A sudden loud section stays large longer |
| Auto-level release | Slows adaptation to a quieter passage | A quiet section stays short longer |
| Max auto boost | Allows a smaller minimum divisor | Very quiet input can be raised higher |

Auto-level attack/release controls the moving reference, not the movement of each
individual column. Bar rise/fall smoothing is a separate later stage.

With auto level off, the runtime divides by a fixed reference. Quiet recordings then
remain visibly quieter than loud recordings, and `gain` is the main size control.

## 14. Response curve

After auto level and gain:

\[
r_i=z_i^\gamma
\]

where \(\gamma\) is `response_curve`.

For values between zero and one:

```text
gamma < 1     lifts quiet bars toward loud bars
gamma = 1     linear; no shaping
gamma > 1     suppresses quiet bars and emphasizes loud bars
```

Example for an input height of 0.25:

| Curve | Output |
| ---: | ---: |
| 0.5 | 0.500 |
| 1.0 | 0.250 |
| 2.0 | 0.0625 |

Because this follows auto level, lowering the curve can make background bars look
busy even when the overall frame peak remains well controlled.

## 15. Rolling average, spread, and related common patterns

These terms are often used loosely, but they describe different mathematics.

### Current: a centered, weighted rolling average

For an odd window of \(w\) columns and a strength \(q\), each bar becomes

\[
\bar y_i=(1-q)\,y_i+q\,\frac{\sum_d k_d\,y_{i+d}}{\sum_d k_d},
\qquad k_d=\tfrac12+\tfrac12\cos\frac{2\pi d}{w+1},\quad |d|\le\tfrac{w-1}{2}
\]

Columns beyond the display are left out of both sums.

```text
input bars:          0.00  0.80  0.00  0.50  0.00
3 columns, 100 %:    0.27  0.40  0.33  0.25  0.17
3 columns, 50 %:     0.13  0.60  0.16  0.38  0.08
```

The weights are a Hann window, the same shape that the capture uses in time. Even weights
(the plain moving average) turn a lone peak into a flat block and let small ripples
through; these turn it into a soft bell. It lowers narrow peaks, so it comes before auto
level, which then measures the averaged bars and keeps the panel as full. It doesn't alter
source FFT-bin coverage.

### Before: max-neighbor dilation (removed), and overlap (dropped)

Until 2026-12-31 a column spread took the maximum of the decayed neighbors instead,
\(s_i=\max_{|d|\le R}(r_{i-d}\,h^{|d|})\), a **morphological dilation**. It filled valleys but
could not smooth: every peak kept its full height. A separate overlap option was
considered as a presentation operation and dropped.

Possible post-process families include:

| Pattern | Typical formula | Character |
| --- | --- | --- |
| Rolling average | Normalized weighted average of neighbors | Smooth, but lowers narrow peaks and raises valleys; current behavior |
| Max spread | Neighborhood maximum with falloff | Fills gaps while preserving peaks; removed |
| Interpolation | Estimate only bars with no source coverage | Targets holes, but creates estimated rather than measured values |
| Convolution blur | Fixed kernel across all columns | Predictable smoothing; changes every bar |

### True spectral-band overlap is different

Filter banks often use overlapping triangular or smooth band windows:

```text
weight
1.0       /\      /\      /\
         /  \    /  \    /  \
0.0 ____/____\__/____\__/____\____ frequency
          bar 1   bar 2   bar 3
```

Then one FFT coefficient contributes to more than one bar. Mel filter banks,
constant-Q displays, and many audio feature extractors use this pattern. It belongs
inside the projection and changes the meaning and deduplication identity of the
measurement. That is not the same as post-processing already projected heights.

### What overlap cannot do

No neighbor operation creates independent acoustic information. If two output bars
derive from one FFT peak or one interpolated curve, they may look different while
remaining strongly correlated.

## 16. Rise and fall smoothing

Each visible bar approaches its new target exponentially:

\[
v_t=v_{t-1}+\left(1-e^{-\Delta t/\tau}\right)(s_t-v_{t-1})
\]

The runtime uses `smoothing_rise_seconds` when the target is above the current bar
and `smoothing_fall_seconds` when it is below.

For a constant target, one time constant reaches about 63.2% of the remaining
change; three time constants reach about 95%.

```text
target  1.0 |-------------------------------
            |                         .-''''
            |                    _.-''
            |               _.-''
            |          _.-''
current 0.0 |_____.-''______________________ time
                  tau       2 tau     3 tau
                  63%        86%       95%
```

Because the formula uses elapsed seconds rather than a fixed amount per frame, its
feel stays approximately consistent when frame rate changes.

### Do not confuse the two attack/release pairs

| Pair | Tracks | Effect |
| --- | --- | --- |
| Auto-level attack/release | The frame's loudness reference | Controls pumping and adaptation between loud and quiet passages |
| Bar rise/fall | Every individual bar | Controls visual snap and tail length |

## 17. Peak markers

Peak markers follow the smoothed bars. A new bar height at or above its marker moves
the marker up and resets `peak_hold_seconds`. After the hold expires, it falls at
`peak_fall_rate` panel-heights per second:

\[
p(t+\Delta t)=\max(0,p(t)-v_{\mathrm{fall}}\Delta t)
\]

Peak color changes only drawing. It does not change the tracked height.

## 18. Shadows, overflow, themes, and drawing modes

These controls are downstream of the FFT math:

- **Bars:** draw or hide the filled columns.
- **Full columns:** use bar height as a crossfade boundary across a fully lit column.
- **Overflow:** allow heights above one panel-height to wrap into additional theme
  colors instead of clipping at the top.
- **Gradient:** select colors per pixel height instead of one color per bar.
- **Shadow:** retain fading pixels after bars move; this is a drawing trail, not
  spectrum smoothing.
- **Theme:** maps height and/or column position to color.
- **Dynamic cycle speed/frozen:** animates supported themes without changing bar
  measurements.

Changing any of these can make the visualization look more or less active while the
underlying projected values remain identical.

---

# Part IV: how the parameters influence each other

## 19. Dependency map

```mermaid
flowchart TD
    FS[Sample rate Fs] --> NY[Nyquist Fs/2]
    FS --> GRID[FFT grid Fs/N]
    N[FFT size N] --> GRID
    FS --> DUR[Block duration M/Fs]
    M[Real block M] --> DUR
    M --> INFO[True detail scale Fs/M]
    FS --> INFO

    NY --> RANGE[Valid min/max range]
    GRID --> COVER[FFT coordinates per bar]
    RANGE --> EDGES[Linear or log edges]
    SCALE[Frequency scale] --> EDGES
    EDGES --> COVER
    EDGES --> POS[Weight-point positions]

    COVER --> AGG[Mean / energy / max]
    AGG --> FLOOR[dBFS floor]
    FLOOR --> WEIGHT[Frequency weighting]
    POS --> WEIGHT
    WEIGHT --> NEIGHBOR[Rolling average]
    NEIGHBOR --> LEVEL[Auto level + gain]
    LEVEL --> CURVE[Response curve]
    CURVE --> SMOOTH[Rise/fall smoothing]
    SMOOTH --> DRAW[Peaks + pixels]
```

## 20. Parameter interaction table

| If you change… | Direct effect | Important secondary effect |
| --- | --- | --- |
| Sample rate | Nyquist and FFT-grid spacing | Changes validity and empty-bar counts for every range |
| Real block size | Captured duration and true frequency separation | Changes latency and window normalization |
| FFT size | Coordinate spacing and FFT cost | May eliminate empty coordinate buckets without adding independent information |
| Listen to, split strength | How much of each frequency is kept | Works best with a 2048 window; auto level raises a part at most 6 dB more than the whole sound, so it can stay low |
| Min/max Hz | Selected spectrum and edge widths | Changes weighting-point Hz locations and auto-level input |
| Linear/log scale | Edge placement | Changes empty bars, center frequencies, and weighting-point Hz locations |
| Aggregation | Statistic inside each bar | Changes response to tones, broadband energy, leakage, and band width |
| Noise floor | Quiet content admitted | Changes what auto level sees; weighting cannot recover rejected content |
| Weight curve | Frequency-dependent multiplier | Changes the frame maximum and therefore the shared auto-level divisor |
| Auto level | Moving loudness reference | Couples all bars through the frame maximum |
| Gain | Height after normalization | More overflow; does not change auto-level envelope |
| Response curve | Contrast among bar heights | Below 1 can expose low-level noise visually |
| Rolling average | Neighbor relationship; less detail | Lowers what auto level sees; can make empty source bars visible without making them measured |
| Rise/fall smoothing | Individual bar motion | Peaks follow the smoothed result |
| Theme/drawing controls | Pixels and color | No change to measured spectrum |

## 21. Two kinds of coupling

It helps to distinguish two ways one bar can affect another:

1. **Shared level reference:** auto level uses the maximum bar. A loud bass bar can
   shorten every treble bar by raising the divisor, even when the rolling average is off.
2. **Spatial neighbor processing:** the rolling average shares
   height between nearby columns.

Frequency weighting happens before auto level. Raising treble weights may therefore
not merely make treble taller; if treble becomes the frame maximum, auto level can
reduce the normalized height of the entire layer.

## 22. Projection sharing across layers

The runtime captures audio and computes one spectrum, then derives one or more
projections:

```mermaid
flowchart LR
    A[One capture] --> B[One Hann + rFFT]
    B --> C[100–6300 Hz projection]
    B --> D[20–500 Hz projection]
    C --> E[Layer A level + theme]
    C --> F[Layer B level + theme]
    D --> G[Layer C level + theme]
```

Layers with identical projection settings can reuse one projected result while
keeping independent auto level, smoothing, peaks, and themes. Settings that change
bar measurement—range, scale, aggregation, floor, or weighting—belong to projection
identity. The rolling average remains layer-local.

---

# Part V: common design patterns and tradeoffs

## 23. Common frequency-display patterns

### Equal-Hz analyzer

- Linear bands.
- Useful for measurement, narrow ranges, and locating tones by absolute frequency.
- Low and high frequencies receive the same hertz per pixel.
- Does not align naturally with musical octaves.

### Octave or fractional-octave analyzer

- Logarithmic bands.
- Common for acoustics and music because each band spans a fixed ratio.
- Needs enough low-frequency resolution or a sufficiently high minimum.
- Standardized octave analyzers often use carefully designed filters rather than
  simply grouping point samples from one short FFT.

### Mel filter bank

- Frequency is mapped to an approximate perceptual pitch scale.
- Usually uses overlapping triangular filters.
- Common in speech and machine-learning features.
- Produces smooth features rather than independent narrow measurements.

### Constant-Q transform

- Uses a nearly constant ratio of center frequency to bandwidth.
- Closely matches musical pitch spacing.
- Low frequencies need much longer time windows than high frequencies, increasing
  complexity and latency.

### Multi-rate bass analysis

- Captures once at the normal rate, low-pass filters, then downsamples a bass copy.
- Gives efficient low-frequency detail while preserving a full-band path.
- Requires anti-alias filtering, buffering, and another transform cadence.

### Peak spreading or interpolation

- Operates after measurement to make sparse visual bars more continuous.
- Cheap and often attractive on a display.
- Must be described as presentation because adjacent values may be estimates or
  duplicates rather than independent bands.

## 24. Useful starting patterns for this visualizer

These are starting points, not automatic rules.

### Broad music view

```text
range:        about 80 or 100 Hz to 6,300 Hz
scale:        log
aggregation:  mean or max
average:      off initially
```

Log spacing gives useful space to bass, mids, and harmonics. Use weighting to tune
the microphone/room balance rather than assuming every frequency should have equal
height.

### Bass-focused view

```text
range:        about 20 Hz to 500 Hz
scale:        linear
aggregation:  max for distinct peaks, or band_energy for broad impact
average:      off while tuning; add presentation treatment deliberately
```

At current FFT settings, linear bars are 7.5 Hz wide and contain FFT coordinates;
the log version has 17 empty source bars.

### Tonal peak display

```text
aggregation:  max
floor:        high enough to suppress room noise
curve:        1 or above 1
smoothing:    fast rise, moderate fall
```

### Dense, energetic visual

```text
aggregation:  band_energy
curve:        below 1
average:      5 to 9 columns
fall:         slower
```

This can look exciting but makes neighboring bars and broadband noise visually
dominant. It should not be interpreted as a precision analyzer.

### A drums layer and a held sounds layer

```text
both layers:  Analysis "Overlapping windows", Window (samples) 2048
drums:        Listen to "Drums", split strength 50 %, short rise and fall
held sounds:  Listen to "Held sounds", split strength 50 %, slower fall
```

Use 2048 for both, whatever the Analyzer section's window is. The same window also lets them share one FFT. More than 50 %
keeps the other part out better and takes more from the part you want: through a microphone, the drums layer followed the real
drums best at 50 % (likeness 0.73, against 0.65 at 100 %). The held sounds still show over half of the drums'
height at 50 %, so start with more there if the kick shows too much. Without drums in the music, the drums layer stays low.

## 25. Diagnosing common symptoms

| Symptom | Likely cause | First controls to inspect |
| --- | --- | --- |
| Hatched or permanently zero bars | Bar intervals contain no FFT coordinates | Scale, min/max range, sample rate, FFT size |
| Bass view has many gaps | Log bars too narrow at the left | Linear scale; higher minimum; fewer logical bands in a future design |
| Every bar moves together | Short real window, leakage, broad content, or a wide rolling average | Real block length, window limits, average window and strength |
| Treble dominates in `band_energy` | Wide high bands collect more coefficients | Aggregation and weight curve |
| One thin tone disappears in a wide bar | Mean dilutes it | Try max aggregation |
| Bars move in silence | Floor too low, weight/curve too aggressive | Raise floor toward −20; reduce weights; use curve closer to or above 1 |
| Quiet sections pump taller and shorter | Auto-level reference adapting | Auto-level attack/release, headroom, max boost |
| Bars react slowly | Bar smoothing or a longer analysis window | Rise/fall seconds first; then capture design |
| Bars are short even though audio is loud | High headroom, low gain, high curve, or auto-level history | Headroom, gain, response curve, auto-level attack |
| A drums layer also shows voices or guitar, or misses hits | A window other than 2048, or a low split strength | Window (samples) to 2048, then split strength |
| Display looks full but graph reports empty source bars | The rolling average is filling presentation gaps | This is expected; the graph reports source coverage |

## 26. What each proposed “fix” really buys

| Proposed change | Empty bars | Independent detail | Latency | Main downside |
| --- | --- | --- | --- | --- |
| Use linear instead of log for 20–500 Hz | Eliminates them at current settings | Unchanged | Unchanged | Loses equal-octave spacing |
| Increase only FFT size | Often reduces them | Essentially unchanged | FFT compute may rise | Denser interpolation can look more informative than it is |
| Increase real block size | Usually reduces them | Improves | Increases | Slower temporal response |
| Lower physical sample rate | Reduces spacing | Can improve low-band efficiency | Depends on block | Low Nyquist; device/filtering issues |
| Downsample a filtered bass copy | Reduces spacing | Useful bass-focused detail | Adds buffering | More architecture and CPU |
| Average/interpolate output bars | Makes gaps less visible | Unchanged | Tiny | Values become correlated/estimated |
| Use fewer logical bars | Reduces or removes empty bars | More honest per bar | Unchanged | Coarser display unless bars are drawn wider |

---

# Part VI: mathematical reference

## 27. Formula sheet

### Sampling and transform

\[
f_{\mathrm{Nyquist}}=\frac{F_s}{2}
\]

\[
T=\frac{M}{F_s}
\]

\[
\Delta f_{\mathrm{grid}}=\frac{F_s}{N}
\]

\[
\Delta f_{\mathrm{window}}\text{ scale}\approx\frac{F_s}{M}
\]

\[
f_k=k\frac{F_s}{N}
\]

### Frequency projection

\[
e_{i,\mathrm{linear}}=f_{\min}+\frac{i}{B}(f_{\max}-f_{\min})
\]

\[
e_{i,\mathrm{log}}=f_{\min}
\left(\frac{f_{\max}}{f_{\min}}\right)^{i/B}
\]

\[
e_i\le f_k<e_{i+1}
\]

### Aggregation and floor

\[
a_{i,\mathrm{mean}}=\frac{1}{|S_i|}\sum_{k\in S_i}|X[k]|
\]

\[
a_{i,\mathrm{max}}=\max_{k\in S_i}|X[k]|
\]

\[
a_{i,\mathrm{energy}}=\sqrt{\sum_{k\in S_i}|X[k]|^2}
\]

\[
F=10^{L_{\mathrm{floor}}/20}
\]

\[
y_i=\max(0,Ca_i-F)W(p_i)
\]

### Level and motion

\[
\alpha(\Delta t,\tau)=1-e^{-\Delta t/\tau}
\]

\[
E_t=E_{t-1}+\alpha(q_t^2-E_{t-1})
\]

\[
\bar y_i=(1-q)\,y_i+q\,\frac{\sum_d k_d\,y_{i+d}}{\sum_d k_d}
\quad\text{(rolling average; }y\text{ below is }\bar y\text{)}
\]

\[
D_t=\max(\sqrt{E_t}H,10^{-G_{\max}/20})
\]

\[
r_i=\left(y_i\frac{g}{D_t}\right)^\gamma
\]

\[
v_t=v_{t-1}+\alpha(r_t-v_{t-1})
\]

## 28. Relevant theorems and principles

| Theorem or principle | Why it matters here |
| --- | --- |
| Nyquist–Shannon sampling theorem | Sets the usable upper frequency and explains aliasing |
| Discrete Fourier transform | Defines the calculated frequency coordinates |
| Conjugate symmetry of real signals | Explains why `rfft` needs only \(N/2+1\) coefficients |
| Convolution theorem | Explains why time-window choice shapes spectral leakage |
| Parseval's theorem | Connects squared FFT magnitude to energy and supports band-energy normalization |
| Time-frequency uncertainty | Explains the latency versus frequency-separation tradeoff |
| Exponential first-order response | Describes auto-level and bar smoothing in frame-rate-independent seconds |
| Logarithmic pitch perception | Motivates equal-ratio spacing for broad musical displays |
| Filter-bank overlap | Explains common triangular/mel band designs and why adjacent outputs are correlated |

## 29. Final mental model

```text
The sample rate sets the ceiling.
The real window sets the information scale.
The FFT size sets the coordinate grid.
The frequency scale sets the bar boundaries.
Aggregation decides what a bar means.
Floor and weighting decide what survives and what is emphasized.
Auto level and gain decide the common height reference.
Rolling average, curve, and smoothing decide the visual character.
Themes decide only how that character is drawn.
```

When tuning, work in that order. Begin with a valid range and an appropriate
frequency scale, inspect source-bin coverage, choose the statistic the bars should
represent, then tune floor and weighting. Only after the measurements behave well
should presentation controls be used to shape motion and appearance.
