# Colors and themes: rough plan

Status: rough plan, 2026-12-30. Color from notes (step 1), rotation inside one layer
(step 2), shared colors (step 3), the color map (step 4), and the Theme Maker's step A are
built. Steps 5 and 6 (detailed in [music-moves-colors.md](music-moves-colors.md)) and the Theme
Maker's step B are designed but not built, and each needs its own approval. The ideas are the user's unless marked *(added)*.

## Goal

Today each Evolvi Music layer names one theme and keeps it until someone edits the layer.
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
| Saved looks *(added)* | Save a rotation or a set of matched colors, as scenes save layers. *Built 2026-12-31 as moods ([ADR-0019](../../decisions/0019-moods.md)), with the music's part* | Rotation or matching |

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
| 3 | Shared colors, with layers taking a part (main, support, accent), from themes or a rotation. Built 2026-12-30 ([ADR-0015](../../decisions/0015-shared-colors.md)) | Rotation gives it something to coordinate |
| 4 | The dynamic source: points on a color map, transitions, and buttons, steered from the phone. Built 2026-12-30 on a page of its own ([ADR-0016](../../decisions/0016-color-map-steering.md)) | Its controls act on the shared colors |
| 5 | The music moves the points: loudness and tone color ([part A](music-moves-colors.md#part-a-slow-movement)), then notes and big moments ([part B](music-moves-colors.md#part-b-big-moments)), both built 2026-12-31 | Needs two small analyzers |
| 6 | Beat and BPM ([part C](music-moves-colors.md#part-c-beat-and-bpm)) | Built: a pulse, and big moments on the beat. Fades and rotation counted in beats aren't |

Step 2 can start inside one layer, but its state should be easy to move into the director.

Where this plan and the older audio analysis proposal (2026-12-27) disagree, for example
on which analyzer to build next, this one wins (the user's decision, 2026-12-30).

## Design for steps 3 to 6

Agreed in outline with the user, 2026-12-30. The pictures are mock-ups drawn for this plan,
not output of the program.

### Shared colors and parts (step 3)

Built; [ADR-0015](../../decisions/0015-shared-colors.md) has what was decided on the way.

The display has one set of shared colors. A layer joins by choosing a part, by hand:

*Changed 2026-12-30 by the user after using it: the parts are Colors 1 to 4, each Color 1 turned round the
wheel and nothing else. The table, the scheme list, and the picture show the first design.*

| Part | Colors | Meant for |
| --- | --- | --- |
| Main | The chosen theme, exactly | The main bars |
| Support | Related, darker and softer | What sits behind |
| Accent | Contrasting and bright | Small or quick things: solos, particles |

The parts are three more entries in the theme picker, so a layer needs no new setting,
any other theme keeps it independent, and particles can take a different part from their
bars. They can't be the source of the shared colors themselves.

Beside the layers, the structure gains the shared settings: the source (one theme, or a
rotation through several), the scheme, and the fade time. The scheme sets Support and Accent:

- **Same family:** the main hue at other brightnesses.
- **Neighbors:** hues close to it.
- **Opposite:** the accent comes from across the color wheel.

![Four themes, each with unmatched layers and with the three schemes](schemes.png)

What the picture shows:

- Support has to depend on how dark Main is. Ocean's lower half is about as dark as the
  mock-up's Support, and the bars sink into it. Main stays exact, so Support must move.
- A rainbow has no main hue, so all three schemes give the same result: Support is the theme
  dimmed, and Accent is near white.
- Album covers already give several matching colors; use those for the parts.

### The dynamic source (step 4)

Built, but for the small drift and the allowed colors; [ADR-0016](../../decisions/0016-color-map-steering.md)
has what was decided on the way.

Instead of a theme, Main can be built from points on a color map: hue around the wheel, and
strong to soft from the edge to the center. One point is the default. A second is optional:
the points then set the bottom and top colors and move independently.

![One and two points with the colors they give, and four ways to move between colors](points.png)

- **On the page:** tap a target, choose a time, and press Transition. The map shows where the
  points are now and where they are going. Buttons nudge them: warmer, cooler, softer,
  bolder, surprise me.
- **How a point moves:** around the wheel, dip through dark, or cut. Straight across is left
  out because opposite colors meet in gray.
- **Where it goes next:** a chosen point, a small drift, or a jump. A jump is random for now,
  but far enough away to be noticed. Later analyzers add reasons to jump and better targets.
- **Schemes as on Paletton** *(user, 2026-12-30, built)*: the parts, and the bars' top color, each
  follow from the main color as adjacent, triad, opposite, tetrad, or free, with a distance.
- **Three places** *(user, 2026-12-30, built)*, dragged along the colors' lines: how far up the bottom
  color is solid, where the two cross over, and from where the top color is.
- **Two points** may pass close to each other or end up opposite, where the bars' middle
  would turn gray. The gradient between them follows the wheel too.
- **Allowed colors** *(idea, not settled)*: hues to stay within, or keep out of. It would
  limit targets, drift, jumps, and calculated accents, but never an exact theme. The simplest
  form is one or more arcs marked on the map.

Steering sends small commands (go to a point, nudge, set the influence, choose a scheme)
instead of the whole structure. That needs an ADR, because of ADR-0005. A simpler page for
everyday use can come later and send the same commands.

### The Theme Maker: making themes on the Color Driver page

Step A is built, 2026-12-30; step B is not. First designed as a page of its own. While it was
built the user decided on one page: the wheel on top, and above it a choice of what it
colors, the display or a theme. The user's idea: it works like [Coolors](https://coolors.co): choose or lock some
colors and generate the rest. The top color can be generated as on Paletton.

![The first mock-up with a saved theme, a triad with one color locked, and a top that fades to white](theme-maker.png)

The picture is from a working mock-up that uses the driver's real wheel code. Its bars are simulated.

| | On the display | A theme |
| --- | --- | --- |
| For | Moving colors while the music plays | Making a theme to keep |
| Result | The run's colors, or a scene | A saved custom theme |
| Starts from | One main color and a scheme | A list of colors, some locked |
| Needs Evolvi Music running | Yes | No, but for Live |

**On the page**

- **Colors:** a list that runs up the bars like the theme does, beside simulated bars. Each color
  has a lock and a handle to move it. Two to 16 colors, the format's limit, or eight
  with hard steps.
- **Generate:** fills every color that isn't locked. It is right below the colors with Undo and Redo
  *(user; it floated at the bottom of the screen before)*; on a computer the space bar does it too.
- **One color:** the wheel shows every color as a numbered dot; the chosen one also has its shade
  on the disc. A color code can be typed. Each color's place is a number in the list, as in the
  old editor, and a dot to drag beside the bars.
- **What Generate makes:** the driver's schemes, or any; the top color from the bottom one (white, one
  hue, adjacent, triad, opposite, or any); and the shades (deep to bright, all bright, mixed).
- **Order** *(user, after trying it)*: the wheel never moves, and has a legend; then the colors, how they
  lie on the bars, what Generate makes, Save, and last the other themes, in a folder for each category.
- **Start from:** blank, a copy of a theme made of color stops, or one of the display's colors, which
  **Save as theme** beside its line in the driver saves at once.

**How Generate chooses**

1. The first locked color sets the hue. With none locked, the hue is random.
2. The scheme gives the hues, spread in order up the bar. Shades follow the chosen rule.
3. It makes 40 tries and keeps the best: neighbors must differ, and must not turn gray where they blend.
4. Opposite hues always blend through gray, so with three or more colors one goes between them.

A theme edited by hand can still have a gray blend. The page says so and offers a color between.

**What it changes**

- The file format stays the same: colors are stops, and hard steps are stops in pairs.
- Evolvi Music's Custom themes section became links, so that no setting is in two places.
  The page does all that section did: rename, copy, delete, overflow, category. On 2026-12-31 the
  section moved to the Color Driver page (the user's wish), where a theme can be edited or set as Color 1.
- Both parts share the page's one wheel (`color_wheel.js`). A theme has a
  darker range (light from 0.2, not 0.4), because the built-in themes start that dark.
- A saved color keeps its exact channels until someone moves it, as the map can't hold every color.
- The driver called hot pink (`#ff2e88`) red. Both now call it pink.

**In two steps**

| Step | Build | Why apart |
| --- | --- | --- |
| A | The page, saving to the themes file | Page work only; the running FFT doesn't change |
| B | Live on the panel, and saved themes that work without restarting Evolvi Music | FFT reads themes only when it starts, so both need a new small command, and an addition to ADR-0016 |

Until step B, a new theme shows after the next start, as now. Live would change only the
layers that have a part of the shared colors, and end when the page closes.

### The music moves the points (steps 5 and 6)

The build plan, in three parts, is [music-moves-colors.md](music-moves-colors.md).

The user sets a **home** for each point, and the music moves the colors around it. A music
influence setting says how far; zero is not at all. A tap on the map moves home, so the
music and the hand don't compete. After a big jump the colors drift back to home. In **free
roam**, an option, the place they jumped to becomes home.

| Music | Effect | Speed | Analysis |
| --- | --- | --- | --- |
| Loudness | Bolder or softer | Seconds | Level exists; needs smoothing |
| Loudness shift (a drop, a chorus) | A jump, or another accent | Occasional | Small detector, not built |
| Tone color | Warmer or cooler | Slow drift | Small analyzer, not built |
| Notes | Lean toward the note's hue | Seconds | Built |
| Beat | A short accent pulse, or the moment of a cut | Each beat, limited | Built ([ADR-0021](../../decisions/0021-beat.md)) |
| BPM | Drift speed, and fades counted in beats | Slow | Not built |
| New song | A new home, or the cover's colors | Per song | Built |

**Freeze** *(user, 2026-12-30)*: a button that stops the automatic changes where they are. With it, a
color that comes by can be kept with the **Save as theme** beside it, which is built.

With two points, each can follow something different, such as bass for the bottom and high
notes for the top *(added)*.

## What the design must respect

- **Settings are bounded.** A layer's settings hold at most 64 fields and 51 are used,
  so shared color settings belong beside the layers in the structure, not in each layer.
  The launch structure must also fit 64 KiB, and 16 layers at their longest already use
  62.2 KB, so the shared settings must be small or that limit must rise. The running snapshot
  must fit 128 KiB.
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

## Decided by the user, 2026-12-30

- Parts chosen by hand for each layer, first three. Schemes with four colors, asked for later the
  same day, added a second accent.
- Main is exactly the chosen theme. The dynamic source is a separate mode.
- One point by default, with an optional second so bottom and top move independently.
- Smooth moves aren't always wanted: colors may also jump to a random or chosen point.
- The colors return home after a jump; free roam is an option.
- Steering survives an edit, not a restart; a scene keeps it. It has a page of its own.
- Colors have numbers, not roles. What changes a color behind the scenes should be little, and
  have a control.
- Steering and making themes share that page, with the wheel on top.

## Open questions

1. What form should allowed colors take, and are they wanted?
2. Should each color have a shade of its own, set on the disc? Now all share Color 1's.

## Related

[Notes](../../decisions/0013-notes.md) ·
[analysis per layer](../../decisions/0012-analysis-per-layer.md) ·
[song lookups](../../decisions/0011-song-lookups-from-the-pi.md) ·
[how themes work now](../../internals.md#themes)
