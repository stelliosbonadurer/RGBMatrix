---
name: verify-rgbmatrix-local
description: Drive the RGBMatrix phone web UI and HTTP API on this Mac, in a throwaway loopback instance with headless Chromium, to prove a controller or page change works the way a user sees it (home page, program pages, FFT layer/scene editor, FFT Library). Use after changing matrix_controller/ (web_service, static pages, JS, presets, settings stores) or when asked to verify, screenshot, or demo the controller UI. Never touches the Raspberry Pi or the panel; hardware proof is a separate, approval-gated check.
---

# Verify RGBMatrix locally (Mac web UI + API)

Runs `matrix_controller.web_service` from this repository's checkout, on `127.0.0.1`, with its own empty state directory, and drives it with
Playwright's headless Chromium at a phone viewport. Commands below run from this
skill's directory (`.claude/skills/verify-rgbmatrix-local/`).

**What this can prove:** page rendering, drafts and unsent changes, Restore
defaults, scene save/load, saved layers and themes in the throwaway store, API
validation and responses, and what the page shows for each.

**What it cannot prove:** anything with a running program. The Mac has no
`rgbmatrix` binding and no audio input, so live values (running window, sample rate,
levels, frame rate) and everything on the panel need the Pi. Use the
`verify-rgbmatrix-pi` skill for that (`../verify-rgbmatrix-pi/`). It needs the user's
approval, under the hardware rules in the repository's `AGENTS.md`. Never report a
local run as proof of panel behavior.

## Setup (once per machine)

