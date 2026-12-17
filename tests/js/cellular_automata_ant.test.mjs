// Cellular automata's Langton's Ant on the page (cellular-automata M8, C6 and C7;
// D-041 to D-046).
import test from 'node:test';
import assert from 'node:assert/strict';

import * as board from '../../matrix_controller/static/js/programs/ca_board.js';
import * as palettes from '../../matrix_controller/static/js/programs/ca_palettes.js';
import {antTriangle} from '../../matrix_controller/static/js/programs/ca_editor.js';
import {applyRules, createLiveController, disabledStarts} from '../../matrix_controller/static/js/programs/cellular_automata.js';

const defaults = {
  automaton: 'life', start: 'random', pattern: 'classic/glider', starter: 'clock', saved_pattern: '', rule: 'pattern',
  custom_rule: 'B3/S23', cyclic_colors: 12, cyclic_threshold: 1, cyclic_neighborhood: 'von-neumann',
  ant_rule: 'RL', ant_count: 1, density: 30, seed: 0, speed: 10, palette: 'white', age_mode: false,
};
const ant = {...defaults, automaton: 'langtons-ant', palette: 'mono'};

// ---- C7: fields and starts (D-043) ----

test("Langton's Ant shows its rule and count and hides what it has no use for", () => {
  const result = applyRules(ant, false, {});
  assert.deepEqual([...result.hidden].sort(), [
    'age_mode', 'custom_rule', 'cyclic_colors', 'cyclic_neighborhood', 'cyclic_threshold', 'density',
    'elementary_rule', 'pattern', 'rule', 'saved_pattern', 'seed', 'starter',
  ]);
  assert.deepEqual(result.disabledChoices.start, ['one-cell', 'library', 'starter']);
  assert.deepEqual(result.disabledChoices.palette, [
    'white', 'green', 'amber', 'ember', 'electric', 'flame', 'neon', 'rainbow', 'ocean', 'sunset', 'classic', 'copper', 'circuit',
    'snow', 'phosphor', 'rose',
  ]);
  assert.match(result.help.ant_count, /classic start/);
  assert.deepEqual(result.errors, {});
  assert.deepEqual(disabledStarts('langtons-ant'), ['one-cell', 'library', 'starter']);
});

test('more than one ant shows the seed; a saved start hides the count', () => {
  const many = applyRules({...ant, ant_count: 4}, false, {});
  assert.ok(!many.hidden.has('seed') && !many.hidden.has('ant_count'));
  assert.match(many.help.ant_count, /seed places the others/);
  const saved = applyRules({...ant, start: 'saved', ant_count: 4}, false, {});
  assert.ok(saved.hidden.has('ant_count') && saved.hidden.has('seed') && !saved.hidden.has('ant_rule'));
  assert.equal(saved.help.ant_count, undefined);
});

test('choosing the ant moves the palette to mono and a library start to random; others hide its fields', () => {
  const result = applyRules({...defaults, automaton: 'langtons-ant', start: 'library'}, false, {});
  assert.equal(result.values.palette, 'mono');
  assert.equal(result.values.start, 'random');
  for (const automaton of ['life', 'brians-brain', 'cyclic', 'wireworld']) {
    const other = applyRules({...defaults, automaton}, false, {});
    assert.ok(other.hidden.has('ant_rule') && other.hidden.has('ant_count'), automaton);
    assert.ok(other.disabledChoices.palette.includes('mono'), automaton);
  }
});

test('a bad turn rule is an error on the page', () => {
  for (const rule of ['R', 'RX', 'R'.repeat(17), '']) {
    assert.match(applyRules({...ant, ant_rule: rule}, false, {}).errors.ant_rule, /letters L, R, N, or U/, rule);
  }
  assert.deepEqual(applyRules({...ant, ant_rule: ' llrr '}, false, {}).errors, {});
});

// ---- States, notation, and colors (D-041, D-045) ----

test('one color per letter, and the turn string as the notation', () => {
  assert.equal(board.statesFor(ant), 2);
  assert.equal(board.statesFor({...ant, ant_rule: 'llrr'}), 4);
  assert.equal(board.statesFor({...ant, ant_rule: 'RX'}), 2);
  assert.equal(board.chosenRule({...ant, ant_rule: ' llrr '}), 'LLRR');
  assert.equal(board.chosenRule({...ant, ant_rule: 'RX'}), 'RL');
});

