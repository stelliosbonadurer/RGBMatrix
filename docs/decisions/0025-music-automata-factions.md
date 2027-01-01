# 0025: Music automata are factions of cells on one board, fed by the notes

Status: Accepted 2027-01-01; the user saw it on the Pi and kept it. [ADR-0026](0026-automata-frequency-ranges.md) adds frequency ranges beside the notes, and cells that never die of age
Source: user request (2026-12-31 and 2027-01-01); replaces the three colonies of music-automata D-001 to D-020

## Context

The first Music automata were three Brian's Brain colonies for bass, mid, and treble, which never met. Their hits were tuned on made
sound, and a long window hid most of them. The user asked for a new layer in its place: the notes are shared out among
factions with a theme each, a note that spikes gives its faction new cells, a child takes after one of its parents by
chance, the rule is a choice, and the page has a picker for who gets which note.

## Decision

- **One board for all factions**, one to six, three by default. The layer type keeps its name, `music-automata`.
- **A child belongs to one of its living neighbors, each with the same chance** (`core/faction_board.py`). So the side with more parents there
  usually gets it.
- **The Game of Life or Brian's Brain** (`rule`). A spawn is a round patch of random cells, in place of what was there.
- **Every cell has a number of generations left.** A spawn starts with `speed` times `life_seconds`, each generation takes one, and a child
  gets what its parent has left. So the board is empty that long after the last spawn, also from still and blinking shapes.
- **A note hits when it gets suddenly louder than it usually is** (`core/level_hits.py`): at least `jump_db` over its own level of the last second, and within
  8 dB of the loudest sound. It reads the 12 notes ([ADR-0013](0013-notes.md)) with a window of its own, 4096 by default.
- **Drums may feed all factions.** The user wants to see that first. Who doesn't sets "Listen to" to the held sounds
  ([ADR-0024](0024-drums-and-held-sounds.md)).
- **A cell's color is its faction's theme**: for 0.15 s the top of it, then from three quarters of its height down to the foot, and darker. Many
  themes are white at the top, and with more of it the factions looked alike.
- **Any theme works, also those that move.** What feeds them came out of the bars into `core/theme_feed.py`, which both use.
- **The picture is made again only for a new generation or new colors.** At the bottom of the scene it goes out with one `SetImage`; over other layers only
  the lit pixels are set, so what is below shows.

## Consequences

- Saved scenes with the old layer load on the page as a new one with the defaults; the FFT itself refuses the old settings.
- Nothing uses the `music-signals` analyzer now. It is still there ([roadmap](../roadmap.md#remove-the-music-signals-analyzer)).
- `core/clock_layer.py` has the named colors now, which only the clock uses.
- The factions' theme settings add about 2 KB to each snapshot.
- Not built: generations on the beat, and big moments that shake the board ([roadmap](../roadmap.md#music-automata-next-steps)).

## Evidence

All on the Mac, 2027-01-01.

- **Hits.** Made-up music with known notes (bass, chords, and a melody, 7 notes a second), a hit being right when its note started within the last 0.25 s. Four of the
  settings that were tried; the last line is what the layer has now. The songs are eight excerpts of 20 s, one of each of
  eight genres.

  | Near the loudest | Smoothed | Window | Right, without and with drums | Notes found | Hits a second, eight songs |
  | --- | --- | --- | --- | --- | --- |
  | 18 dB | no | 4096 | 53 and 50 % | 84 and 85 % | 7 to 31 |
  | 12 dB | no | 4096 | 72 and 63 % | 84 and 73 % | 5 to 25 |
  | 8 dB | 25 ms | 8192 | 87 and 62 % | 62 and 54 % | 3 to 16 |
  | 8 dB | 25 ms | 4096 | 79 and 70 % | 66 and 53 % | 3 to 16 |

  The layer smooths over 30 ms. The first tries let a note be 30 dB under the loudest: then every note hit nearly as often as any other, up to about 30 times a second in all.
- **Microphone.** On room noise from the Pi's microphone no note hit, at a floor of -65, -75, and -85 dBFS. On songs through it there were 9 to 13 hits a second.
- **Held sounds only.** On a pop song, 61 % of the hits came with four or more others; 38 % at a split strength of 50 %, and 26 % at 100 %.
- **Balance.** With four notes each, the smallest of three factions had 15 to 24 % of the cells on average. With eight, three, and one note they had about 61, 32, and 7 %. A setting that
  helped small factions changed little, so it was left out.
- **Cost.** A generation takes 40 to 55 µs, a new picture 0.1 ms (0.2 ms as single pixels), and a frame without either 3 µs. At 12
  generations a second that is about 2 ms of each second. Not measured on the Pi.
