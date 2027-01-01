# State: Library refactor

Updated 2027-01-01.

- The design and the mock-up are approved (D-001 to D-014 in [design.md](design.md)).
- M1 is built and tested on the Mac: the pages say Color 1 to 4, the page is called Library, and the words are in [the glossary](../../glossary.md). On the Pi.
- M2 is built and tested on the Mac ([ADR-0031](../../decisions/0031-noise-floor-from-the-room.md)). Not on the Pi. Still to do there: compare floors made from the room with measured ones.
- The Pi runs `f5b547d`. Its saved scenes, layers, and moods are in the old files and stay there until M6, when the user approves the list.
- Next: M3, the store.
