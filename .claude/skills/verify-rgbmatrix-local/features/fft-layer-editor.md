# FFT layer editor

The Layers panel on the Evolvi Music page edits the draft layer stack (1 to 8
layers, each `current-bars`, `music-automata`, `clock`, or `album-art`): add, open and change settings, rename, hide, reorder,
remove, and discard. A layer can be saved by name and added to any page later. Every
change is a local draft counted as unsent changes until the user launches.

## Sub-features

- `layer-add` adds a layer of the chosen type (`+ Add layer`, up to `8 of 8`).
- `layer-edit` opens a layer and changes its settings (Range & weighting, Level, Appearance groups).
- `layer-rename` changes the layer's `Name` (unique, at most 64 characters).
- `layer-visibility` hides or shows a layer (`Show <name>` switch).
- `layer-reorder` moves a layer (`Move <name> up` / `down`, or the drag handle).
- `layer-remove` removes a layer after a confirmation.
- `layer-discard` throws away all unsent changes (bottom bar `Discard`).
- `layer-save` saves an open layer by name (`Save layer…`).
- `layer-add-saved` adds a saved layer to the page (`Add a saved layer…`).

## How to get to it (user POV)

- Evolvi Music page (`/programs/fft`), Layers panel, and the fixed bottom bar (unsent-change count, `Discard`).
- Saved layers are also listed in the Library, Layers section.

## Driving it with rgbm-browser

Preconditions:

- A fresh run (one layer `current-bars`, no saved layers). `doctor` reports `HEALTHY`.
- No journey file exists yet. Write `journeys/fft-layer-editor.mjs` the way
  `fft-scenes.mjs` is written, with `layers = page.getByRole("region", { name: "Layers" })`.

- **Add.** `layers.getByRole("button", { name: "+ Add layer" }).click()`. A second layer
  item appears, and the count reads `2 of 8`.
- **Open and edit.** `layers.getByRole("button", { name: "Open current-bars" }).click()`. The
  button becomes `Close layer`, and the fields show (`Layer brightness (%)`, `Gradient`,
  `Overflow`, `Bars`, `Peaks`, `Rise (s)`, `Fall (s)`, the `Theme <name> <category>`
  picker, …). Change one and press Tab. The bottom bar's unsent-change count rises.
- **Help.** Help longer than about one line is behind the circled i beside its label (`About <name>`), on all three
  Evolvi Music pages. `journeys/fft-tips.mjs` opens and closes some, and looks for long help that isn't folded.
  The circled i at the top right, beside the three pages' links (`All help on this page`) opens or closes all of it.
- **Noise floor.** `journeys/fft-noise-floor.mjs` (with `bin/rgbm-fft-standin`, in a simulated quiet room) presses `Calibrate noise floor`,
  reads the floors back, adds layers that start with the room's floor, undoes it, and sends something while it listens. Then a
  layer's floor follows its range, becomes its own when changed by hand, and a scene is loaded in a louder room.
- **Clock layer.** `journeys/fft-clock-layer.mjs` adds one (named `clock 2`), changes its
  settings, moves it under the bars, and reads the saved scene back.
- **Music automata layer.** `journeys/fft-music-automata.mjs` (with `bin/rgbm-fft-standin`) adds one, moves notes between
  factions, changes how many there are and their themes, sends it, and loads it again. Then it bases
  the layer on frequency ranges, with a wrong one and one of its own, lets it save up and burst
  with another drum jump, has the generations come with the beat, and turns gravity on.
- **Album art layer.** `journeys/fft-album-art-layer.mjs` does the same for `album-art`
  (named `art 2`; Placement shows only for a smaller size). Finding a song needs audio.
- **Album themes.** `journeys/fft-album-themes.mjs` opens the theme picker's Album Cover
  group, picks `album_skyline`, and reads the saved scene back.
- **Listen to.** `journeys/fft-listen-to.mjs` sets `Listen to` to Drums and the `Split strength` that shows with
  it, and reads the saved scene back.
- **Rolling average.** `journeys/fft-rolling-average.mjs` sets `Rolling average (columns)` and the strength
  that shows with it, and reads the saved scene back.
- **Weighting shapes.** `journeys/fft-weight-shapes.mjs` presses Default, Flat, Balanced, and the
  arrows over the weighting graph.
- **Note themes.** `journeys/fft-note-themes.mjs` does the same for the Notes group and
  `notes_chord`, which must not ask for Song recognition.
- **Theme rotation.** `journeys/fft-theme-rotation.mjs` turns Rotate themes on, picks, orders,
  and removes themes, checks that changing at a new song asks for Song recognition, and
  reads the saved scene back.
- **Mood Colors.** `journeys/fft-display-colors.mjs` gives two layers a part from the Display
  Colors group, changes a layer's theme in Quick Change and in the layer, checks the swatches on
  the cards, and loads and saves a scene whose colors are others. The Color Driver page sets those.
- **Analysis method.** `journeys/fft-analysis-method.mjs` checks the default, the update rate
  each method states, what Launch sends (the request is caught), and Restore defaults.
- **Analysis per layer.** `journeys/fft-layer-analysis.mjs` checks a bars layer's Analysis
  section: the default, which settings each method shows, and the saved scene.
- **Notes.** `journeys/fft-notes.mjs` adds a Notes layer: each way to show them has its own
  settings, the saved scene keeps them, and the Library draws it.
- **Song recognition.** `journeys/fft-song-recognition.mjs` checks the switch under
  Analyzer: off in a fresh run, a confirm when a layer or scene newly needs it, and kept
  across a reload. It needs a fresh run.
- **Particles.** `journeys/fft-particles.mjs` turns them on in `current-bars`, changes
  their settings, checks that a bad value is refused, and reads the saved scene back.
- **Hide.** `layers.getByRole("checkbox", { name: "Show current-bars" }).uncheck()`. The
  switch is off.
- **Reorder.** With two layers, `getByRole("button", { name: "Move <name> down" })`. The
  list order swaps. With one layer, both move buttons are disabled.
- **Remove.** `getByRole("button", { name: "Remove <name>" }).click()`. The confirm text is
  `Remove layer <name>?`. Accept it and the item is gone. Use
  `answerDialogs = "dismiss"` to prove that cancel keeps it.
- **Discard.** Bottom bar `getByRole("button", { name: "Discard" })`. The confirm text is
  `Discard <n> unsent change(s)?`. The page returns to its last loaded state.
- **Save layer.** In an open layer, `getByRole("button", { name: "Save layer…" })`, fill
  the form, and save. The status reads
  `Saved the layer <name> on the Pi. Add a saved layer… adds it to any page.`
  Read-back: `GET /api/v1/presets` lists an entry with `kind` for layers (not `preset`).
- **Add saved layer.** `layers.getByRole("button", { name: "Add a saved layer…" })` opens
  region `Add a saved layer`. With none saved, it reads
  `No saved layers yet. Save layer… in an open layer saves one.`

## Gotchas

- The open layer has its own `Name` textbox. Scope to the Layers region, or the
  scene form's `Name` will match too.
- Nothing here changes the stored state except `Save layer…`. Prove draft edits by
  their on-page result and the unsent count, not by the API.
- The fixed bottom bar overlaps the lower part of the Layers panel. Screenshot the
  region (return the Locator), not the full page.
- The layer `kind` value for saved layers is not yet confirmed in a run. Read it
  from the API response before asserting on it.
