// Cellular automata's pattern editor (cellular-automata M4, D-023 to D-026): one
// 64x64 board that draws starting patterns and, while the run is paused, edits
// its current frame. It is the page's editor for the program file `config` (the
// saved patterns), which it saves itself, as the FFT custom themes do. The board
// model is ca_board.js; the live panel reaches this editor through `hub`.
//
// M5 (D-028): the board shows the chosen palette's background and alive colors,
// and a Colors section previews the palette (with age mode's gradient and trail)
// and edits the Custom palette, which is saved in the same file.
//
// M6 (D-033, D-035): each state is drawn in its palette color (Brian's Brain's
// firing and dying, the cyclic automaton's sampled colors), the state picker
// offers the automaton's states, and the Custom palette edits the automaton's own
// roles. A paused frame uses the run's automaton and states, which the snapshot
// reports, even if the form has since chosen another.
//
// M7 (D-038, D-040): Wireworld's picker names head, tail, and wire and starts on
// wire, and the library list shows the shown automaton's entries (Wireworld's
// starter circuits), or Life's for an automaton that has none.
//
// M8 (D-044 to D-046): for Langton's Ant an Ant tool places an ant facing up, turns
// it clockwise, and removes it; ants draw as a triangle in the ant color pointing
// their way, are saved in the pattern's RLE, and go with a paused frame's edit.
//
// M9 (D-049): an elementary board paints only its newest (bottom) row, outlined: a
// tap or drag anywhere paints that column's newest cell, the top-bottom mirror is
// ignored, and Clear clears the row. Patterns are one row, placed on the newest
// row and saved from it; the library list is hidden.

import {api} from '../api.js';
import {h, showBanner} from '../ui.js';
import * as model from './ca_board.js';
import * as palettes from './ca_palettes.js';

const CELL_PIXELS = 8;
const STATE_NAMES = {'brians-brain': ['Off', 'Firing', 'Dying'], wireworld: ['Empty', 'Head', 'Tail', 'Wire']};
// The state drawing starts on for an automaton (D-040): a circuit is mostly wire.
const FIRST_STATES = {wireworld: 3};
const capitalized = text => text.charAt(0).toUpperCase() + text.slice(1);
const ANT_HINT = 'Ant: tap a cell to place an ant facing up, tap it again to turn it; a turn past left removes it.';
const ANT_TAPS = {placed: 'Ant placed, facing up.', turned: 'Ant turned clockwise.', removed: 'Ant removed.', full: `At most ${model.MAX_ANTS} ants.`};

// An ant's triangle in a cell, as [x, y] corners in cell units, pointing up for
// heading 0 and turned a quarter clockwise per heading.
export function antTriangle(heading) {
  const corners = [[0.5, 0.12], [0.88, 0.85], [0.12, 0.85]];
  return corners.map(([x, y]) => {
    let [dx, dy] = [x - 0.5, y - 0.5];
    for (let turn = 0; turn < heading; turn += 1) [dx, dy] = [-dy, dx];
    return [0.5 + dx, 0.5 + dy];
  });
}

// The state picker's label for a state of an automaton.
export function stateName(automaton, state) {
  return STATE_NAMES[automaton]?.[state] || `State ${state}`;
}

export const firstState = automaton => FIRST_STATES[automaton] || 1;

// The rule a drawing is saved with (M7 review): the loaded pattern's header rule
// stands in for Life's "pattern" choice only when it was loaded for the form's
// automaton, so a Wireworld starter's rule never lands on a Life pattern.
export function drawingRuleFor(values, loaded) {
  const automaton = values?.automaton || 'life';
  const fallback = loaded?.rule && loaded.automaton === automaton ? loaded.rule : 'B3/S23';
  return model.chosenRule(values, fallback);
}

// A board as an automaton saves or loads it: only Langton's Ant keeps ants
// (D-044); an elementary pattern is its newest row (D-049); for the others a copy
// without ants, the board itself unchanged.
export function boardForAutomaton(current, automaton) {
  if (automaton === model.LANGTONS_ANT) return current;
  if (automaton === model.ELEMENTARY) return model.newestRowOnly(current);
  const copy = {...current};
  delete copy.ants;
  return copy;
}

// '' when the board as the automaton saves it uses only its states, else the
// reason. An elementary pattern is its newest row, so a drawing carried over from
// another automaton is checked on that row alone (M9 review).
export function saveStatesProblem(current, automaton, states) {
  if (model.maxState(boardForAutomaton(current, automaton)) < states) return '';
  return `The board uses states ${automaton} doesn't have (0-${states - 1}). Erase them or clear the board first.`;
}

