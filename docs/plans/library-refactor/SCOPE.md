# Library refactor

Status: active
Started: 2027-01-01

## Objective

Everything saved in Evolvi Music works by one rule, and one page finds and organizes it. Today themes follow their
saved version, moods and layers are copied, and the Library doesn't show moods.

The design, with the decisions: [design.md](design.md). Try it: [mockup.html](mockup.html) (sample data).

## Definition of done

1. Every page, help text, and doc uses scene, layer, mood, and theme for one thing each. The four colors are Color 1 to Color 4.
2. A scene follows its saved layers and its saved mood. Editing one on the Layers or Colors page changes only the panel, and the page says "Edited".
3. "Update" on an edited layer or mood lists the scenes that will change, then changes the saved one and those scenes. Scenes with a version of their own don't change.
4. "Save as new" and "Revert" work the same way for a layer, a mood, and a scene.
5. Two phones, and the Layers and Colors pages, show the same state for the running scene, also after a reload.
6. Calibrating the noise floor marks nothing as edited, and a scene loaded in a calibrated room gets floors for that room.
7. The Library has Scenes, Layers, Moods, and Themes, each with folders and search, and says where an item is used.
8. Deleting a saved layer or mood leaves every scene looking the same.
9. The names `preset` and, for a mood, `colors` are gone from the store, the routes, and the page code. The runtime's structure document keeps `colors`.
10. Evolvi Studio and the web demo work with the new store.

## In scope

The four words, one store with its routes, links between scenes and what they use, the "From the room" noise floor,
the scene box and the three buttons on the Layers and Colors pages, the Library page, and removing what these replace.

## Out of scope

- Moving over anything saved now: the user starts from new (D-005).
- New layer types, themes, or color features, and a new layout for the Layers and Colors pages.
- Making layer edits reach the panel without Send update.
- Sharing, exporting, or importing saved items.
- Sending descriptions once ([roadmap](../../roadmap.md)).

## Protected behavior and baseline

Baseline: `bf52400`, on the Pi since 2027-01-01.

- The FFT program takes whole structure documents and knows nothing of links ([ADR-0005](../../decisions/0005-whole-structure-updates.md)).
- The colors steered on the wheel, the music's shift, and mood switching work as they do now.
- A store file that can't be read is never rewritten.
- Going back to the baseline finds its own files as they were, until the purge (M6).

## Milestones

| # | Milestone | Done when | Status |
| --- | --- | --- | --- |
| M1 | **Words.** Color 1 to 4, a glossary in the docs, "Library" as the page's title | No page calls one color a mood | Done, on the Pi |
| M2 | **Noise floor from the room.** A choice in each layer: from the room, or its own | Loading a scene in another room gives that room's floors | Done, on the Pi |
| M3 | **The store.** Scenes, layers, moods, and folders in one file; links; "used in"; delete | The store's tests pass; no page uses it yet | On the Pi |
| M4 | **Layers and Colors pages.** The scene box, the states, and the three buttons | Done 2 to 6, in the page checks | Built, not on the Pi |
| M5 | **The Library page**, as in the mock-up | Done 7 and 8 | Built, not on the Pi |
| M6 | **Clear out.** The old stores, routes, and code go; Studio, web demo, and docs follow; then the Pi's old files | Done 9 and 10; the user approved the list of files | Built, not on the Pi; the Pi's old files are still there |

M1 to M3 can each go to the Pi by themselves. M4 to M6 go together, because the pages must not have two kinds of saved scenes.

## Deferred items

None yet.

## Scope change log

| Date | Change | Approved in |
| --- | --- | --- |
| 2027-01-01 | First version | The user's approval of the plan |
| 2027-01-01 | New parts get their lasting names, and old ones make way (D-014) | The user's request |
