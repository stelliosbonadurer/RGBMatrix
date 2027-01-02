# 0031: A layer's noise floor comes from the room, unless it has its own

Status: Accepted 2027-01-01; on the Pi since then (`02dbb0b`)
Source: library-refactor D-004 and D-008 (M2); adds to [ADR-0030](0030-one-noise-floor-calibration.md)

## Decision

- **Each layer with a noise floor has a choice, `noise_floor_from`:** `room` ("From the room", the default) or `own` ("My own"). Typing a number, or moving,
  adding, or removing a point of the curve, makes it My own.
- **From the room, the page sets the numbers.** It does so when a layer or scene is added or loaded, and when the layer's range, window, or what it is based on, or the
  audio source or shared window changes. Where a layer on the panel hears the same, its floor is used, as that one was measured. Otherwise the page works it out from the saved room.
- **Without a saved room** the numbers stay as they came, which is -65 dB for a new layer.
- **"Calibrate noise floor" leaves My own floors alone** and says how many there are. "Calibrate layer" and the list of points show only with My own.
- **The FFT program only keeps the choice.** It uses the numbers in the document, as before, and never reads the room.

## Consequences

- A scene that is loaded in another room, or for another audio source, gets floors for that one.
- A layer's floor that came from the room shows as an unsent change after its range changes, and goes to the panel with the range.
- Scenes and layers that were saved without the choice count as From the room.
- A bars layer uses 54 of the 64 settings it can have.
- A change without this page, such as by `tools/fft_layers.py`, leaves the numbers as they are.

## Evidence

On the Mac and the Pi, 2027-01-01.

- In steady simulated noise, floors worked out from the room were up to 2 dB under what the same layers then measured. The margin above the noise is 5 dB.
- **On the Pi**, USB mic, in a room with a furnace running and 60 Hz hum; layers of 50 to 10,000 Hz with a 2048-sample window, Analyzer at 8192. Six readings of
  10 seconds. At first the worked-out floor was up to 9 dB too low from 70 to 90 Hz: a short window hears the hum there too, and the room is measured with the
  Analyzer's longer one. `estimatedFloor` now spreads the room's noise as the layer's window does. Checked on three new readings: a median of 0 dB from the
  measured floor, at most 3.5 dB under and 4.1 dB over. Music automata: 0 to 3 dB under. Other windows weren't measured.
- The room itself changed more than that: 50 Hz by 12 dB within a minute, and a floor from one reading was up to 6.6 dB under what another needed.
- The rules: `tests/js/fft_room.test.mjs`. The page, with a scene that is loaded in a room 20 dB louder: the page check `fft-noise-floor`.
