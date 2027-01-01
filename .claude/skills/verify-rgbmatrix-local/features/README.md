# RGBMatrix controller verification map

This directory is the maintained source for verifying what a user can do in the
RGBMatrix phone web UI on a local (Mac) instance. Read this index before driving the
app, then use the matching feature file as the recipe. Hardware behavior (the panel,
audio, frame rate) is out of scope here.

## Baseline preconditions

- A fresh run from `bin/rgbm-local launch`: empty state directory, nothing saved, no
  program running. Several journeys assume an empty store, so use a new run for
  each feature you prove (`stop`, then `launch`).
- `bin/rgbm-local doctor` ends with `HEALTHY` for that run.
- Run every command from the skill directory.
- Never drive an instance this skill did not start (for example the Pi at
  `raspberrypi.local:8080`).

## Driving conventions

- Write the steps as a journey file (see `../journeys/fft-scenes.mjs`) and run it
  with `bin/rgbm-browser journey <file> --name <name>`. A one-off journey for a
  specific change may live in a scratch directory. A journey for a mapped feature
  lives in `../journeys/<feature-id>.mjs`.
- Locate controls by role and accessible name, scoped to their region:
  `page.getByRole("region", { name: "Scene", exact: true }).getByRole("button", { name: "Revert" })`.
  Several controls share names across regions (`Name`, `Save`, `Cancel`).
- Collapsed groups are `<details>`. Open one by clicking its `summary`. Their open
  state is remembered per browser, so a fresh context starts collapsed.
- `confirm()` and the leave-page guard are accepted by default and logged in
  `journey.log`. Set `ctx.answerDialogs = "dismiss"` before a click to prove
  cancellation.
- Wait for the page's own `status` text, never a fixed sleep.
- Never press `Launch` or `Launch with these settings` (the child can't start on a
  Mac).

## Proof and skip reporting

- Each step's screenshot and accessibility snapshot are captured automatically.
  Return the region's Locator from a step so the shot is that element.
- A mutation is proven only with a second view: an API read-back (`ctx.api`) plus a
  fresh browser (`ctx.freshPage()`) or the Library.
- Cite the run id, the source HEAD/dirty hash, and the journey name.
- Report an entry point you didn't drive, with the reason. Never count a different
  path as covering it.

## Feature entry contract

Each feature file starts with an H1 title and one paragraph describing the
user-visible behavior. It then uses exactly four H2 sections in this order.

1. `Sub-features` lists short IDs with one line for each behavior.
2. `How to get to it (user POV)` lists every user entry point.
3. `Driving it with rgbm-browser` starts with `Preconditions:` and uses labeled
   bullets that pair each user action with an exact Playwright call (inside a
   journey) and the observable result.
4. `Gotchas` lists traps that can waste or invalidate a verification run.

## Features

