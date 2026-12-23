# Cellular automata: Wireworld

Mapped and driven end to end by `journeys/ca-wireworld.mjs` (cellular-automata M7).
Choosing Wireworld on the Cellular automata page starts it from a starter circuit
or a saved pattern, offers its palettes, and the pattern editor lists the starter
circuits and paints heads, tails, and wire.

## Sub-features

- `ca-wireworld-start`: "Automaton" `wireworld` moves Start to `starter` (random and
  library are disabled) and shows "Starter" (clock, diode, or-gate); the other
  automata disable `starter`, and leaving Wireworld from it moves Start to random.
- `ca-wireworld-palettes`: classic, copper, circuit, and Custom (roles background,
  electron head, electron tail, wire); no age mode ("· 4 states" on the Colors line).
- `ca-wireworld-editor`: state buttons "Head", "Tail", "Wire" (Wire pressed first);
  the "Library pattern" menu lists `wireworld/clock`, `wireworld/diode`,
  `wireworld/or-gate` while the form is on Wireworld (Life's patterns otherwise).
- `ca-wireworld-live`: a paused Wireworld frame (`state.automaton` `wireworld`,
  `states` 4) is edited in the run's colors; Play sends `set_frame`.

## How to get to it (user POV)

- `/programs/cellular_automata`, options "Automaton", "Start", "Starter",
  "Palette"; the region "Pattern editor" (state buttons, library menu, Colors and
  its "Custom palette" details); the region "Live controls" while a run plays.

## Driving it with rgbm-browser

Preconditions: a fresh run (no saved file). Runtime routes are faked as in
`ca-automata`, with the fake board set to the launched starter from
`/static/ca_patterns.json`.

- **Fields:** `select[name="automaton"]` → `wireworld`; result: `start` is
  `starter` with `random` and `library` disabled, palette `classic`, the Starter
  select shows, density/seed/rule/age mode sit inside a `[hidden]` ancestor.
- **Palettes:** each built-in; result: `.ca-preview` swatches equal
  `previewStrip(colors, false, 'wireworld')` (head, tail, wire).
- **Starter in the editor:** "Library pattern" → `wireworld/diode`, "Load"; result:
  the first head, tail, and wire cells of the centered starter draw in palette colors.
- **Draw and save:** drag with Wire, then Head and Tail; "Save pattern" writes an RLE
  with `rule = WireWorld` and states up to 3, tagged `wireworld` (API read-back).
- **Faked run:** Start `starter`, Starter `or-gate`, launch, "Pause", draw a wire
  branch down from the output wire, "Play from here"; result: the `set_frame` rows
  carry digit `3` along the branch.

## Gotchas

- `ca_patterns.json` entries carry `automaton`; an entry without one is Life's.
- Not proved here: electrons actually flowing (the Python tests pin the starters'
  behavior), the real child under the supervisor, the panel's colors, and speed on
  the Pi.
