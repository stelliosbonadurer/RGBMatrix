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
- M5 is built and tested on the Mac, not on the Pi: `/library` (`library.js`; `panel.js` puts things on the panel; `programs/scene_picture.js` draws the
  pictures). The Undo of a delete is one write on the Pi, `POST /api/v1/library/restore`, which puts back the same IDs and links. The Theme creator names what
  uses a theme before it's deleted. The scene box on the Layers page has no picture: it's beside the real panel.
- Asked for while M5 was built, and built and tested on the Mac, not on the Pi: the layer types are called Frequency Bars, Notes, Music Automata, Clock, and Album
  Art (the stored IDs are the same), and Notes is a layer type of its own ([ADR-0032](../../decisions/0032-notes-layer-type.md)). A bars layer can't show notes any
  more, and a scene that has one is refused. It goes to the Pi with M4 to M6.
- A test of random colors (`test_fft_color_motion`) failed by chance now and then, as it compared whole degrees. It compares hundredths now.
- M6 is done on the Mac, not on the Pi: the old stores, routes, pages, and rules are gone (the preset and mood stores, `/fft-library`, `/api/v1/presets`, `/api/v1/moods`).
  What was still needed of the old preset rules is `matrix_controller/static/js/programs/fft_reconcile.js`. [ADR-0033](../../decisions/0033-one-library-with-links.md) has the library's decision.
  Evolvi Studio, its website, and the web demo save to the library; each was opened in a browser and saved a scene. The web demo didn't start before, as its bundle
  lacked the network watcher and some Unix modules; a test now loads the bundle by itself.
- Next: M4 to M6 and Notes to the Pi together. Then the list of the Pi's old files for the user, and deleting them only after a yes (D-005); custom themes stay (D-013).
