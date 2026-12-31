# FFT custom themes

Custom themes are named color-stop themes that any layer's Theme setting can use. They are
made on the Color Driver page (`/color-driver`) under **A theme**, one at a time, and stored as
the Music FFT program's `themes` file. Music FFT need not run.

## Sub-features

- `theme-generate` fills the colors that aren't locked, by scheme, top color, and shades; Undo, Redo.
- `theme-color` changes one color on the wheel, by code, or by slider; adds, removes, orders, and
  places colors (a number, or a dot dragged beside the bars); points out a gray blend and mends it.
- `theme-save` saves the open theme under its name; it keeps its ID when renamed.
- `theme-more` sets hard steps, the direction, overflow lists, category, and description.
- `theme-copy` copies a saved theme or a stop-based built-in.
- `theme-delete` deletes a saved theme after a confirmation.
- `theme-conflict` keeps another device's change to other themes, and asks when it was the same one.
- `theme-pick` makes a saved theme selectable in a layer's Theme picker.

## How to get to it (user POV)

- Music FFT, Custom themes section: a link for each theme, and `Make a theme ›`.
- FFT Library, Themes: `Make a theme ›`, and a link on each theme's card.
- Color Driver: `A theme`, or `Make a theme of the bars' colors` while the color map is on.
- `/color-driver#<name>` opens that theme, or a copy of a built-in. With nothing running the
  page opens on `A theme`.

## Driving it with rgbm-browser

- On a fresh run (the journey expects no saved themes):
  `bin/rgbm-browser journey journeys/fft-theme-maker.mjs --name fft-theme-maker`
- Making a theme from the display's colors is a step of the Color Driver's journey.
- Read-back: `ctx.api("/api/v1/programs/fft/files/themes")`.
- The bar with Generate stays at the bottom of the screen and can cover a control, so click a
  radio with `evaluate((input) => input.click())`, or scroll first.

## Not covered

- `theme-pick`, and how a theme looks on the panel.
- An unusable saved file: covered below the browser by `tests/test_program_files.py`.
