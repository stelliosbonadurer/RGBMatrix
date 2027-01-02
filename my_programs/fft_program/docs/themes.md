# Themes Guide

Themes control the colors used to render the visualization.

## Available Themes

`ocean` is the default.

| Theme | Description | Best For |
| ----- | ----------- | -------- |
| `ocean` | Deep blue → Cyan → White | Calm, ambient; the only theme the `pillow-bulk` backend accepts |
| `warm` | Red → Orange → Yellow | Acoustic, general use |
| `forest` | Dark green → Bright green → Yellow | Nature vibes |
| `autumn` | Deep brown → Burnt orange → Golden yellow | Mellow |
| `rainbow` | Full spectrum by column position | Colorful displays |
| `dynamic` | Animated hue cycling, same color across columns | Shows, ambient |
| `dynamic_lateral_gradient` | Animated hue cycling that drifts across columns | Shows, ambient |
| `blossom` | Deep rose → Pink → Blush | Soft, warm pink |
| `amethyst` | Indigo → Violet → Lavender | Cool, deep purple |
| `aurora` | Emerald → Teal → Violet | Northern lights, cool multi-hue |
| `vu_meter` | Green → Yellow → Red | Classic audio level meter |
| `moonlight` | Dim slate → Silver-blue → White | Neutral, calm, or under a colorful layer |
| `vice_pink` | Hot pink, dark → light | One layer of a multi-layer Miami look |
| `vice_orange` | Sunset orange, dark → light | One layer of a multi-layer Miami look |
| `vice_purple` | Violet, dark → light | One layer of a multi-layer Miami look |
| `vice_teal` | Ocean teal, dark → light | One layer of a multi-layer Miami look |
| `vice_city` | Purple → Pink → Orange → Peach by height | Single-layer Miami sunset |
| `vice_skyline` | Teal → Purple → Pink → Orange across columns | Single-layer Miami skyline |
| `album` | The playing song's cover: its most used colors, dark → bright | Matching the music |
| `album_vivid` | The cover's most colorful colors, even small ones | Dull covers with an accent |
| `album_contrast` | The cover's two most different colors | Two-tone looks |
| `album_skyline` | The cover's main colors across columns | Covers with several colors |
| `notes` | The color of the strongest note playing now, dark → bright | Following the melody or bass |
| `notes_chord` | Each note playing now side by side, wider when louder | Seeing what a chord is made of |
| `notes_each` | The 12 note colors left to right, C to B | Notes layers, which begin with it |