| Feature | Journey | Status |
| --- | --- | --- |
| [Background Network Watcher](./network-watcher.md): ongoing device observation and explicit panel display | `journeys/network-watcher.mjs` | Driven end to end with fixture API replies (run `20261228-232901`, source `40bf860` plus uncommitted changes) |
| [Scenes](./fft-scenes.md): save, update, and revert a scene, its layers, and its mood, on two phones | `journeys/fft-scenes.mjs`, with `bin/rgbm-fft-standin` | Driven end to end with a stand-in FFT |
| [FFT layer editor](./fft-layer-editor.md): add, edit, reorder, hide, remove, discard; save and add saved layers | `journeys/fft-clock-layer.mjs` (add, edit, move, save scene) | Those steps driven for a `clock` layer (run `20261229-052844`); the rest not yet driven |
| Evolvi Music help tips: long help behind a circled i, on Layers, Colors, and Library; other programs keep theirs open ([layer editor](./fft-layer-editor.md)) | `journeys/fft-tips.mjs`, with `bin/rgbm-fft-standin` | Driven end to end with a stand-in FFT |
| [FFT custom themes](./fft-custom-themes.md): generate, color, save, rename, copy, delete a theme; two devices | `journeys/fft-theme-maker.mjs` | Driven end to end (run `20261230-223920` (15 steps), source `1d18c8b` plus uncommitted changes) |
| [Colors](./fft-color-driver.md): steer a running FFT's color map, match layers, save a color as a theme or all of them as a mood | `journeys/fft-color-driver.mjs` and `journeys/fft-color-music.mjs`, with `bin/rgbm-fft-standin` | Driven end to end with a stand-in FFT (run `20261230-223854-standin`, source `1d18c8b` plus uncommitted changes) |
| [Home page](./home.md): now playing, program list, shared matrix settings | none yet | Controls confirmed in a snapshot; not yet driven |
| [Library](./fft-library.md): search and folders; load a scene, add a layer, use a mood; rename, move, duplicate, delete, each with Undo | `journeys/fft-library.mjs`, with `bin/rgbm-fft-standin` | Driven end to end with a stand-in FFT |
| [Cellular automata editor](./ca-editor.md): draw, save, launch a saved pattern, pause, edit, play | `journeys/ca-editor.mjs` | Driven end to end with faked runtime routes (run `20261216-130445` (12 steps), source `b6642c8` + M4 working tree; rerun `20261216-131806` on `8640b8c` + M5 working tree) |
| [Cellular automata palettes](./ca-palettes.md): every palette plain and in age mode, custom colors saved, live palette and age-mode changes | `journeys/ca-palettes.mjs` | Driven end to end with faked runtime routes (run `20261216-131754` (17 steps), source `8640b8c` + M5 working tree) |
| [Cellular automata automata](./ca-automata.md): Brian's Brain and cyclic fields, palettes, multi-state drawing, paused multi-state frame | `journeys/ca-automata.mjs` | Driven end to end with faked runtime routes (run `20261216-182850` (15 steps), source `e906df9` + M6 working tree); `ca-editor` (12) and `ca-palettes` (18) rerun on the same tree (`20261216-182855`, `20261216-182901`) |
| [Cellular automata Wireworld](./ca-wireworld.md): Wireworld fields and starts, palettes, starter circuits in the editor, four-state drawing, paused Wireworld frame | `journeys/ca-wireworld.mjs` | Driven end to end with faked runtime routes (run `20261216-185028` (12 steps), source `c30956d` + M7 working tree after review fixes); `ca-automata` (15), `ca-editor` (12), and `ca-palettes` (18) rerun on the same tree (`20261216-185034`, `20261216-185111`, `20261216-185148`) |
| [Cellular automata Langton's Ant](./ca-langtons-ant.md): ant fields and turn-rule check, palettes, the Ant tool (place, turn, remove), saving and loading ants, paused ant frame | `journeys/ca-langtons-ant.mjs` | Driven end to end with faked runtime routes (run `20261216-191912` (12 steps), source `6904b12` + M8 working tree after review fixes); `ca-wireworld` (12), `ca-automata` (15), `ca-editor` (12), and `ca-palettes` (18) rerun on the same tree (`20261216-191917`, `20261216-191921`, `20261216-191926`, `20261216-191932`) |
| [Cellular automata elementary](./ca-elementary.md): 1-D rule fields and starts, palettes, newest-row painting, one-row patterns saved and loaded, paused waterfall frame | `journeys/ca-elementary.mjs` | Driven end to end with faked runtime routes (run `20261216-194132` (13 steps), source `7d395f1` + M9 working tree after review fixes); `ca-langtons-ant` (12), `ca-wireworld` (12), `ca-automata` (15), `ca-editor` (12), and `ca-palettes` (18) rerun on the same tree (`20261216-194137` … `20261216-194156`) |
| [Cellular automata, all six](./ca-all-six.md): each automaton launched, recolored live, paused, stepped forward and back, edited, and played on, in one pass | `journeys/ca-all-six.mjs` | Driven end to end with faked runtime routes (run `20261218-005633` (19 steps), source `d1ab35f` + M10 working tree after review fixes); `ca-editor` (12), `ca-palettes` (18), `ca-automata` (15), `ca-wireworld` (12), `ca-langtons-ant` (12), and `ca-elementary` (13) rerun on the same tree (`20261218-004754` … `20261218-004822`) |
| [Cellular automata explanations](./ca-about.md): "How it works" per automaton and "More" per setting, following the picker | `journeys/ca-about.mjs` | Driven end to end (run `20261218-070628` (10 steps), source `326a149` + follow-up working tree); `ca-all-six` (19) rerun on the same tree |

When a journey for a "not yet driven" feature first runs, fix whatever in its file
turned out wrong, then update this table.