// Clear: a paused elementary frame keeps its older rows (D-049); a drawing, even
// one carried over from another automaton, clears whole (M9 review).
export function clearForAutomaton(current, automaton, frameMode) {
  if (automaton === model.ELEMENTARY && frameMode) model.clearNewestRow(current);
  else model.clearBoard(current);
}

// The library entries the editor lists for an automaton (D-038): its own, or
// Life's when it has none. An entry without an automaton is Life's. The 1-D rules
// have none, and Life's 2-D patterns don't apply (D-049).
export function libraryFor(entries, automaton) {
  if (automaton === model.ELEMENTARY) return [];
  const of = entry => entry.automaton || 'life';
  const own = entries.filter(entry => of(entry) === automaton);
  return own.length ? own : entries.filter(entry => of(entry) === 'life');
}

const sameJson = (a, b) => JSON.stringify(a) === JSON.stringify(b);

// The draft after the saved file changed underneath it (another device, M5
// review): each part this page hasn't edited (the patterns, the palettes) follows
// the new file, so a later save can't send back a stale copy of it.
export function rebaseDraft(draft, before, after) {
  const next = {...after};
  for (const key of ['patterns', 'palettes']) {
    if (sameJson(draft?.[key], before?.[key])) continue;
    if (draft?.[key] === undefined) delete next[key];
    else next[key] = draft[key];
  }
  return next;
}

// A document's patterns with another document's palettes.
function withPalettesOf(document, source) {
  const next = {...document};
  if (source?.palettes) next.palettes = source.palettes;
  else delete next.palettes;
  return next;
}