- The source venv (`launch` prints the setup command if it's missing).
- Playwright and its headless shell, kept inside this skill (git-ignored, ~230 MB):

  ```bash
  npm install
  PLAYWRIGHT_BROWSERS_PATH=$PWD/.browsers npx playwright install --only-shell chromium
  ```

  `--only-shell` matters: without it Playwright also downloads a full 376 MB
  Chromium that headless runs never use.

## Launch

```bash
bin/rgbm-local launch            # port 8765, or a free port if 8765 is taken
bin/rgbm-local launch --port 8790
```

It creates `~/.cache/rgbm-verify/runs/<run-id>/` (state, `run.json`, `server.log`),
starts the service in its own process group with the checkout's
`config/matrix-controller.json` (as the Pi's systemd unit does), `--no-sudo
--no-boot-display --no-network-watcher`, and every state file pointed into that directory, and waits until `/healthz`,
`/api/v1/visualizations`, and `/programs/fft` all answer 200. **Ready** is the line
`READY http://127.0.0.1:<port>  run=<run-id>`, after the run's JSON. If the service
dies or isn't usable within 30 s, `launch` prints the log tail, cleans up, and exits 1.

Each launch is isolated (own port, state, log), so parallel runs are safe. Use
`bin/rgbm-local list` to see them. With more than one run, every command needs
`--run <run-id>`.

Access is open (`access.require_pairing` is `false` in
`config/matrix-controller.json`), so no pairing step is needed. Cross-site POSTs are
still refused: a `curl` POST without an `Origin` header works; one with a foreign
`Origin` gets 403.

## Doctor (run first, and whenever anything looks off)

```bash
bin/rgbm-local doctor [--run <run-id>]
```

Read-only. Prints one `PASS`/`FAIL` line per check and ends with `HEALTHY` (exit 0)
or `UNHEALTHY` (exit 1):

- the recorded PID is alive and its command line carries `rgbm-verify run=<run-id>`;
- that PID owns the listening port;
- `/healthz` is `{"status": "ok"}`;
- the supervisor is `idle` with `pid` null. Anything else means a program was
  launched, which can't work on the Mac;
- `fft` is listed in `/api/v1/visualizations`, and `/programs/fft` serves;
- the service uses the checkout's config: the served `config_values.led_gpio_mapping`
  equals the config file's. Without `--config` the service silently falls back to
  built-in defaults, which differ from the Pi;
- the state directory is under `~/.cache/rgbm-verify/runs/`;
- the source HEAD and uncommitted changes match launch time. HTML/JS/CSS are re-read
  on every request, so page edits show without a relaunch. Python edits don't: on a
  `source unchanged` FAIL after a Python change, `stop`, then `launch` again;
- Playwright and the headless shell are installed.

## Drive

**Start from the feature map.** [`features/README.md`](features/README.md) indexes the
user-facing features. Each feature file gives the entry points, exact Playwright calls,
the observable result that proves each step, and gotchas. The table there says which
features have been driven end to end and which are mapped only. A proof that drives
one convenient entry point is incomplete when the map lists others.

**Journeys** (multi-step proofs). A journey is an `.mjs` file whose default export
gets `ctx` (`page`, `step`, `check`, `api`, `freshPage`, `dialogs`, `answerDialogs`,
`allowConsole`, `base`, `run`). The full contract is in the header of
`bin/rgbm-browser`, and `journeys/fft-scenes.mjs` is the worked example.

```bash
bin/rgbm-browser journey journeys/fft-scenes.mjs --name fft-scenes [--run <run-id>]
```

Each `step` saves `NN-<label>.png` and `.aria.yml` after it runs, and saves
`NN-<label>-FAILED.*` if it fails. The run stops at the first failing step. A page
error or an unexpected `console.error` fails the step it happened in. `confirm()`
and leave-page dialogs are accepted and logged unless the journey sets
`ctx.answerDialogs = "dismiss"`. Use a fresh run for each journey that expects an
empty store.

**Single page.** Open a page at a 390×844 phone viewport and capture it:

```bash
bin/rgbm-browser shot /programs/fft --name fft-page [--run <run-id>]
```

Pages: `/` (home: what's playing, program list, matrix settings),
`/programs/<id>` for each registered program (`system_info`, `fft`, `sorts`,
`graph_traversal`, `cellular_automata`, `network_watcher`), `/network-watcher` (scanning is
off in local runs), `/programs/network_watcher/display`, `/fft-library`, and `/setup` (Wi-Fi; its network calls fail on the
Mac because there is no network helper). Locate controls by role and accessible name
from the `.aria.yml` snapshot (for example `button "+ Add layer"`,
`button "Save as new…"`, `combobox "Output"`), never by coordinates or CSS position.

**API** (a second view of stored state, and for checking validation):

```bash
curl -s http://127.0.0.1:8765/api/v1/status
curl -s http://127.0.0.1:8765/api/v1/presets
curl -s http://127.0.0.1:8765/api/v1/visualizations
```

**Never press Launch, "Launch with these settings", or POST `/api/v1/run`** unless
the point is to see the error the page shows. The child can't start on the Mac.

## Evidence

Everything for a run goes to `artifacts/<run-id>/` in this skill (git-ignored).
`shot` writes `<name>.png` (full page), `<name>.aria.yml` (accessibility tree), and
`<name>.log` (URL, HTTP status, title, run id, source HEAD/dirty hash, console
messages, page errors, failed requests). It refuses to overwrite an existing name.
It exits 1 on a non-200 page, an uncaught page error, or a `console.error`, so a
broken page never passes as a picture. `stop` adds `server.log` and `run.json`.

Proof standards:

- Drive the real user path (the page's own controls), not internal setters or
  direct API writes standing in for a click.
- Capture the action and the resulting state: a shot before and after, not just the
  end screen.
- Verify side effects through a second view: after a save, read it back with the
  API (`/api/v1/presets`) or by reloading the page in a fresh browser.
- Cite the run id and the source HEAD/dirty hash from the `.log` with every claim.
- Say which entry points you did not drive. Don't report one as verified through a
  different path.

## Cleanup

```bash
bin/rgbm-local stop [--run <run-id>]
bin/rgbm-local stop --all
```

`stop` signals only a process whose command line carries this run's marker. A PID
reused by anything else is reported and left alone. Never kill by process name. It
sends SIGTERM to the run's process group, then SIGKILL after 10 s. It copies
`server.log` and `run.json` into the evidence directory, then deletes the run's
state directory. Evidence in `artifacts/` is never deleted by `stop`. Run `stop`
after every attempt, failed ones included, so no server or port is left behind.

## Helpers

- `bin/rgbm-local {launch,doctor,list,stop}`: Python 3 standard library. Any
  `python3` runs it; it starts the service with the repository's `.venv/bin/python`.
  `RGBMATRIX_SOURCE` overrides the checkout (default: the repository containing this
  skill). `RGBM_VERIFY_HOME` overrides `~/.cache/rgbm-verify`.
- `bin/rgbm-browser shot <path> --name <name> [--run <run-id>]` and
  `bin/rgbm-browser journey <file.mjs> --name <name> [--run <run-id>]`: Node 22+ and
  Playwright from this skill's `node_modules`. It sets `PLAYWRIGHT_BROWSERS_PATH` to
  this skill's `.browsers` itself. Journey output goes to
  `artifacts/<run-id>/<name>/` with a `journey.log` (steps, API calls, dialogs,
  console).
- `bin/rgbm-fft-standin <file.mjs> --name <name>`: one journey against a running FFT, with
  the supervisor, microphone, and panel stood in for. It starts and stops its own server.
- `journeys/<feature-id>.mjs`: maintained journeys for mapped features.
- `features/`: the verification map. Keep it in step with the app.

## Gotchas

- The fixed "Launch with these settings" bar covers part of the page in full-page
  screenshots. Prove a section with a shot of that element, not the full page.
- The Analyzer row shows "44.1 kHz assumed" on the Mac. With no running program
  there is no real sample rate; that's not a bug.
- `/setup` and the network status calls fail locally (no `matrix_network` helper
  socket). `shot /setup` exits 1 on the Mac because the page logs
  `Failed to load resource: ... 503 (Service Unavailable)`. That is expected here,
  not a regression. Wi-Fi behavior is Pi-only.