test('ant palettes run from first to last and add the ant', () => {
  assert.deepEqual(palettes.paletteNames('langtons-ant'), ['mono', 'heat', 'aurora', 'custom']);
  assert.ok(!palettes.hasAgeMode('langtons-ant'));
  const mono = palettes.BUILTIN['langtons-ant'].mono;
  assert.deepEqual(palettes.stateColors('langtons-ant', mono, 2), [mono.dead, mono.first]);
  const four = palettes.stateColors('langtons-ant', mono, 4);
  assert.equal(four.length, 4);
  assert.deepEqual([four[1], four[3]], [mono.first, mono.last]);
  assert.deepEqual(palettes.previewStrip(mono, false, 'langtons-ant', 4), [...four.slice(1), mono.ant]);
  assert.deepEqual(palettes.customColors(null, 'langtons-ant'), mono);
  assert.equal(palettes.roleLabels('langtons-ant').ant, 'Ant');
});

// ---- The Ant tool and the board's ants (D-044, D-046) ----

test('a tap places an ant facing up, taps turn it clockwise, and a turn past left removes it', () => {
  const b = board.createBoard(8, 8);
  assert.deepEqual(['placed', 'turned', 'turned', 'turned', 'removed'].map(expected => {
    const result = board.tapAnt(b, 3, 4);
    return [result === expected, b.ants.map(a => a[2])];
  }), [[true, [0]], [true, [1]], [true, [2]], [true, [3]], [true, []]]);
  assert.equal(board.tapAnt(b, 8, 0), null);
  for (let i = 0; i < board.MAX_ANTS; i += 1) board.tapAnt(b, i % 8, Math.floor(i / 8));
  assert.equal(board.tapAnt(b, 7, 7), 'full');
  assert.equal(b.ants.length, board.MAX_ANTS);
  board.clearBoard(b);
  assert.deepEqual(b.ants, []);
});

test('clones and comparisons include the ants', () => {
  const b = board.createBoard(8, 8);
  board.tapAnt(b, 1, 1);
  const copy = board.cloneBoard(b);
  assert.ok(board.sameBoard(b, copy));
  board.tapAnt(copy, 1, 1);
  assert.ok(!board.sameBoard(b, copy), 'a turned ant is a change');
  assert.deepEqual(b.ants, [[1, 1, 0]], 'the clone owns its ants');
  assert.ok(board.sameBoard(board.createBoard(8, 8), {...board.createBoard(8, 8), ants: []}));
});

test('RLE keeps the ants in #ant lines, and an ant alone saves', () => {
  const b = board.createBoard(64, 64);
  board.tapAnt(b, 10, 12);
  board.tapAnt(b, 10, 12); // facing right
  const text = board.encodeRle(b, 'RL');
  assert.equal(text, '#ant 0 0 E\nx = 1, y = 1, rule = RL\n!');
  const pattern = board.decodeRle(text);
  assert.deepEqual(pattern.ants, [[0, 0, 1]]);
  assert.deepEqual(board.placeCentered(pattern).ants, [[31, 31, 1]]);
  assert.deepEqual(board.decodeRle('x = 1, y = 1\no!').ants, []);
  assert.throws(() => board.decodeRle('#ant 1 0 N\nx = 1, y = 1\n!'), /outside the declared 1x1/);
  assert.throws(() => board.decodeRle('#ant 0 0 Q\nx = 1, y = 1\n!'), /Expected "#ant x y N"/);
  assert.deepEqual(board.decodeRle('#antenna\nx = 1, y = 1\no!').ants, []);
});

test("a frame's ants are read and checked", () => {
  const rows = board.encodeFrame(board.createBoard());
  assert.deepEqual(board.decodeFrame({width: 64, height: 64, rows, ants: [[1, 2, 3]]}).ants, [[1, 2, 3]]);
  assert.equal(board.decodeFrame({width: 64, height: 64, rows}).ants, undefined);
  for (const ants of [[[64, 0, 0]], [[0, 0, 4]], [[0, 0]], 'x']) {
    assert.throws(() => board.decodeFrame({width: 64, height: 64, rows, ants}), /unreadable ants/, JSON.stringify(ants));
  }
});