export function createPatternEditor(snapshot, {onRemove, onSave, onDiscard, hub}) {
  let saved = snapshot.document;
  let draft = saved;
  let locked = false; // the saved file can't be used (D-047)
  let busy = false; // a save or launch is in flight
  let mode = 'draw'; // 'draw' | 'loading' | 'frame' | 'playing'
  let drawing = model.createBoard();
  let drawingRule = null; // {rule, automaton} of the last pattern loaded into the drawing
  let frame = null; // {board, base, key, generation, edited, rule}
  let tool = 'draw';
  let paintState = 1;
  let pickerFor = null; // the automaton the state picker was drawn for
  let mirror = 'off';
  let library = null;
  let libraryShownFor = null;

  // A paused frame belongs to the run's automaton (D-035); a drawing, the form's.
  const automaton = () => (mode === 'frame' ? frame.automaton : hub.values?.automaton || 'life');
  const states = () => (mode === 'frame' ? frame.states : model.statesFor(hub.values));
  const board = () => (mode === 'frame' ? frame.board : drawing);
  const editable = () => mode === 'draw' || mode === 'frame';
  const frameDirty = () => mode === 'frame' && !model.sameBoard(frame.board, frame.base);
  // The run's palette and age mode as its last reply reported them (M6 review): a
  // paused frame shows them while the form is on another automaton.
  let runLook = null;
  const formLook = () => mode !== 'frame' || (hub.values?.automaton || 'life') === frame.automaton || !runLook;
  const paletteName = () => {
    const name = (formLook() ? hub.values?.palette : runLook.palette) || 'white';
    return palettes.paletteNames(automaton()).includes(name) ? name : palettes.paletteNames(automaton())[0];
  };
  const ageMode = () => Boolean(formLook() ? hub.values?.age_mode : runLook.ageMode) && palettes.hasAgeMode(automaton());
  const colors = () => palettes.paletteColors(paletteName(), automaton(), draft);
  const stateColors = () => palettes.stateColors(automaton(), colors(), states());
  const savedCustom = () => palettes.customColors(saved, automaton());
  const draftCustom = () => palettes.customColors(draft, automaton());
  const colorsDirty = () => !sameJson(draftCustom(), savedCustom());
  // The board as saved or copied: only Langton's Ant keeps its ants (D-044).
  const savedBoard = () => boardForAutomaton(board(), automaton());
  const ruleForSave = () => (mode === 'frame' && frame.rule ? frame.rule : drawingRuleFor(hub.values, drawingRule));

  // ---- Elements ----
  const banner = h('div', {className: 'banner', hidden: true});
  const note = h('p', {className: 'note', hidden: true});
  const remove = h('button', {type: 'button', className: 'button small danger', hidden: true}, 'Remove the saved file');
  remove.addEventListener('click', () => onRemove());
  const message = h('p', {className: 'meta', 'aria-live': 'polite'});
  const modeLine = h('p', {className: 'meta ca-mode-line'});

  const canvas = h('canvas', {className: 'ca-board', 'aria-label': 'Pattern board, 64 by 64 cells. Drag to draw.'});
  const PLAYING_NOTE = 'Pause the run to edit its board. Your drawing comes back when the run stops.';
  const playing = h('p', {className: 'note ca-playing', hidden: true}, PLAYING_NOTE);

  const drawButton = h('button', {type: 'button', className: 'button small secondary', 'aria-pressed': 'true'}, 'Draw');
  const eraseButton = h('button', {type: 'button', className: 'button small secondary', 'aria-pressed': 'false'}, 'Erase');
  const antButton = h('button', {type: 'button', className: 'button small secondary', 'aria-pressed': 'false', hidden: true}, 'Ant');
  const statePicker = h('div', {className: 'ca-states', role: 'group', 'aria-label': 'Cell state', hidden: true});
  const mirrorSelect = h('select', {'aria-label': 'Mirror'}, ...model.MIRRORS.map(value =>
    h('option', {value}, value === 'off' ? 'No mirror' : `Mirror ${value.replace('-', '–')}`)));
  const clearButton = h('button', {type: 'button', className: 'button small ghost'}, 'Clear');
  const revertButton = h('button', {type: 'button', className: 'button small ghost', hidden: true}, 'Revert');
  const playButton = h('button', {type: 'button', className: 'button small primary', hidden: true}, 'Play from here');

  const librarySelect = h('select', {'aria-label': 'Library pattern'}, h('option', {value: ''}, 'Loading the library…'));
  const libraryLoad = h('button', {type: 'button', className: 'button small secondary', disabled: true}, 'Load');
  const libraryRow = h('div', {className: 'ca-row'}, librarySelect, libraryLoad);

  const rleText = h('textarea', {className: 'ca-rle', rows: 4, spellcheck: 'false', autocapitalize: 'off', 'aria-label': 'RLE text'});
  const placeButton = h('button', {type: 'button', className: 'button small secondary'}, 'Place on the board');
  const copyButton = h('button', {type: 'button', className: 'button small ghost'}, 'Copy RLE');
  const rleError = h('p', {className: 'field-error', role: 'alert', hidden: true});

  const nameInput = h('input', {type: 'text', maxlength: model.MAX_NAME_LENGTH, autocomplete: 'off', 'aria-label': 'Pattern name', placeholder: 'Pattern name'});
  const saveButton = h('button', {type: 'button', className: 'button small primary'}, 'Save pattern');
  const saveError = h('p', {className: 'field-error', role: 'alert', hidden: true});
  const savedList = h('ul', {className: 'ca-saved'});
  // Discard here drops only the pattern change; unsaved colors have their own Revert.
  const pendingRow = h('div', {className: 'banner-actions', hidden: true},
    h('span', {className: 'meta'}, 'Saved patterns have a change that was not sent.'),
    h('button', {type: 'button', className: 'button small primary', onClick: () => onSave()}, 'Save'),
    h('button', {type: 'button', className: 'button small ghost', onClick: () => {
      if (!colorsDirty()) {
        onDiscard();
        return;
      }
      draft = withPalettesOf(saved, draft);
      showBanner(banner, '');
      update();
    }}, 'Discard'),
  );


  const boardArea = h('div', {className: 'ca-board-area'},
    h('div', {className: 'ca-tools'}, drawButton, eraseButton, antButton, statePicker, mirrorSelect, clearButton, revertButton, playButton),
    canvas,
    libraryRow,
    h('details', {className: 'ca-rle-details'},
      h('summary', {}, 'RLE text'),
      rleText,
      h('div', {className: 'ca-row'}, placeButton, copyButton),
      rleError),
    h('div', {className: 'ca-row'}, nameInput, saveButton),
    saveError,
  );
  // ---- Colors (D-028) ----
  const colorsLine = h('p', {className: 'meta ca-colors-line'});
  const preview = h('div', {className: 'ca-preview', role: 'img'});
  // One picker per role of the shown automaton, rebuilt when it changes.
  let pickers = {};
  let pickersFor = null;
  const pickerBox = h('div', {className: 'ca-colors'});
  function buildPickers() {
    const shown = automaton();
    if (pickersFor === shown) return;
    pickersFor = shown;
    const labels = palettes.roleLabels(shown);
    pickers = {};
    pickerBox.replaceChildren(...palettes.rolesOf(shown).map(role => {
      const label = labels[role];
      const input = h('input', {type: 'color', className: 'ca-color', 'aria-label': `Custom ${label.toLowerCase()} color`});
      input.addEventListener('input', () => {
        draft = palettes.withCustom(draft, automaton(), {...draftCustom(), [role]: input.value});
        update();
      });
      pickers[role] = input;
      return h('label', {className: 'ca-color-row'}, input, h('span', {}, label));
    }));
  }
  const saveColorsButton = h('button', {type: 'button', className: 'button small primary'}, 'Save colors');
  const revertColorsButton = h('button', {type: 'button', className: 'button small ghost'}, 'Revert colors');
  const copyColorsButton = h('button', {type: 'button', className: 'button small ghost'}, 'Start from the chosen palette');
  const customDetails = h('details', {className: 'ca-custom'},
    h('summary', {}, 'Custom palette'),
    h('p', {className: 'meta'}, 'Choose Palette: custom above to use these. Saved colors reach a running custom palette at once.'),
    pickerBox,
    h('div', {className: 'ca-row'}, saveColorsButton, revertColorsButton, copyColorsButton),
  );
  saveColorsButton.addEventListener('click', () => {
    message.textContent = 'Saving colors…';
    onSave();
  });
  revertColorsButton.addEventListener('click', () => {
    draft = withPalettesOf(draft, saved);
    update();
  });
  copyColorsButton.addEventListener('click', () => {
    const name = paletteName() === palettes.CUSTOM ? palettes.paletteNames(automaton())[0] : paletteName();
    draft = palettes.withCustom(draft, automaton(), palettes.paletteColors(name, automaton()));
    message.textContent = `Custom palette set to ${name}'s colors. Save colors to keep them.`;
    update();
  });

  let previewKey = null;
  function previewLabel(label, current) {
    const shown = automaton();
    if (shown === 'cyclic') return `${label} palette: ${states()} colors around ${palettes.rolesOf(shown).map(role => current[role]).join(', ')}`;
    if (shown === 'brians-brain') {
      return `${label} palette: firing ${current.firing}, dying ${current.dying} on ${current.dead}${ageMode() ? `; trails fade from ${current.trail}` : ''}`;
    }
    if (shown === 'wireworld') return `${label} palette: heads ${current.head}, tails ${current.tail}, wire ${current.wire} on ${current.dead}`;
    if (shown === model.LANGTONS_ANT) return `${label} palette: ${states() - 1} colors from ${current.first} to ${current.last}, ants ${current.ant} on ${current.dead}`;
    return ageMode()
      ? `${label} palette: alive cells shift from ${current.newborn} to ${current.old}; trails fade from ${current.trail}`
      : `${label} palette: alive cells ${current.alive} on ${current.dead}`;
  }

  function renderColors() {
    buildPickers();
    const current = colors();
    const strip = palettes.previewStrip(current, ageMode(), automaton(), states());
    const background = stateColors()[0];
    const name = paletteName();
    const label = capitalized(name);
    const unsaved = colorsDirty() ? ' · custom colors not saved' : '';
    const detail = palettes.hasAgeMode(automaton())
      ? `age mode ${ageMode() ? 'on' : 'off'}`
      : `${states()} ${automaton() === 'cyclic' || automaton() === model.LANGTONS_ANT ? 'colors' : 'states'}`;
    colorsLine.textContent = `${label} palette · ${detail}${unsaved}`;
    const key = JSON.stringify([background, strip, automaton()]);
    if (key !== previewKey) {
      previewKey = key;
      preview.style.background = background; // the CSSOM, which the page's CSP allows
      preview.setAttribute('aria-label', previewLabel(label, current));
      preview.replaceChildren(...strip.map(color => {
        const swatch = h('span', {className: 'ca-preview-cell'});
        swatch.style.background = color;
        return swatch;
      }));
    }
    const custom = draftCustom();
    for (const role of palettes.rolesOf(automaton())) {
      if (pickers[role].value !== custom[role]) pickers[role].value = custom[role];
      pickers[role].disabled = locked;
    }
    saveColorsButton.disabled = locked || busy || !colorsDirty();
    revertColorsButton.disabled = !colorsDirty();
    copyColorsButton.disabled = locked;
  }

  const element = h('section', {className: 'panel ca-editor', 'aria-labelledby': 'ca-editor-title'},
    h('h2', {className: 'section-title', id: 'ca-editor-title'}, 'Pattern editor'),
    banner, note, remove, modeLine, playing, boardArea,
    h('h3', {className: 'ca-subtitle'}, 'Saved patterns'),
    savedList, pendingRow,
    h('h3', {className: 'ca-subtitle'}, 'Colors'),
    colorsLine, preview, customDetails,
    message,
  );

  // ---- Drawing the board ----
  function drawBoard() {
    const current = board();
    canvas.width = current.width * CELL_PIXELS;
    canvas.height = current.height * CELL_PIXELS;
    const context = canvas.getContext('2d');
    if (!context) return;
    const fills = stateColors();
    context.fillStyle = fills[0];
    context.fillRect(0, 0, canvas.width, canvas.height);
    context.fillStyle = '#141a28';
    for (let x = 1; x < current.width; x += 1) context.fillRect(x * CELL_PIXELS, 0, 1, canvas.height);
    for (let y = 1; y < current.height; y += 1) context.fillRect(0, y * CELL_PIXELS, canvas.width, 1);
    context.fillStyle = '#243049';
    for (let x = 8; x < current.width; x += 8) context.fillRect(x * CELL_PIXELS, 0, 1, canvas.height);
    for (let y = 8; y < current.height; y += 8) context.fillRect(0, y * CELL_PIXELS, canvas.width, 1);
    for (let y = 0; y < current.height; y += 1) {
      for (let x = 0; x < current.width; x += 1) {
        const value = current.cells[y * current.width + x];
        if (!value) continue;
        context.fillStyle = fills[value] || fills[fills.length - 1];
        context.fillRect(x * CELL_PIXELS + 1, y * CELL_PIXELS + 1, CELL_PIXELS - 1, CELL_PIXELS - 1);
      }
    }
    if (automaton() === model.LANGTONS_ANT) {
      context.fillStyle = colors().ant;
      for (const [x, y, heading] of current.ants || []) {
        const corners = antTriangle(heading).map(([cx, cy]) => [(x + cx) * CELL_PIXELS, (y + cy) * CELL_PIXELS]);
        context.beginPath();
        context.moveTo(...corners[0]);
        context.lineTo(...corners[1]);
        context.lineTo(...corners[2]);
        context.closePath();
        context.fill();
      }
    }
    const row = automaton() === model.ELEMENTARY;
    context.fillStyle = 'rgb(77 231 255 / 55%)';
    const shownMirror = row ? model.rowMirror(mirror) : mirror;
    if (shownMirror === 'left-right' || shownMirror === 'both') context.fillRect(canvas.width / 2 - 1, 0, 2, canvas.height);
    if (shownMirror === 'top-bottom' || shownMirror === 'both') context.fillRect(0, canvas.height / 2 - 1, canvas.width, 2);
    if (row) {
      // The newest row, the only one that can be edited (D-049).
      context.strokeStyle = 'rgb(77 231 255 / 85%)';
      context.lineWidth = 2;
      context.strokeRect(1, model.newestRow(current) * CELL_PIXELS + 1, canvas.width - 2, CELL_PIXELS - 1);
    }
  }

  // ---- Painting (D-026: dragging paints, never scrolls) ----
  let last = null;
  let pointer = null;
  function cellOf(event) {
    const rect = canvas.getBoundingClientRect();
    const current = board();
    const x = Math.floor(((event.clientX - rect.left) / rect.width) * current.width);
    const y = Math.floor(((event.clientY - rect.top) / rect.height) * current.height);
    return [Math.min(current.width - 1, Math.max(0, x)), Math.min(current.height - 1, Math.max(0, y))];
  }
  function paintAt(event) {
    // An elementary board paints the newest cell of the column (D-049).
    const row = automaton() === model.ELEMENTARY;
    const cell = row ? model.newestRowCell(board(), cellOf(event)) : cellOf(event);
    const state = tool === 'erase' ? 0 : paintState;
    if (model.stroke(board(), last, cell, state, row ? model.rowMirror(mirror) : mirror)) drawBoard();
    last = cell;
  }
  canvas.addEventListener('pointerdown', event => {
    // A reply in flight replaces the frame, so a stroke now would be lost.
    if (!editable() || hub.live?.busy?.()) return;
    event.preventDefault();
    message.textContent = '';
    if (tool === 'ant') {
      // A tap, not a stroke (D-046): place, turn, or remove the ant there.
      const [x, y] = cellOf(event);
      const result = model.tapAnt(board(), x, y);
      if (result) message.textContent = ANT_TAPS[result];
      update();
      return;
    }
    pointer = event.pointerId;
    canvas.setPointerCapture?.(event.pointerId);
    last = null;
    paintAt(event);
  });
  canvas.addEventListener('pointermove', event => {
    if (event.pointerId === pointer) paintAt(event);
  });
  const endStroke = event => {
    if (event.pointerId !== pointer) return;
    pointer = null;
    last = null;
    update();
  };
  canvas.addEventListener('pointerup', endStroke);
  canvas.addEventListener('pointercancel', endStroke);

  // ---- Tools ----
  function setTool(next) {
    tool = next;
    drawButton.setAttribute('aria-pressed', String(tool === 'draw'));
    eraseButton.setAttribute('aria-pressed', String(tool === 'erase'));
    antButton.setAttribute('aria-pressed', String(tool === 'ant'));
  }
  drawButton.addEventListener('click', () => setTool('draw'));
  eraseButton.addEventListener('click', () => setTool('erase'));
  antButton.addEventListener('click', () => {
    setTool('ant');
    message.textContent = ANT_HINT;
  });
  mirrorSelect.addEventListener('change', () => {
    mirror = mirrorSelect.value;
    drawBoard();
  });
  clearButton.addEventListener('click', () => {
    message.textContent = '';
    clearForAutomaton(board(), automaton(), mode === 'frame');
    update();
  });
  revertButton.addEventListener('click', () => {
    if (mode !== 'frame') return;
    frame.board = model.cloneBoard(frame.base);
    update();
  });
  playButton.addEventListener('click', () => hub.live?.act('play'));

  function renderStatePicker() {
    const count = states();
    const shown = automaton();
    if (shown !== pickerFor) {
      pickerFor = shown;
      paintState = firstState(shown);
    }
    statePicker.hidden = count <= 2;
    if (statePicker.hidden) {
      paintState = 1;
      statePicker.replaceChildren();
      return;
    }
    if (paintState >= count) paintState = 1;
    const fills = stateColors();
    statePicker.replaceChildren(...Array.from({length: count - 1}, (_unused, index) => {
      const state = index + 1;
      const swatch = h('span', {className: 'ca-swatch'});
      swatch.style.background = fills[state]; // the CSSOM, which the page's CSP allows
      const name = stateName(shown, state);
      const button = h('button', {type: 'button', className: 'button small ghost ca-state', 'aria-pressed': String(state === paintState), 'aria-label': name},
        swatch, STATE_NAMES[shown] ? name : String(state));
      button.addEventListener('click', () => {
        paintState = state;
        setTool('draw');
        renderStatePicker();
      });
      return button;
    }));
  }

  // Replaces the board in this mode with a pattern; false and a reason if it can't.
  function placePattern(text, errorLine) {
    try {
      const pattern = model.decodeRle(text);
      if (model.maxState(pattern) >= states()) throw new Error(`This pattern uses states this automaton doesn't have (0-${states() - 1}).`);
      // Only Langton's Ant has ants; another automaton's board drops them. A 1-D
      // pattern is one row on the newest row; a paused frame keeps its older rows.
      const placed = automaton() === model.ELEMENTARY
        ? model.placeRow(pattern, mode === 'frame' ? frame.board : null, board().width, board().height)
        : boardForAutomaton(model.placeCentered(pattern, board().width, board().height), automaton());
      if (mode === 'frame') {
        frame.board = placed;
      } else {
        drawing = placed;
        drawingRule = {rule: pattern.rule, automaton: automaton()};
      }
      errorLine.hidden = true;
      update();
      return true;
    } catch (error) {
      errorLine.textContent = error.message;
      errorLine.hidden = false;
      return false;
    }
  }
  placeButton.addEventListener('click', () => placePattern(rleText.value, rleError));
  copyButton.addEventListener('click', () => {
    rleText.value = model.encodeRle(savedBoard(), ruleForSave());
    rleError.hidden = true;
    rleText.closest('details').open = true;
    rleText.select();
    navigator.clipboard?.writeText(rleText.value).catch(() => {});
  });

  // ---- Library (D-025) ----
  librarySelect.addEventListener('change', () => {
    libraryLoad.disabled = !librarySelect.value;
  });
  libraryLoad.addEventListener('click', () => {
    const item = library?.find(entry => entry.id === librarySelect.value);
    if (item && placePattern(item.rle, saveError)) message.textContent = `Loaded ${item.id} from the library.`;
  });
  // Redrawn only when the shown automaton changes, so a choice isn't reset.
  function renderLibrary() {
    if (!library || libraryShownFor === automaton()) return;
    libraryShownFor = automaton();
    const entries = libraryFor(library, libraryShownFor);
    libraryRow.hidden = !entries.length;
    const prompt = entries.some(entry => entry.automaton === 'wireworld') ? 'Load a starter circuit…' : 'Load a library pattern…';
    librarySelect.replaceChildren(h('option', {value: ''}, prompt),
      ...entries.map(entry => h('option', {value: entry.id}, entry.id)));
    libraryLoad.disabled = true;
  }
  api.caPatterns().then(reply => {
    library = Array.isArray(reply.patterns) ? reply.patterns : [];
    renderLibrary();
  }).catch(error => {
    librarySelect.replaceChildren(h('option', {value: ''}, `Library unavailable: ${error.message}`));
  });

  // ---- Saved patterns (D-024) ----
  // Rebuilt only when what it shows changes, so a poll never replaces a button
  // under a finger (M4 review).
  let savedKey = null;
  function renderSaved() {
    const items = model.patternsFor(saved, automaton());
    const key = JSON.stringify([items, editable(), locked || busy]);
    if (key === savedKey) return;
    savedKey = key;
    savedList.replaceChildren(...(items.length ? items.map(item => {
      let size = '';
      try {
        const pattern = model.decodeRle(item.rle);
        size = `${pattern.width}×${pattern.height}`;
      } catch (_error) {
        size = 'unreadable';
      }
      const load = h('button', {type: 'button', className: 'button small secondary'}, 'Load');
      const del = h('button', {type: 'button', className: 'button small ghost'}, 'Delete');
      load.disabled = !editable();
      del.disabled = locked || busy;
      load.addEventListener('click', () => {
        if (placePattern(item.rle, saveError)) {
          nameInput.value = item.name;
          message.textContent = `Loaded "${item.name}".`;
          update();
        }
      });
      del.addEventListener('click', () => {
        if (typeof window !== 'undefined' && window.confirm && !window.confirm(`Delete the saved pattern "${item.name}"?`)) return;
        // From the draft, so unsaved custom colors go with it rather than being lost.
        draft = model.withoutPattern(draft, item.automaton, item.name);
        message.textContent = `Deleting "${item.name}"…`;
        onSave();
      });
      return h('li', {className: 'ca-saved-item'}, h('span', {className: 'ca-saved-name'}, item.name), h('span', {className: 'meta'}, size), load, del);
    }) : [h('li', {className: 'meta'}, 'No saved patterns yet. Draw one and save it.')]));
  }

  function savePattern() {
    const name = nameInput.value;
    const problem = model.nameProblem(name);
    let next = null;
    try {
      if (problem) throw new Error(problem);
      // A drawing made for another automaton may hold states this one lacks.
      const stateProblem = saveStatesProblem(board(), automaton(), states());
      if (stateProblem) throw new Error(stateProblem);
      next = model.withPattern(draft, {name, automaton: automaton(), rle: model.encodeRle(savedBoard(), ruleForSave())});
      if (!model.fitsOneRequest(next, 0)) throw new Error('The saved patterns would be too large to send. Delete a pattern first.');
    } catch (error) {
      saveError.textContent = error.message;
      saveError.hidden = false;
      return;
    }
    saveError.hidden = true;
    draft = next;
    // A drawing saved before launch becomes the launch's start (D-024).
    if (mode === 'draw') hub.selectAfterSave = name;
    message.textContent = `Saving "${name}"…`;
    onSave();
  }
  saveButton.addEventListener('click', savePattern);
  nameInput.addEventListener('input', update);

  // ---- Modes ----
  // While a finger is down the page must not move under it: text and the live
  // panel (both above the board) wait until the stroke ends; only the board draws.
  function update() {
    if (pointer !== null) {
      drawBoard();
      return;
    }
    const editing = editable();
    boardArea.hidden = !editing;
    playing.hidden = mode !== 'playing' && mode !== 'unavailable';
    if (mode === 'playing') playing.textContent = PLAYING_NOTE;
    canvas.classList.toggle('ca-board-frame', mode === 'frame');
    revertButton.hidden = mode !== 'frame';
    revertButton.disabled = !frameDirty();
    playButton.hidden = mode !== 'frame';
    playButton.disabled = Boolean(hub.live?.busy?.());
    const antShown = automaton() === model.LANGTONS_ANT;
    antButton.hidden = !antShown;
    if (!antShown && tool === 'ant') setTool('draw');
    const rowOnly = automaton() === model.ELEMENTARY
      ? ' Only the newest (bottom) row can be edited: tap or drag anywhere to paint it.' : '';
    if (mode === 'draw') modeLine.textContent = `Draw a starting pattern, save it, then choose Start: saved.${rowOnly}`;
    else if (mode === 'loading') modeLine.textContent = 'Loading the paused board…';
    else if (mode === 'playing' || mode === 'unavailable') modeLine.textContent = '';
    else {
      modeLine.textContent = `Editing generation ${frame.generation}${frame.edited ? ' (edited)' : ''} of the paused run. ` +
        `Edits are sent when you play or step forward.${rowOnly}`;
    }
    const exists = Boolean(model.findPattern(saved, automaton(), nameInput.value));
    saveButton.textContent = exists ? 'Replace pattern' : mode === 'frame' ? 'Save frame as pattern' : 'Save pattern';
    saveButton.disabled = locked || busy || !editing;
    // Unsaved colors have their own Save in the Colors section.
    pendingRow.hidden = changeCount() === 0 || sameJson(draft.patterns, saved.patterns);
    renderStatePicker();
    renderLibrary();
    renderSaved();
    renderColors();
    drawBoard();
    hub.live?.redraw?.();
  }

  const changeCount = () => (sameJson(draft, saved) ? 0 : 1);

  const editor = {
    element,
    banner,
    selfSaving: true,
    read() {
      return {document: JSON.parse(JSON.stringify(draft)), errors: {}};
    },
    write(document) {
      saved = document;
      draft = document;
      if (message.textContent.endsWith('…')) message.textContent = '';
      update();
    },
    setSaved(document) {
      if (!sameJson(document, saved)) draft = rebaseDraft(draft, saved, document);
      saved = document;
      update();
    },
    changeCount,
    setState() {},
    setDisabled({editing, busy: next}) {
      locked = editing;
      busy = next;
      // A save that failed leaves its "Saving…" behind; program.js reports why.
      if (!busy && message.textContent.endsWith('…') && changeCount() > 0) message.textContent = '';
      update();
    },
    setUnusable(error) {
      const sentence = error ? error.charAt(0).toUpperCase() + error.slice(1) : '';
      note.textContent = error ? `${sentence}. Launches see no saved patterns until the saved file is removed.` : '';
      note.hidden = !error;
      remove.hidden = !error;
    },

    // ---- The live panel's side (D-023) ----
    // The rows to send before Play or Step forward, or null.
    unsentFrame: () => (frameDirty() ? model.encodeFrame(frame.board) : null),
    // A Langton's Ant frame's ants, sent with its rows (D-042); null otherwise.
    unsentAnts: () => (frameDirty() && frame.automaton === model.LANGTONS_ANT ? model.frameAnts(frame.board) : null),
    frameKey: () => (mode === 'frame' ? frame.key : null),
    frameRevision: () => (mode === 'frame' ? frame.revision : null),
    // The paused board can't be loaded (for example a panel too large to edit).
    noticeFrameError(text) {
      mode = 'unavailable';
      frame = null;
      playing.textContent = `The paused board can't be edited here: ${text}`;
      update();
    },
    // A reply to an action, or a snapshot read while polling.
    noticeReply(reply) {
      const state = reply?.state;
      if (!state) return;
      if (typeof state.palette === 'string') runLook = {palette: state.palette, ageMode: Boolean(state.age_mode)};
      if (!state.paused) {
        mode = 'playing';
        frame = null;
      } else if (reply.frame) {
        try {
          const next = model.decodeFrame(reply.frame);
          // Runs before M6 report neither: Life, two states.
          const running = typeof state.automaton === 'string' ? state.automaton : 'life';
          const count = Number.isInteger(state.states) ? state.states : model.AUTOMATON_STATES[running] || 2;
          frame = {board: next, base: model.cloneBoard(next), key: `${reply.run_id}:${reply.revision}`, revision: reply.revision,
            generation: state.generation, edited: Boolean(state.edited), rule: state.rule || null, automaton: running, states: count};
          mode = 'frame';
        } catch (error) {
          editor.noticeFrameError(error.message);
          return;
        }
      } else if (mode !== 'frame' && mode !== 'unavailable') {
        mode = 'loading';
      }
      update();
    },
    noticeStopped() {
      if (mode === 'draw') return;
      mode = 'draw';
      frame = null;
      update();
    },
    // The form's values changed (`applyRules`): the palette or automaton may have.
    noticeValues: () => update(),
    // For the local UI run and tests.
    board: () => model.cloneBoard(board()),
    mode: () => mode,
  };
  hub.editor = editor;
  update();
  return editor;
}
