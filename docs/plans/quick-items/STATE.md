# Quick items: current state

Last updated: 2026-12-06 by `2026-12-02-4-setup-wifi-password` · Source: `b91e258` on `main`
(not pushed; deployed and kept on the Pi)

**Where we are:** M1 through M4 are done. M4's attended Pi check passed; see the
[M4 handoff](2026-12-02-4-setup-wifi-password/handoff.md). M5 to M11 are `todo`.

## Built so far

- M1 (`0746d3f`): the page, FFT Library, store messages, and current docs say **scene**
  (a saved page) and **layer** or **saved layer** (one saved layer). **Add a saved layer…**
  lists only saved layers. The Library has Scenes and Layers sections.
- M2 (`df00618`): **Save layer…** in an open layer also updates a saved layer in place.
- M3 (`abcfbea`): a custom theme's `name` is its fixed ID, and an optional `display_name` is
  what pages show. Editing Name in the theme editor is the rename.
- M4 (`2d4823f`, `b91e258`): the setup AP password is a generated `word-word-word` phrase.
  `system_info` shows it only while the setup AP is active, and nothing on that screen
  scrolls. The panel/phone `/setup` flow passed on the Pi on 2026-12-06.

No stored record format, route, or error code has changed; M3 added one optional field to
the themes file. M4 changes the format of the passphrase file's value.

## Decisions in force

From [session 1](2026-12-02-1-scenes-and-layers/plan.md):

- D-001: only words people read changed. Stored kinds, routes, error codes, file names,
  browser-memory keys, and code identifiers still say preset.
- D-002: page text and store error messages say scene and saved layer; Library sections
  and card kinds say Scene and Layer.
- D-003: a layer inside a scene is reused only by saving it separately. Kind is never guessed.

From [session 2](2026-12-02-2-update-saved-layer/plan.md):

- D-004 to D-006: the save form picks the target, the layer's source first. A source is
  page-only. A changed target is reported, nothing is written, and it must be chosen again.
- D-007: an update keeps the record's name, description, category, and inner layer name.
- D-008: no update while the output fixes the layer's settings.

From [session 3](2026-12-02-3-rename-custom-theme/plan.md):

- D-016: records store theme IDs, so a rename is one ordinary themes save. `display_name`
  is stored only when it differs from the ID.
- D-017: new, copied, and generated themes get a random page-made ID (`my_` + 16 hex).
- D-018: display names may repeat, 1 to 40 characters after trimming. The ID is shown beside
  the name in the editor and Library.
- D-019: FFT only checks `display_name`. The child, catalog, and snapshot report IDs; pages
  read names from the saved themes file.

From [session 4](2026-12-02-4-setup-wifi-password/plan.md):

- D-020, D-021: text only, no QR code; three four-letter words from a bundled list.
- D-022: an old-format password is replaced when the **network** service starts.
- D-023, D-024: starting the AP doesn't replace another program; no connection-screen
  mode scrolls.

## Interfaces and invariants

- `matrix_network/setup_passphrase.py`: generation, 0600 writes, and the bounded wait. Only
  the network service creates or migrates the file. `system_info` reads it before the
  privilege drop. No public API, log, argument, or environment variable may carry it.
- `matrix_controller/connection_info.py`: connection-screen content and stationary layout
  (`connection_details`, `wrap_text`, `connection_layout`).
- `fft_preset_controls.js`: the Scene line, Add panel, `layerSaver`, and `sources` map; the
  editor calls `carrySources` and `dropSource`.
- `fft_editor.js`: only this page's send reply passes `sent` to `adopt`; `themeLabels` keeps
  the last name seen for each theme, including deleted ones.
- Pure page rules are in `programs/`: `fft_presets.js`, `fft_library.js`, `fft_themes.js`.
  `PresetStore.replace` is revision-checked, keeps the kind, and resets omitted description
  or category, so every replace body sends both.
- Project limits are in [`SCOPE.md`](SCOPE.md#protected-behavior-and-baseline); older page and
  store contracts are in
  fft-authoring-workflow's STATE.md (RGBMatrix_Agents history; summary in [internals.md](../../internals.md)).

## Tests

T1 suites come from the [repository map](../../repository-map.md#tests). T2
has one known error (`test_fft_audio_source`, import order). JavaScript rules need Node 22+.
Page DOM code has no test harness and is checked in a browser.

M4: 38 focused tests pass on `b91e258`. T2 (960 tests, only the known error, 2 skips) ran
before the last review fixes; M11 runs it on the final source. The attended M4 check passed
on `b91e258`: LAN and setup-AP panel layouts, phone join, `/setup` provisioning, protected
file/profile agreement, and password leak checks all passed.

## Reusable tooling

None kept. All M4 reconnect timers and status loggers were transient and were removed.

## Known risks and limits

- M1 to M3 have not had their complete M11 Pi/browser acceptance pass. Reload older open FFT
  pages after deploying; don't save themes from an older page because it drops display names.
  Older code refuses a themes file that has display names. A name of only invisible characters
  is accepted. A rename relaunches FFT when a layer uses the custom theme.
- M2: a send finishing during update/save can lose the new source or cause a needless conflict.
  After a slow edited launch, Discard shows no sources. Neither case overwrites a record.
- The Pi has no physical recovery button wired. A power cycle reconnects a known network and
  is not the button gesture. M4's AP check used the protected root-only local recovery action
  with a tested timed LAN reconnect; the physical-button path remains unverified.
- M6 changes the permissions audio depends on.
- Pi baseline: clean detached `b91e258`, kept by user decision on 2026-12-06. The check's prior
  rollback point was `741a367`; the new wordlist password remains compatible with that code.
