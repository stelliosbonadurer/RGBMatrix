# Update saved layer

Project: [quick-items](../SCOPE.md) · Milestone: M2 Update a saved layer
Session: `2026-12-02-2-update-saved-layer` · Started: 2026-12-02

<!-- Written during intake and approved before building. Update it when a decision
changes; otherwise leave it alone. Progress belongs in log.md, results in handoff.md. -->

## Goal

Replace a saved layer's values from the open layer's save form, without deleting and
re-saving it, and make it obvious which saved layer is being replaced.

## Acceptance criteria

1. Save layer… offers New saved layer (selected at first), then the layer's source if it
   has one, labelled as the one it came from, then the other saved layers by category.
   No scene is offered.
2. With a target chosen, the name, description, and category fields are hidden, the form
   says which record's values it replaces, and the button reads Update and its name.
3. An update replaces settings, type, analyzer, visibility, and the record's output. The
   ID, kind, name, description, category, and the layer name inside stay; the revision
   goes up by one. It works with 32 of 32 records saved.
4. A stale revision (D-006) or a deleted target is reported and nothing is written. The
   draft stays, no other target is chosen for the user, and Update stays off until one
   is chosen. The message doesn't say to reload.
5. The source follows D-005: kept through edits, moves, renames, and this page's sends;
   cleared by a scene load, a removal, a reload, or layers adopted from elsewhere.
6. While the output fixes settings of that layer's type, updating is refused with the
   reason, and New saved layer works as before (D-008).
7. A layer with a field error can't be saved or updated.
8. New saved layer, Save to, Edit, Delete, Add, and the stored file are otherwise unchanged.
9. Current docs describe updating a saved layer.

## Test plan

T1, about 1 minute; needs loopback sockets and Node 22+.

- `python3 -m compileall -q matrix_controller`, `git diff --check` in both repos, and
  `python3 -m unittest tests.test_web_pages tests.test_preset_store tests.test_web_service -q`
  (runs the Node rules; 98 tests, about 35 s, at `0746d3f`).
- Added tests: pure rules for the target list, the update body, pinned revisions, the
  refusal, and the messages; a store test for replacing a layer record, including stale
  and deleted.
- A headless Chrome check with a throwaway store: criteria 1 to 8, with a second client
  changing and deleting the target. Source through a real send needs a running FFT, so
  the send path is checked with a stubbed reply.

Can't show: a launch, the panel, a real phone, or the Pi's own saved file (M11).

## Scope

- **In:** acceptance 1 to 9 and their tests. Expected files: `fft_preset_controls.js`,
  `programs/fft_presets.js`, `fft_editor.js`, its CSS if needed, tests, and docs.
- **Out:** the Library, saved scenes, remembering the source across reloads, renaming the
  layer inside a record, API or store changes, and M3 to M11.
- **Deferred** (to plans/pending at closeout): deprecating `pillow-bulk` (`log.md`).

## Hardware and operations

None authorized. Setup defaults were offered 2026-12-02 and not objected to: T1, no
hardware, a commit only after approval at closeout, no push.

## Baseline

- rgb_Matrix `main` at `0746d3f` (Call saved FFT pages scenes and offer only saved layers to add); clean
- RGBMatrix_Agents `main` at `40b992a` (Record Scenes and Layers and add the noise floor override milestone); clean

## Decisions

<!-- D-001 — title. Decision, the deciding evidence, rejected alternatives, and the
user's answer when one was asked. Record real choices only, not restated scope.
Mark superseded decisions instead of deleting them. -->

Numbered after session 1's D-001 to D-003. During intake these were called D-001 to D-005.

- **D-004 — Choose the target in the save form, with the layer's source listed first.**
  Save layer… in an open layer offers New saved layer (the default), then the saved layer
  that layer was most recently loaded from, then the other saved layers. It must be
  obvious which saved layer is being updated. Evidence: the page keeps no link today, and
  a layer from a scene or a running FFT needs a choice anyway. Rejected: source
  preselected, a direct Save to button, updating from the Add panel. User chose option 1
  and added the source entry, 2026-12-02. Its lifetime is D-005.
- **D-005 — A layer remembers its source until the page reloads.** The link is per draft
  layer and page-only. It follows edits, moves, renames, and this page's own sends (matched
  by the order sent), and Discard keeps it for sent layers (not a removed one). Loading a scene, removing the
  layer, a reload, or adopting layers launched elsewhere clears it. Saving as new or
  updating makes that record the source. Evidence: a send rebuilds every row
  (`fft_editor.js:1197`, `:1736`), so a link kept only by row is gone before the usual
  save. Rejected: browser storage (a reload can only match by name, which can be wrong);
  forgetting at the next send. User chose, 2026-12-02.
- **D-006 — An update is checked against the version the user last had.** For the source,
  the revision this layer was loaded from or last saved to; for any other target, the
  revision shown when it was chosen. If the record changed since, nothing is overwritten,
  the draft and form stay, the list refreshes, and the target must be chosen again, which
  then replaces the newer version. An edit made from this page moves the pin on; a rename
  or recategorize elsewhere is a conflict. The message doesn't say to reload the page.
  Evidence: the list refreshes in the background, so sending its newest revision would
  hide another device's change; Save to already pins its loaded revision
  (`fft_preset_controls.js:534`). Rejected: pin every target when chosen; compare values
  instead of revisions. User chose, 2026-12-02.
- **D-007 — An update keeps the layer name inside the record.** It replaces the layer's
  settings, type, analyzer, and visibility. `layer_id` comes from the record, which the
  page reads first, for every target. Evidence: Add renames a layer whose name is taken
  (`fft_preset_controls.js:791`), and an exact copy would save that automatic suffix.
  Rejected: the open layer's name; keeping it only if the user didn't rename the layer.
  User chose, 2026-12-02.
- **D-008 — No update while the output fixes the layer's settings.** The form says so and
  suggests a new saved layer (switching output can't restore values a send cleared). Evidence: `pillow-bulk` fixes ten settings, so saving what is
  shown would overwrite the record's theme and others; and the user said `pillow-bulk`
  will be deprecated (2026-12-02), so code to merge those values isn't worth adding. The
  check reads the descriptor's constraints, not a backend name, so it does nothing once
  no output fixes settings. Rejected: merge with the record's values; save what is shown.
  Approved with the "go", 2026-12-02.