The `album*` themes change with each song, over about a second, with or without an
album-art layer. They need ShazamIO on the Pi and the Song recognition switch (under
Analyzer; choosing one asks), and send Shazam an audio fingerprint while
a visible layer (its bars or its particles) uses one; see
[Album art layer](visualizers.md#album-art-layer). They show `ocean` until the first song
is found and keep the last song's colors through silence and misses. A black and white
cover gives grays.

The `notes*` themes give each of the 12 notes its own color, going round the circle of
fifths: C red, G orange, D yellow, A lime, E green, B cyan, F♯ light blue, C♯ blue, G♯
indigo, D♯ violet, A♯ magenta, F pink. Notes a fifth apart sound related and look related.
`notes` and `notes_chord` follow the music, mostly there 0.3 s after a note starts, need no
internet or switch, and keep their last colors through silence and drums. They show
`ocean` until the first note. `notes_each` doesn't move; it is for
Notes layers. Why it works this way:
[ADR-0014](../../../docs/decisions/0014-color-from-notes.md).

The `vice_*` themes use the GTA VI Miami-sunset palette (approximate hex values in
`themes/palettes.py`). Each single-color `vice_*` theme stays in its own hue, and its
overflow layers brighten toward white, so stacked layers stay distinct. Use one per
layer, for example pink, purple, and teal for three layers, adding orange for a fourth.

## Rotating Themes

Under a bars layer's **Appearance**, turn on **Rotate themes** and add up to eight themes. The
layer shows its Theme first, then the list in order, then starts again.

- **Change:** after a time (5 s to an hour), at a new song, or whichever comes first. New
  songs need Song recognition. They are named from the sound, so the change comes several
  seconds into the song, or up to about a minute in if there was no gap before it.
- **Theme fade:** 0 to 10 s. Two themes whose colors run the same way, up the bars or across
  them, blend. Any others dim to dark and back.
- Album and notes themes can be in the list. An album theme there keeps Song recognition
  working while the layer shows, also between its turns.
- An edit keeps the rotation's place, but picking another Theme shows that one at once.
- Each layer rotates by itself, and a theme of the particles' own doesn't rotate.

## Mood Colors

Layers can share one set of colors, so they match. Give each layer a theme from the **Mood
Colors** group, then set the colors on the **Colors** page (the Color Driver, in the bar at the top)
while Evolvi Music runs. There **Color 1** comes **from a theme** or **from the wheel**. The **Mood Colors** section
of the main page says what they are; there they only change with a scene.

| Theme | Colors | Meant for |
| --- | --- | --- |
| Color 1 (`display_color_1`) | The theme or the wheel's color, exactly | The main bars |
| Color 2 (`display_color_2`) | The same, turned round the color wheel | Another layer |
| Color 3 (`display_color_3`) | The same, turned the other way or to the opposite | Another layer |
| Color 4 (`display_color_4`) | A fourth, in schemes that have one; else the same as Color 3 | Another layer |

The names in brackets are what scenes and the API store.

- **Scheme** says how far Colors 2 to 4 are turned from Color 1. Each keeps Color 1's strength and
  light at every place, and nothing else changes them. For one that is dimmer, such as a layer
  that sits behind, lower that layer's Brightness.
  - One hue: all are Color 1.
  - Adjacent: Color 2 on one side of Color 1 and Color 3 on the other.
  - Opposite: the others from across the color wheel.
  - Triad: Colors 2 and 3 on either side of the opposite.
  - Tetrad: two pairs of opposites, so all four differ.
  - Free: where they were put on the wheel.
- **Angle**, right below the scheme, is how far apart its hues lie; below 0 mirrors it. **Enable Color 4**
  gives Adjacent and Triad the opposite as Color 4; without it, it is the same as Color 3.
- A theme's dark places stay dark, and dark yellow looks olive.
- With Color 1 from a theme, a change there shows on the panel at once. The lines below it show the
  four colors; for a theme drawn by code, such as an album's, they show a sample.
- **Rotate themes** works as in a layer, but every layer with a part changes together. Those
  layers don't use their own rotation.
- Any theme can be shared, album, notes, and custom ones too.
- Particles can take another part than their bars.
- The page's swatches of Colors 1 to 4 show what they are now, also after steering on the Color Driver page.
- **Quick Change**, a section of the main page, lists the theme of every layer that shows, and of particles that have
  their own, with the top layer first. Picking one there is the same as in the layer itself, so it
  waits for the button at the bottom of the page. Layers without a theme, such as Album Art, aren't listed.

Why it works this way: [ADR-0015](../../../docs/decisions/0015-shared-colors.md).

### Color Driver

With Color 1 **from the wheel**, the shared colors come from a color map instead of a theme. Going to
a theme and back keeps the color where it was steered.

- **Wheel:** the ring has the hues, with a dot for each color (1 to 4), and T for the top of
  Color 1's bars; a legend under the wheel names them, and can be closed. The disc has the shade of all of them: softer to
  stronger from left to right, bright to deep from top to bottom. Tap a color or drag a dot. Dragging
  Color 2, 3, or 4 changes the angle; one that the scheme fixes turns the whole wheel.
  On a phone only the dots can be dragged; a swipe that starts anywhere else on the wheel scrolls the page, as does
  one up or down over a line's handle or a slider.
- **The lines** show each color from the bottom of the bars to the top, with three handles to drag, or places
  from 0 to 100 to type. The bottom color is solid up to the left handle and the top color from the right
  one. The middle one is the crossover, where they are mixed half and half; it keeps its share of the way when
  an end moves. **Even blend** puts them back.
- **The chain** beside each color links it to the others: linked colors share their handles and Gradient,
  as all of them do at first. Tap it, and that color keeps what it has but gets settings of its own; tap again, and it
  takes the linked ones' settings. Both act at once.
- **Save as theme**, beside each line, saves that color at once as a custom theme, named after
  its colors, and offers to open it. Like any new theme it shows from the next launch.
- **Live**, right below the wheel: the panel follows your finger, without the Transition button.
- **Scheme** and **Top of the bars** are chosen the same way. The top can be the same color, fade to
  white, follow the bottom in a scheme, or be free, with a color and shade of its own. The scheme
  turns bottom and top together for the other colors.
- **White at the top**, with a white top, says how white it gets, from 10 to 100 %. Less leaves
  it a paler and brighter color of the bottom's hue.
- **Darker at the bottom** dims the foot of the bars, up to 60 %. Off, a bar has its dot's color all the
  way down.
- **Transition:** what you pick waits for the button. The time and way, under **Fine tune**, count for Shuffle, Random, Reset, and moods too: Around goes
  through the hues between, Through dark dims and comes back, Cut changes at once. Until you press it the pick
  waits, also when you leave the page and come back, as long as Evolvi Music keeps running.
- **Shuffle**, below the wheel, goes to random colors at once that fit the scheme: Color 1 gets a clearly different
  hue and a shade that is neither gray nor very dark, and the others follow at the angle that is set. With the
  Free scheme every color gets a hue of its own from all round the wheel, and so does a free top.
- **Random** takes any colors at all, soft and dark ones too, each by itself. The scheme becomes Free.
- **Reset** goes back to the colors of the launch, or of the scene or mood that was loaded last.
- **Follow the music** lets the music move the colors round where you put them, as far as
  **Music influence** says, in percent and degrees for each effect that is on; it is off at first. **Loudness**: louder passages are bolder, quieter ones softer.
  **Tone**: brighter sound leans toward orange, darker toward blue. Each has a meter that compares the
  sound now with its last seconds. When the music goes on the same, the colors come back, in
  the time **Return Speed** says (3 to 60 seconds), or stay, whichever is set for each. The lines and the small dots on
  the wheel show the colors as they are now. A color at full strength can't get bolder. It needs Color 1 from the wheel.
- **Big moments**, under Follow the music: when the music gets much louder at once, or the bass comes back, each one
  turns the colors round the wheel (with the Free scheme each by itself), shuffles them within the scheme, takes random ones,
  or goes to one of the moods marked there, never the same twice in a row. Of a mood it takes only the colors. With
  **Come back** they glide back over the Return Speed; with **Stay** they are the new colors until the next one.
- **Freeze**, below the wheel while the music moves them, holds them, so **Save as theme**
  can keep one. Tap it again to let them go on. A scene keeps the influence, but not Freeze.
- **Fine tune**, below the wheel, has the same choices as sliders. **Quick Change** is the same list
  as on the main page, but here a change shows on the panel at once.
- **Gradient**, beside each color: on, the colors run along every bar as on the line; off, each bar is one
  color, from its height. It turns the Gradient setting of every layer that has that color, or one linked to it, on or
  off, at once. A layer can still have its own, in its settings.
- Editing layers keeps the colors where you steered them, and so does **Relaunch with changes** on the Music
  FFT page. Stopping and launching again doesn't; to keep them, save a scene on this page. A scene saved on the Evolvi Music page keeps the start color.

Why it works this way: [ADR-0016](../../../docs/decisions/0016-color-map-steering.md) and
[ADR-0017](../../../docs/decisions/0017-music-moves-the-colors.md), and
[ADR-0020](../../../docs/decisions/0020-big-moments-to-new-colors.md).

## Selecting a Theme

### Per Layer

Each layer's `theme` setting picks its theme: the Theme field on the FFT page, or
`settings.theme` in a `structure.set` document. There is no `--theme` option.

On the page, the Theme field shows the current theme's color badge and category.
Pressing it opens the themes grouped by category (Mood Colors, Default, Default Vice, Album Cover, Notes, Custom,
then custom categories), each with its badge. Each category opens and closes on its
own, and this browser remembers which are open for every layer's picker. Categories
whose names differ only in capitalization show as one group.

### Via Settings File

```json
{
  "color": {
    "theme": "vice_city",
    "brightness_boost": 0.8
  }
}
```

### Via Code (config/settings.py defaults)

```python
@dataclass
class ColorSettings:
    theme: str = 'ocean'  # Change default here
    brightness_boost: float = 1.0
```

`brightness_boost` is the launch layer's brightness, 0.1 to 1.0; each layer then has
its own `brightness` (Layer brightness on the FFT page). It dims a theme's colors,
peaks included, and can't brighten them past the theme's own.

## Creating a Custom Theme

### Saved on the Pi (no code)

Custom themes are FFT's program config file, saved by the web service on the Pi
(`<state directory>/program-files/fft.themes.json`). Make them on the **Color Driver** page
(`/color-driver`) under **Theme creator**, on the same wheel that steers the display. Evolvi Music need
not run. The Library links there. The API is `GET`/`PUT /api/v1/programs/fft/files/themes`.

**Custom themes**, at the bottom of that page, has the saved ones in folders. While the wheel steers the
display, tap one for **Edit**, which opens it under **Theme creator**, and **Set as Color 1**. Evolvi Music
loads the themes when it starts, so for a new or changed one the page asks to restart it; the
layers, the settings, and the steered scheme stay. An open theme has the same button beside
**Make a copy**.

- **Start** with a new theme, a copy of any theme made of color stops (themes drawn by code can't
  be copied, and the page says so), or a color saved with **Save as theme**.
- **Generate** fills every color that isn't locked, so lock the ones to keep. The first locked
  color sets the hue. **What Generate makes** has the scheme, the top color from the bottom
  one, and the shades. Generate is right below the colors, with Undo and Redo. The space bar generates too; Undo and Redo go through every change.
- **Change a color** on the wheel, with the sliders under Fine tune, or by its code: `255, 46, 136`,
  `rgb(255, 46, 136)`, or `#FF2E88` (the `#` is optional). A typed or saved color stays exact until
  it is moved.
- **The list** runs up the bars, beside simulated ones. Add or remove colors (2 to 16, or 8 with
  hard steps), and drag a handle or use the arrow keys for another order. The number on each
  color says where it is, or where it starts with hard steps, from 0 to 100: type it, or drag the
  color's dot beside the bars. It stays between its neighbors.
  Where two blend through gray the page says so and offers a color between them.
- **On the bars** has up the bars or across the panel, blended or hard steps, and the colors for
  bars taller than the panel.
- **Save** has the name (1 to 40 characters; two themes may share one), the folder, and the
  description. A saved theme goes to another folder at once. **Custom themes**, last on the page, opens
  another one, by folder, and this browser remembers which are closed.

The Library page renames, moves, duplicates, and deletes your themes too, each with an Undo. In the saved file
a folder is the `category`. A running Evolvi Music keeps the themes it started with, so a layer that uses a deleted
one keeps it, as "Deleted theme", until the next launch; no list offers it any more.

Each theme saves on its own; Launch and Send update never save one. If another device changed
the same theme meanwhile, the page says so before it replaces that.

**Renaming.** Every custom theme has a permanent ID that layers, scenes, and saved layers
store. A new theme gets a random one (`my_` and 16 hex digits); a theme saved before
display names keeps its old name as its ID and shows it until it is renamed. Changing a
theme's name and saving changes only what the pages call it, so nothing that uses it
changes. The Theme creator shows the ID under Description. Messages about a theme that isn't
saved use the last name the open page saw, otherwise the ID. Like any themes save, a rename makes the next Send update a
relaunch while a layer uses a custom theme.

Each FFT launch receives the saved file in `RGB_MATRIX_PROGRAM_CONFIG` and registers
its themes before building any layer, so a saved change applies from the next launch.
Saved themes join every layer's Theme list at once; while FFT runs, a layer that uses
a custom theme after the themes were saved makes Send update a relaunch. A run without
that variable reads the tracked default `config/custom_themes.json` (no custom themes).

If the saved file can't be used (it was edited by hand, or a later version no longer
accepts it), the Color Driver page says why under **Theme creator** and offers **Remove the saved file**; until then
launches use no custom themes.

