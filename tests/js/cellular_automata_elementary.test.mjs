// Cellular automata's 1-D elementary rules on the page (cellular-automata M9, C5
// and C6; D-047 to D-050).
import test from 'node:test';
import assert from 'node:assert/strict';

import * as board from '../../matrix_controller/static/js/programs/ca_board.js';
import * as palettes from '../../matrix_controller/static/js/programs/ca_palettes.js';
import {boardForAutomaton, libraryFor} from '../../matrix_controller/static/js/programs/ca_editor.js';
import {applyRules, createLiveController, disabledStarts} from '../../matrix_controller/static/js/programs/cellular_automata.js';

const defaults = {
  automaton: 'life', start: 'random', pattern: 'classic/glider', starter: 'clock', saved_pattern: '', rule: 'pattern',
  custom_rule: 'B3/S23', cyclic_colors: 12, cyclic_threshold: 1, cyclic_neighborhood: 'von-neumann',
  ant_rule: 'RL', ant_count: 1, elementary_rule: 30, density: 30, seed: 0, speed: 10, palette: 'white', age_mode: false,
};
const elementary = {...defaults, automaton: 'elementary', palette: 'snow'};
const live = cells => cells.reduce((found, value, index) => (value ? [...found, index] : found), []);

// ---- C6: fields and starts (D-047, D-048) ----

test('the 1-D rules show the rule number, density, and seed, and hide the rest', () => {
  const result = applyRules(elementary, false, {});
  assert.deepEqual([...result.hidden].sort(), [
    'age_mode', 'ant_count', 'ant_rule', 'custom_rule', 'cyclic_colors', 'cyclic_neighborhood', 'cyclic_threshold',
    'pattern', 'rule', 'saved_pattern', 'starter',
  ]);
  assert.deepEqual(result.disabledChoices.start, ['library', 'starter']);
  assert.deepEqual(result.disabledChoices.palette, [
    'white', 'green', 'amber', 'ember', 'electric', 'flame', 'neon', 'rainbow', 'ocean', 'sunset', 'classic', 'copper', 'circuit',
    'mono', 'heat', 'aurora',
  ]);
  assert.match(result.help.start, /One cell lights the middle of the first row/);
  assert.deepEqual(result.errors, {});
});

test('one cell hides density and seed; one cell is the 1-D rules\' alone', () => {
  const one = applyRules({...elementary, start: 'one-cell'}, false, {});
  assert.equal(one.values.start, 'one-cell');
  assert.ok(one.hidden.has('density') && one.hidden.has('seed') && !one.hidden.has('elementary_rule'));
  assert.deepEqual(disabledStarts('elementary'), ['library', 'starter']);
  for (const automaton of ['life', 'brians-brain', 'cyclic', 'wireworld', 'langtons-ant']) {
    assert.ok(disabledStarts(automaton).includes('one-cell'), automaton);
    const left = applyRules({...defaults, automaton, palette: palettes.paletteNames(automaton)[0], start: 'one-cell'}, false, {});
    assert.equal(left.values.start, automaton === 'wireworld' ? 'starter' : 'random', automaton);
    assert.ok(left.hidden.has('elementary_rule'), automaton);
  }
  assert.equal(applyRules({...elementary, start: 'library'}, false, {}).values.start, 'random');
});

test('a rule number out of range is an error here and put back elsewhere', () => {
  for (const rule of [256, -1, 2.5, '', 'x']) {
    assert.match(applyRules({...elementary, elementary_rule: rule}, false, {}).errors.elementary_rule, /0-255/, String(rule));
    assert.equal(applyRules({...elementary, automaton: 'life', palette: 'white', elementary_rule: rule}, false, {}).values.elementary_rule, 30);
  }
  for (const rule of [0, 255, '90']) assert.equal(board.elementaryRuleProblem(rule), '', String(rule));
  assert.equal(applyRules({...elementary, automaton: 'life', palette: 'white', elementary_rule: 90}, false, {}).values.elementary_rule, 90);
});

test("the rule notation is Golly's W number, and the run has two states", () => {
  assert.equal(board.chosenRule({automaton: 'elementary', elementary_rule: 110}), 'W110');
  assert.equal(board.chosenRule({automaton: 'elementary', elementary_rule: '90'}), 'W90');
  assert.equal(board.chosenRule({automaton: 'elementary', elementary_rule: 999}), 'W30');
  assert.equal(board.statesFor({automaton: 'elementary'}), 2);
});

// ---- C5: palettes (D-050) ----

test('the 1-D palettes give dead and alive, with no age mode', () => {
  assert.deepEqual(palettes.paletteNames('elementary'), ['snow', 'phosphor', 'rose', 'custom']);
  assert.deepEqual(palettes.rolesOf('elementary'), ['dead', 'alive']);
  assert.ok(!palettes.hasAgeMode('elementary'));
  const rose = palettes.BUILTIN.elementary.rose;
  assert.deepEqual(palettes.stateColors('elementary', rose, 2), [rose.dead, rose.alive]);
  assert.deepEqual(palettes.previewStrip(rose, true, 'elementary', 2), [rose.alive]);
  assert.deepEqual(palettes.customColors(null, 'elementary'), palettes.BUILTIN.elementary.snow);
  assert.equal(palettes.roleLabels('elementary').alive, 'Alive');
});

