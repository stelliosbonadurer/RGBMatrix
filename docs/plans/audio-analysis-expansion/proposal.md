# Evolvi RGB audio analysis expansion: technical proposal

Status: proposed for review, not approved for implementation

Baseline: `40bf8600` on `main`

Date: 2026-12-27

## Executive recommendation

Do not add eleven independent analyzers. Keep one capture owner and compile the features
needed by the visible layer plan into a small, concrete sequence of shared processing
stages:

1. one time-domain block stage;
2. one shared short-window spectrum stage;
3. cheap spectrum descriptors;
4. stateful musical stages that consume those descriptors; and
5. only when a selected feature truly needs it, one bounded shared sample/spectrogram
   history and a second transform cadence.

The first vertical slice should extend the already-proven `music-signals` path with
waveform/RMS and continuous centroid, bandwidth, flatness, and flux values, while
preserving its onset events. It can reuse the current samples and magnitude spectrum,
requires no second FFT, and gives several visually useful signals at low expected cost.
Beat/tempo should follow on the same onset envelope. Chroma/chords and pitch need a
longer real window; HPSS should be last.

This recommendation is intentionally narrower than a general audio graph. The logical
dependencies form a graph, but runtime execution should remain a precompiled tuple of
direct array kernels, matching ADR-0002.

## Evidence labels

- **Verified** means read from this repository or a cited primary source.
- **Estimate** means an order-of-magnitude planning value, not a Pi measurement.
- **Recommendation** is a proposed choice awaiting review.

## Current architecture assessment

### Capture and analysis

**Verified.** `main.main()` resolves the source and analysis window before matrix
initialization, builds one `AudioProcessor`, and gives lifecycle ownership to
`AnalyzerRegistry` (`my_programs/fft_program/main.py`). `AudioProcessor._audio_callback()`
copies one mono callback block, replaces `latest_samples`, increments a generation, and
wakes the worker (`core/audio.py`). It does no analysis and retains no older raw blocks.

`AudioProcessor._analysis_worker()` consumes only the newest generation. With several
bar projections or active music signals, `_process_latest_samples_once()` computes:

```text
samples * Hann -> np.fft.rfft(..., n=8192) -> np.abs(...) -> projections/signals
```

once per analyzed generation. The complex coefficients exist only in the local
`rfft` result and are discarded after `np.abs`. Current bar transports therefore expose
projected magnitudes, not raw samples, power, phase, or the full spectrum.

The callback block is also the real Hann window and hop: 512 samples by default,
non-overlapping, or 11.61 ms at 44.1 kHz. The 8192 transform is zero-padding; it does
not create the low-frequency information of an 8192-sample window. `analysis_window`
can relaunch the process with 512, 1024, 2048, 4096, or 8192 samples, but one value
currently applies to every analysis.

### Existing shared features

**Verified.** `MusicSignalsDetector.process()` (`core/music_signals.py`) already is a
shared feature extractor on the raw magnitude spectrum. It computes:

- bass, mid, treble, and whole-spectrum adaptive levels;
- log-compressed, half-wave-rectified spectral flux in three bands;
- adaptive onset thresholds from median + MAD, a recent flux peak, an absolute gate,
  and per-band refractory periods; and
- monotonic `(event_count, strength_sum)` totals so a latest-value consumer notices
  events missed between render frames.

`AudioProcessor.set_signals_active()` creates a fresh detector and publishes its fixed
`float64` vector through another two-slot transport. `AnalyzerRegistry` activates it
when a compiled layer resolves `music-signals` and turns it off when a committed plan
does not use that analyzer. One nuance: `compile_ordered_layer_plan()` resolves all
layers, including invisible ones, so a hidden `music-automata` layer currently keeps
the detector active even though it is not prepared or drawn.

### Publication and rendering

**Verified.** Every bar projection and the signals vector use `_LatestAnalysisTransport`:
two fixed slots, a short publication/lease lock, latest-value semantics, and epochs that
reject stale workers. There is no unbounded data queue.

