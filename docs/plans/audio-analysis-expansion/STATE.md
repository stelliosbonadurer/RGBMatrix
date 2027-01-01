# Audio analysis expansion: current state

Last updated: 2026-12-31 · Source: `analyzer-refactor`

The [proposal](proposal.md) (2026-12-27) is the research this started from. What was built since was
decided with the user one step at a time, each with its own decision record, and not by the
proposal's milestones. Where they differ, the records and the code hold.

## Built so far

| From the proposal | What there is | Record |
| --- | --- | --- |
| Sample history, longer windows | Overlapping windows of 512 to 8192 samples every 256, a window per frequency, and an analysis per layer | [ADR-0012](../../decisions/0012-analysis-per-layer.md) |
| Chroma | The 12 notes, for bars and for colors | [ADR-0013](../../decisions/0013-notes.md) |
| Loudness, spectral centroid | Loudness and tone against the last seconds, for the colors | [ADR-0017](../../decisions/0017-music-moves-the-colors.md) |
| Changes of section | Big moments, for the colors | [ADR-0018](../../decisions/0018-big-moments-and-staying.md) |
| Beat and tempo | A beat tracker, for the colors | [ADR-0021](../../decisions/0021-beat.md) |
| Harmonic/percussive separation | Layers that listen to the drums or the held sounds, best with a 2048 window | [ADR-0024](../../decisions/0024-drums-and-held-sounds.md) |
| Onsets, flux | Only in `music-signals`, tuned for Music automata; the beat tracker has its own rises in three bands | |

## Not built

- **Drum hits for any layer:** kicks, snares, and hi-hats as events, for particles or a pulse. The split spectrum
  is a cleaner input for them than the whole sound.
- **Chord and key names**, on the notes. **Pitch** of one melody, which is hard in a full mix; a layer of held
  sounds over the instrument's range covers part of that.
- **Waveform, flatness, bandwidth:** until a layer needs them.

## Decisions in force

- One process, one capture, and FFTs shared by window size: ADR-0001 to 0003, ADR-0005, and ADR-0012.
- A reading runs only while something visible asks for it, in the one analysis worker, after the bars are published.
- Music automata isn't tuned until this has settled (the user, 2026-12-30).

## Known risks and limits

- The split is on the Pi and misses 18 to 27 % of its steps there in a scene with both parts, which hardly changes it on the Mac.
  Next to save, if it's ever needed: the notes that the colors follow take an 8192-point FFT of their own in every analysis.
- Drums and held sounds through the Pi's microphone are measured with one speaker in a quiet room only: nearly as good as on clean
  files, except for songs that were hard already ([results](../../benchmarks/pi-check-results.md#drums-and-held-sounds)).
- The beat and big moments with real music in a real room: only tried on the Mac with recordings and a made-up room.
  The cost of the beat isn't measured on the Pi; the split's is ([results](../../benchmarks/pi-check-results.md#drums-and-held-sounds)).
- The split's numbers were learned from songs for non-commercial, educational use (ADR-0024).
- The notes can't name the notes of a dense mix; overtones light others.