// ---- C6: the newest row (D-049) ----

test('painting anywhere lands on the newest row, mirrored only left-right', () => {
  const b = board.createBoard(8, 8);
  assert.deepEqual(board.newestRowCell(b, [3, 1]), [3, 7]);
  assert.equal(board.rowMirror('both'), 'left-right');
  assert.equal(board.rowMirror('top-bottom'), 'off');
  assert.equal(board.rowMirror('left-right'), 'left-right');
  board.stroke(b, board.newestRowCell(b, [1, 0]), board.newestRowCell(b, [2, 5]), 1, board.rowMirror('both'));
  assert.deepEqual(live(b.cells), [57, 58, 61, 62]);
});

test('clearing and saving touch only the newest row', () => {
  const b = board.createBoard(8, 8);
  board.paint(b, 2, 3, 1);
  board.paint(b, 5, 7, 1);
  assert.deepEqual(live(board.newestRowOnly(b).cells), [61]);
  assert.deepEqual(live(boardForAutomaton(b, 'elementary').cells), [61]);
  assert.deepEqual(live(b.cells), [26, 61], 'the board itself is unchanged');
  assert.equal(board.encodeRle(boardForAutomaton(b, 'elementary'), 'W90'), 'x = 1, y = 1, rule = W90\no!');
  board.clearNewestRow(b);
  assert.deepEqual(live(b.cells), [26]);
});

test('a one-row pattern lands centered on the newest row and keeps a frame\'s older rows', () => {
  const pattern = board.decodeRle('x = 3, y = 1, rule = W90\nobo!');
  const fresh = board.placeRow(pattern, null, 8, 8);
  assert.deepEqual(live(fresh.cells), [58, 60]);
  const frame = board.createBoard(8, 8);
  board.paint(frame, 0, 0, 1);
  board.paint(frame, 7, 7, 1);
  const placed = board.placeRow(pattern, frame);
  assert.deepEqual(live(placed.cells), [0, 58, 60], 'the old newest row is replaced');
  assert.deepEqual(live(frame.cells), [0, 63], 'the frame itself is unchanged');
  assert.throws(() => board.placeRow(board.decodeRle('x = 1, y = 2\no$o!'), null, 8, 8), /one row; this one is 2 rows high/);
  assert.throws(() => board.placeRow(board.decodeRle('x = 9, y = 1\n9o!'), null, 8, 8), /9 cells wide/);
  assert.deepEqual(live(board.placeRow(board.decodeRle('x = 0, y = 0\n!'), frame).cells), [0]);
});

test('the library list is empty for the 1-D rules', () => {
  const entries = [{id: 'classic/glider'}, {id: 'wireworld/clock', automaton: 'wireworld'}];
  assert.deepEqual(libraryFor(entries, 'elementary'), []);
  assert.deepEqual(libraryFor(entries, 'cyclic').map(entry => entry.id), ['classic/glider']);
});

// ---- A paused frame's edited newest row is sent with the older rows (D-049) ----

test('Play sends the edited rows and no ants', async () => {
  const running = {visualization_id: 'cellular_automata', state: 'running', run_id: 7};
  const pausedReply = {run_id: 7, revision: 4, state: {generation: 12, paused: true, reason: 'user', steps_back: 12, edited: false, rule: 'W90', automaton: 'elementary', states: 2}};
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
    unsentAnts: () => null,
    frameKey: () => '7:4',
    frameRevision: () => 4,
    noticeReply: reply => { if (reply.revision > 4) edited = false; },
    noticeStopped: () => {},
  };
  const controller = createLiveController({api, shared: {editor}});
  await controller.noticeStatus(running);
  await controller.act('play');
  assert.deepEqual(calls, [['set_frame', {rows: ['0'.repeat(128)]}], ['play', {}]]);
});

// ---- M9 review ----

test('finding 1: a drawing carried over from another automaton saves its newest row and clears whole', async () => {
  const {clearForAutomaton, saveStatesProblem} = await import('../../matrix_controller/static/js/programs/ca_editor.js');
  const drawing = board.createBoard(8, 8);
  board.paint(drawing, 2, 2, 2); // Brian's Brain's dying state, above the newest row
  board.paint(drawing, 3, 7, 1);
  assert.equal(saveStatesProblem(drawing, 'elementary', 2), '', 'only the saved newest row counts');
  assert.match(saveStatesProblem(drawing, 'life', 2), /states life doesn't have/);
  const frame = board.cloneBoard(drawing);
  clearForAutomaton(frame, 'elementary', true);
  assert.deepEqual(live(frame.cells), [18], 'a paused frame keeps its older rows');
  clearForAutomaton(drawing, 'elementary', false);
  assert.deepEqual(live(drawing.cells), [], 'a drawing clears whole');
});

test('finding 3: the page reads a rule number as the integer parser does', () => {
  for (const text of ['1e2', '0x1F', '30.0', ' 30', '+5', '']) assert.notEqual(board.elementaryRuleProblem(text), '', text);
  assert.equal(board.elementaryRuleProblem('-0'), '');
});
