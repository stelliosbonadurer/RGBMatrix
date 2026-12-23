# Cellular automata: Langton's Ant

Mapped and driven end to end by `journeys/ca-langtons-ant.mjs` (cellular-automata
M8). Choosing Langton's Ant on the Cellular automata page asks for a turn rule
(`RL`, `LLRR`, …) and an ant count, offers its palettes, and the pattern editor's
Ant tool places, turns, and removes ants, which are saved with the pattern and sent
with an edited paused frame.

## Sub-features

- `ca-ant-fields`: "Automaton" `langtons-ant` shows "Ant rule" (default `RL`) and
  "Ant count"; density, rule, pattern, starter, and age mode are hidden; the seed
  shows only for more than one ant; "Ant count" hides for a saved start; library and
  starter starts are disabled; a bad rule shows "Use 2-16 letters L, R, N, or U…".
- `ca-ant-palettes`: mono, heat, aurora, and Custom (roles background, first color,
  last color, ant); "· N colors" on the Colors line, N the rule's length; the preview
  is colors 1..N-1 then the ant.
- `ca-ant-tool`: the "Ant" button (only for Langton's Ant); a tap places an ant facing
  up ("Ant placed, facing up."), each further tap turns it clockwise, and a tap on a
  left-facing ant removes it; at most 16. Ants draw as a triangle in the ant color
  pointing their way. Clear removes ants too.
- `ca-ant-save`: a saved ant pattern's RLE starts with `#ant x y N|E|S|W` lines, and
  its box covers its ants; loading it (here or in a fresh page) places them.
- `ca-ant-live`: a paused ant frame carries `frame.ants`; Play sends `set_frame` with
  `rows` and `ants`.

## How to get to it (user POV)

- `/programs/cellular_automata`, options "Automaton", "Ant rule", "Ant count",
  "Start", "Palette"; the region "Pattern editor" (Draw, Erase, Ant, state buttons
  "State 1"…, saved patterns, Colors); the region "Live controls" while a run plays.

## Driving it with rgbm-browser

Preconditions: a fresh run (no saved file). Runtime routes are faked as in
`ca-wireworld`; the fake board is a `ca_board.js` board with `ants`, and the fake
`set_frame` decodes `args.ants` with `decodeFrame`.

- **Fields:** `select[name="automaton"]` → `langtons-ant`; result: palette `mono`,
  start `random`, `[name="ant_rule"]` is `RL`; fill `[name="ant_count"]` with `2` and
  the seed shows.
- **Rule check:** fill `ant_rule` with `RX` (error shows), then `LLRR` (error gone,
  "Mono palette · 4 colors", three state buttons).
- **Ant tool:** "Ant", then `page.mouse.click` on a cell; result: the cell's center
  pixel is the ant color, and the half of the cell with the most ant pixels is
  opposite the heading (the triangle's base).
- **Save:** draw with "State 3" beside the ant, name, "Save pattern"; result: the
  API's RLE starts `#ant 0 0 E\nx = 7, y = 1, rule = LLRR`.
- **Faked run:** launch random with two ants, "Pause", tap an ant with the Ant tool
  and tap an empty cell, "Play from here"; result: `set_frame` `args.ants` lists the
  turned and the new ant.

## Gotchas

- State buttons for the ant are named "State 1"…, not by color name.
- A drawing with colors above the rule's length can't be loaded or saved until the
  turn rule is long enough (fill `ant_rule` first in a fresh page).
- Not proved here: ants moving (the Python tests pin the rule and the highway), the
  real child under the supervisor, the panel's colors, and speed on the Pi.
