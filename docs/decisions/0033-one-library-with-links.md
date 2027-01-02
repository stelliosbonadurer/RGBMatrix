# 0033: Scenes, layers, and moods are in one library, and scenes follow them

Status: Accepted 2027-01-01; on the Pi since then (`3720b09`)
Source: library-refactor D-001 to D-015 ([history](../history.md#evolvi-music-the-library-2027-01-01)); replaces how [ADR-0019](0019-moods.md) saves moods

## Context

Saved scenes and layers were in one file, moods in another, and a scene held copies. So a changed mood had to be changed again in
every scene, and a page's "edited" meant something else for a scene, a layer, and a mood.

## Decision

- **One rule for everything saved:** editing changes only what's on the panel. Update changes the saved item everywhere it's followed.
- A scene holds links. Each of its layers, and its mood, follows a saved one, has an edited version of its own that remembers where it is
  from, or is only in this scene. A whole item is edited or not.
- **One file with one revision** (`matrix_controller/library.py`). So deleting a layer or mood and giving the scenes that followed it their
  own version is one write, and a change made from an old copy is refused.
- The store knows the links, not the FFT's settings. The pages turn a scene into a whole structure document
  ([ADR-0005](0005-whole-structure-updates.md)), and the FFT program knows nothing of links.
- Which saved items the running FFT came from is kept in the service's memory for that run, so every phone shows the same.
- Custom themes stay in their own file, which the FFT program reads, and are always linked.

## The rule

| State of a layer or mood in a scene | It |
| --- | --- |
| Linked | follows the saved one |
| Edited | has a version of its own, and remembers which one it came from. Later Updates of that one don't reach it |
| Only in this scene | was made here, or put there by another tool |

| Button | On an edited layer or mood | On an edited scene |
| --- | --- | --- |
| **Update** | Asks first, with the scenes that will change. Then the saved one takes these values, and this scene follows it again | The saved scene takes what's here. Its edited parts stay its own; the saved layers and mood don't change |
| **Save as new** | Makes a second one, which this scene then follows | Makes a second scene |
| **Revert** | Goes back to the saved one and follows it again | Goes back to the saved scene |

- **Edited means different**, compared with the saved one: setting a value back by hand makes it Linked again. It isn't "unsent", which is only on the phone.
- **Name, order, and hiding belong to the scene.** Changing them edits the scene, not the layer.
- **The music never edits a mood**, nor do drifting colors and big moments. Moving the dots, Shuffle, Random, and a new scheme do.
- **The noise floor belongs to the room** ([ADR-0031](0031-noise-floor-from-the-room.md)), so calibrating edits nothing.
- **Saving isn't sending.** On the Layers page, Save and Update send nothing, and Revert waits for Send update. The Colors page and the Library act at once. All have an Undo.
- **Deleting** a layer or mood leaves every scene looking the same. A scene's layers and mood stay when it's deleted, and the one on the panel can't be.
  What used a deleted theme gets the default one.
- **Load** in the Library shows the scene at once, and asks first when the one on the panel isn't saved. The built-in Default scene can't be changed.
- **Folders, not categories:** one for each item, chosen with one tap. A folder is there as long as something is in it.
- **Generated themes** (Color 1 to 4, Album Cover, Notes) are only in the theme pickers. A deleted theme is gone from every list at once, though the
  running FFT keeps the themes of its launch.
- **Limits:** 64 scenes, 64 layers, and 64 moods.

## Consequences

- Nothing that was saved before is moved over. The older files aren't read, and older versions don't know the new one.
- The pages ask for the links and the library's revision every 2 s.
- Every change is refused when anything else was saved in the meantime; the page reads the library again.
- Another thing worth saving gets a kind in this file, not a store of its own.

## Evidence

- `tests/test_library.py`: the store, deleting, putting back, files it can't use, and the routes. `tests/js/library.test.mjs` and
  `tests/js/scenes.test.mjs`: the rules for links.
- The page checks `fft-scenes`, `fft-moods`, and `fft-library`, with a stand-in FFT, on two phones and all pages.
- On the Mac a full library (182 KB) is read in 6 ms and changed in 51 ms. On the Pi an empty one took about 0.14 s to read over Wi-Fi, and saving and deleting
  a layer 0.11 s and 0.18 s (2027-01-01, one reading each). A full one wasn't measured there.
