# 0028: The generations of Music automata can come with the beat

Status: Accepted 2027-01-01; on the Pi since then (`1de266a`)
Source: user request of 2027-01-01; adds to [ADR-0025](0025-music-automata-factions.md) and [ADR-0027](0027-automata-bursts.md)

## Decision

- **"Generations come" has three choices:** at a set speed, still the default; with the beat, spread evenly over it; or in a rush on each beat, all in its first
  35 %, and then the board holds still. Evenly spread, four or more for each beat look like a steady speed that fits the tempo. The rush
  is there so that the beat itself can be seen.
- **"Generations per beat" is 1 to 16**, four at first. The first one comes with the beat.
- **The beat is that of the one tracker** ([ADR-0021](0021-beat.md)). The layer has a `BeatClock` of its own (`core/beat_steps.py`), only while it is visible and wants one.
  It follows from a confidence of 0.7 until it falls below 0.5: at a single limit it came and went in two of eight songs.
- **Without a known beat the set speed goes on:** for the first 4 to 6 seconds, in music without a clear beat, after the music, and with a capture that has no tracker.
- **No generation comes twice.** When the tracker corrects its place backward, the board waits; after a gap of more than a beat it goes on from there.
- **The cells' time stays in seconds.** They count it in generations, so at another rate what each has left is scaled. That waits until the rate has
  been off by over 10 % for half a second, as the tracker sometimes wavers between two tempos.
- **The jump that a drum needs to set off a burst is a setting** (`drum_jump_db`), 9 dB at first as before.

## Consequences

- The half and double speed buttons and the delay of the Colors page change only the colors' beat. A song that is taken for half or twice as fast needs
  another number for each beat here.
- The tracker runs while such a layer shows, which costs up to one transform for each step of the sound.
- Programs from before refuse scenes that have the new settings.

## Evidence

On the Mac, 2027-01-01. The cost and the delay to the panel are not measured on the Pi.

- **Songs**, the excerpts of ADR-0025, 20 s each, at four for each beat, from 10 s on:

  | | Followed, of all 20 s | Generations a second | Time between two |
  | --- | --- | --- | --- |
  | Disco, 126 BPM | 84 % | 8.4 | 0.12 to 0.13 s |
  | Rock, 95 BPM | 85 % | 6.3 | 0.13 to 0.20 s |
  | Pop, taken for 185 BPM | 84 % | 12.3 | 0.07 to 0.09 s |
  | Blues, 94 BPM, wavers | 81 % | 6.2 | 0 to 0.45 s |
  | Jazz and metal | 0 % | 12, the set speed | 0.08 to 0.09 s |

- **Drum jump**, on the 32 songs of ADR-0027, with the real drum track to compare:

  | Jump | 3 dB | 4 dB | 6 dB | 9 dB | 12 dB |
  | --- | --- | --- | --- | --- | --- |
  | Kicks and snares found | 95 % | 94 % | 89 % | 80 % | 67 % |
  | Of what it finds, right | 66 % | 69 % | 74 % | 78 % | 80 % |

- `tests/test_fft_music_automata.py`, and the page check `fft-music-automata`.
