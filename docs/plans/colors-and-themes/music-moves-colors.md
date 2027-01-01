# The music moves the colors: plan

Status: part A is built, 2026-12-31, and runs on the Pi ([ADR-0017](../../decisions/0017-music-moves-the-colors.md)).
Part B is built, 2026-12-31, and runs on the Pi ([ADR-0018](../../decisions/0018-big-moments-and-staying.md)).
Part C is built, 2026-12-31, and tested on the Mac only ([ADR-0021](../../decisions/0021-beat.md), [result](#built)). These are steps 5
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

### The trial

2026-12-31, on the Mac, outside the program. No live music, and nothing ran on the Pi.

**Sound:** 400 excerpts of 30 s from GTZAN, 40 in each of ten styles, with beats marked by hand
([marks](https://github.com/TempoBeatDownbeat/gtzan_tempo_beat)). 200 were used to choose and tune; the
other 200 were run once, at the end. Neither the sound nor the marks are in this repository. GTZAN is known to have
some repeated songs, so the two halves may share a few.

**Input:** how much the level rises from one 512-sample window to the next, in bass, middle, and treble, 86 times a
second, against the last seconds. It needs no transform beyond the launch's.

**Two methods,** both hearing only the past:

| Method | Beats right (F) | Right at some level | Tempo right, also half or double |
| --- | --- | --- | --- |
| Tempo from the autocorrelation, then a predicted pulse (50 of the tuning excerpts) | 52 | 70 | 82 |
| **Tempo and place in the beat followed together, as chances of 4189 states** (all 200) | 77 | 79 | 88 |

F counts beats within 70 ms, from 6 s on. "At some level" also accepts half, double, a third, or the offbeat, if
it stays there. The second method takes from the tuning excerpts what the three bands do at 16 places in a beat: 144 numbers.

**The chosen one on the 200 unseen excerpts:**

| | Clean | Simulated room and microphone |
| --- | --- | --- |
| Beats right (F) | 78 | 77 |
| Right at some level | 81 | 79 |
| Tempo right, also half or double | 88 | 90 |
| Tempo right, exactly | 64 | 66 |
| Beats shown with a confidence over 0.7, and of those right | 82 %, 89 % | 73 %, 90 % |
| Seconds until the confidence is there, median | 4.5 | 5.5 |

- **By style** (right at some level, in the room): disco, reggae, pop, rock, metal, hip-hop, and country 88 to 97;
  blues 55, jazz 53, classical 34. In classical the confidence is there only a quarter of the time.
- **Half or double tempo is the main error:** about one excerpt in four.
- **Made sound:** noise and a held chord stay under 0.2. A change from 120 to 96 BPM takes about 4 s.
  In a silence it goes on counting, so silence needs a check of its own.
- **Without overlap** (512-sample blocks) it is as good. At half the rate it is clearly worse (F 65 to 68).
- **Cost:** about 25 µs for each update on the Mac, 86 times a second. Not measured on the Pi.
- **Not tried:** speech, real rooms, live playing, and the delay to the panel.

**Pass mark** for the built one, through the program's own analysis, as the user agreed: with a confidence over 0.7, at
least 85 % of the beats shown are right, and at least 70 % are shown.

### Built

*2026-12-31, on the Mac.* The user chose what to build: a pulse on the beat that moves the hue or the strength, big moments
that wait for the beat, and the BPM with a blinking dot, ½× and 2×, a switch, and an amount. Added for the delay to the panel:
Timing. Not built: rotation and transitions counted in beats, until the pulse has been seen on the panel.

Scored with `tools/beats.py` through the program's own `AudioProcessor`, learned from the 200 tuning excerpts only. The second
set is [Ballroom](https://github.com/CPJKU/BallroomAnnotations), 698 excerpts of dance music that the trial didn't have:

| | 200 unseen, clean | In the made-up room | Ballroom, clean | In the made-up room |
| --- | --- | --- | --- | --- |
| Beats shown, over 0.7 | 86 % | 79 % | 85 % | 78 % |
| **Of those right** | **89 %** | **90 %** | **91 %** | **91 %** |
| All beats right (F) | 78 | 76 | 77 | 75 |
| Tempo right, also half or double | 88 % | 90 % | 96 % | 94 % |
| Tempo right, exactly | 65 % | 69 % | 61 % | 60 % |
| Seconds until the confidence is there, median | 4.5 | 5.6 | 4.9 | 5.9 |
| Never there | 4 % | 5 % | 3 % | 7 % |

- **The pass mark is met** on all four.
- Both sets were scored twice. The first time beats were shown less often (72 to 84 %), with the same 90 % right: the jump from
  silence to the first sound counted as a rise and hid the others for seconds. That was found on the tuning excerpts and mended.
- **Weakest:** classical (33 to 40 % shown, a little over half of them right), jazz and blues, and waltzes (42 to 64 % shown, 83 to 87 % right).
- **In separate blocks of 512 samples** it is as good: 85 % shown, 89 % right.
- **Cost on the Mac:** about 15 µs for each 256 samples with a 512 window, beside about 50 µs for the bars; about 60 µs with a
  launch window that has no 512 transform to share.
- **Still open, on the Pi:** the cost, the frame rate with pulsing colors, the delay to the panel, and real music in a real room.

## Order

Part A, then a check on the panel and tuning; then B, which reuses A's readings; then C. The
Theme Maker's step B (saved themes without a restart) stands apart and can go anywhere between.
The Library refactor waits until this has settled ([roadmap](../../roadmap.md#library-refactor)).
