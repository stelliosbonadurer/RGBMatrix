# Quick items

Status: active
Started: 2026-12-02

Promotes every entry that was in the quick-items list (now the [roadmap](../../roadmap.md#quick-items)) on
2026-12-02, plus resuming the last FFT session and a noise floor override (all user
requests). Each is one
milestone, and the project can pause after any of them.

## Objective

Clear the quick-items list: make Scenes and Layers two distinct things on the FFT page,
let saved layers and theme names be changed without losing anything, resume the last
FFT session, make first-time Wi-Fi setup possible without a terminal, tighten control
access and child privileges, finish two small cleanups (program colors, FFT defaults),
and let the analyzer override the layers' noise floors.

## Definition of done

Each milestone's outcomes below are met, the full local suite (T2) passes with only the
known `test_fft_audio_source` order error, and a Pi check passes on the final commit.

**M1 Scenes and Layers**
- A saved full page is called a **scene** everywhere the user reads it, and one saved
  layer is called a **layer**. No page or current doc says "full preset" or "layer
  preset".
- Adding a saved layer offers only saved layers. Layers inside a scene are not offered
  unless they were saved separately.
- The FFT Library has separate Scenes and Layers sections.
- Every record saved before this change still loads, in the same kind and category.

**M2 Update a saved layer**
- A saved layer's values can be replaced from the page without delete and re-save. Its
  ID, name, description, and category stay.
- A stale revision or a deleted target is reported and nothing is overwritten.

**M3 Rename a custom theme**
- After a rename, every scene and saved layer that uses the theme shows its new name, and
  loading it adds no `ocean` fallback note.
- A rename writes only the themes file.

**M4 Setup Wi-Fi password**
- With no known Wi-Fi, a person standing at the panel can join the matrix's network and
  finish `/setup` with no SSH or terminal.
- The password never appears in the public status API, logs, process arguments, or
  environment variables, and isn't shown while the panel is on a normal LAN.

**M5 Web control access**
- The user has chosen an access model, and the shipped config and pages implement it.
- A request whose `Host` isn't on the allowlist can't control the panel (DNS rebinding).
  IP addresses, the configured name, `.local`, and the setup AP address still work, and
  so do `/healthz` on loopback and the captive-portal probe redirects.
- A decision on secure transport is recorded, with its reason, even if it is "not now".

**M6 Dropped root group**
- On the Pi, each managed program's `Groups:` line in `/proc/<pid>/status` has no 0
  after the drop, and includes `audio` for FFT.
- FFT still captures from the USB mic and Bluetooth, and every managed program draws.

**M7 Program colors**
- Sorting Algorithms has a JSON color file, editable on its web page like Graph
  Traversal's.
- With the default file, it draws the same pixels as at `143aaf3`.

**M8 One file for FFT layer defaults**
- Each layer default is written once. `settings.py`, the descriptor, and the analysis
  and scaling code read it.
- The regenerated `fft_catalog.json` is byte-identical.

**M9 Resume the last FFT session**
- After FFT is stopped, replaced by another program, or ended by a service restart or a
  Pi reboot, launching it again from any phone brings back the last configuration the Pi
  ran: layers, output, audio source, and analysis window. No scene has to be saved first.
- The Default scene is still one action away, and saved scenes and layers don't change.
- A missing, unreadable, or outdated saved session never blocks a launch. The page says
  what it used instead, and an unreadable file isn't overwritten silently.
- If the saved audio source is unavailable, FFT doesn't silently use another one.

**M10 Noise floor override**
- The Analyzer section has a yes/no setting that makes FFT run with no noise floor,
  whatever the layers' noise floors say.
- Turning it off brings back each layer's own floor. Layer, scene, and saved-layer values
  never change because of it.
- The page makes it plain when the layers' floors are being overridden.
- With it off, FFT runs as it did before this milestone.

## In scope

The milestones below, their tests, and the maintained docs they make wrong.

## Out of scope

- [FFT performance](../../roadmap.md#fft-performance) and
  [several FFT transforms](../../roadmap.md#several-fft-transforms).
- Everything dropped in the
  2026-12-02 pending cleanup (RGBMatrix_Agents history).
- Converting a saved scene to a layer or back, and editing layer values in the Library.
- Edits that were never sent to the Pi (M9 saves what ran), and a history of sessions.
- New FFT layer settings (one slot is left under the 32-field cap), new defaults values,
  and frame-loop changes. M10 adds an analyzer setting, not a layer setting.
- Captive DNS, and timed retries of known networks while the setup AP is up.
- Rebuilding or patching the native matrix library.

## Protected behavior and baseline

Source baseline `143aaf3` on `main`, clean. The Pi last ran
`741a367`; only docs and `.gitignore` changed between the two. Protect the
preset store's version-1 file, revisions, 32-record limit, and refusal to rewrite an
unusable file; launch-only theme registration; launch/send/relaunch behavior; the
Wi-Fi recovery state machine; and FFT frame cost. Accepted audio sources and one GPIO
owner at a time don't change.

## Milestones

| # | Milestone | Status | Sessions |
| --- | --- | --- | --- |
| 1 | Scenes and Layers | done | [2026-12-02-1](2026-12-02-1-scenes-and-layers/handoff.md) |
| 2 | Update a saved layer in place | done | [2026-12-02-2](2026-12-02-2-update-saved-layer/handoff.md) |
| 3 | Rename a custom theme | done | [2026-12-02-3](2026-12-02-3-rename-custom-theme/handoff.md) |
| 4 | Setup Wi-Fi password | done (`b91e258`; Pi check passed 2026-12-06) | [2026-12-02-4](2026-12-02-4-setup-wifi-password/handoff.md) |
| 5 | Web control access | built; Pi check pending (folds into M11 unless run sooner) | [2026-12-27-1](2026-12-27-1-web-control-access/handoff.md) |
| 6 | Drop the root group in matrix children | todo | |
| 7 | Program colors in config files | todo | |
| 8 | One file for FFT layer defaults | todo | |
| 9 | Resume the last FFT session | todo | |
| 10 | Noise floor override | todo | |
| 11 | T2, Pi check, docs, closeout | todo | |

M2 and M3 follow M1 because they use its names. M4 to M9 can go in any order.
M10 is the last feature and follows M8 and M9; M11 is last. M4 to M6, M9, and M10 need
the Pi to finish, and the M4 check takes the Pi off the LAN, so the user must be present.

## Starting points and open questions

Facts were read from the source at `143aaf3`. Each question is asked at that
milestone's intake; the recommendation is only a starting position.

### M1 Scenes and Layers
- Two kinds already exist in `matrix_controller/presets.py`: `preset` (full) and
  `layer`. Page code is `fft_preset_controls.js`, `fft_library.js`,
  `programs/fft_presets.js`, `programs/fft_library.js`, and `fft_library.html`.
- The "Layer from a full preset" part of the Add panel (`fft_preset_controls.js`) is
  what offers layers from scenes. Removing it supersedes the copy-from-a-preset parts of
  web-control-refactor D-070 and D-072 and fft-authoring-workflow D-033.
- Q: rename the stored kind and API routes, or only the words? Recommended: only the
  words, so old records and a rollback keep working.
- Q: what is a saved layer called, given that the page's own section is "Layers"?
  Recommended: **saved layer** where the two could be confused.
- Q: a scene with one layer stays a scene (kind is never guessed, D-013). To use its
  layer elsewhere, load the scene and save the layer. Is that acceptable?

### M2 Update a saved layer
- `PresetStore.replace` already does a revision-checked replace that keeps the kind,
  and the page already uses it to edit a name. The missing part is probably only the
  page.
- Q: a draft layer doesn't remember which saved layer it came from. Pick the target
  each time, or remember it? Recommended: a target choice in the existing save form.

### M3 Rename a custom theme
- The editor changes `theme.name` in place (`fft_themes_editor.js`) and keeps no
  original name, so a rename looks like a delete plus a create. Swapped or chained
  names in one save need care.
- Themes and presets are separate revisioned files with separate locks, so one atomic
  write across both isn't possible.
- Q: rewrite at save time, or offer the new name on load? Answered: neither. A theme keeps
  a fixed ID and gains a display name (session 3, D-016), so a rename touches no record.

### M4 Setup Wi-Fi password
- The password is per device: 20 random characters, made once in
  `/var/lib/rgb-matrix-network/setup-passphrase` (root, 0600). It is also the password
  for `/setup`. Today only `sudo cat` shows it.
- In AP mode the panel (`my_programs/system_info.py`,
  `matrix_controller/connection_info.py`) shows the SSID, address, and six-digit pairing
  code. The pairing code is not the Wi-Fi password.
- `system_info` starts as root and reads its boot code before the privilege drop, so it
  can read this file the same way. On a first boot the file may not exist yet.
- The panel shows this only while `system_info` is running; another program is not
  replaced when the AP starts.
- Q: text, a Wi-Fi QR code, or both? A join payload is about 53 bytes, roughly 29×29
  modules, so 2 pixels each on 64×64. Whether a phone can scan that is untested.
  Recommended: text first, then try the QR code on the panel.
- Q: keep the random password, or use a shorter one that is easier to type?
- Q: when the AP starts over another program, should the panel switch?

### M5 Web control access
- `access.require_pairing` is `false`; the pages have no pairing UI; the code `000000`
  is always accepted (web-control-refactor D-013); traffic is plain HTTP; and
  `_origin_matches_host` trusts the request's own `Host`
  (details: the archived `2026-11-24-control-access-security-update.md` in the RGBMatrix_Agents history; summary in [ADR-0006](../../decisions/0006-lan-control-access.md)).
- Q: which access model? Options include staying open with the `Host` allowlist, or
  pairing from the panel's code. Required pairing protects nothing while `000000` works,
  so the second option means revisiting D-013, which is the user's call.
- Q: TLS? A local address has no public certificate, so phones show a warning.
  Recommended: record "not now".

### M6 Dropped root group
- `drop_privs` in the native library calls `setresgid` and `setresuid` but never
  `setgroups`. That library is git-ignored and built on the Pi.
- Recommended: call `os.setgroups` with only the needed groups in tracked Python,
  before `RGBMatrix` is constructed. Construction sites are `core/matrix_app.py`,
  `dsa_visualizations/native_matrix.py`, and upstream `samplebase.py`, which `sorts` and
  `system_info` use and which isn't tracked, so those two need the call before
  `process()`.
- FFT opens the audio device after the drop, so it needs `audio`. Audit the other
  programs, including the runtime-control socket, before choosing.

### M7 Program colors
- Sorting colors are `COLORS` in `my_programs/sorts.py`, plus fallback literals there
  and `base_color` in `visualize_sorts.py`. The base color is written twice.
- Follow Graph Traversal: `parse_render_config`, `resolve_render_config`, and a
  `ProgramFileSpec` in `registry.py`
  (steps: the archived `2026-11-24-program-colors-to-config-files.md` in the RGBMatrix_Agents history).

### M8 One file for FFT layer defaults
- Defaults are in `config/settings.py`, `core/layer_plan.py`, `core/analysis_plan.py`,
  `core/scaling.py`, and `config/weighting.py`. Some are literals in the descriptor.
- `config` can't import `core`, so the shared file belongs in `config`.
- Compare both lists first. Report any mismatch; don't pick a value silently.
- Regenerate with `python -m tests.test_fft_catalog --write`.

### M9 Resume the last FFT session
- Today the running layers live only in the child. With FFT stopped, the page starts its
  draft from the built-in catalog, so Launch sends the default layer. The FFT page is the
  only page that launches FFT (`fft_editor.js`, `setBaselineFrom` and `api.run`).
- web-control-refactor D-011 removed `runtime_state.json` because the dropped child can't
  write the state directory and presets replaced it. This milestone revisits that. The
  controller should own the file, following the atomic stores that already exist
  (`matrix_settings.py`, `state_files.py`).
- Audio source and analysis window are launch parameters, which presets deliberately
  don't hold (fft-analysis-window D-004). The saved session needs them, so it isn't a
  hidden preset and shouldn't use one of the 32 slots.
- Save only what the child accepted. A refused launch structure runs the default layer
  and reports `launch_error`; saving that would lose the real session. Likewise a missing
  custom theme runs as a fallback (`theme_fallbacks`), and saving the running snapshot
  would make the fallback permanent.
- A structure changes at launch and at each successful `structure.set`. The frame-rate
  sampler (`frame_rate.py`) also reads snapshots, but it polls, so a change just before
  a stop could be missed.
- Q: fill the page with the last session automatically, or offer a **Resume** button next
  to the default? Recommended: fill it automatically, with a clear way back to Default.
- Q: what should an API launch with no `structure` do? Recommended: keep the default
  layer, so scripts don't change.
- Q: should FFT also start by itself after a reboot? Recommended: no. The boot display
  shows how to connect, and M4 relies on it.
- Q: should it also restore which scene was loaded? That identity is per browser today.

### M10 Noise floor override
- The user's words: "Noise Floor for Bluetooth mode. Add a boolean to the analyzer that
  overrides noise floors, 'override noise floor as 0/no floor'." Read at `0746d3f`.
- Noise floors are layer settings today: `noise_floor_dbfs` and `floor_points`. They are
  compiled into each analysis plan's per-bar floor (`core/analysis_plan.py`,
  `floor_curve_dbfs` and `raw_noise_floor`) and subtracted in `core/audio.py`
  (`plan.bar_floor`). The setting's own range stops at -120 dBFS, so "no floor" isn't a
  value a layer can hold.
- The analyzer's own settings, `audio_source` and `analysis_window`, are launch
  parameters (`matrix_controller/definitions.py`), so changing one relaunches FFT, and
  scenes don't hold them (fft-analysis-window D-004).
- Q: does the override apply only with the Bluetooth source, or with either source?
- Q: a launch parameter like the other analyzer settings, or a live change? Live needs a
  new control path, and the floor is compiled, so layers would be recompiled.
- Q: does "no floor" mean subtracting exactly 0, or the -120 dBFS minimum? Recommended:
  exactly 0, as the request says.
- Q: what do the floor graph and floor controls show while overridden?
- M9's saved session holds the analyzer settings, so it must hold this one too.

## Deferred items

- [Deprecate `pillow-bulk`](../../roadmap.md#deprecate-pillow-bulk), from M2 (medium).
- [64 custom themes, and the running FFT's message size](../../roadmap.md#send-descriptions-once-not-with-every-status),
  from M3 (low; message size medium).
- [Quick item](../../roadmap.md#quick-items): "Separate IDs for layers inside scenes", from M3 (low).
- [Quick item](../../roadmap.md#quick-items): "Retire `000000`, then pair for private reads", from M5 (low).

## Scope change log

| Date | Change | Approved in |
| --- | --- | --- |
| 2026-12-02 | Project created from all eight quick items | user request, 2026-12-02 |
| 2026-12-02 | Added M9, resume the last FFT session; the final check became M10 | user request, 2026-12-02 |
| 2026-12-02 | Added M10, noise floor override (from the user's quick item, removed there); the final check became M11 | user request, 2026-12-02, [session 1](2026-12-02-1-scenes-and-layers/plan.md) |
| 2026-12-02 | M3 uses fixed theme IDs and display names instead of rewriting records; its outcomes and the M9 ordering rule changed to match | user approval, [session 3](2026-12-02-3-rename-custom-theme/plan.md) |
| 2026-12-22 | M7 drops Master Theorem: the program was removed from the source | user request, 2026-12-22 |
