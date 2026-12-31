# Browser demo: phone and Pi in one tab

Branch `browser-demo-spike`. This is a portfolio demo with the controller's real phone
pages on the left and the Pi on the right. The Pi's real control plane and Evolvi Music
runtime run as Python in the browser through Pyodide 0.25.1 (Python 3.11,
NumPy 1.26). There's no server: a static host serves everything.

## How it fits together

```text
phone iframe (matrix_controller/static pages, unchanged)
   │ fetch /api/v1/...                     page files under <demo>/phone/
   ▼
service worker (sw.js) ──── MessagePort ────┐
                                            ▼
runtime worker (runtime.worker.js) = "the Pi", in Pyodide
   browser_controller.py: web_service's real request handler, stores,
   registry and VisualizationSupervisor
       │ process_factory(argv, env)  →  BrowserFftRuntime (browser_runtime.py)
       ▲ capture worklet audio            │ 64×64 RGB frames
demo page (demo.js): audio sources, LED panel drawing ◄──┘
```

| Replaced on the Pi | By | File |
| --- | --- | --- |
| The FFT child process | `BrowserProcess` from the supervisor's injected `process_factory`. It parses the real argv with the FFT program's own parser, and reads the launch structure and custom themes from the real environment | `tools/browser_demo/browser_controller.py` |
| `RuntimeControlServer` (Unix socket) | `BrowserRuntimeChannel`: same surface, calls the child in-process, and raises `RuntimeRemoteError` like the socket does | same |
| `ThreadingHTTPServer` | `BrowserDemoHost.http`: one handler instance per request, over in-memory buffers | same |
| `main.py`'s render loop, analysis worker, control listener | `BrowserFftRuntime`: same construction as `main.py`; one call per block and per frame; `InlineRuntimeBridge` | `my_programs/fft_program/browser_runtime.py` |
| Native matrix canvas | `ArrayCanvas`, drawn by the page; `led_brightness` is applied when drawing | same, and `tools/browser_demo/demo.js` |
| PortAudio callback | AudioWorklet, 512-sample chunks; the audio processor joins them into a longer `analysis_window` | `tools/browser_demo/capture.worklet.js` |
| USB microphone | Generated demo track, the visitor's microphone, or an audio file | `tools/browser_demo/synth.js`, `demo.js` |
| Frame-rate sampler thread | The worker calls `sample_once()` every `SAMPLE_INTERVAL_SECONDS` | `runtime.worker.js` |
| State files | IndexedDB-backed `/home/pyodide/state`, so scenes survive a reload; Reset demo clears it | `runtime.worker.js` |

The pages use absolute paths. `build_bundle.py` rewrites each known form to a
`__PHONE__/` token, and the service worker replaces it with its own path, so the demo
works under any URL prefix. If a page gains an absolute path no rule covers, the build
and `tests/test_browser_demo_host.py` fail.

Only Evolvi Music is listed: the other programs need their own frame drivers. Bluetooth
reports unavailable, and Wi-Fi setup shows a stub page.

## Run it

From the repository root, with the Mac venv:

```bash
.venv/bin/python tools/browser_demo/build_bundle.py   # dist/: Python bundle + rewritten pages
cd tools/browser_demo && python3 -m http.server 8811 --bind 127.0.0.1
```

Open `http://127.0.0.1:8811/`. A service worker needs `localhost`/`127.0.0.1` or
HTTPS. Pyodide and NumPy load from the jsDelivr CDN; the bundle is about 240 KB.

Tests: `tests/test_fft_browser_runtime.py` (the driver) and
`tests/test_browser_demo_host.py` (the host, through the real handler, and the page
rewrite). Both run under CPython in a subprocess, because the demo swaps module
state that other tests use.

## Measured (Mac, headless Chromium, 48 kHz)

| Case | fps | Render per frame | Worker busy |
| --- | ---: | ---: | ---: |
| 1 layer, window 512, phone pages polling | 62 | 1.5–2.1 ms | 18–22 % |
| 2 layers, window 512 | 62–63 | 2.1–2.3 ms | 22–23 % |
| 8 layers, 8 projections, gradient (phase 1 page) | 52 | 10.9 ms | 97 % |

Python, NumPy and the bundle load in 2.5–3 s here with a warm CDN. Phones, Safari and
Firefox are untested.

## Known gaps

- The supervisor builds `RuntimeControlServer` by module name, so the host swaps that
  name. The driver calls two private `AudioProcessor` methods, and the host resets the
  theme registry's private dict between launches. A merge should add public seams.
- Only the `direct` backend; `pillow-bulk` raises.
- The panel is fixed at the launch's `led_cols × led_chain` by `led_rows × led_parallel`.
  Pixel mappers and the other `led_*` driver options have no effect.
