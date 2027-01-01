# 0019: Moods save the colors and their movement without the layers

Status: Accepted 2026-12-31; on the Pi since then, but tested and measured on the Mac only
Source: user request; "Saved looks" in the [colors plan](../history.md#evolvi-music-sound-and-colors-2026-12-27-to-12-31)

## Context

The user likes how the music moves the colors and wants to keep such starting conditions. A theme is one fixed set of
colors for one layer. A scene keeps everything, but loading one replaces the layers. The preset file can't
get a new kind of record: an older version refuses the whole file then, and it has room for 32 records together.

## Decision

- A **mood** is a name and the complete `colors` of a structure document: Color 1's source, the scheme, the top,
  the handles, the theme rotation, and what the music does. So whatever is added to `colors` later is in new moods too.
- The shift of the music, Freeze, the layers, and their Gradient switches aren't in it.
- Saving takes the dots on the wheel, also when they are picked and not sent yet.
- Loading makes the mood's colors the start colors. On the wheel they go there with the time and way
  that are set: one steering command, then the whole structure, which lets a move to its own colors run on.
- Moods have a small file of their own (`matrix_controller/moods.py`), read and saved as a whole list at a revision.
  The controller only bounds them; the page fits older ones to the running version, as it does for scenes, and the FFT
  checks the values.

## Consequences

- An older version doesn't know the file and leaves it alone.
- Loading needs a running Evolvi Music, and shows only on layers that have one of the display's colors.
- Two pages that save at once: the second is refused and shows the new list.
- A mood from a custom theme that was deleted, or that the run hasn't loaded, falls back to the default theme, and the page says so.

## Evidence

- `tests/test_moods.py`: the store, the bounds, files it can't use, and the route. `tests/js/fft_moods.test.mjs`: the page's logic.
- The page check `fft-moods`: saving, going there in the set time, going back after steering, themes, update, rename,
  delete, a change elsewhere, and a small phone.
