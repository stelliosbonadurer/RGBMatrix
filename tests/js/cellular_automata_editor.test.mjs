// Cellular automata's editor model and frame editing (cellular-automata M4,
// A1, A2, A7; D-022 to D-026).
import test from 'node:test';
import assert from 'node:assert/strict';

import * as board from '../../matrix_controller/static/js/programs/ca_board.js';
import {
  applyRules,
  createLiveController,
  liveView,
  savedChoices,
} from '../../matrix_controller/static/js/programs/cellular_automata.js';

const live = b => {
  const cells = [];
  for (let y = 0; y < b.height; y += 1) {
    for (let x = 0; x < b.width; x += 1) if (b.cells[y * b.width + x]) cells.push([x, y, b.cells[y * b.width + x]]);
  }
  return cells;
};

// ---- A1: painting ----

test('a drag paints every cell along it, with no gaps', () => {
  const b = board.createBoard(16, 16);
  board.stroke(b, null, [1, 1], 1);
  board.stroke(b, [1, 1], [6, 3], 1);
  const cells = live(b).map(([x, y]) => `${x},${y}`);
  assert.equal(cells.length, 6);
  for (const x of [1, 2, 3, 4, 5, 6]) assert.ok(cells.some(cell => cell.startsWith(`${x},`)), `column ${x}`);
});

test('erasing paints state 0 and reports what changed', () => {
  const b = board.createBoard(8, 8);
  assert.equal(board.paint(b, 2, 2, 1), 1);
  assert.equal(board.paint(b, 2, 2, 1), 0);
  assert.equal(board.paint(b, 2, 2, 0), 1);
  assert.equal(board.paint(b, -1, 2, 1), 0);
  assert.equal(board.liveCount(b), 0);
});

test('mirrors paint the reflected cells around the board center', () => {
  const cases = {
    off: [[1, 2]],
    'left-right': [[1, 2], [6, 2]],
    'top-bottom': [[1, 2], [1, 5]],
    both: [[1, 2], [6, 2], [1, 5], [6, 5]],
  };
  for (const [mirror, expected] of Object.entries(cases)) {
    const b = board.createBoard(8, 8);
    board.paint(b, 1, 2, 1, mirror);
    assert.deepEqual(live(b).map(([x, y]) => [x, y]).sort(), expected.sort(), mirror);
  }
  // A cell on the axis isn't painted twice.
  assert.equal(board.mirrorPoints(board.createBoard(7, 7), 3, 3, 'both').length, 1);
});

test('clear empties the board', () => {
  const b = board.createBoard(4, 4);
  board.paint(b, 1, 1, 1, 'both');
  board.clearBoard(b);
  assert.equal(board.liveCount(b), 0);
});

// ---- A2: RLE ----

test('RLE round-trips two-state boards, trimmed to the live area', () => {
  const b = board.createBoard(64, 64);
  for (const [x, y] of [[10, 10], [11, 11], [9, 12], [10, 12], [11, 12], [30, 40]]) board.paint(b, x, y, 1);
  const text = board.encodeRle(b, 'B3/S23');
  assert.match(text, /^x = 22, y = 31, rule = B3\/S23\n/);
  const pattern = board.decodeRle(text);
  assert.equal(pattern.rule, 'B3/S23');
  const placed = board.placeCentered(pattern);
  assert.equal(board.liveCount(placed), 6);
  // The glider's shape survives.
  assert.equal(board.encodeRle(placed, 'B3/S23'), text);
  for (const line of text.split('\n')) assert.ok(line.length <= 70, line);
});

test('RLE round-trips multi-state boards with Golly letters', () => {
  const b = board.createBoard(8, 4);
  board.paint(b, 0, 0, 1);
  board.paint(b, 1, 0, 2);
  board.paint(b, 3, 3, 3);
  const text = board.encodeRle(b, 'BB');
  assert.equal(text, 'x = 4, y = 4, rule = BB\nAB3$3.C!');
  const pattern = board.decodeRle(text);
  assert.equal(board.maxState(pattern), 3);
  assert.deepEqual(live(board.placeCentered(pattern, 4, 4)), [[0, 0, 1], [1, 0, 2], [3, 3, 3]]);
});