`OrderedLayerPlan.prepare_frame()` (`core/layer_plan.py`) groups visible layers by
physical analyzer identity, leases each result once, invokes direct `layer.prepare`
callables, and releases before drawing. `draw_frame()` then runs precompiled layers in
order. A layer currently references exactly one `analyzer_id` and receives one numeric
array.

`structure_document_to_definition()` (`structural_control.py`) can replace the backend
and layers, but analyzers are launch-owned. `RuntimeCapabilities` already describes
analyzer types, result shapes/dtypes, named signals, and which analyzer types a layer
accepts. Validation and construction happen off the frame path, and activation happens
between frames.

### Measured headroom

**Verified.** Existing Pi evidence is workload-specific:

- one bars layer: about 102-122 swap FPS and about 60 unique FPS;
- two distinct bar projections: 78.5 swap FPS in the first check and about 44 FPS in a
  later two-layer/peaks check; the Python projection loop is suspected but unprofiled;
- `music-automata` alone: 93.9 swap FPS;
- bars plus `music-automata`: 64.8 swap FPS, 27.6 ms bars result-age p95, and about
  +0.15 process CPU cores; detector versus rendering cost was not isolated.

Sources: `docs/benchmarks/pi-check-results.md`, ADR-0001 through ADR-0003, and
`docs/lessons.md`. These results rule out assuming spare CPU from display FPS alone.

## Capability comparison

All costs below are **estimates** for Raspberry Pi 4, Python 3.11.2, NumPy 1.24.2,
44.1 kHz, and the default 512-sample/8192-point current spectrum. They name incremental
analysis cost, not renderer cost. Ranges are deliberately broad until measured.

