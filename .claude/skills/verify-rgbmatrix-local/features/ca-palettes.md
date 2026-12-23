# Cellular automata: palettes, custom colors, age mode

Mapped and driven end to end by `journeys/ca-palettes.mjs` (cellular-automata M5).

**Entry point:** `/programs/cellular_automata`. The options "Palette" (for Life: white, green,
amber, ember, custom) and "Age mode" (switch); the "Colors" part of the region
"Pattern editor" (line "<Name> palette · age mode on|off", the `.ca-preview` strip,
details "Custom palette" with five color inputs labeled "Custom <role> color",
buttons "Save colors", "Revert colors", "Start from the chosen palette").

**What the journey proves**
- Every built-in palette, plain and age mode: the preview strip's colors (one
  swatch plain; five age steps and four trail steps in age mode) and a drawn board
  cell's pixel match `ca_palettes.js`.
- Custom colors: editing marks "custom colors not saved" and recolors the board;
  "Save colors" writes `palettes.life` into the program file `config`, read back
  through the API.
- With a faked run: changing Palette or Age mode sends `set_palette`
  (`{palette, age_mode}`, plus `colors` for custom) at once, and `#dirty-count`
  never shows an unsent change; saving new custom colors while the run shows custom
  resends them; a refused `set_palette` (400) puts the field back with "Could not
  change the colors"; a palette changed on another device (the snapshot's
  `state.palette`) is followed by the form.

**Not proved here:** the panel's actual colors (Pi only), and the launch argv
`--palette custom --age-mode` reaching the child.

**Faked:** `/api/v1/run`, the status while running, `/api/v1/runtime`, and
`/api/v1/runtime/actions` (the child can't start on the Mac). The real controller
stores the config file.

**Gotchas**
- The refused change logs a browser `console.error` for the 400; the journey adds
  it to `ctx.allowConsole` for that step only.
- Playwright's `fill` sets `<input type="color">` directly; the page listens for
  `input`.
