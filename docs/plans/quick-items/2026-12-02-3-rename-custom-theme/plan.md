# Rename custom theme

Project: [quick-items](../SCOPE.md) · Milestone: M3 Rename a custom theme
Session: `2026-12-02-3-rename-custom-theme` · Started: 2026-12-02

<!-- Written during intake and approved before building. Update it when a decision
changes; otherwise leave it alone. Progress belongs in log.md, results in handoff.md. -->

## Goal

Give custom themes a display name that can be changed at any time without touching any
scene, saved layer, draft, or running layer.

## Acceptance criteria

1. Editing a saved theme's Name and saving changes only that theme's display name. Its ID,
   and every scene and saved layer file byte, stay the same. Any set of renames, swaps
   included, saves together with other theme edits.
2. After it, every page that shows the theme shows the new name: the Theme field and its
   list, layer summaries, scene and saved-layer details, the editor, the Library, and
   messages about a theme that is saved. Loading a record that uses it adds no `ocean` note.
3. Open drafts, other phones (at their next themes read), and a running FFT keep the theme.
   A rename doesn't relaunch FFT by itself and no layer becomes an unsent change. The
   existing "themes changed since launch" reason still applies.
4. New, copied, and generated themes get a random, unused ID (D-017) and a starting name
   (D-018). The ID is shown read-only and never changes.
5. Invalid names are marked on the Name field and block Save; FFT's parser refuses the same
   ones. Equal names are allowed, and the ID tells them apart in the editor and Library.
6. A file saved before this change loads and, if no new theme is added or name set, saves
   with the same fields. Deleting a theme works as before, matched by ID.
7. A missing theme's messages show its ID, or its last name if the page has seen it
   saved. Built-ins, the theme limits, launch, and the
   stored record format are unchanged, and `fft_catalog.json` is byte-identical.
8. Current docs describe display names, IDs, and the rollback limit.

## Test plan

T1, about 1 minute; needs loopback sockets and Node 22+.

- `python3 -m compileall -q matrix_controller my_programs/fft_program`, `git diff --check`
  in both repos, and `python3 -m unittest tests.test_web_pages tests.test_preset_store
  tests.test_web_service tests.test_program_files tests.test_fft_themes
  tests.test_fft_catalog tests.test_fft_structural_control -q`.
- Added tests: the parser (valid, each invalid name, absent, duplicates allowed, size); the
  program file saving a rename with the record file unchanged; page rules for IDs, default
  names, errors, and names in summaries, the picker, the Library, and messages.
- A headless Chrome check with a throwaway store and a stubbed running FFT: criteria 1 to 7,
  with a second client and a file saved by the old code.

Can't show: a real launch, the panel, a real phone, or the Pi's own saved files (M11).

## Scope

- **In:** acceptance 1 to 8 and their tests. Expected files: `themes/custom.py`,
  `fft_themes_editor.js`, `fft_theme_picker.js`, `fft_editor.js`, `fft_library.js`,
  `fft_preset_controls.js` if it shows a theme, `programs/fft_themes.js`,
  `programs/fft_library.js`, `programs/fft.js`, `programs/fft_presets.js`, CSS if needed,
  tests, and docs.
- **Out:** separate layer IDs, display names for built-ins, migrating existing IDs, merging
  stale theme edits from another phone, store or API changes, and M4 to M11.
- **Deferred** (to plans/pending at closeout): 64 custom themes; the snapshot size; separate
  layer IDs (see `log.md`).

## Hardware and operations

None authorized. Setup defaults were offered 2026-12-02 and not objected to: T1, no
hardware, a commit only after approval at closeout, no push.

## Baseline

- rgb_Matrix `main` at `df00618` (Update a saved FFT layer in place from its save form); clean
- RGBMatrix_Agents `main` at `c1e614e` (Record updating a saved layer and add the pillow-bulk deprecation stub); clean

## Decisions

<!-- D-001 — title. Decision, the deciding evidence, rejected alternatives, and the
user's answer when one was asked. Record real choices only, not restated scope.
Mark superseded decisions instead of deleting them. -->

Numbered after session 2's D-004 to D-008.

- **D-009 (superseded by D-016) — A rename rewrites the records when it is saved, in one controller operation.**
  The page sends the new themes and which names were renamed. The Pi saves both names,
  rewrites every scene and saved layer that used the old one (revision up by one), then
  removes the old name, so a stop partway leaves every record on a theme that exists.
  Evidence: M3's definition of done needs every record to use the new name; a page reload
  or lost Wi-Fi can't stop it; `recategorize` is the precedent for a narrow change that
  doesn't check the rest of a record again. Rejected: the page making the same changes
  through today's API, a stored list of old names, asking on load. User chose, 2026-12-02.
- **D-010 (superseded by D-016) — Editing a saved theme's Name is the rename.** The editor remembers each theme's
  saved name and sends the renames with Save themes; the row shows "renamed from" until
  saved or discarded. New, copied, and generated themes have no saved name, and a delete
  plus an add stays that. If records use the theme, Save asks first and lists them. If a
  saved name is no longer in the saved file (changed on another device), the page says so
  and doesn't treat the edit as a rename. Evidence: this Name field is what breaks records
  today (`fft_themes_editor.js:434`), and each row is its own object, so nothing is guessed.
  Rejected: a separate Rename… in the editor or in the Library. User chose, 2026-12-02.