| Capability | Calculation and required inputs | Proposed output and visual applications | Estimated Pi cost and latency | Options and principal limitations |
| --- | --- | --- | --- | --- |
| Onset detection | Existing path: log magnitude, positive frame difference, band aggregation, adaptive median/MAD threshold, gate, refractory period. Alternatives: high-frequency content or complex-domain novelty; the latter needs current and previous complex FFT coefficients. Requires magnitude history; raw audio is optional. | Continuous `onset_strength` plus event `count`, `last_sample`, and accumulated strength, globally and/or by band. Bursts, shock waves, palette flashes, particle births, scene cuts. | Existing detector already pays most work. Exposing global strength and timestamp: under 0.1 ms/update and under 10 KiB extra. Event latency roughly one hop/window: 12-25 ms at 512, plus peak confirmation if used. | Prefer custom NumPy, extending `MusicSignalsDetector`. `aubio` is a live C alternative; librosa/Essentia are reference oracles. False hits from vibrato/noise, missed soft attacks, threshold dependence, and band leakage remain. Current band onsets are verified on the synthetic track, not broad music. |
| Beat detection | Consume onset strength. A causal tracker predicts a pulse from recent inter-onset intervals or a comb/PLL; an offline-quality alternative estimates tempo by autocorrelation then uses dynamic programming to favor strong onsets with regular spacing. Needs seconds of onset history and tempo state, not another audio FFT. | `beat_count`, last/predicted beat sample, phase 0-1, strength, confidence, and bar subdivision if later justified. Synchronized expansion/contraction, traveling pulses, tempo-locked automata steps. | Streaming update under 0.2 ms/onset; periodic search about 1-5 ms at 1-2 Hz; under 100 KiB. First plausible beats in 1-3 s; confidence improves over 4-10 s. | Custom causal tracker or `aubio.tempo`; librosa dynamic-programming tracker is a useful offline oracle. Beat is perceptual, can be absent, and half/double-tempo errors, syncopation, rubato, sparse ambient music, and latency/accuracy tradeoffs are unavoidable. |
| Tempo/BPM | Autocorrelation or tempogram of the onset envelope over candidate lags, weighted by a tempo prior; optionally track lag with Viterbi/PLL and expose alternative peaks. Beat intervals provide another estimate after tracking begins. | BPM, confidence, stability, candidate half/double tempos, inter-beat interval, phase derivative. Rotation speed, animation clock, periodic palette drift, tempo-stable transitions. | Autocorrelation over 6-12 s at 86 Hz, refreshed 1-2 Hz: about 1-5 ms/refresh and 4-20 KiB history; negligible average load. Intrinsic stabilization 4-10 s, longer for sparse music. | Custom NumPy autocorrelation is small. `aubio` is live; Essentia/librosa are validation references. Octave ambiguity, tempo changes, irregular meter, genre priors, and onset errors dominate; BPM is not beat position. |
| Pitch detection | Monophonic F0 from raw audio with YIN: difference function, cumulative-mean normalization, thresholded minimum, parabolic interpolation; pYIN adds candidate probabilities, voicing, and Viterbi continuity. A cheaper spectral/HPS or YINFFT path can use magnitude but is less robust. Needs a longer raw window and usually history. | F0 Hz, MIDI note/cents, pitch class, voiced flag/probability, confidence, smoothed pitch and change event. Note-position cursor, pitch-controlled hue/height, tuner rings, melodic trails. | 2048-4096 samples, 20-43 updates/s: roughly 1-5 ms/update for optimized YIN and 2-10 ms for pYIN; 50-200 KiB. Algorithmic latency about 46-100 ms plus smoothing. | Custom YIN is feasible; `aubio.pitch` and Essentia `PitchYinFFT` are native candidates; librosa pYIN is an oracle. Fundamental pitch is well-defined mainly for one dominant periodic source. Chords, drums, missing fundamentals, octave errors, noise, and low F0 need more data. Polyphonic transcription is out of scope. |
| Chroma and chords | Precompute a 12×K pitch-class filter and multiply a power/magnitude spectrum into twelve semitone classes; normalize and optionally estimate tuning. Robust low notes need a real 4096+ sample window or CQT/HPCP peaks. Chords compare smoothed chroma against major/minor/no-chord templates; an HMM/Viterbi stage can reduce flicker. | Twelve chroma energies; dominant pitch class/tuning/confidence; chord root, quality, strength, change count/time. Key-colored rings, harmonic constellations, chord-change wipes, pitch-class automata. | Chroma projection about 0.2-1 ms/update if spectrum is available. A long-window transform at 10-30 Hz adds low-single-digit core percent. Chord matching is under 0.2 ms; history under 200 KiB. Chroma latency about 90 ms; stable chord labels usually 0.5-2 s. | Custom fixed filter/template matcher first; librosa chroma and Essentia HPCP/chords as oracles. Chroma discards octave, confuses harmonics with fundamentals, depends on tuning, and is polluted by percussion. Chord vocabulary, inversions, extensions, non-Western harmony, and rapid changes challenge template methods. |
| Spectral centroid | Brightness center of mass: `sum(f[k] A[k]) / sum(A[k])`, with a silence guard. Uses current magnitudes and a precompiled frequency vector. | Centroid Hz and normalized 0-1 brightness. Horizontal color temperature, spotlight position, gradient center, particle speed. | About 0.05-0.2 ms/update, one scalar plus a 16-32 KiB fixed frequency vector. Current 12 ms block latency. | Custom NumPy. librosa/Essentia are numerical references. Loud high-frequency noise dominates; it is level- and band-limit-sensitive and is not pitch. |
| Spectral flux | Positive difference between current and previous log magnitude or normalized power, summed/mean globally or by bands. Uses two magnitude frames; complex flux additionally uses phase prediction. | Global/band flux 0-1 or calibrated units, positive/negative flux, novelty confidence. Turbulence, motion acceleration, reactive trails, and the onset envelope itself. | Existing signals already allocate 4097-element log/previous/difference buffers. Additional published values are effectively free; a separate simple implementation is about 0.1-0.5 ms/update and 32-100 KiB. One-hop latency. | Extend current custom detector. librosa SuperFlux/complex flux or Essentia can benchmark alternatives. Gain changes, vibrato, noise, normalization, skipped generations, and chosen band scale affect it. Flux measures change, not necessarily a musical event. |
| Waveform and RMS | RMS `sqrt(mean(x²))`, peak/crest, optional DC; waveform for 64 columns should publish per-segment min/max (or an anti-aliased decimation), not the raw block. Uses current raw samples before the Hann window. | RMS/peak/crest plus fixed 64×2 min/max waveform. Oscilloscope, mirrored ribbons, amplitude breathing, clipping indicators. | Under 0.1 ms/update; roughly 0.5 KiB output and small fixed scratch. Current 12 ms block latency. | Custom NumPy only; a library adds no value. A 512-sample view shows only 11.6 ms, so bass shapes are incomplete; min/max preserves transients but not phase continuity across dropped blocks. RMS is level, not perceived loudness. |
| Spectral flatness | Geometric mean divided by arithmetic mean of nonnegative power, computed stably as `exp(mean(log(P+eps))) / mean(P+eps)`. Uses magnitude/power. | 0-1 tonality/noisiness, optionally per broad band. Dissolve versus crisp geometry, noise-driven texture, tonal/noise palette blending. | About 0.1-0.4 ms/update and one 16-32 KiB log scratch if not fused with flux. Current block latency. | Custom NumPy and reuse the flux log buffer where semantics agree. librosa/Essentia are references. Silence needs a defined output; broadband distortion and percussion appear noisy, dense chords can be less flat than listeners expect, and the value depends on band limits. |
| Spectral bandwidth | Weighted p-th central moment around centroid; for p=2, square root of weighted variance. Reuses magnitudes, frequency vector, centroid, and denominator. | Bandwidth Hz/normalized spread, optionally skew later. Shape width, blur radius, fan-out, radial thickness. | About 0.05-0.3 ms/update; one fixed/scratch K-vector if not algebraically fused. Current block latency. | Custom NumPy; librosa as oracle. Sensitive to noise, spectral range, and dominant peaks; does not distinguish two separated clusters from one broad cluster with the same variance. |
| Harmonic-percussive separation | Median-filter a magnitude spectrogram across time to favor stable harmonics and across frequency to favor vertical transients; form hard or Wiener-like masks `H^p/(H^p+P^p)`. Magnitude history is enough for masks/energy; inverse-STFT audio needs complex coefficients and overlap-add. | First expose harmonic/percussive energy ratios and masked feature views, not waveforms. Percussion flashes over harmonic backgrounds, two coupled particle systems, harmony-colored sustain with separate beat impacts. | At 4097 bins × 31 frames, one float32 history is about 0.5 MiB; masks/scratch likely 2-5 MiB. Median filtering is roughly 5-30 ms/update unless native/optimized. A centered 31-frame kernel adds about 174 ms at hop 512 (or more at slower cadence). | Prototype with librosa offline; production would need measured native/SciPy/Essentia support or a deliberately cheaper causal approximation. Smearing, mixed attacks, short notes, parameter dependence, and causal quality are major limits. Full separated audio is much more expensive and not yet justified. |

