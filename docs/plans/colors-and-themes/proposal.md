# Colors and themes: rough plan

Status: rough plan, 2026-12-30. Color from notes (step 1) and rotation inside one
layer (step 2) are built; each later step needs its own approval and design. The ideas are the user's unless marked
*(added)*.

## Goal

Today each Music FFT layer names one theme and keeps it until someone edits the layer.
The goal is color that changes by itself, follows the music, works across layers, and can
be steered from the phone.

## Ideas

| Idea | What it does | Needs |
| --- | --- | --- |
| Color from the music | The notes sounding set the hue | Notes (built) |
| Rotate themes | Moves through a chosen list, after a time or at a new song | Fades between themes; song change needs Song recognition on |
| Pick by music | Notes, tempo, loudness, or tone choose the theme or its speed | Notes (built); tempo and tone color (not built) |
| More dynamic themes | Colors that drift, breathe, or move with a beat | Beat, for those that follow it |
| Layers that match | Layers respond to each other and stay complementary | One place that knows every layer's colors |
| Steering | Phone controls that push the colors live: hue, warmth, speed, next, hold | A quick message to the running program |
| Calm and busy *(added)* | Quiet passages lose saturation, loud ones gain it | Loudness over a few seconds |
| Saved looks *(added)* | Save a rotation or a set of matched colors, as scenes save layers | Rotation or matching |

## The shape

A theme today is three things in one. Keeping them apart lets the ideas share parts:

1. **Colors:** a short list of color stops, plus those for overflow.
2. **Placement:** where they go: up the bar, across the panel, or both.
3. **Driver:** what changes them: nothing, a clock, the song, the notes, a beat, or the phone.

The album themes already work this way: the song finder is the driver, and the theme fades
its color tables to the new colors (`themes/album.py`). So the plan is to share that fade
and add drivers. Later, one **color director** per running FFT holds what layers have in
common: the current colors, the rotation, and the steering. Layers take a part from it
(main, support, or accent), or keep their own theme as now.

## Order

| Step | Build | Why here |
| --- | --- | --- |
| 1 | Color from notes, on a fading theme base shared with the album themes. Built 2026-12-30 ([ADR-0014](../../decisions/0014-color-from-notes.md)) | Asked for; its fade is reused by every later step |
| 2 | Rotation: a list, a time, and an optional change at a new song. Built 2026-12-30 inside one layer (`themes/rotation.py`) | Needs no new analysis |
| 3 | The color director, with matching layers | Rotation gives it something to coordinate |
| 4 | Steering from the phone | Its controls act on the director |
| 5 | Pick by tempo, beat, and tone color | Waits for those analyzers |

Step 2 can start inside one layer, but its state should be easy to move into the director.

Where this plan and the older audio analysis proposal (2026-12-27) disagree, for example
on which analyzer to build next, this one wins (the user's decision, 2026-12-30).

## What the design must respect

- **Settings are bounded.** A layer's settings hold at most 64 fields and 51 are used,
  so shared color settings belong beside the layers in the structure, not in each layer.
  The launch structure must also fit 64 KiB, and the running snapshot 128 KiB.
- **Edits restart dynamic colors.** An edit rebuilds each layer's theme; bars, peaks,
  particles, and note colors carry over, other theme state doesn't. Rotation survives an edit; steering must too.
- **Steering and whole-structure updates.** [ADR-0005](../../decisions/0005-whole-structure-updates.md)
  allows only complete structure changes, one at a time. Dragging a slider that way may be
  too slow, and would restart the colors. A small steering message would need an ADR.
- **Not every pair of themes can fade.** Two that run the same way blend as color tables.
  One that runs up and one that runs across don't, and `dynamic_lateral_gradient` runs
  both ways. Those dip through dark.
- **Frame time.** Bars draw quickly because most gradients run one way (`gradient_axis`).
  Colors should change in steps, as album fades do, not be recomputed for each pixel.
- **Readability.** Matched colors must stay distinct where layers overlap, and none may be
  too dark for the panel.
- **Flashing.** Beat-driven color should shift hue, not flash brightness, and large changes
  should stay under three a second, the usual limit for photosensitive viewers.

## Open questions

1. Does matching change the layers' colors, or only suggest colors on the page?
2. When rotation, the music, and a hand on the phone disagree, who wins? Suggested: the
   phone, for a while, then back to automatic.
3. Does rotation belong to each layer or to the whole display? Suggested: the display, with
   a layer able to opt out.
4. Is steering remembered after a restart, or only when saved as a look?

## Related

[Notes](../../decisions/0013-notes.md) ·
[analysis per layer](../../decisions/0012-analysis-per-layer.md) ·
[song lookups](../../decisions/0011-song-lookups-from-the-pi.md) ·
[how themes work now](../../internals.md#themes)
