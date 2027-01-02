# Architecture decision records

Decisions that shape the code across projects. Each record gives the context, the
decision, its consequences, and the evidence. A superseded record stays, marked with
what replaced it.

| ADR | Decision | Status |
| --- | --- | --- |
| [0001](0001-single-process-fft-runtime.md) | The FFT runtime is one process; no separate matrix process | Accepted 2026-11-20 |
| [0002](0002-compiled-hot-path.md) | Compile modular configuration into a concrete per-frame plan; no general compositor | Accepted 2026-11-19 (supersedes the November 17 refactor design) |
| [0003](0003-one-capture-one-transform.md) | One audio capture and one FFT per process; ranges are per-layer projections | Accepted 2026-11-22; amended by 0012 |
| [0004](0004-direct-backend-default.md) | `direct` is the default backend; `pillow-bulk` is explicit and deprecated | Accepted 2026-11-19; amended 2026-12-16 |
| [0005](0005-whole-structure-updates.md) | FFT changes are whole `structure.set` documents applied between frames | Accepted 2026-11-23 |
| [0006](0006-lan-control-access.md) | Visualization control is open on the trusted LAN until a security update | Accepted 2026-11-23; revised 2026-12-27 |
| [0007](0007-pi-deploys-by-commit.md) | The Pi runs exact commits deployed from the Mac; checks gate from the Mac's tools | Accepted 2026-11-20 |
| [0008](0008-docs-in-source-repo.md) | Agent docs, plans, and workflows live in this repository; `devgit` is retired | Accepted 2026-12-22 (supersedes the 2026-11-20 companion-repo split) |
| [0009](0009-private-program-files.md) | Personal data reaches a program only through a private program file, never argv or the status | Accepted 2026-12-27 |
| [0010](0010-third-party-hosts-from-the-phone.md) | Third-party hosts are fetched by the phone; only that page's CSP names them | Accepted 2026-12-27 |
| [0011](0011-song-lookups-from-the-pi.md) | The album-art layer's helper process looks songs up online from the Pi; nothing else there does | Accepted 2026-12-30 |
| [0012](0012-analysis-per-layer.md) | A bars layer can choose its own analysis, on the one capture; at most five FFTs per tick | Accepted 2026-12-30 (amends 0003) |
| [0013](0013-notes.md) | The 12 notes are one shared reading of a spectrum; a bars layer shows them as a projection | Accepted 2026-12-30 |
| [0014](0014-color-from-notes.md) | Themes can follow the notes, with hues round the circle of fifths | Accepted 2026-12-30 |
| [0015](0015-shared-colors.md) | Layers can share one set of colors by taking a part: Color 1 to Color 4 | Accepted 2026-12-30 |
| [0016](0016-color-map-steering.md) | Colors can come from a color map with schemes, steered with a small message | Accepted 2026-12-30 (an exception to 0005) |
| [0017](0017-music-moves-the-colors.md) | The music shifts the color map, read from one small bar view | Accepted 2026-12-31 |
| [0018](0018-big-moments-and-staying.md) | Big moments move the colors, and each effect comes back or stays | Accepted 2026-12-31 (extends 0017) |
| [0019](0019-moods.md) | Moods save the colors and their movement without the layers | Accepted 2026-12-31 (how they are saved: see 0033) |
| [0020](0020-big-moments-to-new-colors.md) | Big moments can go to new colors, by chance or to a mood | Accepted 2026-12-31 |
| [0021](0021-beat.md) | The beat is followed as chances of tempo and place, and moves the colors a little | Accepted 2026-12-31 |
| [0022](0022-colors-wander-or-jump.md) | The colors can wander or jump by themselves | Accepted 2026-12-31 |
| [0023](0023-rolling-average.md) | A rolling average across the columns in place of the spread | Accepted 2026-12-31 |
| [0024](0024-drums-and-held-sounds.md) | A bars layer can listen to only the drums or only the held sounds | Accepted 2026-12-31 |
| [0025](0025-music-automata-factions.md) | Music automata are factions of cells on one board, fed by the notes | Accepted 2027-01-01 |
| [0026](0026-automata-frequency-ranges.md) | Music automata can be based on frequency ranges, and cells can live forever | Accepted 2027-01-01 |
| [0027](0027-automata-bursts.md) | Music automata can save up the music and let it out in bursts | Accepted 2027-01-01 |
| [0028](0028-automata-on-the-beat.md) | The generations of Music automata can come with the beat | Accepted 2027-01-01 |
| [0029](0029-automata-gravity.md) | Gravity can move the cells of Music automata down, like rain | Accepted 2027-01-01 |
| [0030](0030-one-noise-floor-calibration.md) | One button measures the room and sets every layer's noise floor at once | Accepted 2027-01-01 |
| [0031](0031-noise-floor-from-the-room.md) | A layer's noise floor comes from the room, unless it has its own | Accepted 2027-01-01 |
| [0032](0032-notes-layer-type.md) | Notes are a layer type: a grid of letters, bars, or a music staff | Accepted 2027-01-01 |
| [0033](0033-one-library-with-links.md) | Scenes, layers, and moods are in one library, and scenes follow them | Accepted 2027-01-01 |

## Conventions

- Add a record for a decision that constrains future work beyond one project:
  process topology, data-plane rules, public contracts, security posture, tooling.
  Project-level choices stay in the project's `plan.md` and `STATE.md`.
- Number sequentially; never renumber. To reverse a decision, add a new record and
  set the old one's status to `Superseded by NNNN`.
- Citations like "web-control-refactor D-015" name a numbered decision in a project's
  records, which are only in git history. [history.md](../history.md) says where, and lists the
  ones still in force that have no ADR.

Template:

```markdown
# NNNN: <decision>

Status: Proposed | Accepted YYYY-MM-DD | Superseded by NNNN
Source: <project and decision IDs>

## Context
## Decision
## Consequences
## Evidence
```
