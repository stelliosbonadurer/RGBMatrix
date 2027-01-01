# What Evolvi Music can hear

Every analysis that the visualizer has, what it gives, who uses it, and how a new layer can read it. The code is
authoritative; the reasons are in the linked decision records, and the math is in the [FFT math guide](guides/fft-math.md).

## At a glance

| Analysis | What it gives | Used by now | New values a second | Scored on |
| --- | --- | --- | --- | --- |
| [Spectrum](#spectrum) | Level of each of up to 64 frequency ranges | Bars | 172 | Made sound |
| [Drums or held sounds](#drums-or-held-sounds) | The same levels, of only that part | Bars | 172; 125–141 on the Pi with both parts | 50 songs, and 16 through the Pi's microphone |
| [Notes](#notes) | Level of each of the 12 notes, C to B, or of each key from C2 to C6 | Notes layers, colors, Music Automata | 172 | Made sound |
| [Loudness and tone](#loudness-and-tone) | How much louder and brighter than the last seconds | Colors | Up to 60 | Made sound |
| [Big moments](#big-moments) | An event: a drop, or a louder passage | Colors, theme rotation | At most one in 8 s | Made sound |
| [Beat and tempo](#beat-and-tempo) | Place in the beat, its length, and a confidence | Colors, Music automata | 86 | 898 recordings, clean and in a made-up room |
| [Band levels and hits](#band-levels-and-hits) | Level and hits of bass, mid, and treble | Nothing now | 172 | Made sound |

172 a second is the default step of 256 samples at 44.1 kHz; a step of 512 gives 86. "Made sound" is generated in the tests, so
how well these follow real music was only judged by eye, if at all.

Two more things can change the picture, and aren't analyses: the colors can [wander or jump](decisions/0022-colors-wander-or-jump.md) by themselves,
and song recognition gives the [playing album](decisions/0011-song-lookups-from-the-pi.md), with a cover and its colors, some seconds into a song.

## Shared rules

- One capture feeds everything ([ADR-0003](decisions/0003-one-capture-one-transform.md)), and analyses of the same sound share their FFTs
  by window size, so there are at most five in a step ([ADR-0012](decisions/0012-analysis-per-layer.md)).
- Each runs only while something visible asks for it. A hidden layer costs nothing.
- All of them use only sound that already played.
- A reader gets the newest result and no backlog. An event is therefore a running count, which a slow reader can't miss.

## The analyses

### Spectrum

*`core/audio.py`, `core/analysis_plan.py`, `core/layer_analysis.py`, `core/frequency_windows.py`*

- **Gives:** one level for each bar, above the noise floor. A range from Min Hz to Max Hz is divided evenly in pitch (`log`) or in Hz (`linear`).
  A bar is the `mean`, the `max`, or the `band_energy` of its frequencies.
- **Window:** how much sound one analysis looks at. Shorter reacts faster; longer tells close pitches apart.

  | Samples | Time | Good for |
  | --- | --- | --- |
  | 512 | 12 ms | Hits and fast playing |
  | 1024 | 23 ms | In between |
  | 2048 | 46 ms | Layers on the drums or the held sounds |
  | 4096 | 93 ms | Chords and bass lines |
  | 8192 | 186 ms | Single bass notes, and the 12 notes |

- **Method:** `overlapping` (the default) moves the window on by a small step, so every size updates equally often. `separate` waits for a whole new
  window. `per_frequency` uses long windows for the bass and short ones for the treble. Each layer can choose its own.
- **Limits:** loud sounds spill into the frequencies beside them, more with a short window. A noise floor depends on the window too.
- **Cost:** on the Mac about 35 µs for each step with one short window, 75 to 110 with one or two more, and 150 with a window per frequency.

### Drums or held sounds

*`core/sound_parts.py`, [ADR-0024](decisions/0024-drums-and-held-sounds.md)*

- **Gives:** the spectrum with the other part turned down, by a strength from 0 to 100 %. Held sounds are voices, bass, chords, and melodies. It works with every
  window, range, and the notes.
- **How:** a small neural network says how much of each of 64 bands is drums.
- **Use:** a 2048 window and 50 % strength to start with ([how to set it up](guides/fft-math.md#a-drums-layer-and-a-held-sounds-layer)).
- **How good:** through the Pi's microphone, the drum bars follow the real drums with a likeness of 0.73, against 0.56 without the split; 1 is exact.
  42 % of the drums' height and 16 % of the other sounds' are left ([scores](benchmarks/pi-check-results.md#drums-and-held-sounds)).
- **Limits:** it is a guess, and a few songs split badly. Over half of the drums still show in the held sounds. It doesn't tell kick, snare, and
  hi-hat apart, and it gives levels, not hits.
- **Cost:** the most of all. On the Pi 1.2 ms of the 5.8 ms that a step has, for both parts at 2048, and the bars of each part on top.

### Notes

*`core/notes.py`, [ADR-0013](decisions/0013-notes.md); colors: `core/note_colors.py`, [ADR-0014](decisions/0014-color-from-notes.md); Notes layers: `core/notes_layer.py`, [ADR-0032](decisions/0032-notes-layer-type.md)*

- **Gives:** 12 levels, C to B, all octaves together, or 49 levels, one for each key from C2 to C6. For the colors also one hue, the strongest note's, on the circle of fifths.
- **Delay:** it needs a long window, 8192 samples for the colors and 4096 by default for layers, so it trails the sound by more than the bars do. A color is halfway to a new note after 0.16 s.
- **Limits:** overtones light other notes, mostly the fifth, and drums light all 12 a little. The bass often decides the strongest note. It names no
  chord or key. By keys, an overtone looks like a note of its own; leaving out what is hit together with a lower key it belongs to removes about nine in ten of the wrong hits.
- **Cost:** on the Mac about 60 µs more for each step, 20 of them for the notes and the rest for the long window.

### Loudness and tone

*`Hearing` in `core/color_motion.py`, [ADR-0017](decisions/0017-music-moves-the-colors.md)*

- **Gives:** two differences from the last seconds: loudness in dB, and tone in octaves, up for brighter and down for darker sound. They are relative, so the
  volume and the microphone don't matter, and a sound that stays the same goes back to zero.
- **Delay:** "now" is an average of about a second, so single beats don't show. "The last seconds" are 2 to 40, 10 by default, and follow Return Speed.
- **Cost:** no FFT of its own; 16 values of the shared spectrum.

### Big moments

*`Moments` in `core/color_motion.py`, [ADR-0018](decisions/0018-big-moments-and-staying.md)*

- **Gives:** an event when the sound rises 3 dB over everything heard from five seconds to one second ago, or when the bass returns by 6 dB, as in a
  drop. Within 0.6 s, and at most one in 8 s.
- **Limits:** passages that get quieter don't count. A bass line with rests of over four seconds can. How well it finds the moments a listener would pick isn't measured.
- **Cost:** none of its own; it reads the same 16 values.

### Beat and tempo

*`core/beat_tracker.py`, [ADR-0021](decisions/0021-beat.md)*

- **Gives:** the place in the beat, the time from one to the next (55 to 215 BPM), and a confidence. `BeatClock` counts on between results and only
  reports a beat from a confidence of 0.7.
- **How good:** above that confidence about 90 % of the beats shown are right, and about 80 % of all beats are shown
  ([scores](benchmarks/2026-12-31-beat.md#the-built-one)). It takes 4 to 6 s to be sure.
- **Limits:** half or double the tempo in about one song of four, which the page's ½× and 2× correct. Weak on classical music, jazz, and waltzes. It doesn't know
  which beat is the first of a bar.
- **Cost:** on the Mac 15 µs for each step, or 60 without a 512 window to share. Not measured on the Pi.

### Band levels and hits

*`core/music_signals.py`; the first Music automata used it, and nothing does now ([roadmap](roadmap.md#remove-the-music-signals-analyzer))*

- **Gives:** for bass (40 to 200 Hz), mid (400 to 2500 Hz), and treble (2500 to 12000 Hz) a level from 0 to 1 against its recent peak, and a running count and strength of
  hits. Also one loudness from 0 to 1.
- **Limits:** the hits were tuned on made sound with a 512 window. They depend on the Analyzer's window: from 4096 samples up it misses nearly
  all treble hits ([known issues](known-issues.md#fft-runtime-limits-by-design)). A band isn't an instrument: a bass note counts like a kick.
  Don't build on these hits for something new.

## Not available

- **Drum hits** as events that any layer can use, or kick, snare, and hi-hat apart.
- **Chord and key names**, the **pitch** of a melody, and the **waveform**.
- **The first beat of a bar**, verse and chorus, and anything that needs to hear ahead.

What is known about building them is in the [roadmap](roadmap.md#more-to-hear-in-the-sound).

## Reading one from a layer

A layer's `build` gets the analyzer registry in its context. Get a reading there, once, and in `prepare` lease its newest
values, use or copy them, and release them. `definition` below is the layer's analyzer, which has to be `main-audio` ([pipeline](internals.md#layers-projections-and-structure-changes)).

| To get | Ask for |
| --- | --- |
| A few levels of a range | `registry.resolve_projection(definition, settings, columns=16)`. `settings` are the seven range, floor, and weight settings; `_READING` in `core/color_motion.py` is an example. |
| The same with its own window, or only the drums or held sounds | The same call with `analysis=layer_analysis(...)`, which takes a bars layer's analysis settings. **With a part the array is twice as long:** first the part's values, then the whole sound's. |
| The 12 notes | `columns=12` and the scale `notes`, as `note_colors_for` in `core/note_colors.py` does. |
| Every key from C2 up by itself | As many `columns` as keys, at least 12, and the scale `keys`, as `core/notes_layer.py` does for its staff. |
| The beat | `registry.resolve(definition).beats`, which can be missing. Keep a `BeatClock` on it and call its `update` every frame: asking keeps the tracker running. `BeatSteps` (`core/beat_steps.py`) counts even steps in each beat. |
| Loudness and tone, or big moments | Give 16 levels of 40 to 16000 Hz to a `Hearing` or `Moments` of your own. Both only do arithmetic on them. |
| The moments a note gets suddenly louder | Give the 12 notes to a `LevelHits` of your own (`core/level_hits.py`) every frame, as `core/music_automata.py` does. |
| The level of a few ranges of your own, and when they get louder | `resolve_projection(..., bands=...)` gives one level for each range (`core/bands.py`); a `LevelHits` finds the hits. `core/music_automata.py` does both ([ADR-0026](decisions/0026-automata-frequency-ranges.md)). |
| When a kick or a snare is hit | `drum_hits_for` in `core/burst_bank.py`: about four in five are found, and about one in five it finds is wrong. Another jump finds more, or fewer wrong ones ([scores](decisions/0028-automata-on-the-beat.md#evidence)). |
| Band levels and hits | The analyzer `music-signals`, read through `SIGNAL_LAYOUT`. |

Equal requests share one reading, so asking for what another layer already uses costs next to nothing. The Pi has little time left with both parts on, about 1.7 ms of
each 5.8 ms step, and misses about a quarter of the steps then ([measurement](benchmarks/pi-check-results.md#drums-and-held-sounds)).
