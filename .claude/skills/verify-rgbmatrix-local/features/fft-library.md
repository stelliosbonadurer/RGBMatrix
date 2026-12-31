# FFT Library

The FFT Library page (`/fft-library`) lists everything saved for Evolvi Music, grouped by
category: scenes, saved layers, and themes (built-in and custom). Changes made here
reach the store at once, and built-ins are read-only.

## Sub-features

- `library-summary` shows counts: `<n> of 32 saved (<s> scenes, <l> layers) · <t> custom themes`.
- `library-scenes` lists the built-in Default and saved scenes by category.
- `library-layers` lists saved layers by category.
- `library-themes` lists built-in and custom themes by category.
- `library-refresh` reloads the lists (`Refresh`).
- `library-category` moves an entry to another category (`Save category`).
- `library-delete` deletes an entry after a confirmation.

## How to get to it (user POV)

- `Library` in the bar at the top of every Evolvi Music page, or open `/fft-library`.
- `Layers` in the same bar returns to the FFT page.

## Driving it with rgbm-browser

Preconditions:

- A run with at least one saved scene. The easiest way is to run
  `journeys/fft-scenes.mjs` first on the same run. `doctor` reports `HEALTHY`.

- **Empty state** (fresh run). The summary reads
  `0 of 32 saved (0 scenes, 0 layers) · 0 custom themes`. Scenes shows only
  `Default`, plus `No saved scenes yet. Save the page as a scene on Evolvi Music.`
  Layers reads `No saved layers yet. Use Save layer… in a layer on Evolvi Music.`
- **Listing** (driven by fft-scenes). In region `Scenes`, group `Saved scenes`, open
  `locator(":scope > details > summary", { hasText: "Uncategorized" })`. Its text is
  `Uncategorized · 1` and the scene name is visible.
- **Refresh.** After saving something in another tab or through `freshPage()`,
  `getByRole("button", { name: "Refresh" })`. The new entry appears and the counts update.
- **Not yet driven:** `library-category` and `library-delete`. Snapshot an open scene
  card first to get its control names. Prove a delete with `GET /api/v1/presets` and
  the summary count.

## Gotchas

- Category groups and each entry card are both `<details>`. Use
  `:scope > details > summary` for the category level.
- `/api/v1/fft-library` is the page's data source and needs a paired session. Access
  is open locally (`require_pairing: false`), so it answers.
