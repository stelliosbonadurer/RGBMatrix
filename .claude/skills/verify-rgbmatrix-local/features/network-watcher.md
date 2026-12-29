# Background Network Watcher

The Network screen shows the Pi's ongoing observation regardless of the panel program. Opening it never launches a display. Users can mark iPhones and explicitly show, stop, or test the optional panel display.

## Sub-features

- `observe`: device count, cadence, last scan, device details, iPhones, away devices and recent changes.
- `health`: scanning, unavailable, disabled, stopped and stale states; retry after a failed poll.
- `mark`: mark/unmark an iPhone with any panel program or no program running.
- `panel`: explicitly show Network Watcher, stop only its display, test only its running alert.
- `display options`: `/programs/network_watcher/display`, the ordinary program page with the display's own options.

## How to get to it (user POV)

- Home top navigation → Network (`/network-watcher`).
- Home Programs → Network Watcher (`/programs/network_watcher`).
- Home Now playing → Open when Network Watcher runs (same program URL).
- Bookmark either URL.

## Driving it with rgbm-browser

Preconditions: a fresh local run, doctor healthy. The maintained journey replaces only observation/status/action API responses with fixtures; pages, scripts and navigation are real. No scan or panel child runs.

- **Navigation**: `page.getByRole('link', {name: 'Network', exact: true}).click()`; the count and 60-second cadence appear while the mocked panel is idle. The journey also clicks `page.locator('#program-list').getByRole('link', {name: /Network Watcher/})` and asserts neither entry launches a program.
- **Details**: `page.locator('summary').filter({hasText: 'Test phone'}).click()`; IP/MAC, arrival and visit details appear while FFT is the mocked active program.
- **Mark**: `page.getByRole('button', {name: 'This is an iPhone'}).click()`; the global watcher action is recorded and reloading reads the mark back from the fixture.
- **Panel**: `page.getByRole('button', {name: 'Show on panel'}).click()`; only this click sends a launch. `Test alert` names the watcher run; `Stop panel display` stops the fixture display while observation remains visible.
- **Failure and retry**: fixture scan error/stale state appears on the next poll; a 503 retains visible data; the next successful poll clears the warning without any launch.
- **Run**: `bin/rgbm-browser journey journeys/network-watcher.mjs --name network-watcher`.

## Gotchas

- Mutations in this journey are browser route fixtures, not proof of persistence, actual scanning or hardware output. Python service tests cover storage/API integration.
- The journey covers both home entries; Now playing Open shares the program URL but is not clicked in this journey.
- Background scans send local discovery probes; background does not mean packet-free observation.
- Test alert is hidden unless status says the actual Network Watcher visualization is running.
