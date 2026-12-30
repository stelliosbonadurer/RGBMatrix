# Overlapping FFT windows in a real-time music visualizer

Evolvi RGB is a 64×64 LED panel driven by a Raspberry Pi 4. Its main program listens to
music through a USB microphone and draws the spectrum as 64 bars. I changed how the
program cuts sound into pieces before each FFT, so that bass notes show up as separate
peaks instead of one wide hump.

![One bass note with four harmonics, analyzed with 512 samples and with 2048 samples](overlapping-fft-windows/note-with-harmonics.png)

Both panels show the same sound: a steady low E (82.4 Hz) and its next three harmonics.
The layer settings are identical. Only the analysis window differs.

## The problem

My bass layer covers 49.7 to 398 Hz with 64 bars, about 5.4 Hz per bar. The program
analyzed 512 samples at a time, which at 44.1 kHz is 11.6 ms of sound. One cycle of an
82.4 Hz note lasts 12.1 ms, so each FFT saw less than one full cycle of the note it was
measuring.

The FFT itself was already 8192 points long. The 512 samples were padded with zeros to
reach that length. Padding calculates the spectrum at more closely spaced points, but it
adds no information about the sound, so it can't separate two notes that the 512 samples
don't separate.

A longer window was available as a setting, but it had a cost. Each window was a separate
block of audio, so a window four times as long updated a quarter as often. At 2048
samples the bars got 21.5 new results a second. On my USB microphone that block size also
lost about two thirds of the incoming audio.

## The math

### How wide one note looks

Each block of $N$ samples is multiplied by a Hann window before the FFT. A pure tone then
appears as a peak with a fixed shape, and its width at half height is about two FFT bins
of the real window length:

$$
\Delta f \approx \frac{2 f_s}{N}
$$

Here $f_s$ is the sample rate, 44,100 Hz. For the two windows compared here:

$$
\Delta f_{512} \approx \frac{2 \times 44100}{512} = 172\ \text{Hz},
\qquad
\Delta f_{2048} \approx \frac{2 \times 44100}{2048} = 43\ \text{Hz}
$$

The transform length, 8192, doesn't appear in the formula. Dividing by 5.4 Hz per bar
gives the width on the panel:

| Window (samples) | Sound per window | Width of one note | Width on the bass layer |
| ---: | ---: | ---: | ---: |
| 512 | 11.6 ms | 172 Hz | 32 bars |
| 1024 | 23.2 ms | 86 Hz | 16 bars |
| 2048 | 46.4 ms | 43 Hz | 8 bars |
| 4096 | 92.9 ms | 22 Hz | 4 bars |
| 8192 | 185.8 ms | 11 Hz | 2 bars |

I also calculated these widths numerically from the Hann window. They match the formula
to within 1 Hz.

At 512 samples, a single note covers half the layer:

![One 82.4 Hz tone with 512 samples and with 2048 samples](overlapping-fft-windows/one-note.png)

The 512-sample peak is also in the wrong place, near 140 Hz instead of 82 Hz. The layer
boosts higher frequencies with a weighting curve, and when a peak is this wide, the curve
pulls its top to the right. With 2048 samples the top is within two bars of the note.

### When two notes separate

Two equally loud notes need to be roughly $\Delta f$ apart before a clear dip appears
between them. At 512 samples that is 172 Hz, wider than most gaps between bass notes. At
2048 samples it is 43 Hz.

The harmonics of a note are spaced by the note's own frequency. So at 2048 samples, any
note above about 43 Hz shows its harmonics as separate peaks, which covers the whole
layer. The next still has two notes 55 Hz apart, an A at 110 Hz and an E at 165 Hz:

![Tones at 110 Hz and 165 Hz with 512 samples and with 2048 samples](overlapping-fft-windows/two-notes.png)

### What overlap adds

With separate windows, the update rate is $f_s/N$. With overlapping windows, the program
moves forward by a smaller hop of $H$ samples and analyzes the newest $N$ each time:

$$
\text{updates per second} = \frac{f_s}{H} = \frac{44100}{512} = 86.1,
\qquad
\text{overlap} = 1 - \frac{H}{N} = 1 - \frac{512}{2048} = 75\%
$$

The update rate no longer depends on $N$.

![Readings of one bar with separate and with overlapping 2048-sample windows](overlapping-fft-windows/update-rate.png)

The chart follows the bar at 110 Hz while a new note starts every 250 ms. The reading is
taken before the visualizer's own smoothing. Every note is equally loud, but the separate
windows read peaks between 72% and 100%, depending on where each note falls in a block.
The overlapping windows read between 97% and 100%.

## The change

- The microphone always delivers 512 samples at a time.
- The audio callback keeps references to the last $N/512$ blocks. It copies no extra
  audio.
- The analysis thread joins those blocks into one reused buffer, then runs the same
  window and FFT as before.
- A block that the analysis thread is too late to handle on its own is still part of the
  next window.

There is still one audio stream and one FFT per update. At 512 samples the window is a
single block, so the default behaves as it did before. The code is in
`my_programs/fft_program/core/audio.py`.

## Results

I ran both windows on the Raspberry Pi with the USB microphone and my three visible bar
layers, for 30 seconds each:

| | 512 samples | 2048 samples, overlapping |
| --- | ---: | ---: |
| Panel frame rate | 134.5 FPS | 134.3 FPS |
| Audio blocks received per second (86.13 expected) | 86.13 | 86.13 |
| Audio blocks analyzed | 96.9% | 97.0% |
| Age of the result on screen, 95th percentile | 21.5 ms | 21.4 ms |
| CPU cores used | 0.52 | 0.53 |

The longer window cost almost nothing, because the FFT was 8192 points in both cases. The
audio loss at 2048 samples didn't occur, since the microphone no longer changes its block
size. The room was nearly silent during these runs, so they show the cost of the
analysis, not of drawing tall bars.

Steady sounds also flicker less. I measured the average change in bar height from one
frame to the next on the Mac, using generated tones:

| Sound | 512 samples | 2048 samples |
| --- | ---: | ---: |
| Low E with harmonics | 0.70 px | 0.12 px |
| 110 Hz and 165 Hz together | 0.32 px | 0.06 px |
| Low E alone | 0.02 px | 0.03 px |

A window shorter than a cycle or two gives a different reading depending on where in the
cycle it starts. The low E alone is steady in both cases because its cycle happens to be
almost as long as the 512-sample window.

## Tradeoffs

- **Longer windows react later.** A sudden steady tone reaches half its height after about
  half a window: 6 ms at 512 samples and 23 ms at 2048. Overlap raises the update rate,
  but it doesn't remove this delay.
- **Peaks get thin.** At 4096 and 8192 samples, a note is only two to four bars wide, with
  dark gaps in between. More detail is not always the better picture on 64 columns.
- **Quiet sound reads lower.** Background noise drops about 3 dB each time the window
  doubles, so noise floors set at 512 samples need adjusting.
- **Short hits are harder to detect.** A separate program layer that reacts to drum hits
  found 127 of 149 treble hits in a test track at 512 samples and 104 at 2048.

All layers currently share one window. Bass gains the most from a long one, while my high
layer starts at 3,750 Hz, where 512 samples already give enough detail and the fastest
reaction. The next step I'm considering is a separate window for each layer.

## How the stills were made

The stills are frames from the visualizer's own analysis and drawing code, run on a Mac
with generated tones and my bass layer's settings, 2.8 seconds into each sound. They are
not photographs of the panel. The black triangles mark the frequencies in the sound. The
layer uses auto level and a weighting curve, so compare the width and position of the
peaks, not their exact heights.