test('an empty board is a 0x0 pattern', () => {
  const text = board.encodeRle(board.createBoard(), 'B3/S23');
  assert.equal(text, 'x = 0, y = 0, rule = B3/S23\n!');
  assert.equal(board.liveCount(board.placeCentered(board.decodeRle(text))), 0);
});

test('decoding refuses bad text with a reason', () => {
  assert.throws(() => board.decodeRle(''), /header/);
  assert.throws(() => board.decodeRle('hello'), /header/);
  assert.throws(() => board.decodeRle('x = 3, y = 1\n3z!'), /Unexpected character "z"/);
  assert.throws(() => board.decodeRle('x = 2, y = 1\n3o!'), /outside the declared 2x1/);
  // Comments and a run-counted row break, as in the library files.
  const pattern = board.decodeRle('#N test\nx = 2, y = 21\no20$bo!');
  assert.deepEqual(live(board.placeCentered(pattern, 2, 21)), [[0, 0, 1], [1, 20, 1]]);
});

test('a pattern larger than the board is refused, not cropped (D-002)', () => {
  const pattern = board.decodeRle('x = 65, y = 1\n65o!');
  assert.throws(() => board.placeCentered(pattern), /65x1; the board is 64x64/);
});

// ---- D-022: frames ----

test('a 64x64 frame is 32 strings of 128 hex digits and round-trips', () => {
  const b = board.createBoard();
  for (let index = 0; index < b.cells.length; index += 7) b.cells[index] = index % 16;
  const rows = board.encodeFrame(b);
  assert.equal(rows.length, 32);
  assert.ok(rows.every(row => row.length === 128 && /^[0-9a-f]+$/.test(row)));
  assert.ok(board.sameBoard(board.decodeFrame({width: 64, height: 64, rows}), b));
  assert.throws(() => board.decodeFrame({width: 64, height: 64, rows: rows.slice(1)}), /unreadable/);
  assert.throws(() => board.decodeFrame({width: 64, height: 64, rows: [...rows.slice(1), 'G'.repeat(128)]}), /unreadable/);
  assert.equal(board.canEdit(board.createBoard(64, 64)), true);
  assert.equal(board.canEdit(board.createBoard(128, 64)), false);
});

// ---- D-024: the saved-pattern document ----

test('pattern names follow the program\'s rules', () => {
  assert.equal(board.nameProblem('glider gun'), '');
  assert.equal(board.nameProblem('Ünïcode'), '');
  assert.match(board.nameProblem(''), /name/);
  assert.match(board.nameProblem('x'.repeat(41)), /40/);
  assert.match(board.nameProblem(' padded'), /space/);
  assert.match(board.nameProblem('a\tb'), /control/);
  assert.match(board.nameProblem('-glider'), /"-"/); // argparse would read it as an option
  assert.match(board.nameProblem('a\u200db'), /invisible/); // Cf, as Python refuses
});

test('saving adds or replaces by name within an automaton', () => {
  let document = {patterns: []};
  document = board.withPattern(document, {name: 'a', automaton: 'life', rle: 'x = 1, y = 1\no!'});
  document = board.withPattern(document, {name: 'b', automaton: 'life', rle: 'x = 1, y = 1\no!'});
  document = board.withPattern(document, {name: 'a', automaton: 'life', rle: 'x = 2, y = 1\n2o!'});
  assert.deepEqual(board.patternNames(document, 'life'), ['a', 'b']);
  assert.equal(board.findPattern(document, 'life', 'a').rle, 'x = 2, y = 1\n2o!');
  assert.equal(board.findPattern(document, 'wireworld', 'a'), null);
  document = board.withoutPattern(document, 'life', 'a');
  assert.deepEqual(board.patternNames(document, 'life'), ['b']);
});

test('at most 64 patterns, and the file must fit one request', () => {
  let document = {patterns: []};
  for (let index = 0; index < board.MAX_PATTERNS; index += 1) {
    document = board.withPattern(document, {name: `p${index}`, automaton: 'life', rle: 'x = 1, y = 1\no!'});
  }
  assert.throws(() => board.withPattern(document, {name: 'one more', automaton: 'life', rle: '!'}), /At most 64/);
  board.withPattern(document, {name: 'p0', automaton: 'life', rle: 'x = 1, y = 1\no!'}); // a replace is fine
  assert.ok(board.fitsOneRequest(document));
  const huge = {patterns: [{name: 'x', automaton: 'life', rle: 'o'.repeat(70000)}]};
  assert.ok(!board.fitsOneRequest(huge));
});

