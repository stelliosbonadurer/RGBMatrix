# Visualizers Guide

Evolvi Music draws up to 16 layers on top of each other, each of one of five types: Frequency Bars (`current-bars`),
[Notes](configuration.md#notes-layers), [Music automata](#music-automata-layer), a [clock](#clock-layer), and [album art](#album-art-layer). What they can react to is
listed in [What Evolvi Music can hear](../../../docs/analyzers.md).

## Display Modes

A bars layer has these modes. Each is a per-layer setting in the
layer structure (set with `structure.set`); there are no keyboard toggles.

| Layer setting | Mode | Description |
| ------------- | ---- | ----------- |
| `gradient` | Gradient | ON = per-pixel color gradient, OFF = uniform color per bar |
| `overflow` | Overflow | ON = bars can exceed height with layered colors, OFF = clamped to height |
| `bars` | Bars | ON = show bars, OFF = show only peaks |
| `full` | Full | ON = entire screen lit with crossfade at bar height |

## Mode Combinations

| Gradient | Overflow | Result |
| -------- | -------- | ------ |
| OFF | OFF | Uniform color per bar, clamped to height |
| ON | OFF | Per-pixel gradient within bar, clamped to height |
| OFF | ON | Uniform color based on total bar height (color changes as bar grows) |
| ON | ON | Per-pixel gradient with overflow layer colors |

The word *layer* in overflow theme APIs means a vertical matrix-height color band
when a single bar exceeds the panel height. It does not mean an independent analyzer
or renderer.

## Gradient and Overflow

`gradient` and `overflow` are settings of each layer, set on the FFT page or in a
`structure.set` document; there are no `--gradient` or `--overflow` options. The
default layer starts with gradient off and overflow from the settings file
(`overflow.enabled`, on by default).

## Particles

Turn on **Particles** in a bars layer's Particles section to put loose particles on top of
the bars. A rising bar throws the ones resting on it; they fall, bounce, stack, and slide
off toward shorter bars. A hard throw carries them out over the top; they fall back in.

- **Count** and **Particle color:** 1 to 128, in white or a color of the layer's theme.
  Choose `theme` to give the particles a theme of their own, built-in or custom.
- **Radius:** 1 is a single pixel (the default); more makes balls, up to 15. Radius 3 is 5
  pixels across, and 15 is 29. Balls rest across the bars under them, drop only into gaps
  wide enough for them, pile up, and roll off each other. Use fewer of bigger ones: 13 of
  radius 3, or 2 of radius 15, already fill the panel's width.
- **Gravity, Kick, Bounce:** how fast they fall, how hard a rising bar throws them, and
  how much speed they keep when they land.
- **Slide, Scatter:** how strongly they run downhill, and how far they spray sideways.
- **Fade after (s):** a particle that has settled this long fades out, so only the bars
  are left between songs. It comes back when the bar at its own place, spread evenly
  across the panel, rises by a few pixels and throws it. At 0 they stay where they settle.
- **Interact with other particles:** they bounce off and stack on each other and on those
  of every other visible layer that has this on. Off, they pass through other layers'
  particles. Either way, only their own layer's bars move them.

They work with `direct` output only.

## Music automata layer

Add a layer of type `music-automata` for a board of living cells in up to six factions, each with a theme of its own. When a note or
a frequency range gets suddenly louder, the faction that has it gets a patch of new cells. Where factions meet, a new cell takes after one of its parents, by chance.

- **Factions:** how many there are, what they are based on, and their themes.
  - **Notes:** choose a faction, then tap its notes; tap one again to take it
    out. A note without a faction does nothing. At first the notes are shared out in order, so in any major key each of three factions has two or three of the seven notes.
  - **Frequency ranges:** a range in Hz for each faction. Three factions start as bass (50 to 250), mid (250 to 2000), and high (2000 to 10000).
    Ranges may overlap or leave gaps, and the button under them spreads them evenly again.
- **Automaton:** the Game of Life, where cells settle into small still and blinking shapes, or Brian's Brain, where everything keeps moving. Also the
  speed, how long cells last, and their size. Cells fade over their time, so the panel is dark that long after the music stops.
  At "Cells die after" 0 they never die of age, and shapes that hold together stay.
  - **With the beat:** "Generations come" can also be with the beat, spread evenly over it, or in a rush on each beat, with the board still until the next. "Generations per beat" says how
    many. It takes 4 to 6 seconds of music to find the beat; until then, and in music without a clear one, the set speed counts.
  - **Gravity:** moves all cells down at a steady speed, and what reaches the bottom is gone. For the look of rain, set it to about 20 and let new cells come "Along the top".
- **New cells:** "Spawning" is either every hit, with one or more patches for each, or save up and burst. Then each faction saves up while its part of the music is loud, and a drum, or a
  jump of its own, lets it all out at once: a few large bursts, and next to nothing when it is quiet. "Time to fill" and "Fullness needed" set how often,
  and "Patches in a full burst" and "Size" how large. A lower "Drum jump needed" hears softer drums, and takes more other sounds for one. Also how much louder than usual a note or range must get, how big a patch is, and where it lands: each note at its own place, from C at the top left
  to B at the bottom right, and ranges side by side from the left; or all side by side along the top; or anywhere.
- **Listening:** a drum sounds in every note and most ranges at once, so it gives most factions new cells. Set "Listen to" to the held sounds for less of that. A shorter window hears notes
  sooner but mixes up neighbors, and the noise floor keeps a quiet room dark.

It works with `direct` output only.

## Clock layer

Add a layer of type `clock` on the FFT page to show the time over the music. Layers
draw in list order, so drag it above or below the others. Its settings:

- **Time:** 12- or 24-hour, AM/PM, seconds, a blinking colon, a date line, and the
  time zone (`America/Denver` by default, because the Pi's own zone is London).
- **Look:** size (digits 5, 10, or 15 pixels high), color, brightness, and a backdrop
  (outline, box, or none) that keeps it readable over bright layers. A size that
  doesn't fit the panel's width draws one step smaller.
- **Placement:** left, center, or right; top, middle, or bottom; then a nudge in pixels.

It works with `direct` output only.

## Album art layer

Add a layer of type `album-art` to show the cover of the song that is playing. It
listens to the same sound as the visualizer (USB mic or Bluetooth), so it works with any
speaker or source. A full-size cover hides what is below it: move it under the bars.

Install ShazamIO on the Pi once, from the checkout: `deploy/album-art/install.sh`
(`uninstall.sh` removes it). Then turn on **Song recognition** under Analyzer on the
Evolvi Music page: it is off at first, and adding this layer asks about it. Until both are
done the layer shows a gray note with a red slash. A plain gray note means it is
listening. The page's line under the switch says which it is.

- **Look:** size (64, 48, 32, or 24 pixels), brightness, and the listening note.
- **Only show new albums** (off at first): the cover shows for a set time (1-300 s, 10 at
  first) when a different album is found, then clears until the next one. Songs count as
  one album when their covers are the same picture. The same album coming back after a
  pause isn't new; showing the layer again after hiding it starts over. Lookups go on
  while the cover is cleared, as they find the next album.
- **Placement:** for the smaller sizes, left, center, or right; top, middle, or bottom.

What to expect:

- A lookup needs 6 seconds of sound, so a cover appears some seconds into a song. A
  change without a pause can take a minute to show, because it asks Shazam only about
  once a minute.
- The cover goes after 10 seconds of silence, or after three lookups in a row that find
  nothing.
- ShazamIO is an unofficial client. Shazam refuses frequent requests, and it could stop
  working at any time; the layer then waits longer between tries.
- While the layer is visible, the Pi sends Shazam a fingerprint of the sound, not a
  recording, and downloads the cover from Apple. Hidden or removed, it sends nothing. The
  names of songs are not logged.

It works with `direct` output only.

## Adding a new kind of drawing

There is no `--visualizer` flag or visualizer registry to extend from the command
line. A new way of drawing is an FFT **layer type**: a `LayerType` entry (descriptor,
settings normalizer, supported analyzers and backends, and a `build` that returns the
runtime factory) listed in `PRODUCTION_LAYER_TYPES` in
`my_programs/fft_program/core/layer_types.py`. `core/music_automata.py` is the worked
example. Follow the "A layer type" change pattern in
[docs/development.md](../../../docs/development.md#change-patterns), and keep to the
hot-path rules in [ADR-0002](../../../docs/decisions/0002-compiled-hot-path.md).
