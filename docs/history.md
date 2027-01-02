# What has been done

Every project so far, newest first, with its outcome, the commit it ended at, and the decisions that still hold and aren't in a
[decision record](decisions/README.md). What the programs do now is in [programs.md](programs.md) and [analyzers.md](analyzers.md);
numbers from the Pi are in [benchmarks/](benchmarks/README.md); what is left is on the [roadmap](roadmap.md).

**Looking up a cited decision.** Docs and code cite project decisions such as "web-control-refactor D-015". The plans and session records
that hold them are only in git history:

| Projects | Where |
| --- | --- |
| quick-items, always-on-network-watcher, colors-and-themes, audio-analysis-expansion | This repository: `git show 22b545a:docs/plans/<project>/...` |
| library-refactor | This repository: `git show fa5d5ca:docs/plans/library-refactor/...`, with the mock-up |
| flight-tracker | This repository: `git show c717233:docs/plans/flight-tracker/...` |
| All earlier ones, under "November" and "December, to the 22nd" below | The private, retired `RGBMatrix_Agents` repository at `f7b21c1`, in `plans/archive/` |

## Evolvi Music: the Library (2027-01-01)

**library-refactor** (`fa5d5ca`)

- One file holds the saved scenes, layers, and moods. Scenes follow their saved layers and mood, or have versions of their own, with the same three buttons for
  all of them: Update, Save as new, and Revert ([ADR-0033](decisions/0033-one-library-with-links.md)).
- A Library page with folders, search, and small pictures, which puts things on the panel at once.
- Noise floors come from the room, unless a layer has its own ([ADR-0031](decisions/0031-noise-floor-from-the-room.md)).
- Notes became a layer type of its own: a grid, bars, or a music staff ([ADR-0032](decisions/0032-notes-layer-type.md)). Bars only show frequencies.
- The words are in the [glossary](glossary.md): Mood 1 to 4 became Color 1 to 4, and the layer types have plain names. The stored IDs are the same.
- Decided by the user: start from new. Nothing saved before was moved over; the Pi's two old files were deleted after the user saw the list, with copies in
  `~/rgb-matrix-evidence/library-clearout-20270101/`. New parts get their lasting names at once (D-014).

## Evolvi Music: sound and colors (2026-12-27 to 12-31)

**Hearing more** (audio-analysis-expansion)

- Overlapping, separate, or per-frequency analysis windows, a 256-sample step, and 256-sample microphone blocks. Each layer can have an analysis of
  its own ([ADR-0012](decisions/0012-analysis-per-layer.md)). The math and a comparison: [case study](case-studies/overlapping-fft-windows.md).
- Readings beside the bars: the 12 notes, loudness and tone, big moments, the beat, and drums apart from held sounds
  (ADR-0013, 0017, 0018, 0021, 0024).
- A rolling average across the columns in place of the spread ([ADR-0023](decisions/0023-rolling-average.md)), and Default, Flat, and
  Balanced shapes for the weighting.
- Scored through the Pi's own microphone: 16 songs for the drums and held sounds, and the noise floor before and after calibration.

**Colors that move and match** (colors-and-themes)

- Colors from the notes, themes that rotate, and shared colors that a layer joins by taking Mood 1 to Mood 4 (ADR-0014, 0015).
- The Colors page: a wheel with schemes, handles on each color's line, and the Theme Maker, which generates colors round the locked ones (ADR-0016).
- Moods, which save the colors and their movement; the music, big moments, and the beat move them, or they wander or jump by themselves (ADR-0017 to 0022).
- Decided by the user: one page for steering and for making themes, with the wheel on top. Colors have numbers, not roles. What changes a color
  behind the scenes should be little, and have a control. Smooth moves aren't always wanted.

**Layers and speed**

- Particles on the bars: gravity 3, a theme and radius of their own, and fading out once settled. Also a clock layer, and the cover of the
  song that plays, with four themes from it, behind a switch that is off at first ([ADR-0011](decisions/0011-song-lookups-from-the-pi.md)).
- Three and four layers went from 67–95 to about 134 FPS: one NumPy call for all bars, bars drawn as lines, and an adaptive pause, now the
  default ([measurements](benchmarks/2026-12-30-multi-layer-frame-rate.md)).
- Up to 16 layers, 64 settings each, and a 128 KiB message between the service and the program.
- Tried and dropped: catching up on skipped sound blocks (the panel lost frames), and 128-sample blocks (no gain).
- "Evolvi Music" replaced "Music FFT" wherever the name is shown.

## Programs and control (2026-12-02 to 12-29)

**always-on-network-watcher** (12-28 to 12-29, `ce1fbc0`)

- The controller scans the network every 60 s whatever is on the panel, and alone writes the device history. A Network page and an optional alert when a device joins.
- D-001, D-002: one thread in the existing controller, no second root service; scans never overlap. D-003: nothing takes over the panel unless the
  alert is on (D-010). D-005: the history is never reset, and a file that can't be read is reported.
- Never run `43fe7e6` with the alert on: it loses Evolvi Music's layers. `ce1fbc0` fixed that.

**flight-tracker** (12-26 to 12-27, `c717233`)

- The flights near home from adsb.lol and adsbdb, with a phone page, radar, street map, and place search (ADR-0009, 0010).

