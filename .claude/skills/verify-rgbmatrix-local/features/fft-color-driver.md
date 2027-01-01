# Colors

`/color-driver` steers the shared colors of a running Evolvi Music: a color wheel with schemes, moved
at once with small commands (ADR-0016). It needs a running FFT, which the Mac can't start, so
its journey has its own runner with a stand-in.

## Sub-features

- `driver-source` takes Color 1 from the wheel or from a theme, with its rotation. Those changes
  show at once. The theme keeps the scheme, and the wheel the steered color.
- `driver-custom`: Theme creator lists the custom themes and opens one. Set as Color 1 shows it, after a question and a
  restart if the running Evolvi Music hasn't loaded it as it is saved.
- `driver-folds` closes the legend, Mood Colors, and Follow the music, each on its own. The phone remembers it.
- `driver-pick` picks on the ring (hue) and the disc (shade), by tap, dragged dot, or the
  Fine tune sliders. A pick shows in the strips and waits for Transition, or Undo.
- `driver-scheme` places the parts: One hue, Adjacent, Opposite, Triad, Tetrad, Free, an angle right below them,
  and Color 4, the opposite, when it is enabled. Each color is Color 1 turned, with its shade.
- `driver-top` makes the top of the bars white, follow the bottom in a scheme, or be free.
- `driver-blend` drags a line's three handles, or types their places: solid ends and the crossover.
- `driver-link` opens a color's chain, which gives it handles and a Gradient of its own, and links it again.
- `driver-dim` darkens the bottom of the bars; off at first.
- `driver-keep` keeps a pick that isn't sent when the page is left or the network is lost, and the steered
  colors when Evolvi Music's page relaunches.
- `driver-live`, right below the wheel, sends picks while the finger moves.
- `driver-music` lets the music move the colors: Music influence; Loudness, Hue (Tone or Notes), and Big moments,
  each with a switch and Come back or Stay; the time coming back takes; and Freeze, beside Shuffle and Reset. The lines and the small dots show the
  colors as they are now, and the white line on the ring where Color 1 was in the last 30 s.
- `driver-switch`: a big moment turns the colors, shuffles them, takes random ones, or goes to one of the moods marked under it
  (`journeys/fft-mood-switching.mjs`, with the same runner).
- `driver-drift`, below the wheel: the colors wander round it at a set speed, or jump every few seconds or at random times, with or without music.
- `driver-beat`: the Beat switch lets the colors move on each beat, the hue or the strength, with Amount and Timing. The tempo and a
  dot that blinks show under it, with ½× and 2× for a wrong guess. Big moments have Wait for the beat.
- `driver-moods` saves the colors and what the music does as a mood, without the layers. Its name and state are over the wheel, with Update,
  Save as new, and Revert below the settings ([scenes](./fft-scenes.md)). A tap on a saved one goes there with the set time.
- `driver-shuffle`: Shuffle, below the wheel, goes to random colors that fit the scheme, Random to any at all; Reset goes
  back to the start colors. They act at once, with the Time and Way under Fine tune.
- `driver-match` sets each visible bars layer's part.
- `driver-save`: a scene saved on the Layers page has the steered colors.
- `driver-theme` saves one color as a theme from its line, and opens it. Making themes is in
  [FFT custom themes](./fft-custom-themes.md).

## How to get to it (user POV)

- `Colors` in the bar at the top of every Evolvi Music page, or in the text of its Mood Colors section.

## Driving it

- `bin/rgbm-fft-standin journeys/fft-color-driver.mjs --name fft-color-driver`. It starts and
  stops its own server. A launch there loads the saved themes and the structure. The page, routes, structure, steering, and plan are the real code; the
  supervisor, microphone, and panel aren't, so it proves nothing about the panel.
- `journeys/fft-color-music.mjs`, with the same runner, does `driver-music`. The stand-in's sound is quiet and
  dull for five seconds, then loud and bright for five. `journeys/fft-moods.mjs`, also with it, does `driver-moods`.
  `journeys/fft-beat.mjs` does `driver-beat`, with drums at 120 BPM in real time instead. `journeys/fft-color-drift.mjs` does `driver-drift`.
- With nothing running: `bin/rgbm-browser shot /color-driver --name driver-stopped` on a
  normal run opens on `Theme creator`; `Live edit` shows a banner and no controls.
