# 0030: One button measures the room and sets every layer's noise floor at once

Status: Accepted 2027-01-01; on the Pi since then (`bf52400`)
Source: user request of 2027-01-01; replaces "Calibrate all" of auto-noise-floor (D-001, D-009), which wrote an unsent draft

## Decision

- **"Calibrate noise floor" is on the Layers page**, not in a layer. It listens for ten seconds and sends the new floors to the
  panel itself. Only the floors change: the update is made from what runs, so other unsent changes stay unsent. "Undo" puts the old floors back.
- **Every running layer gets a floor from its own levels**, hidden ones too, as the noise a layer hears depends on its range, window, and aggregation.
  One decibel number for all would be too high for some and too low for others. Frequency bars get a curve; notes
  and Music automata, which have one number, get what keeps the loudest of what they hear quiet.
- **The room is saved on the Pi, for each audio source**, as decibels in 1 Hz in 60 bands. That doesn't depend on a layer's settings, so the page
  works out a fitting floor for any layer added later. Scenes and saved layers keep the floors they were saved with (until [ADR-0031](0031-noise-floor-from-the-room.md)).
- **It uses the rule of "Calibrate layer"** (`calibratedFloorCurve`: the same readings, percentile, margin, and curve), by the user's choice. So a background that
  changed meanwhile gives the floors all the same, with a warning to try again; a check that changed nothing until the user agreed was built and taken out.
- "Calibrate layer" stays, and still only edits the draft.

## Consequences

- The page does the listening. Closing it, or sending something else, ends it with nothing changed.
- While it listens, the program measures one more projection of 60 bands and the levels of every layer; 2 seconds after the last read it stops.
- A floor is kept with the layer. Changing a layer's range or window afterwards doesn't change it: calibrate again (until ADR-0031).
- Programs from before have no such reading, so the button reports an error there and changes nothing.

## Evidence

On the Mac, 2027-01-01; not yet on the Pi.

- **Floors worked out from the room**, against what the same layer then measured in steady simulated noise: about 1 to 2 dB lower along the default bars, and 1 dB lower for Music automata.
  The margin above the noise is 5 dB.
- `tests/test_fft_room_noise.py` (the room's reading against known noise), `tests/test_room_noise.py` (the store and the routes),
  `tests/js/fft_room.test.mjs` (the floors), and the page check `fft-noise-floor`.
