// Cellular automata's editor model (cellular-automata M4, D-022 to D-026). Pure,
// so node --test covers it: the board, painting with mirrors, RLE, the frame
// codec, and the saved-pattern document. ca_editor.js draws it.
//
// M8 (D-042 to D-046): a Langton's Ant board also carries `ants`, a list of
// [x, y, heading] (0 up, 1 right, 2 down, 3 left), kept in clones, compared by
// sameBoard, sent beside a frame's rows, and saved in RLE as `#ant x y N` lines.
//
// M9 (D-047 to D-049): an elementary board is a waterfall whose newest row is the
// bottom one. Only that row is edited, and a 1-D pattern is one row, placed
// centered on it.

export const SIZE = 64;
// Life-like presets, as rule_notation.PRESETS (pinned by tests/test_web_pages.py).
export const PRESETS = {
  life: 'B3/S23',
  highlife: 'B36/S23',
  'day-and-night': 'B3678/S34678',
  seeds: 'B2/S',
  maze: 'B3/S12345',
};
// States per automaton, as config_file.AUTOMATON_STATES (pinned the same way);
// a cyclic run has its own number of colors, at most 16.
export const AUTOMATON_STATES = {life: 2, 'brians-brain': 3, cyclic: 16, wireworld: 4, 'langtons-ant': 16, elementary: 2};
// The 1-D elementary rules' id and rule numbers, as rule_notation.py (pinned the same way).
export const ELEMENTARY = 'elementary';
export const ELEMENTARY_RULES = [0, 255];
// Langton's Ant, as rule_notation.py: the turn letters, the rule's length, the
// most ants on a board, and the RLE heading letters (pinned the same way).
export const LANGTONS_ANT = 'langtons-ant';
export const ANT_TURN_LETTERS = 'LRNU';
export const ANT_RULE_LENGTH = [2, 16];
export const MAX_ANTS = 16;
export const ANT_HEADINGS = 'NESW';
// Brian's Brain's and Wireworld's notations and the cyclic neighborhood sizes, as
// rule_notation.py.
export const BRIANS_BRAIN_NOTATION = 'B2/S/C3';
export const WIREWORLD_NOTATION = 'WireWorld';
export const NEIGHBORHOOD_SIZES = {'von-neumann': 4, moore: 8};
export const CYCLIC_COLORS_RANGE = [3, 16];
export const MAX_PATTERNS = 64;
export const MAX_NAME_LENGTH = 40;
// The controller refuses a request body over 96 KiB; the file keeps well under it.
export const MAX_REQUEST_BYTES = 64 * 1024;
export const MIRRORS = ['off', 'left-right', 'top-bottom', 'both'];
// D-022: one hex digit per cell, cut into strings of 128 digits (frame_codec.py).
export const CHUNK_DIGITS = 128;
export const MAX_CHUNKS = 32;

const HEX = '0123456789abcdef';
const RLE_LINE = 70;

// ---- Boards -----------------------------------------------------------------

export function createBoard(width = SIZE, height = SIZE) {
  return {width, height, cells: new Uint8Array(width * height)};
}

export function cloneBoard(board) {
  const copy = {width: board.width, height: board.height, cells: board.cells.slice()};
  if (board.ants) copy.ants = board.ants.map(ant => [...ant]);
  return copy;
}

const antsOf = board => board?.ants || [];

export function sameBoard(a, b) {
  if (!a || !b || a.width !== b.width || a.height !== b.height) return false;
  for (let index = 0; index < a.cells.length; index += 1) {
    if (a.cells[index] !== b.cells[index]) return false;
  }
  return JSON.stringify(antsOf(a)) === JSON.stringify(antsOf(b));
}

export const cellAt = (board, x, y) => board.cells[y * board.width + x];
export const liveCount = board => board.cells.reduce((count, value) => count + (value ? 1 : 0), 0);

