# 0014: Themes can follow the notes, with hues round the circle of fifths

Status: Accepted 2026-12-30
Source: user request; step 1 of the [colors and themes plan](../history.md#evolvi-music-sound-and-colors-2026-12-27-to-12-31)

## Context

[ADR-0013](0013-notes.md) reads the 12 notes from a spectrum. The user wants layers to take
the color of what is playing. The album themes already change while they show, and later
steps of the plan (rotation, steering) will too.

## Decision

- `themes/live.py` holds what changing themes share: color tables swapped whole, an optional
  fade, and `update(colors, now)` once a frame. The album themes moved onto it unchanged.
- Three themes in a Notes group: `notes` (one hue, the strongest note's), `notes_chord` (each
  sounding note side by side, wider when louder), and `notes_each` (fixed: every note's own
  color in its place, for bars that show notes). Being themes, they work for bars, peaks,
  and particles, and need no new setting.
- Hues go round the circle of fifths, not up the keyboard. A chord's fifth and a note's
  strongest foreign overtone are then neighbors in color, so blends stay full colors, and
  the chords of a key get related ones.
- The one hue weighs each note's energy to the third power, as directions round that circle:
  the strongest note decides and near ties blend. A plain mean was tried first and gave G,
  C, and D chords the same olive. When the notes point no one way (drums, noise) or there is silence, the last color stays.
- `core/note_colors.py` reads one 12-column notes projection for all of a plan's layers, 80
  to 2000 Hz, at most 30 times a second. It is a second lease beside the layer's own. Only a
  visible layer with `notes` or `notes_chord` asks for it. An edit keeps the colors.

## Consequences

- The color trails the note: halfway after 0.16 s and 90 % after 0.30 s, from the 186 ms
  window and a 0.15 s time constant that keeps it from flickering.
- The strongest note decides, so with a full band the bass often does.
- `notes_each` only lines up with bars that show notes; on frequency bars its colors have no
  meaning.
- It costs what a notes layer costs in the analysis (ADR-0013) plus the numbers below.

## Evidence

- `tests/test_fft_note_colors.py`, on generated sound through the real pipeline: C, G, A
  minor, and F♯ chords each give a hue near their root, an edit and silence keep it, and
  layers share one reading. Real recordings are not tested.
- Mac: `notes` takes an analysis from 35 to 97 µs beside a 512 launch. Following the notes
  costs 0.09 ms at each of up to 30 updates a second with one layer, 0.36 ms with eight.
- Pi: the standard check passed with this version ([results](../benchmarks/pi-check-results.md)),
  without a note theme. A note theme is not measured there, nor seen on the panel.
