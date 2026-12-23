# Home page

The home page (`/`) shows what is playing (with Stop), links to every program's page,
and edits the matrix settings shared by all programs. Saved matrix settings apply at
each program's next launch.

## Sub-features

- `home-now-playing` shows `Nothing running` / `The matrix is free.` or the running program, with `■ Stop`.
- `home-programs` lists every allowlisted program as a link to `/programs/<id>`.
- `home-matrix-edit` edits shared matrix settings (Brightness, Rows, Cols, Chain, Parallel, GPIO mapping, …, `Advanced (9)`).
- `home-matrix-save` saves them (`Save`), with the revision shown afterwards.
- `home-matrix-reset` fills the form with the Pi config values (`Reset to Pi config values`).
- `home-nav` links to `Telemetry` and `Wi-Fi setup`.

## How to get to it (user POV)

- Open `/`, or `Evolvi RGB home` / `‹ Programs` from any program page.

## Driving it with rgbm-browser

Preconditions:

- A fresh run (nothing running, no saved matrix settings). `doctor` reports `HEALTHY`.
- No journey file exists yet.

- **Now playing.** `page.goto(base + "/")`. Region `Now playing` shows
  `Nothing running` and `■ Stop` is disabled. `GET /api/v1/status` has `state: "idle"`.
- **Programs.** `page.getByRole("navigation", { name: "Programs" }).getByRole("link")`
  gives one link per registered program (`/programs/<id>` for `cellular_automata`,
  `fft`, `graph_traversal`, `network_watcher`, `sorts`, `system_info`). Each target
  page answers 200.
- **Edit matrix settings.** Open the collapsed `Matrix settings` group (its `summary`),
  then set `getByRole("textbox", { name: "Brightness" })` from `100` to `60`. `Save`
  becomes enabled, and the `Passes` line shows `--led-brightness 60`.
- **Save.** `getByRole("button", { name: "Save" })`. The message reads
  `Matrix settings saved. Each program uses them at its next launch.`, and the line
  reads `Saved on the Pi · revision <n>. …`. Read-back:
  `ctx.api("/api/v1/matrix-settings")` has brightness 60. A `freshPage()` shows 60.
- **Reset.** `Reset to Pi config values` puts the form back to the config defaults
  (`Brightness 100`). It is a draft until saved.

## Gotchas

- On the Mac, `■ Stop` stays disabled because nothing can run. Driving Stop needs the Pi.
- The matrix defaults shown here come from the checkout's
  `config/matrix-controller.json` (`led_gpio_mapping: adafruit-hat-pwm` at `b91e258`).
  They show correctly only because `launch` passes `--config`. A service started
  without it shows built-in defaults (`adafruit-hat`), and doctor's `config in use`
  check fails.
- `Wi-Fi setup` (`/setup`) logs a 503 on the Mac (no network helper). See SKILL.md.
