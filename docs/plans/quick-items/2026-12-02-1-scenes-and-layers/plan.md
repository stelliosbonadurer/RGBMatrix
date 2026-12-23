# Scenes and layers

Project: [quick-items](../SCOPE.md) · Milestone: M1 Scenes and Layers
Session: `2026-12-02-1-scenes-and-layers` · Started: 2026-12-02

## Goal

Make scenes (whole saved FFT pages) and layers (one saved layer each) two distinct
things in everything the user reads, and stop offering layers from inside scenes.

## Acceptance criteria

1. On the Music FFT page and the FFT Library, no visible text, accessibility label,
   confirmation, status, or error says "preset". The wording is D-002's.
2. Add a saved layer… lists only records of kind `layer`. There is no scene picker and
   no Default entry in it, and opening it fetches no scene.
3. The Library has separate Scenes and Layers sections; a record's kind decides its section.
4. Every record saved before this change loads in the same kind and category, including
   one-layer scenes, records without `kind` or `category`, and descriptions. Saving,
   recategorizing, and deleting write the same file layout as at `143aaf3`.
5. Stored kinds, routes, error codes, file names, and browser-memory keys are unchanged
   (D-001). Store error messages say scene and saved layer.
6. Current docs (`README.md`, FFT `configuration.md` and `themes.md`, `architecture/`)
   use scene and layer, say that a stored `preset` is a scene, and describe D-003's steps.
   No current doc says "full preset" or "layer preset".
7. The page's other preset behavior (load, save, Save to, edit, delete, remembered scene,
   background refresh) is unchanged.

## Test plan

T1, approved as a tier at intake (2026-12-02); details need the "go".

- `python3 -m compileall -q matrix_controller`, `git diff --check` in both repos, and
  `python3 -m unittest tests.test_web_pages tests.test_preset_store tests.test_web_service -q`
  (97 tests, 35 s at `143aaf3`; runs the Node rules; needs loopback sockets).
- Added tests: the new wording in the pure rules; a pre-change file with every record
  shape loads with the same kinds and categories and an edit keeps the layout.
- A text scan of the page sources and current docs for leftover wording.
- A browser check on the Mac (headless Chrome, temporary profile, the local page smoke
  check with a throwaway store): both pages, the Add panel, save/edit/delete of each kind.

Can't show: a launch, the panel, a phone's layout on a real device, or the Pi's own saved
file. Those come at M11's Pi check.

## Scope

- **In:** acceptance 1–7, their tests, removing code and CSS the copy section leaves unused.
- **Out:** everything D-001 keeps; M2–M11; `docs_overview/`, dated plans, and archives.
- **Deferred:** none. The parking lot was settled at closeout (`log.md`).

## Hardware and operations

None authorized (user, session prompt). Nothing is pushed.

## Baseline

- rgb_Matrix `main` at `143aaf3` (Add microphone to hardware parts); clean
- RGBMatrix_Agents `main` at `1cc0b89` (Create the quick-items project from the pending quick items); clean

## Decisions

<!-- D-001 — title. Decision, the deciding evidence, rejected alternatives, and the
user's answer when one was asked. Record real choices only, not restated scope.
Mark superseded decisions instead of deleting them. -->

- **D-001 — Rename the words, not the data.** Text a person reads (page, accessibility
  labels, confirmations, Library, current docs, and store error messages, which the page
  shows) says scene and layer. Stored kinds, routes, error codes, file names,
  browser-memory keys, and code identifiers stay; a comment and a docs line state that a
  stored `preset` is a scene. Evidence: the loader accepts only a missing kind or
  `layer` (`presets.py:492`), so one stored `scene` would make the whole file unusable
  after a rollback. Rejected: renaming code identifiers too (large diff before M2/M3);
  renaming stored kinds and routes. User chose, 2026-12-02.
- **D-002 — "Saved layer" where it could be confused, "layer" elsewhere.** Music FFT page
  text says scene and saved layer; the Library's sections are Scenes and Layers, its card
  kinds Scene, Layer, and Built-in scene. Buttons: Save layer…, Add a saved layer…. Text
  about the shared file, names, or limit says both ("Another scene or saved layer has
  this name."). Evidence: the page's own Layers section holds the draft's layers, and
  delete is irreversible only for the saved one. Rejected: "saved layer" everywhere
  (departs from SCOPE's section names); plain "layer" everywhere (ambiguous delete).
  User chose and approved the wording table, 2026-12-02.
- **D-003 — A layer in a scene is reused only by saving it.** Load the scene, Save
  layer…, then add the saved layer. A one-layer scene stays a scene (kind is never
  guessed, fft-authoring-workflow D-013). The Add panel no longer copies from Default
  either; + Add layer gives the same default layer. Supersedes the copy-from-a-preset
  parts of web-control-refactor D-070 and D-072 and fft-authoring-workflow D-033.
  Rejected: Save layer… on Library scene cards (new Library action, near SCOPE's excluded
  conversion; parked), keeping the copy section (contradicts the definition of done).
  User chose, 2026-12-02.
