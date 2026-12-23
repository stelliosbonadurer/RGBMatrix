# Cellular automata: all six automata in one pass

Mapped and driven end to end by `journeys/ca-all-six.mjs` (cellular-automata M10),
the local stand-in for M10's final Pi box. Each of the six automata is launched from
a freshly loaded page, recolored while playing, paused, stepped forward and back,
edited on its paused frame, and played on from the edit.

## Sub-features

- `ca-six-list`: the "Automaton" choice offers exactly life, brians-brain, cyclic,
  wireworld, langtons-ant, elementary.
- `ca-six-launch`: each automaton launches with its own built-in palette (Elementary
  from `one-cell`); a palette change while playing is sent as one `set_palette`.
- `ca-six-transport`: Pause loads the frame into the editor (multi-state automata
  show their paint states); Step forward and Step back move the counter one
  generation each.
- `ca-six-edit`: a tap on the paused frame changes exactly one cell (Elementary's
  newest row, wherever tapped), Step back disables for the unsent edit, and "Play
  from here" sends `set_frame` then `play`; Langton's ants ride along unchanged, no
  other automaton sends `ants`.

## How to get to it (user POV)

- `/programs/cellular_automata`: "Automaton", "Start", "Palette", the bottom launch
  button, the region "Live controls" ("Pause"/"Play", "Step forward one
  generation", "Step back one generation"), and the region "Pattern editor" ("Play
  from here").

## Driving it with rgbm-browser

Preconditions: a fresh run. Runtime routes are faked as in `ca-editor`
(`/api/v1/run`, the running status, `/api/v1/runtime`, `/api/v1/runtime/actions`),
with one fake run per automaton (run ids 101-106) whose snapshot carries the
automaton, its state count, and steps back; step actions move the generation by one.

- **Launch:** `select[name="automaton"]` → the automaton, `select[name="palette"]`
  → its first built-in, `#bottom-action`; result: "Generation N · playing" and the
  faked launch body names the automaton and palette.
- **Live palette:** choose the second built-in while playing; result: one
  `set_palette` with it.
- **Transport:** "Pause", then "Step forward one generation", then "Step back one
  generation"; result: "Generation N · paused", N+1, N.
- **Edit and play:** tap (40, 40) (Elementary: (40, 20), which paints (40, 63));
  result: "unsent edit", Step back disabled; "Play from here" sends `set_frame` with
  exactly that cell changed, then `play`.

## Gotchas

- Each automaton starts from a reloaded page and a reset fake, so one automaton's
  run never leaks into the next.
- This is a breadth pass: palettes, saved patterns, starters, ants, and the 1-D rules
  are proved in depth by `ca-palettes`, `ca-editor`, `ca-automata`, `ca-wireworld`,
  `ca-langtons-ant`, and `ca-elementary`.
- Not proved here: the real child under the supervisor, the panel, speed, or Wi-Fi
  latency. Those are the Pi boxes.
