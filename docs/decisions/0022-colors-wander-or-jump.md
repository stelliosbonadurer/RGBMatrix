# 0022: The colors can wander or jump by themselves

Status: Accepted 2026-12-31; on the Pi since then, but tested and measured on the Mac only
Source: user request

## Context

The music moves the colors ([ADR-0017](0017-music-moves-the-colors.md)), and a theme rotation changes them by a clock, but only with
themes. The user wants the colors of the wheel to change at random by themselves, in two ways, and the scheme to hold.

## Decision

- `drift` in `colors` is `off` (at first), `wander`, or `jump`; `core/color_drift.py` works it out.
- **Wander** goes round the wheel at `drift_speed` (1 to 60 degrees a second). After a random 30 to 180 degrees it goes on or turns back, by chance, and
  slows down for that.
- **Jump** goes 60 to 180 degrees either way at once, every `drift_jump_seconds` (1 to 300), or with `drift_jump_random` after a random time from
  1 second up to that.
- **It is an angle on top of the picked colors**, part of the same shift that the music makes. So all four colors and the top turn
  together, the scheme and the shades hold, the dots on the wheel stay, the two add up, and Freeze, scenes, and Save as theme work as with the music.
  With the free scheme they turn together too, as only then their distances hold.
- **It needs no sound and no influence**, so nothing is analyzed for it.
- **A pick or Reset starts from there again:** the angle goes away in 1.5 s, or at once with a cut to another color. So does turning it off.
- Moods keep it. A mood that a big moment goes to gives only its look, as before.

## Consequences

- Programs from before refuse scenes that have the new settings.
- With a theme as Color 1 nothing drifts; rotation is for that.
- While it wanders, colors are worked out again for each degree, one color a frame, as with the music. Not measured on the Pi.

## Evidence

- `tests/test_fft_color_drift.py`: the speed, soft turns, all of the wheel, times of jumps, the scheme, Freeze, a pick, an edit, off, and with music.
- The page check `fft-color-drift`.