test("an ant's triangle points its way", () => {
  const tip = heading => antTriangle(heading)[0].map(value => Math.round(value * 100) / 100);
  assert.deepEqual([0, 1, 2, 3].map(tip), [[0.5, 0.12], [0.88, 0.5], [0.5, 0.88], [0.12, 0.5]]);
});

// ---- A paused frame's ants go with its edit (D-042) ----

test('Play sends the edited ants with the rows', async () => {
  const running = {visualization_id: 'cellular_automata', state: 'running', run_id: 7};
  const pausedReply = {run_id: 7, revision: 4, state: {generation: 4, paused: true, reason: 'user', steps_back: 4, edited: false, rule: 'RL', automaton: 'langtons-ant', states: 2}};
  const calls = [];
  const api = {
    runtime: async () => pausedReply,
    runtimeAction: async (_runId, _revision, action, args) => {
      calls.push([action, args]);
      return action === 'play' ? {...pausedReply, revision: 6, state: {...pausedReply.state, paused: false}} : {...pausedReply, revision: 5};
    },
  };
  let edited = true;
  const editor = {
    unsentFrame: () => (edited ? ['0'.repeat(128)] : null),
    unsentAnts: () => (edited ? [[3, 4, 2]] : null),
    frameKey: () => '7:4',
    frameRevision: () => 4,
    noticeReply: reply => { if (reply.revision > 4) edited = false; }, // the edit's reply
    noticeStopped: () => {},
  };
  const controller = createLiveController({api, shared: {editor}});
  await controller.noticeStatus(running);
  await controller.act('play');
  assert.deepEqual(calls, [['set_frame', {rows: ['0'.repeat(128)], ants: [[3, 4, 2]]}], ['play', {}]]);
});

// ---- M8 review ----

test('finding 1: an ordinary "#ant ..." comment is not an ant', () => {
  assert.deepEqual(board.decodeRle('#ant farm by someone\nx = 1, y = 1\no!').ants, []);
  assert.throws(() => board.decodeRle('#ant -1 0 N\nx = 1, y = 1\n!'), /Expected "#ant x y N"/);
});

test('finding 3: only the ant keeps ants when saving or loading', async () => {
  const {boardForAutomaton} = await import('../../matrix_controller/static/js/programs/ca_editor.js');
  const b = board.createBoard(64, 64);
  board.paint(b, 5, 5, 1);
  board.tapAnt(b, 7, 5);
  assert.ok(!board.encodeRle(boardForAutomaton(b, 'life'), 'B3/S23').includes('#ant'));
  assert.equal(boardForAutomaton(b, 'life').ants, undefined);
  assert.deepEqual(b.ants, [[7, 5, 0]], 'the drawing keeps its ants');
  assert.ok(board.encodeRle(boardForAutomaton(b, 'langtons-ant'), 'RL').startsWith('#ant 2 0 N\n'));
});

test('finding 6: a frame with more than MAX_ANTS ants is unreadable', () => {
  const rows = board.encodeFrame(board.createBoard());
  const ants = Array.from({length: board.MAX_ANTS + 1}, (_unused, i) => [i, 0, 0]);
  assert.throws(() => board.decodeFrame({width: 64, height: 64, rows, ants}), /unreadable ants/);
});

test('finding 7: leaving the ant puts a bad hidden turn rule back to RL', () => {
  const result = applyRules({...ant, automaton: 'life', palette: 'white', ant_rule: 'RX'}, false, {});
  assert.equal(result.values.ant_rule, 'RL');
  assert.deepEqual(result.errors, {});
  assert.equal(applyRules({...ant, automaton: 'life', palette: 'white', ant_rule: 'llrr'}, false, {}).values.ant_rule, 'llrr');
  assert.equal(applyRules({...ant, ant_rule: 'RX'}, false, {}).values.ant_rule, 'RX', 'kept while the ant shows it');
});
