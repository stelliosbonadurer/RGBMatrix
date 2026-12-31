# 0015: Layers can share one set of colors, by taking a part of it

Status: Accepted 2026-12-30
Source: user request; step 3 of the [colors and themes plan](../plans/colors-and-themes/proposal.md)

## Context

Each layer picks its own theme, so several layers match only if the user finds themes that
do, and a rotation in one layer knows nothing of the others. The user wants layers that
match, with three parts, chosen by hand, and Main exactly the chosen theme.

## Decision

- The structure document gets one optional object beside `layers`: `colors`, with a theme, a
  scheme, and the same rotation settings a layer has. Left out, it is the defaults, so
  documents from before stay valid. Given, it must be complete
  ([ADR-0005](0005-whole-structure-updates.md)).
- A layer joins by its theme: `display_main`, `display_support`, or `display_accent`. No new
  layer setting, particles can take another part than their bars, and any other theme keeps
  a layer independent.
- **Main** is the theme itself. **Support** is each of its colors at half the lightness and
  slightly less chroma, so it stays darker than Main at every place; a fixed darkness was
  drawn first and hid Ocean's bars. **Accent** is one bright color.
- (Support was too dark on the panel, the user found: since 2026-12-30 it has two thirds of
  Main's lightness, and a dark Main gives it a little more.)
- (More schemes, a distance, and a second accent came with
  [ADR-0016](0016-color-map-steering.md); both parts now turn 50° in neighbors.) The scheme sets hues only: same family (none turned), neighbors (Support 45° one way,
  Accent 50° the other), or opposite (Accent 180°). Hues and lightness are OKLab's, so equal
  steps look about equal. A theme without a main hue, such as `rainbow`, gets a near white
  Accent. With an album theme the Accent takes the cover's own nearest hue, if it has one.
- One rotation for all. A layer that joins shows the current theme at once. A layer with a
  part ignores its own rotation, and a part can't be in a rotation or be the shared theme.

## Consequences

- Clients must send `colors` back. The page, scenes, the arrival alert, the frame rate
  sampler, and `tools/fft_layers.py` do; one that doesn't resets it to the defaults.
- Support and Accent are worked out when a plan is compiled. For themes that move (album,
  notes, `dynamic*`) they are worked out again at most every 0.05 s, on the render thread,
  with new tables each time: one set per part and brightness, shared by the layers.
- Shared `dynamic*` themes move at the default speed; there is no setting for it yet.
- Two close colors are still possible: `vu_meter` holds green, yellow, and red, so a
  neighbor's Accent lies near one of them. Opposite works better there.

## Evidence

- `tests/test_fft_shared_colors.py`: Main is the theme exactly, Support is darker and Accent
  apart from Main for every built-in theme that stands still, in each scheme; layers change together, and an edit
  keeps the place.
- Mac, nine bars layers, `prepare_frame` only: 0.08 to 0.09 ms at the median with or without
  parts. A shared `dynamic` theme adds 0.4 ms to a frame 20 times a second, about 0.07 ms a
  frame on average.
- Pi: the standard check passed with this version ([results](../benchmarks/pi-check-results.md)),
  without parts. Layers with parts are not measured there. How dark Support may go on the
  panel is open.
