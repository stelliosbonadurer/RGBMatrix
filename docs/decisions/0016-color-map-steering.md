# 0016: Colors can come from a color map with schemes, steered with a small message

Status: Accepted 2026-12-30 (an exception to [ADR-0005](0005-whole-structure-updates.md))
Source: user request; step 4 of the [colors and themes plan](../history.md#evolvi-music-sound-and-colors-2026-12-27-to-12-31)

## Context

The user wants to choose a color on a map and "transition to point", with buttons such as
warmer and cooler, on a page of its own, and later the music to do the same. The shared
colors ([ADR-0015](0015-shared-colors.md)) come from fixed themes. ADR-0005 allows only whole
structure documents, which compile a new plan and change the revision for every one.

## Decision

- The Color Driver page is the only place that sets the shared colors (the user's wish, 2026-12-31):
  Color 1 from the wheel or from a theme, with the theme's rotation. Evolvi Music's page had fields
  for them too; it now only carries them along with what it sends and saves. So they can't be
  set while Evolvi Music is stopped, only loaded with a scene.
- The shared colors get a `source`: a theme, or the **map**. What is chosen on the map is one
  **look**: the bars' bottom color as a `point` (hue, strength, light), how their `top` color
  follows from it, and the scheme that places the other parts.
- **Schemes work as on paletton.com** (the user's choice): one hue, adjacent, opposite, triad,
  tetrad, or free, with a **distance** in degrees; a negative one mirrors the scheme. Adjacent
  and triad can add the opposite. The top color has the same kinds of rule: same, adjacent,
  triad, opposite, or free. Only a free top has a point of its own. It can also be white
  (the user's wish after seeing the panel), as far as `top_white` says: all the way at first.
- Four-color schemes need a fourth part (`display_color_4`). A scheme with fewer colors repeats its
  last. Themes use the schemes too, not only the map.
- **Every color is Color 1 turned**: both ends of its bars, at the same strength and light, so
  its dot on the wheel is what the panel shows. Before 2026-12-30 the parts were darkened, softened,
  or whitened by rules of their own, and the bars' bottom always had 60 % of the lightness.
- That dimming is now a setting, `bottom_dim`, off at first (the user: such things should be few,
  and seen). Colors saved without it get 0, an exception to complete documents, as for `blend`.
- `blend` has three places up the bars (the user's wish), for all colors that are **linked**, as they are at first: up to the first only the bottom's
  color, from the last only the top's, and halfway between them at the second, the crossover. Colors
  saved without it get an even blend. A middle with a color of its own was built first and taken out
  before anyone used it: themes do that.
- A color can be unlinked (the user's wish, 2026-12-31): then it has three places of its own in
  `own_blends`, where a linked one has null, so no second value says whether it is linked. Its Gradient, which
  stays a setting of the layers with that color, is then set apart from the linked ones' too.
- A preview gives each color as a theme's stops, so the page can save one as a theme as it is.
- The document holds the look at the **start**. Where the colors are now belongs to the run,
  like a layer's bars. An edit keeps what was steered unless it changes that in the document;
  new points bring their scheme along, while a new scheme leaves the points (until 2026-12-31 they counted
  apart, so a scene or mood could get the scheme that was steered before it). With Color 1 from a theme
  the document's scheme is the one that shows, so it is also the one on the way back to the wheel. A relaunch from Evolvi Music's page with
  changes is an edit too: the page takes the steered look into the new start, unless other colors were
  chosen there. Any other restart goes back to the start, and saving a scene
  on the Color Driver page stores the look the map is going to (the user's choice).
- **One steering message**: `POST /api/v1/runtime/colors` with `go` (a whole look, a time, and
  a way), `nudge`, `home`, or `preview`, which moves nothing. It changes no document, compiles
  nothing, and leaves the revision alone. A look is sent whole, as in ADR-0005, but only what
  differs moves. The nudges are worked out in the FFT, so another page or the music can use
  the same ones.
  Since 2026-12-31 the page has no buttons for the nudges (the user's wish): it has Shuffle, and Random (`shuffle`,
  [ADR-0020](0020-big-moments-to-new-colors.md)) and Reset, which is `home`. The command stays.
- A command is checked on the listener thread and applied on the render thread between
  frames, so one can't be lost while a plan is swapped.
- The map's state is one value: five moves (bottom, top, the turns, the bottom's dimming, the four blends), each from where,
  to where, since when, how. Every color follows from it and the time, so at rest it costs one
  comparison a frame, a report needs no frame, and the page animates the wheel itself between
  two reports a second apart.
- A move goes around the wheel, through dark, or cuts. Straight across isn't offered,
  because opposite colors meet in gray. The colors between bottom and top go round the wheel
  too, never more than 270°.
- The page is a ring of hues with a dot for each color, round a disc of shades. Dragging a dot
  sets the scheme's distance, or turns the whole wheel if the scheme fixes that dot. A pick is
  a draft until Transition is pressed; with **Live** on it goes every 0.1 s while the finger
  moves.
- The strongest color at each hue is the panel's own, except that blue is a little lighter
  than pure blue, which looks dark. Hues are OKLab's, so an opposite here isn't the painter's
  opposite that Paletton uses: blue's is orange-yellow in both, but red's is cyan, not green.

## Consequences

- The page needs the same math for the wheel, so `programs/color_map.js` repeats part of
  `themes/color_map.py` and `themes/harmony.py`. One set of test vectors holds both.
- Moving colors are worked out at most every 0.05 s on the render thread, with new tables.
- A preview works the parts' colors out on the listener thread, about 1 ms on the Mac.
- With a theme, Evolvi Music's own page has all the settings. With the map it shows only that
  the map is on and a link here, so nothing can be set in two places at once.
  Saving a scene there stores the start.
- Not built: music moving the colors, free roam, limits on the colors allowed, and Paletton's
  shades for each part.

## Evidence

- `tests/test_fft_color_map.py`: the moves, 600 random looks after each other, layers through
  the real plan, edits, the real coordinator with a render loop beside it, and bad commands.
- `tests/js/color_map.test.mjs`: the page's math against the same vectors, and every handle
  dragged in every scheme.
- The page check `fft-color-driver` runs the page against the real steering code.
- Mac, nine layers with parts, `prepare_frame` only: 0.09 ms at the median, at rest or
  moving. Moving adds about 0.1 ms a frame on average (0.16 with two points), and about 1 ms to the slowest 1 %.
- Not run on the Pi or seen on the panel.
