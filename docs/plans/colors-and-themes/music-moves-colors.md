# The music moves the colors: plan

Status: part A is built, 2026-12-31, and runs on the Pi ([ADR-0017](../../decisions/0017-music-moves-the-colors.md)).
Part B is built, 2026-12-31, and runs on the Pi ([ADR-0018](../../decisions/0018-big-moments-and-staying.md)).
Part C is designed, not built, and needs the user's go-ahead. These are steps 5
and 6 of the [colors plan](proposal.md#order), now split in three so each can be judged on
the panel before the next.

## Goal

The colors set on the Colors page move by themselves with the music, round the place where the
user put them, by as much as the user allows.

| Part | What it adds | Analysis |
| --- | --- | --- |
| A. Slow movement | Loudness makes the colors bolder or softer; tone color makes them warmer or cooler. Influence, Freeze, meters | Loudness and tone, against the last seconds (new) |
| B. Big moments | A drop or a chorus makes the colors jump. Free roam; leaning toward the notes | A detector on part A's values (new); notes (built) |
| C. Beat and BPM | Pulses, cuts on the beat, fades and rotation counted in beats | Beat tracker (new) |

## Rules for all three

- **The hand and the music don't compete.** The music's shift is kept apart from what was steered
  and added to it. A moved dot moves the center; the music goes on round it. Going to the
  start color, edits, and scenes work as now.
- **The scheme holds.** The music turns the whole wheel, so Moods 2 to 4 and the top keep their
  distances to Mood 1.
- **Off costs nothing.** With influence 0, or no visible layer that has a shared color, the
  analysis doesn't run.
- **One capture, no added FFT** ([ADR-0003](../../decisions/0003-one-capture-one-transform.md)).
  The readings come from the launch's spectrum, which the bars already use.
- **No flashing.** The music moves hue and strength, not brightness, and big changes stay under
  three a second.

## Part A: slow movement

### What the user gets, on the Colors page

- **Music influence**, 0 to 100 %. 0 at first, also for scenes saved before.
- A switch each for **Loudness** and **Tone**.
- **Freeze**: the music's shift stays as it is until it is pressed again. Transitions by
  hand still work. **Save as theme** then saves the colors as they are shown.
- Two **meters**: loudness and tone now, against the song's last seconds. They run while the
  influence is above 0.
- The dots on the wheel move with the music, and the center stays marked.

It works when Mood 1 comes from the wheel. With a theme, the controls say so.

### The analysis

`core/music_signals.py` already has a loudness, but its reference follows the music within
seconds, so a chorus soon reads like a verse. *Built differently than planned:* not as more
signals there, which would also detect onsets in every block, but as a small bar view of the
spectrum, like the notes' (`core/color_motion.py`).

| Reading | From the spectrum | Averages |
| --- | --- | --- |
| Loudness | Energy from 40 to 16000 Hz, in dB | A short average (about 0.5 s) and a long one (about 10 s) |
| Tone | The middle of the sound, in octaves | The same two |

What moves the colors is the short average minus the long one, so neither the volume nor the
microphone matters. In silence the averages hold and the colors go back to their center.

### From the readings to the colors

| Reading | Effect at full influence *(first guess, to tune on the panel)* |
| --- | --- |
| 6 dB above or below the last seconds | Strength up or down by 0.4 |
| Half an octave brighter or darker | Up to 40° toward orange or blue |

- The render thread reads the values at most 60 times a second and shifts the points in
  `themes/color_map.py`. New color tables are made only when the shift changed enough to see.
- The settings are one more entry of the shared colors (`core/shared_colors.py`); scenes keep them.
  Freeze is a steering command (`color_steering.py`) and belongs to the run.
- The shift and the readings go in the steering report, which the page already polls.

### Done when

Built and checked on the Mac: 1 to 7. Point 8 was looked at on the Pi, without the standard check: at
full influence three layers first lost up to 30 of 133 FPS, and since `6d54f04` they run at about 132.

1. With influence 0, colors and analysis work are the same as before.
2. On generated sound, a passage 6 dB louder makes the colors bolder within 2 s, and they are back
   at the center after the passage has lasted. The same at a tenth of the volume.
3. The same for tone: a brighter sound leans warm, a darker one cool.
4. A dot moved while music plays goes where it was put, and the shift stays the same.
5. Freeze holds the shift through an edit, and Save as theme then keeps the shown colors.
6. A scene from before loads with the influence at 0; a new one keeps influence and switches.
7. The page check covers the controls, and the full suite passes.
8. On the Pi, after its own approval: the standard check, and the frame rate with moving colors.

### Open

- **A color at full strength can't get bolder**, so loudness can then only soften it. Suggested:
  start like this. If loud passages feel flat, move a little of the light as well, slowly.
- How strong it should feel, and the two averages' lengths, need real music and the user's ears.
  The Mac tests only have generated sound.

## Part B: big moments

*Built 2026-12-31. The user found part A's strength right and asked that coming back be an option. So loudness, hue,
and big moments each have Come back or Stay; Stay for big moments is the free roam below. Settled: quiet moments
don't count; the jump is 90° to 180° at random, times the influence; the bass coming back counts too.
How long coming back takes is a setting, Return Speed. The page also shows where Mood 1 has been, on the ring.
Since then a big moment can also go to new colors by chance or to a saved mood ([ADR-0020](../../decisions/0020-big-moments-to-new-colors.md)).*

- **What counts:** the short loudness average rises well above the long one within about two
  seconds, after a quieter passage. At most one in about 8 s.
- **What happens:** the colors jump to a hue at least 90° away, then drift back over about 15 s. With
  **free roam** the new place becomes the center.
- **With a theme as Mood 1:** a big moment can be one more reason to go to the next theme of the
  rotation, beside a time and a new song.
- **Notes:** the hue leans toward the strongest note's. It would fight with tone, so the hue
  follows one of the two, by choice.
- Settle first: whether quiet moments (a breakdown) count too, and where to jump.

## Part C: beat and BPM

- **Analysis:** a tempo from how regularly the onsets repeat over the last seconds, then a pulse
  that stays in step with them, and a confidence. Below that confidence nothing moves on the
  beat. The onsets of the music signals are a start; they are tuned for Music automata, so expect
  to rework them.
- **Uses:** a short pulse of hue or strength, cuts that wait for the beat, transitions and rotation
  counted in beats, and the BPM on the page.
- **Hard parts:** half and double tempo, tempo changes, music without drums, and the delay
  between sound and panel.
- Try it first outside the program, on recordings with a known tempo, and agree on the pass
  mark before building it in. The [audio analysis proposal](../audio-analysis-expansion/proposal.md)
  compares the methods.

## Order

Part A, then a check on the panel and tuning; then B, which reuses A's readings; then C. The
Theme Maker's step B (saved themes without a restart) stands apart and can go anywhere between.
The Library refactor waits until this has settled ([roadmap](../../roadmap.md#library-refactor)).
