# 0024: A bars layer can listen to only the drums or only the held sounds

Status: Accepted 2026-12-31; on the Pi since then, and kept by the user
Source: user request; harmonic/percussive separation of [the analyzer proposal](../plans/audio-analysis-expansion/proposal.md)

## Context

With several layers, one could follow the drums while another shows voices and chords. The usual way to tell them apart
compares each frequency's median over time with the median over its neighbors. In a trial on songs with separate tracks it was weak:
what it called drums still had over half the height of everything else, and looking ahead hardly helped ([evidence](#evidence)).

## Decision

- `sound_part` ("Listen to") is `everything`, `drums`, or `held`, and `sound_part_strength` (0 to 1) says how strongly the other part is cut.
  Everything, the default, and a strength of 0 are the analysis from before, untouched.
- **A small recurrent network says how much of each of 64 bands is drums**, 172 times a second (`core/sound_parts.py`). It hears the
  newest 2048 and 512 samples, whose FFTs the layers' own analyses share ([ADR-0012](0012-analysis-per-layer.md)), and only
  sound that already played. It is about 45,000 numbers and plain NumPy.
- **It changes the spectrum, not the bars**, so it works with every window, range, aggregation, and the notes. One network serves all layers.
- **A layer that listens to a part should have a window of 2048 samples**: `analysis_method` `overlapping` and
  `analysis_window` `2048`. Every window works, but this one splits best ([evidence](#evidence)): of the five sizes it keeps
  the most of the drums in the drums bars and the least of them in the held sounds. 1024 and 4096 come close. The likely reason: 2048 samples are 46 ms.
  512 (12 ms) put a kick and a bass note into the same few frequencies, and 8192 (186 ms) put a hit and the notes around it
  into the same moment, and a gain for each frequency can't part what shares one. It is a recommendation, in the
  setting's help, and not forced, so a layer keeps its window when `sound_part` changes.
- **It runs only while a visible layer needs it**, and starts over after a gap of half a second.
- **Auto level sees the whole sound too.** The result carries the whole sound's bars behind the part's, and a part is raised at most
  6 dB more than the whole would be. Else a drum layer would blow up what little gets through in a song without drums.
- **The floor, the weights, and the level meter work on the whole sound**, and the part gets its share of each bar. So a noise floor
  that was calibrated stays right.
- **The numbers were learned from MUSDB18's 7 second excerpts**, which are for non-commercial, educational use. Its sound isn't in this
  repository. Any other use of this project needs numbers learned from other songs: `tools/sound_parts.py learn`.

## Consequences

- Programs from before refuse scenes that have the new settings.
- The split is a guess. Where snare, voice, and guitar overlap, drums are missed most, and some of the drums stay in the held sounds.
- A layer that listens to a part has an analysis of its own even with the shared windows, so it costs one more projection of the spectrum.
- NumPy's math library gets one thread in the whole program (`main.py`). With its default of three, the split kept almost three
  cores of the Pi busy and the analysis fell to half its rate. With one, the drawing keeps its rate and the analysis misses about a quarter of its
  steps in a scene with both parts, which hardly changes the split ([measurement](../benchmarks/pi-check-results.md#drums-and-held-sounds)).
- For the same reason it does no unseen work: the network hears unpadded FFTs unless a layer already made the padded ones, its
  gains are worked out only for the frequencies that a layer shows, and hidden layers get no bars.
- Through the Pi's microphone it splits nearly as well as on clean files: on 16 songs played on a speaker, the drum bars' likeness
  was 0.73 in place of 0.78 ([measurement](../benchmarks/pi-check-results.md#drums-and-held-sounds)). Songs that were hard
  already lose the most. The user also compared three layers on the panel on 2026-12-31 (everything, drums, and held sounds;
  2048 window, strength 100 %, 550 Hz to 10 kHz): not perfect, but it works a good amount of the time.
- A strength of 100 % cuts more of the other part, but follows the real drums less well than 50 %: 0.65 in place of 0.73 through the microphone.

## Evidence

Measured 2026-12-31 on the Mac, over 50 songs of MUSDB18 that were kept out of the learning, with the program's own code at a strength of 50 %
(`tools/sound_parts.py score`). Each number is how much of a part's height is left in the bars. Likeness is how well the bars follow
the real separate track (1 is exact).

| Window | Drums: drums left | Drums: rest left | Likeness | Held: rest left | Held: drums left | Likeness |
| --- | --- | --- | --- | --- | --- | --- |
| 512 | 46 % | 21 % | 0.69 | 86 % | 64 % | 0.87 |
| 1024 | 50 % | 21 % | 0.75 | 86 % | 60 % | 0.90 |
| 2048 | 51 % | 20 % | 0.79 | 86 % | 58 % | 0.91 |
| 4096 | 48 % | 20 % | 0.76 | 86 % | 62 % | 0.91 |
| 8192 | 40 % | 20 % | 0.64 | 87 % | 70 % | 0.89 |
| 2048, in a simulated room | 38 % | 16 % | 0.69 | 90 % | 72 % | 0.93 |

- The trial before it, at a 2048 window: the median method left 65 % of the drums and 54 % of the rest, likeness 0.55. A perfect split
  by the same gains would leave 75 % and 18 %, likeness 0.97. Where no drums played, the network's drum bars kept 7 % of the height.
- Cost of one analysis on the Mac, median: 512 window 36 µs without a split, 142 with drums, 165 with drums and held sounds;
  2048 window 46 without and 169 with both.
- `tests/test_fft_sound_parts.py` and the page check `fft-listen-to`.
