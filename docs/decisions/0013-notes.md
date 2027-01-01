# 0013: Notes are a shared spectrum reading, shown first as bars

Status: Accepted 2026-12-30; the choice in a bars layer is replaced by [ADR-0032](0032-notes-layer-type.md)
Source: user request (notes as an alternative to frequencies, and later for colors and
other layers)

## Context

A pitch-class profile (chroma) says which of the 12 notes sound, whatever the octave. It
needs a window long enough to tell semitones apart, which a layer can now have
([ADR-0012](0012-analysis-per-layer.md)). More than bars will want it.

## Decision

- `core/notes.py` turns a magnitude spectrum into 12 values. It finds the spectrum's
  peaks, interpolates each one's frequency between bins, and adds its energy to the nearest
  note (A4 = 440 Hz). Partials above 1 kHz count less, 6 dB an octave, because most there
  are overtones that belong to other notes.
- A bars layer picks it with `frequency_scale: notes` ("Bars show" on the page): 12 equal
  bars, C to B. It is a projection like any other, so levels, smoothing, themes, peaks, and
  particles work unchanged, and there is no new setting or analyzer.
- The base noise floor applies. Aggregation and the floor and weighting curves don't: they
  place things along a range whose octaves are now folded together. Their values are kept.
- With the analysis `shared`, notes use overlapping 8192-sample windows, not the launch's,
  because the launch's is usually too short. A layer's own choice is used as it is.
- Any other user asks for a 12-column `notes` projection and leases the bare values, C
  first. It costs no FFT that a notes layer at the same window doesn't already run.

## Consequences

- An 8192 window covers 186 ms, so notes react later than short-window bars.
- Overtones light other notes: the third partial is a fifth up, the fifth a major third.
  Drums light all 12 a little. Instruments tuned about a quarter tone off A4 = 440 Hz fall
  between notes.
- Calibrating the noise floor is for frequency bars only.
- Nothing names chords or keys yet.

## Evidence

- `tests/test_fft_notes.py`, on generated sound with 8192-sample windows: every note
  from C2 to B6 with six partials is named right, also 30 cents flat or sharp; four chords
  light their own notes and no others above half height; two notes a semitone apart both show
  from A3 (220 Hz) up. Real recordings are not tested.
- Mac, 256 step: a notes layer takes an analysis from 38 to 95 µs beside a 1024 launch, and
  from 145 to 181 µs beside a window per frequency. About 20 µs of that is reading the
  notes; the rest is what any 8192-window layer costs.
- Pi: the standard check passed with this version ([results](../benchmarks/pi-check-results.md)),
  on frequency bars. A layer that shows notes is not measured there.
