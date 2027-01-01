# State: Library refactor

Updated 2027-01-01.

- The design and the mock-up are approved (D-001 to D-014 in [design.md](design.md)).
- M1 is built and tested on the Mac: the pages say Color 1 to 4, the page is called Library, and the words are in [the glossary](../../glossary.md). On the Pi.
- M2 is built and tested on the Mac ([ADR-0031](../../decisions/0031-noise-floor-from-the-room.md)), and on the Pi. The comparison there led to a fix for hum in `static/js/programs/fft_room.js`, which is on the Pi too.
- The Pi runs `79964ef`. Its saved scenes, layers, and moods are in the old files and stay there until M6, when the user approves the list.
- M3 is built and on the Pi: `matrix_controller/library.py`, its routes ([web service](../../operations/web-service.md#library)), and the rules for links in
  `static/js/programs/library.js`. Its library is empty there. The times to read and change it on the Pi are still to be measured.
- M4 is built and tested on the Mac, not on the Pi. The Layers page has the scene box, the Colors page the mood's line, and both the same three buttons
  (`scene_controls.js`, `color_moods.js`, `saved_item.js`, `library_client.js`, and the rules in `programs/scenes.js`). The running FFT reports `picked`, the look someone
  last chose, so that the music never marks a mood as edited.
- For now "Load another" opens the old Library page, which can't load from the new store. That comes with M5, so M4 to M6 go to the Pi together.
- A test of random colors (`test_fft_color_motion`) failed by chance now and then, as it compared whole degrees. It compares hundredths now.
- Next: M5, the Library page.
