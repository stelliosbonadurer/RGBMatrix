# 0018: Big moments move the colors, and each effect comes back or stays

Status: Accepted 2026-12-31. On the Pi since `be7e9ae`, where the user found it good
Source: user request; part B of [the music moves the colors](../history.md#evolvi-music-sound-and-colors-2026-12-27-to-12-31)

## Context

Loudness and tone shift the colors round the place where the user put them
([ADR-0017](0017-music-moves-the-colors.md)), and they always came back. The user likes how it looks but
doesn't always want that: whether the colors return should be an option, for each effect. The plan also has
big moments, notes as a guide for the hue, and themes that change with the music.

## Decision

- **Three effects, each with its own Come back or Stay:** loudness (strength), hue, and big moments. The
  settings are booleans in `colors` and true at first, so scenes from before look the same.
- **Come back** measures against the last seconds, as before. **Stay** measures loudness and tone against a
  fixed point, which moves along only when the sound goes further than the whole effect. So a loud
  passage stays bold for as long as it lasts, silence changes nothing, and the way back starts at once.
- **One time for all that comes back**, Return Speed on the page, 3 to 60 s, 15 at first: a jump takes just that long, and loudness and tone are
  measured against an average over two thirds of it. So a short time also makes those two act less.
- **The hue goes by tone or by the strongest note**, not both: they would pull against each other. Notes use
  the reading and the colors of [ADR-0014](0014-color-from-notes.md). With Stay the hue walks from note to
  note round the wheel, at up to 40° a second.
- **A big moment** is a quarter-second average that rises 3 dB over everything heard from five seconds to
  one second ago. Or the bass (up to about 180 Hz) rises 6 dB over its own while the whole isn't quieter, as in a drop. At
  most one in 8 s. A passage getting quieter is none: loudness already softens the colors then.
- It turns all the colors by 90° to 180°, either way at random, times the influence. With Come back they
  drift home. With Stay the center itself moves, like a dot moved by hand, so Start color still goes back.
- **Picking a color wins:** what stayed starts again from the color that was picked, and so does Start color.
- **A rotation can go on at a big moment**, for the display's colors and for a layer's own, also with no
  influence and with a theme as Color 1. Only the reading runs then.
- Big moments are off at first.
- The page draws where Color 1 has been in the last 30 s on the wheel's ring. The page works it out from the
  reports it already asks for; the program sends nothing more but the seconds since the last big moment.

## Consequences

- Programs from before `music_moments` refuse scenes that have the new settings.
- With Stay the colors depend on what was played, so a scene doesn't always look the same. Freeze and Save as
  theme keep one.
- A bass line with rests of over four seconds can count as big moments. The 8 s limit it.
- The thresholds are first guesses, tested only with generated sound.

## Evidence

- `tests/test_fft_color_motion.py`: one moment for a passage 6 dB louder and for returning bass, within
  0.6 s, and none for a steady beat, a slow rise of 10 dB, a quieter passage, or a one-second rest; the jump, its way
  home, and the center that moves; Stay through silence and long passages; picking a color; notes; rotations.
- The page check `fft-color-music` covers the controls, a jump, and the line on the ring.
- Mac, three layers, `prepare_frame` only: 0.047 ms on average with loudness and tone, 0.061 with notes, all three
  staying, and big moments; the slowest 1 % takes 0.13 and 0.20 ms.
- Not known: how often real music has a big moment, and whether they come where a listener expects them.
