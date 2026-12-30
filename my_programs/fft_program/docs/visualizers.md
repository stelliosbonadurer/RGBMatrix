# Visualizers Guide

The visualizer renders the standard 64-bin FFT result directly to the LED matrix.

## Display Modes

The unified `bars` visualizer supports these modes. Each is a per-layer setting in the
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
off toward shorter bars.

- **Count** and **Particle color:** 1 to 128, in white or a color of the layer's theme.
  Choose `theme` to give the particles a theme of their own, built-in or custom.
- **Gravity, Kick, Bounce:** how fast they fall, how hard a rising bar throws them, and
  how much speed they keep when they land.
- **Slide, Scatter:** how strongly they run downhill, and how far they spray sideways.
- **Return:** each particle has its own place, spread evenly across the panel. One that has
  settled elsewhere for a second rolls back, hopping over bars in its way; this sets how
  fast. At 0 they gather where the music is quiet.
- **Interact with other particles:** they bounce off and stack on each other and on those
  of every other visible layer that has this on. Off, they pass through other layers'
  particles. One on its way back to its place slips by the others until it is there.
  Either way, only their own layer's bars move them.

They work with `direct` output only.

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

## Adding a new kind of drawing

There is no `--visualizer` flag or visualizer registry to extend from the command
line. A new way of drawing is an FFT **layer type**: a `LayerType` entry (descriptor,
settings normalizer, supported analyzers and backends, and a `build` that returns the
runtime factory) listed in `PRODUCTION_LAYER_TYPES` in
`my_programs/fft_program/core/layer_types.py`. `core/music_automata.py` is the worked
example. Follow the "A layer type" change pattern in
[docs/development.md](../../../docs/development.md#change-patterns), and keep to the
hot-path rules in [ADR-0002](../../../docs/decisions/0002-compiled-hot-path.md).