**A missing theme.** A scene or saved layer can name a custom theme that is no longer
saved (deleted, or saved on another Pi). Loading it on the page sets that layer to
`ocean` and says so. A launch structure naming an unregistered `my_*` theme runs that
layer with `ocean` and reports it in the structure snapshot's `theme_fallbacks`
(`path`, `layer_id`, `theme`), which the page shows; the other layers are unchanged.
A live `structure.set` with an unregistered theme, and any non-`my_*` name that isn't
registered, are still refused.

```json
{
  "themes": [
    {
      "name": "my_sunset",
      "display_name": "Sunset",
      "description": "Purple to gold",
      "axis": "height",
      "stops": [
        {"position": 0.0, "color": [60, 20, 140]},
        {"position": 1.0, "color": [255, 200, 80]}
      ],
      "overflow": [
        [{"position": 0.0, "color": [255, 200, 80]}, {"position": 1.0, "color": [255, 255, 255]}]
      ]
    }
  ]
}
```

- `name` is the ID: `my_` plus 1-29 lowercase letters, digits, or underscores, so it
  never collides with a built-in theme. IDs are unique within the file.
- `display_name` is optional: 1-40 characters, no whitespace at the ends, no control
  characters. The pages leave it out when it is the ID. Older versions refuse a file that
  has one (launches then use no custom themes), so after rolling back, roll forward again
  or edit the fields out. After updating, reload FFT pages that were already open: their
  older code drops every display name when it saves themes.
