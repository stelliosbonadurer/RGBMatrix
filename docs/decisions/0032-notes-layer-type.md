# 0032: Notes are a layer type: a grid of letters, bars, or a music staff

Status: Accepted 2027-01-01; on the Pi since then (`3720b09`)
Source: user request of 2027-01-01; replaces the choice in a bars layer of [ADR-0013](0013-notes.md)

## Decision

- **Notes have a layer type of their own**, `notes`, with 18 settings in two sections. A bars layer no longer offers them, so its Spacing is only logarithmic or linear.
- **Three displays:**
  - *Grid:* 12 letters, C at the top left. A letter's cell lights up when its note is hit and fades over a set time, also while the note is held.
  - *Bars:* the bars from before, drawn by a bars layer's own code with its defaults for what Notes don't offer: auto level, peaks, particles, rolling average, and the rest.
  - *Staff:* treble and bass staff. Each hit comes in at the right as a quarter note and moves left at a set speed. Notes heard within 60 ms stand in one place, as a chord.
- **The staff shows the real octave.** `KeyMap` in `core/notes.py` gives one level for each key from C2 to C6; keys beyond that count in the nearest octave. Hits are found for each key
  by itself. A key that is hit within 0.12 s of one 12, 19, 24, 28, 31, 34, or 36 keys below it is taken for its overtone and left out.
- **Grid and staff go by hits**, the same as the automata's (`core/level_hits.py`): a jump of 6 dB, and at most 8 dB under the loudest.
- **The colors come from one theme**, `notes_each` at first, which gives each of the 12 notes its own.

## Consequences

- A scene with `frequency_scale: notes` in a bars layer is refused. None was in use.
- Two notes an octave apart that start together show as the lower one. An octave played on top of a note that already sounds does show.
- The same note in another octave right after counts on the staff. On the grid, where octaves are one, it lights the letter again only if it gets louder.
- Lengths, rests, bar lines, and flats aren't shown, as nothing knows them.
- On real music more hits are wrong than below; for the automata it was a fifth to a third.

## Evidence

On the Mac, 2027-01-01, on made-up sound; not tried with real music or on the Pi.

- **Three made-up songs** of 10 s with chords, bass, melody, kick, and snare, 154 notes. Right means the right key and octave within 0.2 s:

  | The staff hears | Shown | Right |
  | --- | --- | --- |
  | The 12 notes, and the octave by the lowest strong key | 108 | 105 |
  | Each key by itself | 166 | 133 |
  | Each key, without overtones (chosen) | 123 | 118 |

- **A tune of 30 notes** with many octave jumps: 14 right of 15 shown, 25 of 44, and 25 of 29.
- **How far under the loudest a hit may be**, with the 12 notes, 4 songs, 176 notes: at 8 dB 143 shown and 138 right; at 12 dB 155 and 140; at 20 dB 240 and 140.
- **Time for a frame**, prepare and draw with an image: grid 65 µs, staff 52 µs, and in one frame of a hundred 0.2 and 0.35 ms. The automata take 54 to 75 µs in the same test.
