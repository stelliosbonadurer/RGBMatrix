# FFT scenes

A scene is the whole Evolvi Music page (output backend plus every layer and its settings)
saved by name in the controller's store. A user saves the current draft as a new
scene, loads a saved scene back into the page, and finds it in the FFT Library.
Loading only fills the page; nothing reaches the panel until the user launches.

## Sub-features

- `scene-save-new` saves the page draft as a new named scene, with optional description and category.
- `scene-load` replaces the page draft with a saved scene (asks first when there are unsent changes).
- `scene-save-to` overwrites the loaded scene with the current draft ("Save to <name>").
- `scene-edit` renames a scene or changes its description or category (`⋯` menu, "Edit name, description, and category").
- `scene-delete` deletes a scene after a confirmation (`⋯` menu, "Delete…").
- `scene-library` lists saved scenes on the FFT Library page, grouped by category.

## How to get to it (user POV)

- Evolvi Music page (`/programs/fft`), the Scenes panel: the scene picker, `Load`, `Save as new…`, `Save to <name>`, and the `More actions for this scene` menu.
- The FFT Library (`/fft-library`, or `Library` in the bar at the top), Scenes section.

## Driving it with rgbm-browser

Preconditions:

- A fresh run (no saved scenes). `bin/rgbm-local doctor` reports `HEALTHY`.
- The full journey: `bin/rgbm-browser journey journeys/fft-scenes.mjs --name fft-scenes`.

Locators below are scoped as `scenes = page.getByRole("region", { name: "Scenes" })` and
`layers = page.getByRole("region", { name: "Layers" })`.

- **Baseline.** Open the page. `page.goto(base + "/programs/fft")`. The picker
  button is named `Scene Default Built-in`, and `GET /api/v1/presets` has no scene of the test name.
- **Change the draft.** Open the layer and set Layer brightness to 40.
  `layers.getByRole("button", { name: "Open current-bars" }).click()`, then
  `layers.getByRole("textbox", { name: "Layer brightness (%)" }).fill("40")` and
  `.press("Tab")`. The field keeps `40`, and the bottom bar shows unsent changes.
- **Save as new.** `scenes.getByRole("button", { name: "Save as new…" }).click()`, fill
  `scenes.getByRole("textbox", { name: "Name" })` and `"Description"`, then
  `scenes.getByRole("button", { name: "Save", exact: true }).click()`. The status reads
  `Saved <name> on the Pi.`, the picker shows the new scene under `Uncategorized`,
  and `Save to <name>` appears.
- **Store read-back.** `ctx.api("/api/v1/presets")` lists the scene. Its
  `GET /api/v1/presets/<preset_id>` has `structure.layers[0].settings.brightness === 0.4`.
- **Second view.** In `ctx.freshPage()`, open `/programs/fft`, click
  `getByRole("button", { name: /^Scene / })`, open `locator("summary", { hasText: "Uncategorized" })`,
  check `getByRole("radio", { name: /<name>/ })`, and click `Load`. The status reads
  `Loaded <name>.` Opening the layer shows Layer brightness `40`.
- **Library.** `page.goto(base + "/fft-library")`. In region `Scenes`, the group
  `Saved scenes` has the category `Uncategorized · 1`
  (`locator(":scope > details > summary", { hasText: "Uncategorized" })`). Opening it
  shows the scene name.
- **Not yet driven:** `scene-save-to`, `scene-edit`, and `scene-delete`. For delete,
  the confirm text is `Delete scene <name>? This can't be undone.`, and
  `GET /api/v1/presets` must no longer list it afterwards.

## Gotchas

- The page shows Layer brightness in percent, and the store keeps a 0–1 fraction
  (`brightness: 0.4`). Assert each in its own unit.
- Saved scenes sit in collapsed `<details>` groups, in the picker and in the Library.
  `getByText("Uncategorized · 1")` never matches, because the label and count are
  separate spans. Match the `summary` instead. In the Library, use
  `:scope > details > summary`, because each scene card is also a `<details>`.
- `Name`, `Save`, and `Cancel` exist in more than one region at once (scene form and
  open layer). Always scope to the region.
- Leaving the FFT page with unsent edits raises the leave guard (a `beforeunload`
  dialog). The runner accepts it and logs it.
- The loaded-scene identity is kept in `localStorage`. A fresh browser context has
  none, which is what makes it a true second view.
- After a load, the bar shows unsent changes and the layer shows a `new` badge.
  That's expected: Load fills the page, and only Launch sends it.