**quick-items** (12-02 to 12-27; what wasn't built is on the [roadmap](roadmap.md#asked-for-by-the-user-not-built))

- Saved pages are **scenes** and saved layers **layers** (`0746d3f`). D-001: only the words changed; stored kinds, routes, and error codes still
  say preset, so old records and rollbacks work. D-003: a layer inside a scene is reused only after saving it by itself.
- A saved layer can be updated in place (`df00618`). D-004 to D-008: the save form picks the target, a target that changed meanwhile is never
  overwritten, and the name, description, and category stay.
- Custom themes have a fixed ID and a display name that may repeat (`abcfbea`, D-016 to D-019), so renaming one touches no scene.
- The setup Wi-Fi password is three short words, shown on the panel only while the setup network is up (`2d4823f`, `b91e258`). D-020 to D-024: text, no
  QR code; the setup network doesn't replace a running program.
- The controller answers only to its own names (`40bf860`, D-025 to D-029, [ADR-0006](decisions/0006-lan-control-access.md)).
- Master Theorem was removed (`7b194d4`).

## December, to the 22nd

- **Docs moved into this repository** (12-22, `6b3085f`, [ADR-0008](decisions/0008-docs-in-source-repo.md)).
- **auto-noise-floor** (12-22, `52464d1`): one button measures the room and fits a floor curve for a layer, or for all. D-004 to D-010: it edits only the
  draft, and Send applies it. D-008: floor points reach ±100 dB. D-011: 5 dB of headroom.
- **music-automata** (12-22, `1d1376b`): three Brian's Brain colonies as a layer, which brought the pluggable layer types. An exploratory step
  that gave way to the factions of 2027-01-01 ([ADR-0025](decisions/0025-music-automata-factions.md)).
- **network-watcher** (12-19 to 12-20, `3f8865d`): device count, arrival cards, iPhones, and history on the panel.
- **cellular-automata** (12-16 to 12-18, `c1111f5`): six automata with live pause, step, and editing. Its speed was never measured.
- **agent-doc-checks** (12-16): rules in the docs became tests, for import boundaries, forbidden calls, generated files, and paths, and a hook refuses
  AI attribution in commits. A check replaces prose only after it has failed on a planted violation.
- **Clean-up of pending ideas** (12-02): see [Considered and dropped](#considered-and-dropped).

## November

- **fft-authoring-workflow** (11-29, `741a367`): categories, layer sections, harmony tools, and the Library. Which scene is loaded is remembered by each browser and
  never guessed (D-001, D-016). Deleting a theme or a scene never deletes something else.
- **fft-analysis-window** (11-29, `f6d65bc`): windows of 512 to 8192 samples. D-004: scenes hold no Analyzer settings.
- **fft-frequency-projection** (11-28, `79dbe52`): log or linear scale, a noise floor curve, the level meter, and brightness for each layer. D-012: no control for bars that overlap in frequency.
  D-017: brightness only dims.
- **fft-themes** (11-27, `08db348`): themes from color stops, and custom themes saved on the Pi. A missing theme falls back to `ocean`, with a note.
- **fft-live-fps** (11-27, `796a6e3`): live counters that allocate nothing, and the Telemetry page.
- **fft-level-controls** (11-27, `170716e`): gain, auto level, a floor in dBFS taken off before the weighting, response curve, and ways to combine bins. Times are in seconds.
- **web-control-refactor** (11-25, `67632ae`): a phone page for each program, editing first and then sending, presets on the Pi, and Bluetooth pairing. Still binding:
  - D-013: the pairing code `000000` always works, and the pages never mention it.
  - D-015: changes to the layers are whole documents ([ADR-0005](decisions/0005-whole-structure-updates.md)).
  - D-035: one set of matrix settings for all programs.
  - D-036: control is open on the LAN, and requests from other websites are refused.
  - D-062: nothing that belongs to one program is in the general status.
- **fft-modular-runtime** (11-20 to 11-22): ordered layers on one capture, changed between frames. A separate process for the matrix was measured and rejected
  ([ADR-0001](decisions/0001-single-process-fft-runtime.md)).
- **bluetooth-audio-input** (11-21, `cfb00c9`): a phone's Bluetooth sound as input. Device names never cross the API, and no source silently replaces another.
- **test-telemetry-infra** (11-20, `8c6bd7d`): the Mac test environment, telemetry, and deploying exact commits to the Pi ([ADR-0007](decisions/0007-pi-deploys-by-commit.md)).
  Evidence on the Pi is never pruned automatically.
- **First FFT refactor** (11-17 to 11-18): rejected after a comparison on the same hardware, 36–70 FPS against 94
  ([what went wrong](benchmarks/2026-11-18-fft-refactor-regression.md)). The next attempt went in small steps, each measured
  ([direct or Pillow](benchmarks/2026-11-19-output-path-direct-vs-pillow.md)).

## Before the projects (2025-10 to 2026-11)

- 2025-10: the first sorting visualizations, and the Game of Life.
- 2026-01 to 04: the music visualizer, its first themes, peaks, shadows, and two layers.
- 2026-10 to 11: the web service and its systemd unit, the fallback Wi-Fi with its setup page and recovery button, pairing by boot code, the first phone forms, and
  Graph Traversal. Python stays, with the native matrix driver.

## Considered and dropped

Decided by the user, mostly in the clean-up of 2026-12-02. Don't propose these again without a new reason.

- **Evolvi Music:** handling a lost audio source (a relaunch is the accepted recovery), a longer FFT than the window (no real detail added), adjusting the floor to the
  window by itself, a debug layer, detecting empty bars, levels linked across layers, copying a settings group to all layers, mirrored or flipped layers, defaults
  set by the user, a blur shape for the spread, and a theme search.
- **Pages:** changes that apply while editing. Edit first, then send, stays; only the Colors page steers live.
- **Controller, low risk on a one-person Pi:** run IDs that start at 1 again with the service, deeply nested state files, refetching the matrix settings on each poll, and saving a
  program file over a change made elsewhere.
- **Tools:** the terminal launcher ignores the matrix settings saved on the web. Checks of Bluetooth sound at every window size.
- **Workflow:** a Git worktree for each session, and a copy of the Pi's archives on another machine.
