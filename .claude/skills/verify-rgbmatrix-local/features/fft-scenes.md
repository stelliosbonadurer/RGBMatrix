# Scenes, and what they follow

A scene is the whole Layers page: the output, the layers, and the mood. It follows its saved layers and its saved mood, or has
versions of its own. Editing changes only what's on the panel; Update changes the saved item everywhere it's followed
([the rule](../../../../docs/decisions/0033-one-library-with-links.md#the-rule)).

## Sub-features

- `scene-state`: the Scene box shows the name and Saved, Edited, Built-in, or Not saved; each layer, and the mood, is Linked, Edited, or Only in this scene.
- `scene-save`: Save to Library, or Save as new, asks for a name that isn't taken. Saving sends nothing to the panel.
- `scene-update`: on a scene it saves the edits in it. On a layer or mood it asks first, with the scenes that follow it.
- `scene-revert` goes back to the saved one. On the Layers page it waits for Send update.
- `scene-undo`: each of them has an Undo for ten seconds.
- `scene-add-saved`: the list beside + Add layer has the saved layers, by folder.
- `scene-two-phones`: another phone, and the Colors page, show the same within two seconds.

## How to get to it (user POV)

- Evolvi Music (`/programs/fft`): the Scene box, a layer's second line, and the buttons at the end of an open layer.
- Colors (`/color-driver`): the mood's name over the wheel, and the buttons below its settings.

## Driving it

- `bin/rgbm-fft-standin journeys/fft-scenes.mjs --name fft-scenes` does all of it, on two phones and both pages. It needs a running
  FFT: without one, which saved items a scene is from is known only to the page that is open.
- `journeys/fft-moods.mjs`, with the same runner, does the mood's part on the Colors page.
- `journeys/shared/scenes.mjs` saves a scene and reads it back, for journeys about other things.

## Gotchas

- Saving, Update, and Revert show a `.toast` with Undo. The questions are a `dialog.ask` on the page, not the browser's.
- A new layer closes the row that was open.
- After a Revert to what already runs, Send update is off.
- A value set on the Colors page is sent a moment later: wait for the structure to have it before a reload.
