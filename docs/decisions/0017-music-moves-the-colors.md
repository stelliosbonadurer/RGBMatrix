# 0017: The music shifts the color map, read from one small bar view

Status: Accepted 2026-12-31, runs on the Pi since `68d43cf`
Source: user request; part A of [the music moves the colors](../history.md#evolvi-music-sound-and-colors-2026-12-27-to-12-31)

## Context

The user wants colors that change by themselves with the music, round the place they set, by as much
as they allow, and a button that stops it where it is. The colors come from the color map
([ADR-0016](0016-color-map-steering.md)), which so far only moved by hand.

## Decision

- Louder than the last seconds makes the colors bolder, quieter softer. Brighter sound leans them
  toward orange, darker toward blue. All is relative, so neither volume nor microphone matters, and a
  sound that goes on the same becomes the usual: the colors come back.
- **The shift stays apart** from what is steered: degrees for both ends of the bars, and a part of
  their strength, added when the map works out its colors. So a moved dot goes where it is put, the
  scheme and a white top hold, and home, edits, and scenes work as before. The hue never goes past
  orange or blue.
- **The reading** is a projection like the notes' ([ADR-0014](0014-color-from-notes.md)): 16 bars
  from 40 to 16000 Hz of the launch's spectrum. Loudness is their energy, tone the middle of
  their levels in octaves. It adds no FFT. `core/color_motion.py` compares about the last second with about
  the last ten, on the render thread, at most 60 times a second.
- Not the music signals, as first planned: turning those on would also detect onsets in every
  block, and their loudness forgets what came before within seconds.
- `colors` gets `music_influence` (0 to 1, 0 at first), `music_loudness`, and `music_tone`. Colors
  saved without them get these defaults. Without influence, or a visible layer with a part, nothing is read.
- **Freeze** is a steering command and belongs to the run: the shift stays, also over an edit; moves by
  hand still work. A scene doesn't keep it.
- The steering report gets the shift, what is heard, and each color as it shows, which the
  page's lines have and **Save as theme** saves.
- It works only with the map. A theme as Color 1 isn't moved.

## Consequences

- A color at full strength can't get bolder; loudness can then only soften it. The page says so.
- New colors mean new tables, on the render thread. They are made only for a step that can be seen, and
  making a table takes half the time it did, with the same result. The colors follow the music one
  a frame, so for up to four frames some are a step ahead of others; the overflow layers' tables are made
  when a bar first overflows. What the user changes still changes all colors at once.
- The page asks for the report four times a second, not once, while the music is read.
- How strong the effects are (6 dB or half an octave for all of it; 40 % of the strength and 40°) and
  how long the averages last are first guesses, tested only with generated sound.

## Evidence

- `tests/test_fft_color_motion.py`, on a generated chord with a beat, through the real analysis and
  plan: a passage 6 dB louder makes the colors bolder within 2 s, the same at a tenth of the volume,
  and it wears off; tone in both directions; silence; steering, edits, and Freeze on top of the shift; and that
  nothing is read when nothing needs it.
- The page check `fft-color-music` runs the page against the real code, on noise that alternates.
- Mac, three layers with parts, 512-sample windows, `prepare_frame` only, music that changes much every
  3 s: 0.035 ms on average without influence, 0.10 ms with it; the slowest 1 % takes 0.09 and 0.56 ms. New colors came 12 times a second.
- The Pi, `68d43cf`, 2026-12-31, the user's three bar layers with music, read from the live page: 133 FPS without
  influence, about 103 at 100 %, down to 70 at times; about 130 at an influence of 12 %.
- So the colors now follow one a frame. Mac, the same test as above: 0.045 to 0.052 ms on average with
  influence, and 0.13 to 0.23 ms for the slowest 1 %. If every overflow layer shows too, the average is as before and the
  slowest 1 % takes about 0.2 ms, not 0.34.
- The Pi, the user's three bar layers at 100 %, live page, minutes apart and not the same passage of music: `68d43cf`
  121 FPS on average (111–128), `6d54f04` 132 (130–135).
- Not known: how it looks with real music.
