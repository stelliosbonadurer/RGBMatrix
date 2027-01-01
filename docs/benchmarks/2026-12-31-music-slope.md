# How much music falls toward the treble, as the bars measure it

2026-12-31, on the Mac. It decides the Balanced weighting shape (`weightShape` in `matrix_controller/static/js/programs/fft_layout.js`).

## The level of music along the range

200 recordings of 30 s in ten genres (GTZAN, 22.05 kHz), from up to 200 places each: a Hann window as long as 512 and 4096 samples are
at 44.1 kHz, 8192-point spectrum, 64 log bars from 100 Hz to 9 kHz, no floor, no weighting. Mean level of the bars in dB, each row around its own mean:

| Aggregation, window | 100 Hz | 200 | 400 | 800 | 1.6k | 3.2k | 6.4k | 9k | Line, dB an octave (10th to 90th percentile) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `band_energy`, 512 | 3 | 5 | 3 | 1 | 0 | -3 | -8 | -13 | -2.0 (-4.3 to -0.8) |
| `band_energy`, 4096 | 3 | 4 | 2 | 2 | 1 | -1 | -6 | -11 | -1.3 (-3.3 to -0.1) |
| `max`, 512 | 12 | 10 | 6 | 2 | -2 | -6 | -14 | -19 | -4.3 (-6.5 to -3.1) |
| `max`, 4096 | 9 | 8 | 4 | 2 | 0 | -4 | -12 | -17 | -3.2 (-5.1 to -2.0) |
| `mean`, 512 | 14 | 12 | 7 | 2 | -2 | -8 | -17 | -23 | -5.2 (-7.5 to -4.0) |
| `mean`, 4096 | 15 | 12 | 6 | 2 | -2 | -7 | -15 | -21 | -4.6 (-6.7 to -3.5) |

Treble bars are wider on a log scale. That makes up for 3 dB an octave in their energy, for about 1 in the maximum, and for nothing in the mean.

## The shape

Energy of 4 dB at 100 Hz, 3 at 400, 2 at 800, 0 at 1.6k, -3 at 3.2k, and -8 at 6.4k, less 3 dB an octave for `mean` and 2 for `max`. Above 6.4 kHz these
recordings have little, so -5 dB an octave there is an estimate. The weights are the opposite, at five places in equal parts of the octaves, with 1
in the middle.

A straight line of 1.5 dB an octave for `band_energy` was tried first. From 555 Hz to 6.3 kHz it hardly differed from flat, as music
falls faster there.

## Through the whole program

20 other-than-classical-and-jazz songs of the same 200, 8 s each, the last two thirds. Mean bar height in each eighth of the panel over the mean of all
of them, from left to right, and the last eighth against the first:

| Layer | Shape | Heights | Right against left |
| --- | --- | --- | --- |
| One of the user's: 555 Hz to 6.3 kHz, `band_energy`, window per frequency | default | 0.36 0.57 0.95 1.16 1.45 1.34 1.26 0.91 | +8 dB |
| | flat | 1.64 1.32 1.34 1.08 1.02 0.73 0.54 0.33 | -14 dB |
| | balanced | 1.21 1.04 1.15 1.04 1.12 0.94 0.86 0.65 | -5 dB |
| 100 Hz to 6.3 kHz, `mean`, 512 samples, floor at -90 dBFS | default | 0.90 1.26 1.20 1.25 1.11 0.99 0.82 0.47 | -6 dB |
| | flat | 2.79 2.00 1.16 0.81 0.53 0.36 0.24 0.11 | -28 dB |
| | balanced | 1.23 1.17 0.93 0.88 0.87 0.91 1.09 0.92 | -3 dB |

The first version of this table (0ebd939) was wrong: its runs shared processes, and only the first in each had a clock that moved. These are
from a process for each run. Balanced was the most even both times.

A room and a microphone change the balance again. Not measured.