test('the chosen rule is what a launch would use', () => {
  assert.equal(board.chosenRule({rule: 'highlife'}), 'B36/S23');
  assert.equal(board.chosenRule({rule: 'custom', custom_rule: 'B36 / S23'}), 'B36/S23');
  assert.equal(board.chosenRule({rule: 'pattern'}, 'B2/S'), 'B2/S');
  assert.equal(board.chosenRule(null), 'B3/S23');
});

// ---- A7: launch rules for a saved start ----

const values = {
  automaton: 'life', start: 'saved', pattern: 'classic/glider', saved_pattern: '', rule: 'pattern',
  custom_rule: 'B3/S23', density: 30, seed: 0, speed: 10, palette: 'white',
};
const document = {patterns: [{name: 'spinner', automaton: 'life', rle: 'x = 3, y = 1\n3o!'}]};

test('a saved start shows only the saved-pattern menu, filled from the file', () => {
  const shared = {savedDocument: document};
  const result = applyRules(values, false, shared);
  assert.deepEqual([...result.hidden].sort(), ['ant_count', 'ant_rule', 'custom_rule', 'cyclic_colors', 'cyclic_neighborhood', 'cyclic_threshold', 'density', 'elementary_rule', 'pattern', 'seed', 'starter']);
  assert.deepEqual(result.choices.saved_pattern, ['', 'spinner']);
  assert.equal(result.errors.saved_pattern, 'Choose a saved pattern.');
  assert.match(result.help.rule, /saved pattern's own rule/);
  assert.deepEqual(applyRules({...values, saved_pattern: 'spinner'}, false, shared).errors, {});
  assert.match(applyRules(values, false, {savedDocument: {patterns: []}}).errors.saved_pattern, /No saved patterns yet/);
});

test('a running name no longer saved stays listed', () => {
  assert.deepEqual(savedChoices(document, 'life', 'gone'), ['', 'spinner', 'gone']);
  assert.deepEqual(savedChoices(null, 'life', ''), ['']);
});

test('a drawing saved before launch becomes the start', () => {
  const shared = {savedDocument: document, selectAfterSave: 'spinner'};
  const result = applyRules({...values, start: 'random'}, false, shared);
  assert.equal(result.values.start, 'saved');
  assert.equal(result.values.saved_pattern, 'spinner');
  assert.equal(shared.selectAfterSave, null);
  // Once only.
  assert.equal(applyRules({...values, start: 'random'}, false, shared).values.start, 'random');
});

// ---- A7: frame editing through the live controller (D-023) ----

const running = {visualization_id: 'cellular_automata', state: 'running', run_id: 7};
const paused = (generation = 12, extra = {}) => ({
  run_id: 7, revision: generation, state: {generation, paused: true, reason: 'user', steps_back: 3, edited: false, rule: 'B3/S23', ...extra},
});

function fakeEditor(rows = null) {
  const replies = [];
  let key = null;
  return {
    replies,
    rows,
    unsentFrame() { return this.rows; },
    frameKey: () => key,
    frameRevision: () => (key ? Number(key.split(':')[1]) : null),
    noticeFrameError(text) { replies.push(`error: ${text}`); },
    noticeReply(reply) {
      replies.push(reply);
      if (reply?.state?.paused && reply.frame) {
        key = `${reply.run_id}:${reply.revision}`;
        this.rows = null;
      }
    },
    noticeStopped() { replies.push('stopped'); },
  };
}

function fakeApi(reply) {
  const calls = [];
  return {
    calls,
    runtime: async () => {
      calls.push(['runtime']);
      return reply('runtime');
    },
    revisions: [],
    runtimeAction: async function (runId, revision, action, args) {
      calls.push([action, args]);
      this.revisions.push(revision);
      return reply(action, args);
    },
  };
}

test('Play sends an unsent edit first, then plays', async () => {
  const editor = fakeEditor();
  const shared = {editor};
  const api = fakeApi(action => (action === 'play'
    ? {...paused(12, {edited: true}), state: {...paused(12).state, paused: false}}
    : {...paused(12, {edited: true}), revision: 13, frame: {width: 64, height: 64, rows: []}}));
  const controller = createLiveController({api, shared});
  await controller.noticeStatus(running);
  editor.rows = ['0'.repeat(128)]; // the user edits the loaded frame
  api.calls.length = 0;
  await controller.act('play');
  assert.deepEqual(api.calls, [['set_frame', {rows: ['0'.repeat(128)]}], ['play', {}]]);
  assert.equal(api.revisions[0], 13, 'set_frame carries the edited frame\'s revision');
  assert.equal(editor.replies.at(-1).state.paused, false);
});

test('Step forward sends the edit, then steps and asks for the frame', async () => {
  const editor = fakeEditor();
  const api = fakeApi((action, args) => ({...paused(13), frame: {width: 64, height: 64, rows: []}, action, args}));
  const controller = createLiveController({api, shared: {editor}});
  await controller.noticeStatus(running);
  editor.rows = ['1'.repeat(128)];
  api.calls.length = 0;
  await controller.act('step_forward');
  assert.deepEqual(api.calls.map(call => call[0]), ['set_frame', 'step_forward']);
  assert.deepEqual(api.calls[1][1], {frame: true});
});

test('a refused edit stops there and says so', async () => {
  const editor = fakeEditor(['2'.repeat(128)]);
  const messages = [];
  const api = fakeApi(action => {
    if (action === 'set_frame') throw new Error('frame uses state 2');
    return paused();
  });
  const controller = createLiveController({api, shared: {editor}, onMessage: text => messages.push(text)});
  controller.noticeStatus(running);
  await new Promise(resolve => setTimeout(resolve, 0));
  api.calls.length = 0;
  await controller.act('play');
  assert.deepEqual(messages, ['Could not send your edit: frame uses state 2']);
  assert.ok(!api.calls.some(call => call[0] === 'play'));
});

test('step back is disabled while an edit is unsent (D-023)', () => {
  const snapshot = paused();
  assert.equal(liveView(running, snapshot, {unsentEdit: true}).back.disabled, true);
  assert.equal(liveView(running, snapshot, {unsentEdit: false}).back.disabled, false);
  assert.match(liveView(running, snapshot, {unsentEdit: true}).line, /unsent edit$/);
  assert.match(liveView(running, paused(12, {edited: true})).line, /^Generation 12 \(edited\) · paused/);
});

test('a paused run found by polling loads its frame once', async () => {
  const editor = fakeEditor();
  const api = fakeApi(action => (action === 'runtime' ? paused() : {...paused(), frame: {width: 64, height: 64, rows: []}}));
  const controller = createLiveController({api, shared: {editor}});
  await controller.noticeStatus(running);
  assert.deepEqual(api.calls.map(call => call[0]), ['runtime', 'get_frame']);
  // Paused with the frame loaded: no more requests.
  assert.equal(controller.noticeStatus(running), null);
  controller.noticeStatus({...running, state: 'stopped'});
  assert.equal(editor.replies.at(-1), 'stopped');
});

test('an edit refused as stale says so and reloads the current frame', async () => {
  const editor = fakeEditor();
  const messages = [];
  let revision = 12;
  const api = fakeApi(action => {
    if (action === 'runtime') return paused(revision);
    if (action === 'set_frame') {
      const error = new Error('the run changed on another device; load its board again');
      error.status = 409;
      error.code = 'revision_conflict';
      throw error;
    }
    return {...paused(revision), frame: {width: 64, height: 64, rows: []}};
  });
  const controller = createLiveController({api, shared: {editor}, onMessage: text => messages.push(text)});
  await controller.noticeStatus(running);
  editor.rows = ['1'.repeat(128)];
  revision = 15; // another device stepped
  api.calls.length = 0;
  await controller.act('play');
  assert.match(messages[0], /^Your edit was not sent: the run changed on another device/);
  assert.deepEqual(api.calls.map(call => call[0]), ['set_frame', 'runtime', 'get_frame']);
  assert.equal(editor.frameKey(), '7:15');
});

test('a paused board that can\'t be loaded is reported to the editor', async () => {
  const editor = fakeEditor();
  const api = fakeApi(action => {
    if (action === 'runtime') return paused();
    throw new Error('a 128x64 board is too large to edit');
  });
  const controller = createLiveController({api, shared: {editor}, onMessage: () => {}});
  await controller.noticeStatus(running);
  assert.equal(editor.replies.at(-1), 'error: a 128x64 board is too large to edit');
});
