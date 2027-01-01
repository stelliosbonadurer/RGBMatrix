# 0026: Music automata can be based on frequency ranges, and cells can live forever

Status: Accepted 2027-01-01; on the Pi since then (`4b9c742`)
Source: user requests of 2027-01-01; adds to [ADR-0025](0025-music-automata-factions.md)

## Decision

- **"Based on" chooses between the 12 notes and frequency ranges.** Notes stay the default, so saved scenes look the same.
- **Each faction has one range, from and to in Hz.** Three start as bass (50 to 250), mid (250 to 2000), and high (2000 to 10000).
  Ranges may overlap or leave gaps. Another number of factions spreads them evenly again if they were even, as with the notes.
- **A range is read as band energy by the one analysis** (`core/bands.py`), so its width doesn't water down what sounds in it, and the noise
  floor and "Listen to" work as for the notes. The bars' ranges couldn't do it: theirs are neighbors that divide one range.
- **The same hit detector serves both** (`core/level_hits.py`). For ranges the rule that a hit must be near the loudest sound is off. They have a jump and a window
  of their own, 3 dB and 2048 samples, as the level of a whole range moves less than that of one note and needs no long window.
- **Ranges stand side by side** on the panel, faction 1 at the left, each over the whole height.
- **"Cells die after" 0 means never of age.** A cell then counts its own age, not that of its spawn, and fades over 6 s to its last shade, where it stays.
  So busy places are bright and settled shapes dim. Above 0 a child still has only the time its parent had left.

## Consequences

- A sound that starts suddenly is a click, which all ranges hear, so a drum feeds most factions, as with the notes.
- At 0 the panel doesn't go dark when the music stops.

## Evidence

All on the Mac, 2027-01-01, with the eight song excerpts and the made-up track of ADR-0025.

- **Near the loudest:** with the notes' 8 dB rule the high range had no hit at all in 20 s of blues and of jazz. Without it, it had 1.9 and 0.9 a second.
- **Jump:** the bass of the made-up track plays every half second. At 3 dB every one of its notes was found, at 6 dB 62 %, and at both every hit was right. The hits came about 25 ms
  after the note with a window of 2048, and 42 ms with 4096.
- **Songs:** each of the three ranges had 0.8 to 2.8 hits a second, and the factions 23 to 50 % of the cells.
- **Room noise** from the Pi's microphone, 9 s: one hit, where the recording begins.
- **Cost:** reading three ranges takes 2 µs, against 36 µs for the notes. The Pi's frame rates are in [ADR-0027](0027-automata-bursts.md#evidence).