- **D-011 (superseded by D-016) — A save that reuses a renamed theme's names is refused.** A rename's new name
  can't be one the saved file already uses, and its old name can't be taken by another
  theme in the same save. So a swap, a chain, a rename onto a theme deleted in the same
  save, and a new theme on the old name each need separate saves. The Name field says so
  and the Pi checks it too. Independent renames, color edits, other additions, and
  unrelated deletions still go in one save. Evidence: records refer to themes only by
  name, so a reused name could leave wrong colors with nothing to show it. Rejected: a
  temporary name; allowing them directly. User chose, 2026-12-02.
- **D-012 (superseded by D-016) — A rename that doesn't fit is refused; the limit stays 32.** When the old and
  new names together would pass 32 themes or 48 KiB, nothing is written and the message
  says what to free up. Only renamed themes that records use need the extra room. One
  unrelated theme can be deleted in the same save. Evidence: one order, always safe; the
  user first asked for 64, but a running FFT's snapshot must fit one 64 KiB frame and 64
  themes can exceed it (`log.md`), so 64 and that message are a separate item. Rejected: a
  second write order for a full list, 64 now with smaller messages, 64 only during a
  rename. User chose, 2026-12-02.
- **D-013 (superseded by D-016) — If the records can't be rewritten, the Pi puts the previous themes back.** It
  reports that nothing was renamed, and the edits stay on the page for another try. If the
  undo fails too, both themes stay and the report lists the records still on the old name.
  Two cases leave both themes: power lost partway (the records are all on one name or the
  other), and a failed last step (the rename worked; the old theme is unused and the report
  says so). An unreadable record file refuses a save that holds a rename, before any write
  (only safe choice, not asked). Evidence: the record file is one atomic write, and D-011
  would refuse a retry if the new name stayed saved. Rejected: keep both and report. User
  chose, 2026-12-02.
- **D-014 (superseded by D-016) — The Pi remembers renames and every open page follows them.** The controller
  keeps the renames made since it started, in memory and bounded, and adds them to what a
  page reads with the themes. A layer on a renamed theme switches to the new name and the
  page says so. An entry is dropped if its old name is saved again. A rename never
  relaunches FFT; the layers are unsent changes until the user does. The renaming page
  moves its record pins on; another phone gets a conflict (D-006). Unsaved theme edits on
  another page follow too, because saving them as they are would delete the renamed theme.
  Evidence: FFT loads themes at launch, so a reload during a run brings back the old name
  and the next relaunch would use `ocean`; pages already poll the themes file. Rejected:
  only the renaming page follows; nothing follows. User chose, 2026-12-02; the theme-edits
  part was added at scope triage.
- **D-015 (superseded by D-016) — A new route, with no nested store locks.** `POST /api/v1/fft-themes/rename`
  takes the expected revision, the document, and the renames. Each step is a revision-
  checked locked write, so another device's save between steps ends the rename with a
  report and is never overwritten. A save with no rename uses today's route. Not asked:
  implementation of D-009.
- **D-016 — A theme keeps its name as a fixed ID and gains a display name.** Records keep
  the ID, so a rename changes only the display name, in one ordinary theme save, and no
  record, draft, or running layer changes. Existing themes show their current name until
  one is set. The field is optional and stored only when it differs, so a file without one
  still loads in older code. Scenes and saved layers already have IDs. FFT's parser needs a
  small change. Supersedes D-009 to D-015; from D-010, editing a saved theme's name in the
  editor stays the rename. Evidence: the user asked for IDs and display names at the go
  gate; `category` is the precedent for an optional theme field; every failure case of the
  rewrite comes from the name being the key. Rejected: separate layer IDs (own item),
  random theme IDs (needs a migration), the rewrite. User chose, 2026-12-02.
- **D-017 — New themes get random IDs.** `my_` and 16 hex digits, made by the page when the
  theme is added and never changed; FFT's name pattern already allows it. Copies and
  generated themes get one too. Existing themes keep theirs. A new theme therefore always
  stores a display name, so older code refuses a file with one. A deleted theme's ID
  isn't reused, so its records stay on `ocean` rather than take another theme's colors.
  Rejected: an ID made from the first name (recommended), typing both. User chose,
  2026-12-02.
- **D-018 — Display names may repeat.** They are 1 to 40 characters after trimming, with
  spaces and capitals allowed and no control characters. New blank themes start as
  "Theme 1", copies as "Dusk copy", generated ones as "Dusk triadic", numbered if taken.
  Built-ins keep their names; an existing custom theme shows its ID until renamed. The ID
  shows beside the name in the editor and the Library, so equal names can be told apart
  there (added by the agent, confirmed at scope triage). Rejected: unique ignoring case
  (recommended). User chose, 2026-12-02, and didn't object to the rules.
- **D-019 — Only the parser changes in FFT.** The file field is `display_name`, beside
  `category`. The running FFT keeps reporting IDs; pages take names from the saved file, so
  the catalog and the snapshot don't change. Not asked: implementation of D-016.
