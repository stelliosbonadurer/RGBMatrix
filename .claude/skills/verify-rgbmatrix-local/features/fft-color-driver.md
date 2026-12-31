# Color Driver

`/color-driver` steers the shared colors of a running Music FFT: a color wheel with schemes, moved
at once with small commands (ADR-0016). It needs a running FFT, which the Mac can't start, so
its journey has its own runner with a stand-in.

## Sub-features

- `driver-source` switches between the theme and the color map. The theme keeps the scheme.
- `driver-pick` picks on the ring (hue) and the disc (shade), by tap, dragged dot, or the
  Fine tune sliders. A pick shows in the strips and waits for Transition, or Undo.
- `driver-scheme` places the parts: One hue, Adjacent, Opposite, Triad, Tetrad, Free, a distance,
  and the opposite as Color 4. Each color is Color 1 turned, with its shade.
- `driver-top` makes the top of the bars white, follow the bottom in a scheme, or be free.
- `driver-blend` drags a line's three handles, or types their places: solid ends and the crossover.
- `driver-dim` darkens the bottom of the bars; off at first.
- `driver-keep` keeps a pick that isn't sent when the page is left or the network is lost, and the steered
  colors when Music FFT's page relaunches.
- `driver-live`, right below the wheel, sends picks while the finger moves.
- `driver-nudge` moves at once: Warmer, Cooler, Softer, Bolder, Surprise me, Start color.
- `driver-match` sets each visible bars layer's part.
- `driver-save` saves the running layers and the steered colors as a scene.
- `driver-theme` saves one color as a theme from its line, and opens it. Making themes is in
  [FFT custom themes](./fft-custom-themes.md).

## How to get to it (user POV)

- `Colors` in the bar at the top of every Music FFT page, or `Open the Color Driver ›` in its
  Display colors section.

## Driving it

- `bin/rgbm-fft-standin journeys/fft-color-driver.mjs --name fft-color-driver`. It starts and
  stops its own server. The page, routes, structure, steering, and plan are the real code; the
  supervisor, microphone, and panel aren't, so it proves nothing about the panel.
- With nothing running: `bin/rgbm-browser shot /color-driver --name driver-stopped` on a
  normal run opens on `A theme`; `On the display` shows a banner and no controls.
