# State: Library refactor

Updated 2027-01-01.

- The design and the mock-up are approved (D-001 to D-014 in [design.md](design.md)).
- M1 is built and tested on the Mac: the pages say Color 1 to 4, the page is called Library, and the words are in [the glossary](../../glossary.md). On the Pi.
- M2 is built and tested on the Mac ([ADR-0031](../../decisions/0031-noise-floor-from-the-room.md)), and on the Pi. The comparison there led to a fix for hum in `static/js/programs/fft_room.js`, which isn't on the Pi yet.
- The Pi runs `02dbb0b`. Its saved scenes, layers, and moods are in the old files and stay there until M6, when the user approves the list.
- M3 is built and tested on the Mac: `matrix_controller/library.py`, its routes ([web service](../../operations/web-service.md#library)), and the rules for links in
  `static/js/programs/library.js`. No page uses it, and it isn't on the Pi.
- Next: M4, the Layers and Colors pages.