- `category` is optional too (default `custom`). Every theme has the other five fields.
  `axis` is `height` or `column`; `description` is at most 80 characters.
- `stops` (and each `overflow` list) holds 2-16 stops whose positions run from 0 to 1
  without decreasing; colors are `[r, g, b]` integers 0-255. Overflow layer n uses
  list n and later layers reuse the last list; with `[]` overflow repeats the main
  gradient. At most 4 overflow lists and 32 themes, and the whole file at most
  48 KiB as compact JSON (a few themes of 3-5 stops is about 1-2 KB).
- The web service refuses a file that breaks these rules. If FFT is ever handed one,
  it prints one line and runs with the built-in themes only.

These are color-stop themes, drawn exactly like the built-in ones below.

### From color stops (built in)

Most built-in themes are a gradient. Describe one as color stops in
`themes/palettes.py` and add it to `PALETTE_THEMES`:

```python
NavyGoldTheme = color_stop_theme(
    "navy_gold",
    "Navy (low) -> gold (high)",
    ((0.0, (10, 20, 90)), (0.5, (120, 60, 160)), (1.0, (255, 200, 40))),
    axis="height",              # or "column" to spread colors across the display
    overflow=(                  # optional: one stop list per overflow layer
        ((0.0, (255, 200, 40)), (1.0, (255, 240, 200))),
        ((0.0, (255, 240, 200)), (1.0, (255, 255, 255))),
    ),
)
```

