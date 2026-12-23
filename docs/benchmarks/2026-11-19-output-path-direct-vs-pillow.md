# 2026-11-19: direct `SetPixel` versus one Pillow `SetImage`

**Outcome: no material win; `direct` stays the default.** The `pillow-bulk` backend
was kept as an explicit option ([ADR-0004](../decisions/0004-direct-backend-default.md)).

## Question

On a 64×64 panel, does replacing many Python-to-Cython `SetPixel` calls with one
reused Pillow `RGB` image and one `SetImage` call raise displayed and fresh-content
frame rates? The approved bar for a "material win" was 10%.

## Method

The threaded analyzer and latest-value transport were fixed; only output changed.

- **Direct:** clear the native canvas, `SetPixel` each visible bar pixel.
- **Pillow:** clear and fill one reused image, then one `SetImage`; the binding
  traverses all 4,096 pixels.

Four fresh processes in the order `direct-1 → pillow-1 → pillow-2 → direct-2`, each
settled for 60 s and measured for exactly 300 s on live music. Per-frame `uint64`
samples covered renderer, swap, draw-through-swap, result age, sequence, and visible
pixel density; an observer sampled the process every 5 s.

## Results

| Run | Swap FPS | Total p50 ms | Total p95 ms | Renderer p50 ms | Swap p50 ms | Unique FPS |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `direct-1` | 104.377 | 4.053 | 4.388 | 1.529 | 2.518 | 60.677 |
| `pillow-1` | 101.428 | 3.968 | 4.372 | 1.996 | 1.977 | 59.566 |
| `pillow-2` | 102.385 | 4.007 | 4.366 | 1.976 | 2.047 | 59.543 |
| `direct-2` | 104.256 | 4.076 | 4.369 | 1.510 | 2.594 | 60.286 |

Pooled, Pillow relative to direct (positive is better): swap FPS −2.31%,
draw-through-swap p50 +1.70% and p95 +0.27%, renderer p50 −30.66%, swap p50 +21.28%,
unique-content FPS −1.53%. Both counterbalanced pairs agreed. All runs were valid:
97.3–98.3% of callbacks published, result-age p95 under 23.22 ms, no callback or
worker failures, throttling `0x0`, 45.7–53.0 °C. Pillow used about 92% process CPU
against 87%.

## Why one call was not faster

- **Call count is not work count.** `SetImage` loops over every pixel and calls
  native `SetPixel` internally; the scenes averaged 389–457 lit pixels, so Pillow
  touched about ten times more pixels.
- **Work moved, it didn't disappear.** Renderer time rose about 31% while the
  measured swap fell 17–21%, because `SetImage` writes the canvas before
  `SwapOnVSync` begins. Stage timers must follow where work happens, not API names.
- **Reuse is not zero-copy.** The binding still translates Pillow's storage pixel
  by pixel.

## Scope caveat

This holds for **one sparse bar layer**. The loop was refresh-bound (about 104 Hz),
so no output-path change could pass an FPS gate at this workload. Direct drawing
grows with lit pixels across layers while a full-frame upload is fixed, so dense or
multi-layer scenes might reverse the result. A credible next attempt is a native
contiguous-buffer binding method with validation outside the frame loop, measured with
the same counterbalanced gate. Later checks found `pillow-bulk` slower with lit
multi-layer scenes as well ([pi-check-results.md](pi-check-results.md)); its removal
is on the [roadmap](../roadmap.md#deprecate-pillow-bulk).
