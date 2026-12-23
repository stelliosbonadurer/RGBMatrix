# Cellular automata: the 1-D elementary rules

Mapped and driven end to end by `journeys/ca-elementary.mjs` (cellular-automata
M9). Choosing `elementary` on the Cellular automata page asks for a rule number
(0-255, default 30) and a start (one cell or a random first row), offers its
palettes, and the pattern editor paints only the newest (bottom) row of the
scrolling waterfall, before launch and on a paused frame.

## Sub-features

- `ca-elementary-fields`: "Automaton" `elementary` shows "Elementary rule" (`30`),
  density, and seed for a random start; "Start" `one-cell` hides density and seed;
  library and starter starts are disabled, and `one-cell` is disabled for every
  other automaton (leaving Elementary moves it back to random); a number over 255
  shows the page's "Elementary rule must be at most 255.".
- `ca-elementary-palettes`: snow, phosphor, rose, and Custom (roles background and
  alive); "· 2 states" on the Colors line; no age mode.
- `ca-elementary-row`: the editor's mode line says only the newest row can be
  edited; a tap or drag anywhere paints that column's newest cell; the newest row
  is outlined; a top-bottom mirror is ignored (left-right applies); Clear empties
  only the newest row; the library list is hidden.
- `ca-elementary-save`: a saved pattern is one row (`x = N, y = 1, rule = W<n>`);
  loading it (here or in a fresh page) puts it centered on the newest row; a
  two-row RLE paste is refused ("A 1-D pattern is one row; …").
- `ca-elementary-live`: a paused frame shows the waterfall (generation 0 scrolled up
  by the generation count); Play sends `set_frame` with every row, the older ones
  unchanged, and no `ants`.

## How to get to it (user POV)

- `/programs/cellular_automata`, options "Automaton", "Start", "Elementary rule",
  "Palette"; the region "Pattern editor" (Draw, Erase, Mirror, Clear, saved
  patterns, Colors); the region "Live controls" while a run plays.

## Driving it with rgbm-browser

Preconditions: a fresh run (no saved file). Runtime routes are faked as in
`ca-wireworld`; the fake board is a Rule 90 waterfall built in the journey (20
generations from one cell), and the fake `set_frame` decodes `args.rows`.

- **Fields:** `select[name="automaton"]` → `elementary`; result: palette `snow`,
  start `random`, `[name="elementary_rule"]` is `30`.
- **Row painting:** Mirror `both`, drag from (10, 20) to (14, 20); result: x 10-14
  and 49-53 lit on row 63, nothing on rows 0 or 20.
- **Save:** name, "Save pattern"; result: the API's RLE starts
  `x = 44, y = 1, rule = W90`.
- **Faked run:** one cell, rule 90, palette rose, launch, "Pause"; result: the apex
  at (32, 43) and row 63's cells at x 12, 20, 44, 52 in rose. "Clear", tap (5, 30),
  "Play from here"; result: `set_frame` rows equal the waterfall above row 63 and
  row 63 is only x 5.

## Gotchas

- While a run plays the board area is hidden, so a hidden library row can't be
  found by role; read the select's parent `hidden` through a CSS locator.
- Rule 90 row n has 2^popcount(n) cells: for n = 20 at offsets ±12 and ±20.
- Not proved here: the waterfall scrolling on the panel (the Python tests pin rules
  30, 90, 110 and all 256 against a reference), the real child under the
  supervisor, the panel's colors, and speed on the Pi.
