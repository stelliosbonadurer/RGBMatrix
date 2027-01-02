# 0033: Scenes, layers, and moods are in one library, and scenes follow them

Status: Accepted 2027-01-01; on the Pi since then (`3720b09`)
Source: [Library refactor](../plans/library-refactor/design.md) D-001 to D-014; replaces how [ADR-0019](0019-moods.md) saves moods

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

## Consequences

- Nothing that was saved before is moved over. The older files aren't read, and older versions don't know the new one.
- The pages ask for the links and the library's revision every 2 s.
- Every change is refused when anything else was saved in the meantime; the page reads the library again.
- Another thing worth saving gets a kind in this file, not a store of its own.

## Evidence

- `tests/test_library.py`: the store, deleting, putting back, files it can't use, and the routes. `tests/js/library.test.mjs` and
  `tests/js/scenes.test.mjs`: the rules for links.
- The page checks `fft-scenes`, `fft-moods`, and `fft-library`, with a stand-in FFT, on two phones and all pages.
- Not measured yet: how long reading and changing the file takes on the Pi.
