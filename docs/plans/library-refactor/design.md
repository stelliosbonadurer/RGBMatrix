# Design: one rule for everything saved

Approved 2027-01-01. [mockup.html](mockup.html) is this design with sample data: open it on a phone or a computer and tap anything.

## The words

| Word | What it is | In the code now | After |
| --- | --- | --- | --- |
| **Theme** | A named set of colors: built-in, custom, from an album cover, or from the notes | `theme` | The same |
| **Layer** | One layer's type and all its settings. It names its theme | `layer_type` and `settings`; a saved one is a preset of kind `layer` | `layer` |
| **Mood** | Colors 1 to 4, their scheme, and how they move, with the music or by themselves | `colors`, for the running one and in a saved mood | `mood` in the store and pages; `colors` stays in the structure document |
| **Color 1 to 4** | The four colors of a mood, which a layer picks as its theme. Together: the Mood Colors | `display_color_1` to `display_color_4`, shown as Mood 1 to 4 | The same IDs, shown as Color 1 to 4 |
| **Scene** | An ordered set of layers, which of them are hidden, one mood, and the output mode | a preset of kind `preset` | `scene` |
| **Library** | Everything saved | two stores and the custom themes | one store and the custom themes |

Not in any of them: the Analyzer's settings (source, window, step), the room's noise, Song recognition, and Freeze. They belong to the display and the room.
A layer with an analysis of its own keeps that.

## The rule

**Editing changes only what's on the panel. Update changes the saved item everywhere it's followed.**

A scene holds links. Each of its layers, and its mood, is in one of three states:

| State | The page shows | It |
| --- | --- | --- |
| Linked | the saved one's name | follows the saved one |
| Edited | the name and "Edited" | has a version of its own, and remembers which one it came from |
| Only in this scene | "Only in this scene" | was made here |

What the buttons do:

| Button | On an edited layer or mood | On an edited scene |
| --- | --- | --- |
| **Update** *name* | Asks first, with the scenes that follow it. Then the saved one takes these values, and this scene follows it again | The saved scene takes what's here. Edited parts become that scene's own; the saved layers and moods don't change |
| **Save as new** | Makes a second one, which this scene then follows | Makes a second scene |
| **Revert** | Goes back to the saved one and follows it again | Goes back to the saved scene |

Details:

- **A whole item is edited or not.** Following some settings and not others is hard to keep track of.
- **Edited means different.** Setting a value back by hand makes the layer Linked again.
- **Name, order, and hiding belong to the scene**, so changing them doesn't edit the layer. They do edit the scene.
- **The music never edits a mood**, nor do wandering and jumping colors. Moving the dots, Shuffle, Random, and a new scheme do.
- **The same saved layer can be in a scene twice.** After an Update, both change, here at once.
- **Themes are always linked**, as now. They are edited in the Theme creator, where Save changes them everywhere.
- **Saving isn't sending.** On the Layers page, Save and Update keep what the page shows and send nothing, and Revert waits for Send update. On the Colors
  page everything acts at once, as before. All three have an Undo for ten seconds.
- **Update on a scene asks nothing**, as it changes only that scene. On a layer or mood it always asks, also when no other scene follows it.
- **When a big moment stays**, the dots are elsewhere than someone put them. The mood still isn't edited, but Save as new is there and keeps them where they are.
- **Edited isn't unsent.** Unsent changes are only on the phone, until Send update. Edited ones are on the panel, but not in the saved item.

## Deleting

- **A layer or mood:** scenes that followed it get a version of their own, so they look the same. The question names them.
- **A scene:** its saved layers and mood stay. The scene that is on the panel can't be deleted.
- **A theme:** what used it gets the default theme, as now. The question names what uses it.

## The noise floor

- A layer's floor has a choice: **From the room** (the default) or **My own**. Dragging the curve or typing a number makes it My own.
- From the room: the page works the floor out from the room that was saved for the audio source ([ADR-0030](../../decisions/0030-one-noise-floor-calibration.md)),
  when a scene or a layer is loaded and when its range or window changes. Without a saved room the floor stays as it came: -65 dB for a new layer.
- Where a running layer hears the same, its floor is used instead, as that one was measured. So loading the scene that runs changes nothing.
- "Calibrate noise floor" measures each running layer, as now, and saves the room. The floors it sets aren't an edit.
- A saved layer keeps the choice, and the numbers only for My own.
- The FFT program gets plain numbers, as now, and one more setting that only says which choice it was. That makes 54 of a bars layer's 64 settings.
- Checked on the Pi: the floor made from the room stays within the 5 dB margin of the measured one ([ADR-0031](../../decisions/0031-noise-floor-from-the-room.md)), so
  the measured floors aren't stored.

## How it is stored