Stops run from position 0 to 1 with RGB values 0-255. Each layer's theme builds a
256-entry lookup table once at launch, so drawing costs one table lookup per pixel.

### From code

#### Step 1: Create Theme Class

Add to `themes/gradients.py` (or create a new file):

```python
class PurplePinkTheme(BaseTheme):
    """Description of your theme."""

    name = "purple_pink"  # The value of a layer's theme setting; built-ins never start with my_
    description = "My custom color scheme"

    def get_color(self, height_ratio: float, column_ratio: float = 0.0) -> Tuple[int, int, int]:
        """
        Args:
            height_ratio: 0.0 (bottom) to 1.0 (top) - bar height
            column_ratio: 0.0 (left) to 1.0 (right) - column position

        Returns:
            (r, g, b) tuple with values 0-255
        """
        # Example: simple gradient from purple to pink
        r = int(128 + 127 * height_ratio)
        g = int(50 * height_ratio)
        b = int(200 + 55 * height_ratio)

        return self._apply_brightness(r, g, b)
```

#### Step 2: Register the Theme

In `themes/registry.py`, add to `_register_builtin_themes()`:

```python
from .gradients import PurplePinkTheme  # Add import

def _register_builtin_themes():
    builtin_themes = [
        # ... existing themes ...
        PurplePinkTheme,  # Add here
    ]
```

#### Step 3: Update __init__.py (optional)

For cleaner imports, add to `themes/__init__.py`:

```python
from .gradients import PurplePinkTheme
```

## Theme Methods

### get_color(height_ratio, column_ratio)

Main method - returns RGB color for a pixel.

- `height_ratio`: 0-1, position within the bar (0=bottom, 1=top)
- `column_ratio`: 0-1, horizontal position (0=left, 1=right)

### get_overflow_color(layer, height_ratio, column_ratio)

Color for overflow layers (when bars exceed display height).

- `layer`: 0=first layer, 1=second overflow, etc.
- Default: red→orange (layer 0), orange→white (layer 1), then theme colors

### get_peak_color(mode, bar_color, column_ratio)

Color for peak indicator dots.

- `mode`: 'white', 'bar', 'contrast', or 'peak'
- `bar_color`: Current bar's RGB color
- Default handles all modes, override for custom behavior

## Tips for Good Themes

1. __Contrast at extremes__ - Make bottom (quiet) and top (loud) clearly different
2. __Smooth gradients__ - Avoid harsh jumps between color bands
3. __Consider brightness__ - Very dark colors are hard to see on LED panels
4. __Test with music__ - Colors look different in motion than static
5. __Use column_ratio__ - Makes wide displays more interesting (rainbow effect)

## Example: Position-Based Theme

```python
class WaveTheme(BaseTheme):
    name = "wave"
    description = "Colors shift across the display"

    def get_color(self, height_ratio, column_ratio=0.0):
        # Hue shifts based on column position
        hue = (column_ratio * 180 + height_ratio * 60) % 360

        # Convert HSV to RGB (simplified)
        # ... HSV conversion code ...

        return self._apply_brightness(r, g, b)
```
