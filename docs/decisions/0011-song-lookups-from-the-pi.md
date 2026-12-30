# 0011: The album-art layer looks songs up from the Pi, in its own process

Status: Accepted 2026-12-30
Source: user decision (ShazamIO for the album-art layer)

## Context

The `album-art` layer shows the cover of the song that is playing, heard through the
capture the visualizer already has. Naming the song needs an online service, and the
phone can't do it: its page isn't open while the panel runs. [ADR-0010](0010-third-party-hosts-from-the-phone.md)
keeps the controller off the internet. Shazam has no official client for the Pi;
ShazamIO is an unofficial one with 17 packages behind it, some native.

## Decision

- One exception: a helper process owned by the FFT child
  (`my_programs/fft_program/core/song_helper.py`) may reach Shazam and Apple's artwork
  servers. The controller and the FFT process itself still make no internet request.
- It runs only while an `album-art` layer, or a layer whose bars or particles use an
  `album*` theme, is visible, and only with the saved Song recognition switch on. The
  switch is the consent: off by default, and the page asks when an edit or a loaded scene
  newly needs it. Hiding the layers still stops the lookups by itself. What is sent is an
  audio fingerprint, never a recording.
- The packages are pinned, live in their own environment under `/opt`, and run only as
  the matrix library's `daemon` account, with an empty environment and only pipes to the
  FFT process. Covers are fetched only over https from `*.mzstatic.com`, with size
  limits, and decoded in the helper.
- Song names are never logged.

## Consequences

- This is not the split [ADR-0001](0001-single-process-fft-runtime.md) rejected: capture,
  analysis, and drawing stay in one process. The helper keeps ShazamIO's imports, network
  waits, and decoding off the FFT process's GIL, and a crash there costs only the cover.
- Shazam can refuse or break the client at any time. Another recognizer needs only a
  helper that speaks the same two-line protocol.
- The pinned packages need a deliberate update now and then.

## Evidence

`tests/test_fft_album_art.py`. On the Mac, 2026-12-30: four 12 s preview clips were named
correctly, clean and at a tenth of the level with added noise; plain noise found nothing.
After about 15 requests in two minutes Shazam began refusing some.

On the Pi, 2026-12-30, at `117380c`: `pi_cycle.py check`, Bluetooth, `direct`, adaptive
pause, one 20 s run each of the user's four layers (three visible) and the same with a
full-size cover at the bottom. Both passed every gate.

| | Without | With album art |
|---|---:|---:|
| Frames per second | 134.5 | 133.5 |
| Fresh frames per second | 77.2 | 77.6 |
| Sound age, p95 (limit 23.22 ms) | 18.2 ms | 20.9 ms |
| Audio analyzed | 97.0% | 97.0% |
| CPU cores (FFT and helper, warm-up included) | 0.89 | 1.04 |
| Temperature | 48.7 °C | 50.1 °C |

The helper ran as `daemon` at nice 19 with about 50 MB resident. In the scene launched
afterwards it had decoded a cover within 14 s. One run each, so small differences may be
chance. The first lookup fell mostly in the 12 s warm-up: its CPU time is in the cores
figure, but its effect on frames isn't measured. Not tested: whether that cover was the right one, hours of normal use against
Shazam's limits, and the USB mic in a room.

The album themes and the switch, at `08e6e5f`: with both unused, the user's layers on the
USB mic ran as they did at `117380c`, and both commits analyzed less than the 95% limit
([results](../benchmarks/pi-check-results.md#album-themes-and-the-song-recognition-switch-08e6e5f-2026-12-30)).
Not measured on the Pi: either one in use.
