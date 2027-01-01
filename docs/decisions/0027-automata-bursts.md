# 0027: Music automata can save up the music and let it out in bursts

Status: Accepted 2027-01-01; on the Pi since then (`980c3f7`)
Source: user request of 2027-01-01; adds to [ADR-0025](0025-music-automata-factions.md) and [ADR-0026](0026-automata-frequency-ranges.md)

## Context

With a patch for every hit, quiet music gave as many new cells as loud music, because a hit is measured against the last second. The user wanted few
new cells when it is quiet, and large bursts: activity is saved up, and a drum, a level, or a rise sets it all off. Both ways stay, with a selector.

## Decision

- **"Spawning" chooses between every hit, still the default, and saving up.** A hit can give up to eight patches (`hit_patches`), for the look of a burst
  without the wait.
- **Each faction has a bank** (`core/burst_bank.py`). It fills while the faction's notes or range are loud, and empties while they are quiet. Loud is measured against the
  loudest of the last minutes, each faction against itself, so the volume doesn't matter and high sounds count as much as bass.
  The loudness is averaged over half a second. The level of a moment filled a bank hardly ever, as a beat is only at its loudest for moments.
- **Nothing goes off before a bank is half full** (`burst_from`), else a kick on every beat would give many small bursts.
- **A drum sets off all factions**, as soon as one is full enough, each with what it has. So they empty together and fill up together. This
  trigger, a faction's own jump, and its loudness can each be switched off; loudness is off at first.
- **A drum is a jump of 9 dB in the kick (40 to 150 Hz) or the snare (800 to 5000 Hz)** of the drums part of the sound
  ([ADR-0024](0024-drums-and-held-sounds.md)), in a reading of its own with a window of 2048 and the split at 50 %.
  The jump is a setting since [ADR-0028](0028-automata-on-the-beat.md).
- **A burst is a number of patches**, eight for a full bank, in the faction's places, all as wide as "Size".
- **A second reader of a result names itself** (`reader` in `core/analyzer_registry.py`), because only one can hold a result at a time. Before, a note
  theme on a layer with a window of 8192 and a floor of -80 dBFS would have stopped the program.

## Consequences

- With the drum trigger on, the layer needs the drums split, which costs the Pi what a bars layer that listens to the drums does.
- After a loud part the first hit of a quiet one may still let out what is left.
- A song that is much quieter than the last one fills the banks slowly for its first minute or so.

## Evidence

On the Mac, 2027-01-01, but for the last table.

- **Drums**, on 32 songs of MUSDB18 with the real drum track to compare, 7 s each: the trigger finds 80 % of the kicks and snares, and 78 % of what it finds is one. The best
  setting without the split had 73 and 68 %. A jump of 6 dB finds more (89 %), and more wrong ones (74 % right).
- **Loud and quiet**, on the eight song excerpts of ADR-0025, each 8 s, 8 s more at 15 dB less, and 8 s again, with the notes and with three ranges:

  | | Every hit | Saving up |
  | --- | --- | --- |
  | Patches a second, loud | 2 to 16 | 3 to 7 |
  | Patches a second, quiet | 2 to 14 | 0 to 2.5, and 0 in 11 of 16 |
  | Patches at once, on average | 1.2 to 2.8 | 5.7 to 10.6 |
  | Time between, on average | 0.2 to 0.6 s | 1.2 to 2.3 s |

- **Cost:** three full bursts at once, 24 patches, take 0.3 ms, and a frame without a generation 5 µs, on the Mac.
- **On the Pi**, 2027-01-01, `980c3f7`, the user's one automata layer at 16 generations a second, about 20 s each, without knowing what sounded. No error, `0x0` throttled:

  | | Frames a second | Slowest frame | Analyses a second |
  | --- | --- | --- | --- |
  | Ranges, every hit | 132 | 17 ms | 86 |
  | Ranges, saving up | 131 | 16 ms | 80 |
  | Notes, saving up | 130 | 23 ms | 66 |
