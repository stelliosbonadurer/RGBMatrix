# 0023: A rolling average across the columns in place of the spread

Status: Accepted 2026-12-31; on the Pi since then, but tested and measured on the Mac only
Source: user request

## Context

The column spread lifted the neighbors of a tall bar and never lowered anything, so it filled valleys but left every spike. The
user wants the outline itself smoother, with a window across the panel and a strength.

## Decision

- `average_window` (`off`, or an odd number of columns from 3 to 33) and `average_strength` (0 to 1) take the place of `spread_radius` and
  `spread_falloff`, which are gone.
- **A centered moving average with Hann weights**, mixed with the bar itself by the strength. The window is odd, so a bar is in the middle of its own.
  Even weights were not taken: they turn a lone peak into a flat block.
- **It comes before auto level.** An average lowers narrow peaks. Measured after it, the level makes up for that, so the panel stays as full.
- **At the edges the columns that are there share the weight**, so the outer bars don't sink.
- It is one matrix, worked out when the settings change, and one multiplication by it a frame into a fixed buffer. Off does nothing.

## Consequences

- Scenes and layers saved with the spread open without it, and the page says so. Programs from before refuse scenes that have the new settings.
- When it is changed while music plays, bars first get shorter or taller and auto level settles over its attack and release.
- Bars beside each other move more alike; no detail is added. A bar that holds no FFT bin can light from its neighbors, as with the spread.
- Not measured on the Pi.

## Evidence

- `tests/test_fft_scaling.py`, `RollingAverageTests`.
- The page check `fft-rolling-average`.
- One samba recording through the whole program with one of the user's layers, the second 7 of 14 s. Jagged is the mean step between neighbors over the
  mean height; tallest and mean are in panel heights.

  | Window, strength | Jagged | Tallest | Mean |
  | --- | --- | --- | --- |
  | off | 0.25 | 0.46 | 0.16 |
  | 3, 100 % | 0.16 | 0.51 | 0.21 |
  | 5, 100 % | 0.11 | 0.55 | 0.24 |
  | 9, 100 % | 0.06 | 0.62 | 0.31 |
  | 17, 100 % | 0.04 | 0.68 | 0.38 |
  | 33, 100 % | 0.03 | 0.71 | 0.43 |
  | 9, 50 % | 0.15 | 0.51 | 0.21 |
  | 17, 50 % | 0.14 | 0.52 | 0.22 |
