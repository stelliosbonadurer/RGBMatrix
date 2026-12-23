# Cellular automata: pattern editor and frame editing

Mapped and driven end to end by `journeys/ca-editor.mjs` (cellular-automata M4).

**Entry point:** `/programs/cellular_automata`, region "Pattern editor" (below the
options) and region "Live controls" (above them, only while the program runs).

**What the journey proves**
- Library load (combobox "Library pattern", button "Load"), RLE paste ("RLE text",
  "Place on the board"), Copy RLE, oversize refusal ("…the board is 64x64.").
- Drawing on `canvas.ca-board` with combobox "Mirror" = both.
- "Save pattern" with textbox "Pattern name" writes the program file `config`
  (`GET /api/v1/programs/cellular_automata/files/config`), and the options switch
  to Start `saved` with that name; a fresh page lists it.
- Launch sends `start=saved`, `saved_pattern=<name>` (POST /api/v1/run faked).
- Pause asks for the frame (`args.frame: true`); the editor shows "Editing
  generation N of the paused run."; an edit disables "Step back one generation"
  and the live line ends "unsent edit"; Revert clears it; Play sends `set_frame`
  (32 strings of 128 hex digits) then `play`; one tap changes one cell.

**Faked:** status while running, `/api/v1/runtime`, `/api/v1/runtime/actions`, and
`/api/v1/run` (the child can't start on the Mac). The real controller stores the
patterns file.

**Gotchas**
- Playwright's mouse API doesn't scroll: call `scrollIntoViewIfNeeded()` on the
  canvas before `boundingBox()`, or taps land outside the viewport.
- The board is far down a phone page; screenshot the region, not the full page.
