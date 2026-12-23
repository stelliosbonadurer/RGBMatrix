# Cellular automata: Brian's Brain and the cyclic automaton

Mapped and driven end to end by `journeys/ca-automata.mjs` (cellular-automata M6).
Choosing an automaton on the Cellular automata page shows only its fields and
palettes, the pattern editor paints its states in palette colors, and a paused run's
frame is edited with the run's own automaton and states.

## Sub-features

- `ca-automaton-fields`: the "Automaton" choice (life, brians-brain, cyclic) hides
  Life's rule fields for the others, shows "Cyclic colors", "Cyclic threshold", and
  "Cyclic neighborhood" only for cyclic, hides density and age mode for cyclic, and
  disables the library start for both new automata (and, since M7, the Wireworld
  `starter` start; Wireworld is in `ca-wireworld.md`).
- `ca-automaton-palettes`: Palette lists every automaton's names; the others are
  disabled and the draft moves to the automaton's first (custom is shared).
- `ca-automaton-editor`: Brian's Brain paints "Firing"/"Dying"; cyclic paints
  "State 1" … "State N−1"; the Custom palette shows the automaton's roles
  ("Custom firing color", "Custom stop 1 color", …).
- `ca-automaton-live`: a paused cyclic frame uses the snapshot's `automaton` and
  `states`; Play sends `set_frame`; a palette change is sent live only while the
  form's automaton is the run's.

## How to get to it (user POV)

- `/programs/cellular_automata`, options "Automaton", "Palette", "Age mode", the
  cyclic fields; the region "Pattern editor" (state buttons, the Colors section and
  its "Custom palette" details); the region "Live controls" while a run plays.

## Driving it with rgbm-browser

Preconditions: a fresh run (no saved file). Runtime routes are faked as in
`ca-editor`: `/api/v1/run`, the running status, `/api/v1/runtime`, and
`/api/v1/runtime/actions`, with `state.automaton` and `state.states` in the
snapshot.

- **Fields:** `select[name="automaton"]` → `brians-brain`; result: palette
  `electric`, disabled palette options are the other automata's, `start` has
  `library` and `starter` disabled, the cyclic fields sit inside a `[hidden]` ancestor.
- **Palettes:** each built-in, age mode off and on; result: `.ca-preview` swatches
  equal `previewStrip(colors, age, 'brians-brain')` or `cyclicColors(stops, N)`.
- **Draw and save:** state buttons "Firing"/"Dying", drag on `canvas.ca-board`;
  result: pixel colors match the palette; "Save pattern" writes an RLE with
  `rule = B2/S/C3` and states up to 2, tagged `brians-brain` (API read-back).
- **Cyclic refusal:** "Cyclic threshold" 5 with von Neumann; result: "At most 4
  with von Neumann neighbors." until Moore is chosen.
- **Faked run:** launch cyclic, "Pause", "State 5", paint, "Play from here";
  result: the `set_frame` rows carry digit `5` at that cell; then the form's
  automaton set to life and a palette chosen sends no `set_palette`.
- **Form on another automaton while paused:** the paused frame and Colors line keep
  the run's palette ("Ocean palette · 6 colors"); back on cyclic, Palette shows the
  run's `ocean` again.

## Gotchas

- Custom is every automaton's palette, so switching automaton keeps `custom`
  (with that automaton's Custom roles) rather than moving to the first built-in.
- The drawing carries over between automata; saving one with states the chosen
  automaton lacks is refused on the page.
- Not proved here: the real child under the supervisor, the panel's colors, and
  speed on the Pi.