- **One file** with one revision holds scenes, layers, and moods, so that deleting a layer and giving its scenes their own version is one write. The
  old files are left alone; they go from the Pi when the user has approved the list. Themes stay in their own file, which the FFT program reads.
- **The new code gets the plain, lasting names** (D-014): `library.json`, the module `library`, the route `/api/v1/library`, and the page `/library`. Where an old file, route, or
  test already has the best name, the old one gets "old" in its name until M6 deletes it. Nothing new is named around something that is going away.
- **Items have an ID that never changes**, so renaming breaks nothing. Each has a name and one folder or none; a folder is there as long as something is in it. Scenes may have a description.
- **A scene's layer** is `{name, visible, from, own}`. `from` is the saved layer's ID or null. `own` is the type and settings, or null when it follows. The mood is `{from, own}`.
- **A mood** is its `colors` and `moods`, the IDs of up to 8 moods its big moments go to. Deleting one of those takes it off the list.
- **The running scene is stored on the Pi too:** which scene it came from, and which saved item each layer and the mood came from. So every phone, and both pages, show the same state. It is kept in memory for one run, as the FFT ends with the service. The pages
  work out "Edited" by comparing with what runs. A layer that was put there by another tool has no link, and shows as "Only in this scene".
- **The pages put a scene together** and send one whole structure document, as now. The FFT program and its checks don't learn about links.
- **Writing** is one item at a time, at the library's revision that was read, so that an Update has named every scene it changes; if another phone was faster, the page reloads and says so.
- **Limits** to start with: 64 each of scenes, layers, and moods, in place of 32 scenes and layers together. A layer is about 1.4 KB and a linked scene far less.
  On the Mac a full library of linked scenes (182 KB) is read in 6 ms and changed in 51 ms. The Pi's times are still to be measured.

## The pages

- **Library:** a search field, four tabs (Scenes, Layers, Moods, Themes), and the folders of each. A closed card shows a small picture, the name, and one line; an open one says what it
  holds or where it is used. One main button each: Load, Add to this scene, or Use now. Rename, Folder, Duplicate, and Delete are below it (D-015). Themes lead to the Theme creator.
- **The picture of a scene** is drawn on the phone from its settings, with made-up sound. It isn't a photo of the panel.
- **Layers:** the scene box at the top gets the state and the three buttons, and "Load another" opens the Library. Each layer card shows its state; an open one has the three buttons.
- **Colors:** the mood's name and state are over the wheel, with the three buttons under its settings. The Moods box stays for a quick change.

## Decisions

By the user, 2027-01-01:

- **D-001** The four words as above.
- **D-002** Mood 1 to 4 become Color 1 to 4. This takes back the rename of 2026-12-31.
- **D-003** Scenes follow their saved layers and mood, by the one rule.
- **D-004** The noise floor belongs to the room, not to the saved layer.
- **D-005** Start from new. Nothing saved now is moved over; each file is deleted only after the user has seen the list.

Proposed with the design, and confirmed by the user on the same day:

- **D-006** Load in the Library shows the scene on the panel at once, with Undo. Today it fills the Layers page and waits for Send update, while moods already go at once. It asks first when there are unsaved changes.
- **D-007** Folders replace categories, one for each item, also for moods.
- **D-008** "Calibrate noise floor" leaves a layer with its own floor alone, and says how many it left. Today it changes every layer.
- **D-009** A mood also keeps which moods its big moments go to, as links. Today only a scene keeps them, as copies.
- **D-010** An edited layer or mood that stays in a saved scene doesn't follow later Updates, and the Update question names it as not changed.
- **D-011** Scene thumbnails are drawn from the settings. They are the part to drop first if they cost too much on a phone.
- **D-012** The built-in Default scene stays, and can't be changed or deleted.
- **D-013** Custom themes are kept in the purge.

By the user, later on the same day:

- **D-014** The new parts get good names at once, and what is on its way out is renamed where it's in the way. The saved files on the Pi aren't renamed: the old program needs them if it's put back.

After the first try on the Pi (2027-01-01), by the user: generated themes aren't in the Library, and a theme's delete and folder didn't work right.

- **D-015** Color 1 to 4, Album Cover, and Notes are only in the theme pickers. A custom theme has Rename, Folder, Duplicate, and Delete on its card, as a scene has, and no card has a More to open first.
  A folder is chosen with one tap. A deleted theme is gone from every list at once, though the running Evolvi Music keeps it until its next launch.

## What could go wrong

- **Updating the wrong thing.** Update on the scene and Update on a layer are on one page. Each button has the name of what it changes, and there is an Undo.
- **Old versions.** After M6, going back to the baseline starts with an empty Library, unless the old files are kept as a backup on the Pi.
- **Evolvi Studio and the web demo** use the same pages and stores, so M6 isn't done until both work.