// The cells a mirror paints for (x, y), without repeats.
export function mirrorPoints(board, x, y, mirror = 'off') {
  const points = [[x, y]];
  const mx = board.width - 1 - x;
  const my = board.height - 1 - y;
  if (mirror === 'left-right' || mirror === 'both') points.push([mx, y]);
  if (mirror === 'top-bottom' || mirror === 'both') points.push([x, my]);
  if (mirror === 'both') points.push([mx, my]);
  const seen = new Set();
  return points.filter(([px, py]) => {
    const key = py * board.width + px;
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

// Every cell on the line from (x0, y0) to (x1, y1), ends included (Bresenham).
export function linePoints(x0, y0, x1, y1) {
  const points = [];
  const dx = Math.abs(x1 - x0);
  const dy = -Math.abs(y1 - y0);
  const sx = x0 < x1 ? 1 : -1;
  const sy = y0 < y1 ? 1 : -1;
  let error = dx + dy;
  let x = x0;
  let y = y0;
  for (;;) {
    points.push([x, y]);
    if (x === x1 && y === y1) return points;
    const twice = 2 * error;
    if (twice >= dy) {
      error += dy;
      x += sx;
    }
    if (twice <= dx) {
      error += dx;
      y += sy;
    }
  }
}

// Paints `state` at (x, y) and its mirrors; returns how many cells changed.
export function paint(board, x, y, state, mirror = 'off') {
  if (x < 0 || y < 0 || x >= board.width || y >= board.height) return 0;
  let changed = 0;
  for (const [px, py] of mirrorPoints(board, x, y, mirror)) {
    const index = py * board.width + px;
    if (board.cells[index] !== state) {
      board.cells[index] = state;
      changed += 1;
    }
  }
  return changed;
}

// A drag from `from` (null on the first touch) to `to`, with no gaps.
export function stroke(board, from, to, state, mirror = 'off') {
  const start = from || to;
  let changed = 0;
  for (const [x, y] of linePoints(start[0], start[1], to[0], to[1])) changed += paint(board, x, y, state, mirror);
  return changed;
}

export function clearBoard(board) {
  board.cells.fill(0);
  if (board.ants) board.ants = [];
}

// ---- Ants (D-046) -------------------------------------------------------------

export const antIndex = (board, x, y) => antsOf(board).findIndex(([ax, ay]) => ax === x && ay === y);

// The Ant tool's tap at (x, y): no ant there places one facing up, an ant turns
// clockwise, and a left-facing ant is removed. Returns what happened: 'placed',
// 'turned', 'removed', or 'full' (MAX_ANTS already, nothing placed).
export function tapAnt(board, x, y) {
  if (x < 0 || y < 0 || x >= board.width || y >= board.height) return null;
  if (!board.ants) board.ants = [];
  const index = antIndex(board, x, y);
  if (index < 0) {
    if (board.ants.length >= MAX_ANTS) return 'full';
    board.ants.push([x, y, 0]);
    return 'placed';
  }
  const ant = board.ants[index];
  if (ant[2] === 3) {
    board.ants.splice(index, 1);
    return 'removed';
  }
  ant[2] += 1;
  return 'turned';
}

// The ants as a frame sends them (frame_codec.encode_ants).
export const frameAnts = board => antsOf(board).map(ant => [...ant]);

// '' for a usable turn rule, else the reason (rule_notation.check_ant_rule).
export function antRuleProblem(text) {
  const rule = String(text ?? '').trim().toUpperCase();
  const [low, high] = ANT_RULE_LENGTH;
  if (rule.length < low || rule.length > high || [...rule].some(letter => !ANT_TURN_LETTERS.includes(letter))) {
    return `Use ${low}-${high} letters L, R, N, or U, one per color, like RL or LLRR.`;
  }
  return '';
}

// ---- The 1-D elementary rules (D-049) -------------------------------------------

export const newestRow = board => board.height - 1;

// Where a tap or drag at `cell` paints on an elementary board: the newest cell of
// that column (a phone row is a few pixels tall).
export const newestRowCell = (board, [x]) => [x, newestRow(board)];

// The mirror an elementary board paints with: left-right stays in the row; a
// top-bottom mirror would leave it, so it is ignored.
export const rowMirror = mirror => (mirror === 'left-right' || mirror === 'both' ? 'left-right' : 'off');

export function clearNewestRow(board) {
  const row = newestRow(board);
  board.cells.fill(0, row * board.width, (row + 1) * board.width);
}

// A copy of the board with only its newest row: what an elementary pattern saves.
export function newestRowOnly(board) {
  const copy = createBoard(board.width, board.height);
  const start = newestRow(board) * board.width;
  copy.cells.set(board.cells.subarray(start, start + board.width), start);
  return copy;
}

// A copy of `base` (an empty board when null) with a one-row pattern centered on
// its newest row (library.place_row); taller or wider patterns are refused.
export function placeRow(pattern, base = null, width = SIZE, height = SIZE) {
  const board = base ? cloneBoard(base) : createBoard(width, height);
  delete board.ants;
  if (pattern.height > 1) throw new Error(`A 1-D pattern is one row; this one is ${pattern.height} rows high.`);
  if (pattern.width > board.width) throw new Error(`The pattern is ${pattern.width} cells wide; the board is ${board.width}.`);
  clearNewestRow(board);
  const left = Math.floor((board.width - pattern.width) / 2);
  if (pattern.height) board.cells.set(pattern.cells.subarray(0, pattern.width), newestRow(board) * board.width + left);
  return board;
}

// '' for a usable rule number, else the reason (rule_notation.check_elementary_rule).
// Text is read as model.js reads an int field: digits only (M9 review).
export function elementaryRuleProblem(value) {
  const number = typeof value === 'string' ? (/^-?\d+$/.test(value) ? Number(value) : NaN) : value;
  const [low, high] = ELEMENTARY_RULES;
  return Number.isInteger(number) && number >= low && number <= high ? '' : `Use a rule number ${low}-${high}.`;
}

// The notation of a rule number, as Golly writes it (rule_notation.elementary_notation).
export const elementaryNotation = number => `W${number}`;

// ---- RLE ----------------------------------------------------------------------

// Two-state boards use b/o; more states use . and A-X (Golly's letters), as
// rle_text.py reads them.
function stateChar(state, multi) {
  if (!multi) return state ? 'o' : 'b';
  return state ? String.fromCharCode(64 + state) : '.';
}

// The box around the live cells and the ants (D-044: an ant on an empty board saves).
function bounds(board) {
  let top = board.height;
  let bottom = -1;
  let left = board.width;
  let right = -1;
  const include = (x, y) => {
    top = Math.min(top, y);
    bottom = Math.max(bottom, y);
    left = Math.min(left, x);
    right = Math.max(right, x);
  };
  for (let y = 0; y < board.height; y += 1) {
    for (let x = 0; x < board.width; x += 1) {
      if (board.cells[y * board.width + x]) include(x, y);
    }
  }
  for (const [x, y] of antsOf(board)) include(x, y);
  return bottom < 0 ? null : {top, bottom, left, right};
}

// The board's live area as RLE with `rule` in the header, after one `#ant` line
// per ant (D-044).
export function encodeRle(board, rule = 'B3/S23') {
  const box = bounds(board);
  if (!box) return `x = 0, y = 0, rule = ${rule}\n!`;
  const antLines = antsOf(board).map(([x, y, heading]) => `#ant ${x - box.left} ${y - box.top} ${ANT_HEADINGS[heading]}\n`).join('');
  const width = box.right - box.left + 1;
  const height = box.bottom - box.top + 1;
  const multi = board.cells.some(value => value > 1);
  const tokens = [];
  const push = (count, char) => tokens.push(`${count > 1 ? count : ''}${char}`);
  let blankRows = 0;
  for (let y = box.top; y <= box.bottom; y += 1) {
    const row = [];
    for (let x = box.left; x <= box.right; x += 1) row.push(board.cells[y * board.width + x]);
    while (row.length && row[row.length - 1] === 0) row.pop();
    if (y > box.top) blankRows += 1;
    if (!row.length) continue;
    if (blankRows) push(blankRows, '$');
    blankRows = 0;
    let index = 0;
    while (index < row.length) {
      let end = index;
      while (end < row.length && row[end] === row[index]) end += 1;
      push(end - index, stateChar(row[index], multi));
      index = end;
    }
  }
  const lines = [];
  let line = '';
  for (const token of [...tokens, '!']) {
    if (line.length + token.length > RLE_LINE) {
      lines.push(line);
      line = '';
    }
    line += token;
  }
  lines.push(line);
  return `${antLines}x = ${width}, y = ${height}, rule = ${rule}\n${lines.join('\n')}`;
}

const HEADER = /^\s*x\s*=\s*(\d+)\s*,\s*y\s*=\s*(\d+)\s*(?:,\s*rule\s*=\s*(\S+))?\s*$/i;
// "#ant" and a number; any other "#ant..." is an ordinary comment (M8 review).
const ANT_LINE = /^#ant\s+-?\d/;
const ANT = /^#ant\s+(\d+)\s+(\d+)\s+([NESW])\s*$/;

// Every `#ant` line as [x, y, heading] (rle_text._scan_ants).
function antsIn(lines, width, height) {
  const ants = [];
  for (const line of lines) {
    const stripped = line.trim();
    if (!ANT_LINE.test(stripped)) continue;
    const match = ANT.exec(stripped);
    if (!match) throw new Error(`Expected "#ant x y N", got "${stripped.slice(0, 30)}".`);
    const [x, y] = [Number(match[1]), Number(match[2])];
    if (x >= width || y >= height) throw new Error(`An ant at (${x}, ${y}) is outside the declared ${width}x${height}.`);
    ants.push([x, y, ANT_HEADINGS.indexOf(match[3])]);
  }
  if (ants.length > MAX_ANTS) throw new Error(`The pattern has ${ants.length} ants; at most ${MAX_ANTS}.`);
  return ants;
}

function stateOf(char) {
  if (char === 'b' || char === '.') return 0;
  if (char === 'o') return 1;
  if (char >= 'A' && char <= 'X') return char.charCodeAt(0) - 64;
  return null;
}

// {width, height, rule, cells, ants}; throws Error with a reason for bad text.
export function decodeRle(text) {
  const lines = String(text).split(/\r?\n/);
  let header = null;
  let start = 0;
  for (let index = 0; index < lines.length; index += 1) {
    const stripped = lines[index].trim();
    if (!stripped || stripped.startsWith('#')) continue;
    header = HEADER.exec(stripped);
    if (!header) throw new Error(`Expected an "x = .., y = .." header, got "${stripped.slice(0, 30)}".`);
    start = index + 1;
    break;
  }
  if (!header) throw new Error('No "x = .., y = .." header.');
  const width = Number(header[1]);
  const height = Number(header[2]);
  if (width > 4096 || height > 4096) throw new Error(`A ${width}x${height} pattern is far too large.`);
  const cells = new Uint8Array(width * height);
  const ants = antsIn(lines, width, height);
  let x = 0;
  let y = 0;
  let run = '';
  for (const line of lines.slice(start)) {
    if (line.trimStart().startsWith('#')) continue;
    for (const char of line) {
      if (/\s/.test(char)) continue;
      if (char >= '0' && char <= '9') {
        run += char;
        continue;
      }
      const count = run ? Number(run) : 1;
      run = '';
      if (char === '!') return {width, height, rule: header[3] || null, cells, ants};
      if (char === '$') {
        y += count;
        x = 0;
        continue;
      }
      const state = stateOf(char);
      if (state === null) throw new Error(`Unexpected character "${char}" in the pattern.`);
      if (state) {
        if (y >= height || x + count > width) {
          throw new Error(`A live cell at row ${y}, column ${x} is outside the declared ${width}x${height}.`);
        }
        cells.fill(state, y * width + x, y * width + x + count);
      }
      x += count;
    }
  }
  return {width, height, rule: header[3] || null, cells, ants};
}

export const maxState = pattern => pattern.cells.reduce((high, value) => Math.max(high, value), 0);

// A new board with `pattern` centered (library.place_centered); a pattern
// larger than the board is refused, never cropped (D-002).
export function placeCentered(pattern, width = SIZE, height = SIZE) {
  if (pattern.width > width || pattern.height > height) {
    throw new Error(`The pattern is ${pattern.width}x${pattern.height}; the board is ${width}x${height}.`);
  }
  const board = createBoard(width, height);
  const top = Math.floor((height - pattern.height) / 2);
  const left = Math.floor((width - pattern.width) / 2);
  for (let y = 0; y < pattern.height; y += 1) {
    board.cells.set(pattern.cells.subarray(y * pattern.width, (y + 1) * pattern.width), (top + y) * width + left);
  }
  if (pattern.ants?.length) board.ants = pattern.ants.map(([x, y, heading]) => [x + left, y + top, heading]);
  return board;
}

// ---- Frames (D-022) -----------------------------------------------------------

export function encodeFrame(board) {
  let digits = '';
  for (const value of board.cells) digits += HEX[value];
  const rows = [];
  for (let start = 0; start < digits.length; start += CHUNK_DIGITS) rows.push(digits.slice(start, start + CHUNK_DIGITS));
  return rows;
}

export function decodeFrame(frame) {
  const {width, height, rows} = frame || {};
  if (!Number.isInteger(width) || !Number.isInteger(height) || !Array.isArray(rows)) {
    throw new Error('The run sent an unreadable board.');
  }
  const digits = rows.join('');
  if (digits.length !== width * height || !/^[0-9a-f]*$/.test(digits)) throw new Error('The run sent an unreadable board.');
  const board = createBoard(width, height);
  for (let index = 0; index < digits.length; index += 1) board.cells[index] = HEX.indexOf(digits[index]);
  if (frame.ants !== undefined) {
    const ok = Array.isArray(frame.ants) && frame.ants.length <= MAX_ANTS && frame.ants.every(ant => Array.isArray(ant) && ant.length === 3
      && ant.every(Number.isInteger) && ant[0] >= 0 && ant[0] < width && ant[1] >= 0 && ant[1] < height && ant[2] >= 0 && ant[2] < 4);
    if (!ok) throw new Error('The run sent unreadable ants.');
    board.ants = frame.ants.map(ant => [...ant]);
  }
  return board;
}

export const canEdit = board => board.width * board.height <= CHUNK_DIGITS * MAX_CHUNKS;

// ---- Rules ----------------------------------------------------------------------

// The cyclic notation (rule_notation.cyclic_notation).
export function cyclicNotation(colors, threshold, neighborhood) {
  return `R1/T${threshold}/C${colors}/${neighborhood === 'von-neumann' ? 'NN' : 'NM'}`;
}

// The states a launch with these values has: a cyclic run has its colors, an ant
// run one per letter of its turn rule (2 while the rule is unusable).
export function statesFor(values) {
  const automaton = values?.automaton || 'life';
  if (automaton === LANGTONS_ANT) return antRuleProblem(values?.ant_rule) ? 2 : String(values.ant_rule).trim().length;
  if (automaton !== 'cyclic') return AUTOMATON_STATES[automaton] || 2;
  const colors = Number(values?.cyclic_colors);
  const [low, high] = CYCLIC_COLORS_RANGE;
  return Number.isInteger(colors) && colors >= low && colors <= high ? colors : high;
}

// The rule a launch would use from these values; `fallback` for Life's "pattern".
// Brian's Brain, cyclic, Wireworld, Langton's Ant, and the 1-D rules take theirs
// from their fields (D-034).
export function chosenRule(values, fallback = 'B3/S23') {
  if (values?.automaton === 'brians-brain') return BRIANS_BRAIN_NOTATION;
  if (values?.automaton === 'wireworld') return WIREWORLD_NOTATION;
  if (values?.automaton === LANGTONS_ANT) return antRuleProblem(values.ant_rule) ? 'RL' : String(values.ant_rule).trim().toUpperCase();
  if (values?.automaton === ELEMENTARY) return elementaryNotation(elementaryRuleProblem(values.elementary_rule) ? 30 : Number(values.elementary_rule));
  if (values?.automaton === 'cyclic') {
    return cyclicNotation(statesFor(values), values.cyclic_threshold, values.cyclic_neighborhood);
  }
  const rule = values?.rule;
  if (rule === 'custom') return String(values.custom_rule || '').replace(/\s+/g, '') || fallback;
  return PRESETS[rule] || fallback;
}

// ---- Saved patterns (D-024) -------------------------------------------------------

// '' for a usable name, else the reason (config_file.check_name).
export function nameProblem(name) {
  if (typeof name !== 'string' || !name) return 'Give the pattern a name.';
  if ([...name].length > MAX_NAME_LENGTH) return `Names are at most ${MAX_NAME_LENGTH} characters.`;
  if (name !== name.trim()) return 'Names cannot start or end with a space.';
  if (name.startsWith('-')) return 'Names cannot start with "-".';
  // Every Unicode "other" category, as Python's unicodedata check.
  if (/\p{C}/u.test(name)) return 'Names cannot contain control or invisible characters.';
  return '';
}

const patternsOf = document => (Array.isArray(document?.patterns) ? document.patterns : []);

export function patternsFor(document, automaton) {
  return patternsOf(document).filter(pattern => pattern.automaton === automaton);
}

export const patternNames = (document, automaton) => patternsFor(document, automaton).map(pattern => pattern.name);

export function findPattern(document, automaton, name) {
  return patternsOf(document).find(pattern => pattern.automaton === automaton && pattern.name === name) || null;
}

// A copy of `document` with the pattern added, or replacing the one of that name.
export function withPattern(document, pattern) {
  const patterns = patternsOf(document);
  const index = patterns.findIndex(item => item.automaton === pattern.automaton && item.name === pattern.name);
  if (index < 0 && patterns.length >= MAX_PATTERNS) {
    throw new Error(`At most ${MAX_PATTERNS} patterns can be saved. Delete one first.`);
  }
  const next = patterns.map(item => ({...item}));
  const entry = {name: pattern.name, automaton: pattern.automaton, rle: pattern.rle};
  if (index < 0) next.push(entry);
  else next[index] = entry;
  return {...document, patterns: next};
}

export function withoutPattern(document, automaton, name) {
  return {...document, patterns: patternsOf(document).filter(item => !(item.automaton === automaton && item.name === name))};
}

// The bytes a save of `document` sends (the PUT body).
export function saveBytes(document, revision = 0) {
  return new TextEncoder().encode(JSON.stringify({expected_revision: revision, document})).length;
}

export const fitsOneRequest = (document, revision = 0) => saveBytes(document, revision) <= MAX_REQUEST_BYTES;
