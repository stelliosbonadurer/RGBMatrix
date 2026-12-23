# FFT custom themes

Custom themes are named color-stop themes that any layer's Theme setting can use.
A user starts one blank or as a copy of a stop-based theme, edits it, then saves all
theme edits at once or discards them. Saved themes are stored as the Music FFT
program's `themes` file.

## Sub-features

- `theme-new-blank` starts a blank theme.
- `theme-new-copy` copies a stop-based theme (built-in or custom) as a separate theme.
- `theme-save` saves every pending theme edit (`Save themes`).
- `theme-discard` drops pending theme edits (`Discard theme edits`).
- `theme-delete` deletes a custom theme after a confirmation; layers using it fall back to the default after saving.
- `theme-pick` makes a saved theme selectable in a layer's Theme picker.

## How to get to it (user POV)

- Music FFT page (`/programs/fft`), region `Custom themes`.
- A layer's Appearance group, `Theme <name> <category>` picker, to use a saved theme.
- The FFT Library, Themes section, to see built-in and custom themes.

## Driving it with rgbm-browser

Preconditions:

- A fresh run (`No custom themes yet.`, status `Saved`, both save buttons disabled).
- No journey file exists yet. Scope with `themes = page.getByRole("region", { name: "Custom themes" })`.

- **Start.** `themes.getByRole("button", { name: "+ New theme" }).click()`. Group
  `Start a new theme` appears, with `Blank theme`, group `Themes to copy` (built-in
  `Default Vice · 6`), and `Cancel`.
- **Blank.** `getByRole("button", { name: "Blank theme" }).click()`. A theme editor item
  appears, the status changes from `Saved` to `1 unsaved theme`, and `Save themes` and
  `Discard theme edits` become enabled.
- **Save.** `themes.getByRole("button", { name: "Save themes" }).click()`. The status returns
  to `Saved`. Read-back: `ctx.api("/api/v1/programs/fft/files/themes")` returns the
  document containing the new theme.
- **Second view.** A `freshPage()` on `/programs/fft` lists the theme in
  `Custom themes`, and the layer Theme picker offers it.
- **Discard.** Start another, then `Discard theme edits`. The pending theme disappears
  and the status reads `Saved`.

## Gotchas

- `autumn, dynamic, dynamic_lateral_gradient, forest, ocean, rainbow and warm` are
  drawn by code and can't be copied. Only stop-based themes appear under
  `Themes to copy`.
- Invalid fields show `Fix the marked fields to save.` and block saving. Assert that
  text when proving validation.
- The theme editor's form fields haven't been snapshotted yet. Take a `shot` of the
  open editor first and use the names it shows.
