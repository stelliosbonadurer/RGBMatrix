# Library

The Library page (`/library`) has every saved scene, layer, and mood, and every theme, in folders. What it does reaches the panel and the Pi at once.

## Sub-features

- Four tabs with their counts, a search, and folders that stay closed on this phone.
- A card: a picture, the name, one line, **On now**; open, what a scene holds or where a layer, mood, or theme is used.
- **Load**, **Add to this scene**, **Use now**: on the panel at once, with Undo. **Start with it** when Evolvi Music is stopped.
- Rename, Folder, Description (scenes), Duplicate, Delete, each with Undo. A folder is one tap, or typed when it is new.
- Themes: the custom ones by folder, then the built-in ones. Color 1 to 4, Album Cover, and Notes are generated, so they are only in the pickers. Edit colors leads to the Theme creator.

## How to get to it (user POV)

`Library` in the bar at the top of every Evolvi Music page, or **Load another** in the Scene box on the Layers page.

## Driving it with rgbm-browser

`bin/rgbm-fft-standin journeys/fft-library.mjs --name fft-library` covers all of it, as most buttons need a running FFT. It saves its items through the API.

- A card is `.library-card` with its name in `.library-card-name`; its head is the button that opens it, and one is open at a time.
- Questions are `dialog.ask`, and what happened is in `.toast` with its `Undo`.
- On the plain server (`rgbm-local`) the page works with nothing running: everything but Add and Use now.

## Gotchas

- A run keeps the custom themes of its launch. A deleted one is gone from every list at once, but a layer that uses it still has it, as "Deleted theme".
- The page reads the Library and the panel every 2 s and draws only when what it shows changed.
- `runtime` answers 503 in the stand-in after a stop: allow `status of 50[13]` in the console.
