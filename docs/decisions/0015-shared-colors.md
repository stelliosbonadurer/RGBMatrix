# 0015: Layers can share one set of colors, by taking a part of it

Status: Accepted 2026-12-30
Source: user request; step 3 of the [colors and themes plan](../history.md#evolvi-music-sound-and-colors-2026-12-27-to-12-31)

## Context

Each layer picks its own theme, so several layers match only if the user finds themes that
do, and a rotation in one layer knows nothing of the others. The user wants layers that
match, with parts chosen by hand, and the first exactly the chosen theme.

## Decision

- The structure document gets one optional object beside `layers`: `colors`, with a theme, a
  scheme, and the same rotation settings a layer has. Left out, it is the defaults, so
  documents from before stay valid. Given, it must be complete
  ([ADR-0005](0005-whole-structure-updates.md)).
- A layer joins by its theme, one of the parts: `display_color_1` and so on. No new
  layer setting, particles can take another part than their bars, and any other theme keeps
  a layer independent.
- Since 2026-12-30 (the user, who saw olive for Support): the parts are **Color 1 to Color 4**.
  Color 1 is the theme itself. Colors 2 to 4 are its colors turned round the wheel by the scheme's
  angles, each at the same strength and light, measured as places on the color map's disc
  ([ADR-0016](0016-color-map-steering.md)). Nothing else changes them.
- That replaced Main, **Support** (each color at two thirds of the lightness, so that it sat behind
  Main), and **Accent** (one bright color, near white for themes with every hue, and a cover's own
  nearest hue for album themes). These rules couldn't be seen or set, and a yellow Support at that
  lightness is olive. To set a layer back there is its Brightness.
- The themes are `display_color_1` to `display_color_4`, shown as Color 1 to Color 4 (the user's wish),
  and all of them as the **Mood Colors**. On 2026-12-31 the pages called them Mood 1 to Mood 4; since 2027-01-01 a mood is
  only the whole saved set ([ADR-0019](0019-moods.md)). The stored IDs stay, so that saved scenes and older versions keep working.
  Their first names, `display_main`, `display_support`, `display_accent`, and `display_accent2`, aren't
  known any more: no saved scene or layer had one. One that does gets the default theme, with a note.
- One rotation for all. A layer that joins shows the current theme at once. A layer with a
  part ignores its own rotation, and a part can't be in a rotation or be the shared theme.

## Consequences

- Clients must send `colors` back. The page, scenes, the arrival alert, the frame rate
  sampler, and `tools/fft_layers.py` do; one that doesn't resets it to the defaults.
- Colors 2 to 4 are worked out when a plan is compiled. For themes that move (album,
  notes, `dynamic*`) they are worked out again at most every 0.05 s, on the render thread,
  with new tables each time: one set per part and brightness, shared by the layers.
- Shared `dynamic*` themes move at the default speed; there is no setting for it yet.
- Two layers can look alike where a theme holds many hues: `vu_meter` turned is still green,
  yellow, and red in part. A theme's dark places stay dark, and dark yellow looks olive.

## Evidence

- `tests/test_fft_shared_colors.py`: Color 1 is the theme exactly, and the others are it turned
  and nothing else, for every built-in theme that stands still, in each scheme; layers change together, and an edit
  keeps the place.
- Mac, nine bars layers, `prepare_frame` only: 0.08 to 0.09 ms at the median with or without
  parts. A shared `dynamic` theme adds 0.4 ms to a frame 20 times a second, about 0.07 ms a
  frame on average.
- Pi: the standard check passed with this version ([results](../benchmarks/pi-check-results.md)),
  without parts. Layers with parts are not measured there.
