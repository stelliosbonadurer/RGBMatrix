# Evolvi Music's words

Each word means one thing, on the pages, in the docs, and in comments.

| Word | What it is | Its name in the code |
| --- | --- | --- |
| **Theme** | A named set of colors: built-in, custom, from an album cover, or from the notes. A layer names its theme, so a changed theme shows wherever it's used | `theme`; custom ones have IDs that begin with `my_` |
| **Layer** | One layer: its type (Frequency Bars, Notes, Music Automata, Clock, or Album Art) and all its settings | `layer_type` (`current-bars`, `notes`, `music-automata`, `clock`, `album-art`), `settings`. A **saved layer** is a preset of kind `layer` |
| **Color 1 to 4** | The four colors that layers share. Color 1 is a theme or comes from the wheel, and the scheme turns it into the others. A layer takes one as its theme | `display_color_1` to `display_color_4` |
| **Mood Colors** | Color 1 to 4 together | `colors` in the structure document |
| **Mood** | The Mood Colors, their scheme, and how they move, with the music or by themselves. One is on at a time, and it can be saved with a name | `colors`; a saved one is in `matrix_controller/moods.py` |
| **Scene** | A set of layers in their order, which of them are hidden, one mood, and the output | the structure document; a saved one is a preset of kind `preset` |
| **Library** | The page with everything saved | `library` |

The Analyzer's settings, the room's noise, Song recognition, and Freeze aren't in a scene. They belong to the display and the room.

"Preset" is only in code and in stored files, never on a page. The [Library refactor](plans/library-refactor/SCOPE.md) renames it to scene and layer.