Algorithm references: librosa documents [spectral centroid](https://librosa.org/doc/main/api/generated/librosa.feature.spectral_centroid.html),
[bandwidth](https://librosa.org/doc/main/api/generated/librosa.feature.spectral_bandwidth.html),
[flatness and its formula](https://librosa.org/doc/latest/_modules/librosa/feature/spectral.html),
[RMS](https://librosa.org/doc-playground/latest/generated/librosa.feature.rms.html),
[spectral-flux onset strength](https://librosa.org/doc/1.1.0/api/generated/librosa.onset.onset_strength.html),
[chroma](https://librosa.org/doc/main/api/generated/librosa.feature.chroma_stft.html), and
[HPSS](https://librosa.org/doc/main/api/generated/librosa.effects.hpss.html).
The beat/tempo design follows Ellis's [onset-autocorrelation and dynamic-programming
tracker](https://labrosa.ee.columbia.edu/~dpwe/pubs/Ellis06-beattrack.pdf) and the
[tempogram](https://librosa.org/doc-playground/latest/generated/librosa.feature.tempogram.html).
Pitch follows the [YIN paper](https://www.ee.columbia.edu/~dpwe/papers/deChevK02-yin.pdf).
Chords/HPCP behavior is cross-checked against Essentia's
[HPCP](https://essentia.upf.edu/reference/streaming_HPCP.html) and
[ChordsDetection](https://essentia.upf.edu/reference/streaming_ChordsDetection.html).
Median-filter HPSS comes from [FitzGerald 2010](https://www.dafx.de/paper-archive/2010/DAFx10/DerryFitzGerald_DAFx10_P15.pdf).

## Window and cadence plan

**Recommendation.** Keep feature cadence independent from render cadence. The worker
owns sample time; renderers lease the latest complete result and never schedule analysis.
Each feature stage has an integer hop in capture generations and runs only when due.

| Stage | Suggested real window / hop | Rate at 44.1 kHz | Why |
| --- | --- | ---: | --- |
| Waveform/RMS, centroid, bandwidth, flatness, flux, onset | current 512 / 512 | 86.1 Hz | Low latency and direct reuse of current work. Larger launch windows naturally reduce this rate. |
| Beat state | onset update every block; tempo search every 0.5-1 s | 1-86 Hz | Phase/event state is cheap; periodicity search need not run per block. |
| Pitch | 2048-4096 / 1024-2048 | 21.5-43.1 predictions/s | Enough cycles for useful F0 while limiting repeated work. |
| Chroma | 4096-8192 / 1024-2048 | 21.5-43.1 Hz | Actual low-frequency resolution, not zero-padding; chord labels can update at 5-10 Hz. |
| HPSS masks | 2048-4096 / 512-1024, 17-31 spectral frames | 43.1-86.1 Hz input; publish 10-30 Hz | Needs both time and frequency context; publishing every input frame is unnecessary. |

The current callback block cannot itself become an overlapping 4096-sample analysis
window: only the latest block survives. A later tonal/pitch milestone needs one bounded
single-producer sample history owned by the capture/analysis worker. The callback should
still make one bulk copy and publish generation metadata; it must not assemble windows.
The worker should copy or gather a complete scheduled window into a stable preallocated
buffer, then run every due transform from it. This is the prerequisite named by
`docs/roadmap.md#several-fft-transforms`.

## Recommended architecture

```text
PortAudio callback
  bulk-copy newest mono block; generation + sample clock; wake worker
                           |
                           v
shared capture owner (one InputStream)
  latest block now; bounded sample history only when a selected feature needs it
                           |
                           v
compiled FeaturePipelinePlan (analysis worker; newest generation only)
  time block -----------> waveform/RMS ------------------------------+
  short Hann/rFFT ------> complex -> magnitude/power ----------------+----+
                                  |                                   |    |
                                  +-> current bar projections         |    |
                                  +-> centroid/bandwidth/flatness     |    |
                                  +-> flux -> onset -> beat/tempo     |    |
  optional long window/transform -> pitch; chroma -> chord            |    |
  optional spectrogram history ----> HPSS masks/ratios                |    |
                                                                       v    v
                         fixed latest-value feature views + event state
                                      |
                                      v
compiled OrderedLayerPlan
  lease each required view once -> direct layer.prepare calls -> release
  -> draw visible layers bottom-to-top -> SwapOnVSync
```

### Concrete ownership

1. **Capture owner.** `AudioProcessor` (or a narrowly renamed successor only if the
   implementation project approves it) remains the sole `InputStream` and sample clock.
   No analyzer opens audio.
2. **Transform owner.** The worker owns transforms and stable scratch. Keep the current
   transform identity. Add a second transform plan only when a pitch/chroma slice proves
   that current geometry cannot meet its acceptance criteria.
3. **Feature stages.** Small concrete kernels consume named upstream arrays/state.
   Compile a topologically ordered tuple once. Do not execute a generic graph, mappings,
   dynamic dispatch, validation, or dependency lookup per block.
4. **Stateful processors.** A processor owns its fixed history and counters:
   previous spectrum for flux, threshold history for onsets, onset ring and pulse state
   for rhythm, F0 state for pYIN, chroma smoothing for chords, and spectrogram columns
   for HPSS. Generation gaps advance time exactly as `MusicSignalsDetector` does.
5. **Publication.** Use separate fixed feature views by update domain, not one growing
   all-features vector that every layer must copy/lease. Likely groups are `time`,
   `spectral-low-level`, `rhythm`, `tonal`, and `hpss`. A view remains a fixed NumPy
   layout with catalog metadata compiled into direct indices.
6. **Layer requirements.** Add trusted `required_features` metadata/function to a
   `LayerType`, derived from normalized layer settings at compile time. The registry
   unions requirements from **visible** layers, expands their fixed dependencies, and
   prepares/commits the pipeline with the layer plan. The public structure should not
   expose the internal DAG. Keep `analyzer_id` for current compatibility until a real
   multi-source need proves a schema change useful.
7. **Disablement.** If no visible layer requires a stage, it has no worker callable and
   owns no live large history. A frame-boundary plan commit enables/disables stages and
   retires their epochs. Decide separately whether state resets on disable; event counts
   should remain monotonic if current `music-signals` semantics are preserved.

### Why this is not eleven analyzers

- Centroid, bandwidth, flatness, flux, onset, chroma, and HPSS masks all start from a
  shared spectrum or spectrogram.
- Beat and tempo consume onset strength, not audio.
- Chords consume chroma, not another FFT.
- Waveform/RMS and YIN consume shared captured samples.
- Independent analyzer objects would either duplicate work or need hidden cross-analyzer
  coupling. Shared feature stages make dependencies explicit while the compiled plan
  keeps execution direct.

### Continuous and discrete contracts

**Recommendation.** Continuous features publish the latest sample-clock-stamped vector:

```text
generation, center_sample, published_ns, values[], confidence[]
```

Discrete events should not be represented as a one-frame boolean; renderers can miss it.
For the first slice, extend the proven monotonic aggregate contract:

```text
event_count, strength_sum, last_event_sample, last_strength
```

A consumer detects a count increase, can average accumulated strength, and knows the
latest timing. Beat state additionally publishes continuous phase and predicted next-beat
sample. Introduce a fixed event journal only if an accepted visualization needs every
individual timestamp; if added, it must have a fixed capacity, sequence range, and
overflow counter, never back-pressure capture or analysis.

## Implementation choices

### Recommended production baseline: custom NumPy

The cheap features are a few reductions and elementwise operations, and the repository
already has fixed buffers, a detector, transports, compile-time catalogs, generation-gap
semantics, and allocation tests. Custom NumPy minimizes dependencies and makes reuse and
allocations explicit. Precompute frequencies/filter weights, use `out=` where available,
and fuse shared denominators/log spectra only when tests show identical semantics.

### Libraries

| Option | Strength | Cost/risk | Recommended role |
| --- | --- | --- | --- |
| librosa | Broad, readable reference implementations for every requested family; ISC license. | The current 1.1.0 release requires Python 3.13, while the Pi is 3.11.2. Compatible 0.11 adds SciPy, Numba, scikit-learn and other untracked dependencies and is designed primarily around array/offline workflows. | Separate development/oracle environment and prototype notebooks, not the production worker. [PyPI](https://pypi.org/project/librosa/) and [0.11 package](https://pypi.org/project/librosa/0.11.0/). |
| aubio 0.4.9 | Native C onset, live tempo/beat, pitch, descriptors; small streaming API. | GPLv3; latest release is from 2019; source build/Python 3.11/Bookworm/AArch64 must be proven, and feeding aubio could duplicate window/FFT work. | Benchmark candidate for pitch and causal beat only, behind the existing capture. [Project](https://github.com/aubio/aubio) and [PyPI](https://pypi.org/project/aubio/). |
| Essentia | Very broad optimized C++ streaming MIR catalog, including HPCP/chords/pitch/rhythm. | AGPLv3, beta packaging, heavier build; current PyPI listing lacks a Linux AArch64 wheel. Its documented `RhythmExtractor2013` relies on whole-track statistics and is not suited to real time. | Offline oracle or targeted native experiment after license/build review; not the first dependency. [Documentation](https://essentia.upf.edu/documentation.html), [rhythm note](https://essentia.upf.edu/tutorial_rhythm_beatdetection.html), [PyPI](https://pypi.org/project/essentia/). |
| Custom native extension | Full control and potential GIL relief. | New build/deploy surface and substantial maintenance; benefits are unmeasured. | Only after a custom NumPy vertical slice fails an approved Pi gate and profiling names the kernel. |

## Prioritized roadmap

The order balances visual value, expected cost, and architectural risk. Each milestone is
a separately reviewed vertical slice; later rows are not approved work.

| Priority | Slice | Why now / gate before continuing |
| --- | --- | --- |
| P0 | Accuracy and performance harness | Extend the deterministic 120 BPM track with scalar-feature oracle vectors and add saved/streamed block replay. Establish feature-age and stage-cost telemetry. No architecture expansion without a baseline. |
| P1 | Low-level bundle + one proving layer | Add waveform/RMS, centroid, bandwidth, flatness, and continuous flux to the existing shared-spectrum path; preserve current onset values bit-for-bit. Compile requirements from a single layer. Proves value with no new transform/history. |
| P2 | Rhythm bundle | Add causal beat phase/events and BPM/confidence from the onset envelope. This has high visual payoff and reuses P1. Decide event timing contract and recovery after silence/tempo change. |
| P3 | Tonal bundle | Add bounded sample history, one measured long-window cadence, 12-bin chroma, tuning, and simple chord templates. This is the first legitimate reason to support another transform geometry. |
| P4 | Monophonic pitch | Add YIN/pYIN or a measured aubio candidate on the shared long raw window. Keep it explicitly “dominant monophonic F0,” not polyphonic transcription. |
| P5 | HPSS feature masks | Prototype masked harmonic/percussive energy and downstream descriptors offline, then measure a native or cheaper causal implementation. Do not reconstruct audio unless a later visual needs it. |

P1 should not first build a universal scheduler. A direct extension of the existing
signals worker is sufficient. Generalize into `FeaturePipelinePlan` only when P2/P3 adds
a second cadence or another layer type needs a different subset; that is the demonstrated
benefit threshold.

## Validation and benchmarking

### Hardware-free correctness

1. **Deterministic signals.** Extend `tests/fft_music_track.py` with tempo changes,
   swing/syncopation, single tones, glides, chords, noise, silence, clipping, and
   harmonic/percussive mixtures. Keep ground truth explicit.
2. **Numerical oracles.** In a separate research environment, compare centroid,
   bandwidth, flatness, RMS, chroma, YIN, and HPSS against version-pinned
   librosa/Essentia results. Commit small numeric fixtures, not library dependencies.
3. **Accuracy metrics.** Onsets: one-to-one precision/recall/F1 within 50-70 ms. Beats:
   event F1/continuity and phase error. Tempo: percentage within 4%, reported both strict
   and half/double-tempo tolerant. Pitch: voiced F1, cents error, and gross octave error.
   Chords: duration-weighted root/major-minor/no-chord accuracy. Low-level features:
   tolerance against formulas/oracles. HPSS: mask/energy agreement first.
4. **Invariants.** Tests must assert one `InputStream`, the approved transform count per
   generation, newest-only processing, fixed slot/history identities, epoch retirement,
   inactive-stage non-execution, generation-gap time, and no per-frame configuration
   construction.
5. **Allocations.** Use the existing `tracemalloc` pattern for feature kernels and layer
   prepare paths. Name every retained history, per-update allocation, copy, lock, and
   wait. The callback remains one bulk copy plus metadata.

### Future Pi measurement (requires a separately approved plan)

Use committed baseline and candidate SHAs, the same USB source, matrix flags, audio,
layer scene, temperature state, and counterbalanced order. Measure at least two arms:
baseline scene and identical scene with the required feature stages active. A second
scene should exercise the new layer without conflating analysis with a much denser
renderer; sampled stage timings separate them.

Record:

- callback rate/status and analyzed/published fraction;
- skipped generations, transport drops, worker failures, and transform count;
- per-stage update count and sampled p50/p95 duration;
- feature age at layer prepare and standard result age at display;
- swap FPS and unique-content FPS;
- process-tree CPU, PSS/RSS, temperature, and throttling; and
- visible correctness on representative music, explicitly separate from metrics.

Suggested initial P1 gates for discussion, not approval: no second stream or transform;
zero worker failures; analyzed/published fraction at least 97.5%; standard result-age
p95 no more than 2 ms or 10% above its matched baseline (whichever is larger); unique
content at least 95% of baseline; no more than +0.10 CPU core and +5 MiB PSS for the
low-level bundle. Later rhythm/tonal/HPSS slices need their own cost budgets rather than
inheriting P1's.

Unit tests cannot prove audio content, native-library compatibility, callback timing,
GIL contention, GPIO output, or panel appearance. Those remain T3 evidence.

## Open questions and decisions for review

1. **First visual:** Which P1 feature combination has a concrete layer concept worth
   building? The architecture should follow that use, not expose features speculatively.
2. **Requirement source:** Should hidden layers disable their analysis (recommended) or
   keep it warm so showing them resumes state immediately?
3. **Event contract:** Are monotonic totals + last timestamp sufficient, or does an
   accepted visual require a bounded event journal with every timestamp?
4. **Long-window policy:** When P3 arrives, should the default 512 callback feed one
   overlapping long-window transform, or should users relaunch the entire runtime with
   a larger analysis window and accept slower onset response?
5. **Feature state on disable:** Reset adaptive thresholds/tempo/chord state, preserve
   it for a bounded idle time, or retain only monotonic event totals?
6. **Public schema:** Keep feature requirements implicit in trusted layer types
   (recommended), or let users configure analyzers/features explicitly? The latter is a
   much larger UI, validation, and compatibility surface.
7. **Libraries/licenses:** Is GPL/AGPL acceptable for a public project/deployed device?
   If not, aubio and Essentia are oracle-only regardless of performance.
8. **Pitch promise:** Is dominant monophonic pitch useful enough given mixed phone audio,
   or should chroma/chords take precedence and pitch stop at an experimental layer?
9. **HPSS scope:** Are harmonic/percussive ratios and masks enough, or is separated audio
   required? No current visualization demonstrates a need for reconstruction.
10. **Performance gates:** Accept, tighten, or replace the proposed P1 relative budgets
    before any candidate implementation or Pi measurement.

## Proposed review outcome

Approve only P0 and a named P1 visualization, plus these architecture constraints:
one capture, reuse the current FFT, demand-driven visible-layer requirements, fixed
latest-value views, monotonic discrete events, and no new runtime dependency. Defer a
general multi-transform feature pipeline until P3 makes its benefit concrete.
