// Cellular automata's Wireworld on the page (cellular-automata M7, C5 to C7;
// D-037 to D-040).
import test from 'node:test';
import assert from 'node:assert/strict';

import * as board from '../../matrix_controller/static/js/programs/ca_board.js';
import * as palettes from '../../matrix_controller/static/js/programs/ca_palettes.js';
import {firstState, libraryFor, stateName} from '../../matrix_controller/static/js/programs/ca_editor.js';
import {applyRules, disabledStarts} from '../../matrix_controller/static/js/programs/cellular_automata.js';

const defaults = {
  automaton: 'life', start: 'random', pattern: 'classic/glider', starter: 'clock', saved_pattern: '', rule: 'pattern',
  custom_rule: 'B3/S23', cyclic_colors: 12, cyclic_threshold: 1, cyclic_neighborhood: 'von-neumann',
  density: 30, seed: 0, speed: 10, palette: 'white', age_mode: false,
};
const wireworld = {...defaults, automaton: 'wireworld', start: 'starter', palette: 'classic'};

// ---- C7: fields and starts (D-037) ----

test('Wireworld shows the starter and hides the fields it has no use for', () => {
  const result = applyRules(wireworld, false, {});
  assert.deepEqual([...result.hidden].sort(), [
    'age_mode', 'ant_count', 'ant_rule', 'custom_rule', 'cyclic_colors', 'cyclic_neighborhood', 'cyclic_threshold', 'density',
    'elementary_rule', 'pattern', 'rule', 'saved_pattern', 'seed',
  ]);
  assert.deepEqual(result.disabledChoices.start, ['random', 'one-cell', 'library']);
  assert.deepEqual(result.disabledChoices.palette,
    ['white', 'green', 'amber', 'ember', 'electric', 'flame', 'neon', 'rainbow', 'ocean', 'sunset', 'mono', 'heat', 'aurora', 'snow', 'phosphor', 'rose']);
  assert.match(result.help.start, /starter circuit/);
  assert.match(result.help.starter, /pattern editor/);
  assert.deepEqual(result.errors, {});
  assert.deepEqual(result.values, wireworld);
});

test('choosing Wireworld moves a random or library start to the starter and the palette to classic', () => {
  for (const start of ['random', 'library']) {
    const result = applyRules({...defaults, automaton: 'wireworld', start}, false, {});
    assert.equal(result.values.start, 'starter', start);
    assert.equal(result.values.palette, 'classic');
  }
  // A saved start stays saved.
  assert.equal(applyRules({...wireworld, start: 'saved'}, false, {}).values.start, 'saved');
});

test('leaving Wireworld from the starter moves to random; the others disable the starter', () => {
  for (const automaton of ['life', 'brians-brain', 'cyclic']) {
    const result = applyRules({...wireworld, automaton}, false, {});
    assert.equal(result.values.start, 'random', automaton);
    assert.ok(result.disabledChoices.start.includes('starter'), automaton);
    assert.ok(result.hidden.has('starter'), automaton);
  }
  assert.deepEqual(disabledStarts('life'), ['one-cell', 'starter']);
  assert.deepEqual(disabledStarts('cyclic'), ['one-cell', 'library', 'starter']);
  assert.deepEqual(disabledStarts('wireworld'), ['random', 'one-cell', 'library']);
});

// ---- C5/C7: states, notation, and colors (D-036, D-039) ----

test('four states, Golly letters, and the WireWorld notation', () => {
  assert.equal(board.statesFor(wireworld), 4);
  assert.equal(board.chosenRule(wireworld), 'WireWorld');
  const b = board.createBoard(6, 3);
  board.stroke(b, [0, 1], [5, 1], 3);
  board.paint(b, 2, 1, 1);
  board.paint(b, 1, 1, 2);
  const text = board.encodeRle(b, board.chosenRule(wireworld));
  assert.equal(text, 'x = 6, y = 1, rule = WireWorld\nCBA3C!');
  assert.deepEqual(Array.from(board.decodeRle(text).cells), [3, 2, 1, 3, 3, 3]);
});

test('Wireworld palettes give dead, head, tail, and wire, with no age mode', () => {
  assert.deepEqual(palettes.paletteNames('wireworld'), ['classic', 'copper', 'circuit', 'custom']);
  assert.ok(!palettes.hasAgeMode('wireworld'));
  const classic = palettes.BUILTIN.wireworld.classic;
  assert.deepEqual(palettes.stateColors('wireworld', classic, 4), [classic.dead, classic.head, classic.tail, classic.wire]);
  assert.deepEqual(palettes.previewStrip(classic, true, 'wireworld', 4), [classic.head, classic.tail, classic.wire]);
  assert.deepEqual(palettes.customColors(null, 'wireworld'), classic);
  assert.ok(!palettes.isPalette(palettes.BUILTIN['brians-brain'].neon, 'wireworld'));
  assert.equal(palettes.roleLabels('wireworld').wire, 'Wire');
});

// ---- C7: the editor (D-038, D-040) ----

test('the editor names Wireworld states and starts drawing wire', () => {
  assert.deepEqual([1, 2, 3].map(state => stateName('wireworld', state)), ['Head', 'Tail', 'Wire']);
  assert.equal(firstState('wireworld'), 3);
  assert.equal(firstState('brians-brain'), 1);
});

test("the library lists the automaton's own entries, else Life's", () => {
  const entries = [
    {id: 'classic/glider', automaton: 'life'},
    {id: 'old-entry'},
    {id: 'wireworld/clock', automaton: 'wireworld'},
    {id: 'wireworld/diode', automaton: 'wireworld'},
  ];
  assert.deepEqual(libraryFor(entries, 'wireworld').map(entry => entry.id), ['wireworld/clock', 'wireworld/diode']);
  for (const automaton of ['life', 'brians-brain', 'cyclic']) {
    assert.deepEqual(libraryFor(entries, automaton).map(entry => entry.id), ['classic/glider', 'old-entry'], automaton);
  }
});

// M7 review finding 1: a starter loaded into the drawing left its WireWorld rule
// behind, so a Life drawing saved with rule "pattern" got a rule Life refuses.
test("a drawing's loaded rule is used only by the automaton it was loaded for", async () => {
  const {drawingRuleFor} = await import('../../matrix_controller/static/js/programs/ca_editor.js');
  const life = {...defaults, rule: 'pattern'};
  assert.equal(drawingRuleFor(life, {rule: 'WireWorld', automaton: 'wireworld'}), 'B3/S23');
  assert.equal(drawingRuleFor(life, {rule: 'B36/S23', automaton: 'life'}), 'B36/S23');
  assert.equal(drawingRuleFor(life, null), 'B3/S23');
  assert.equal(drawingRuleFor(wireworld, {rule: 'B36/S23', automaton: 'life'}), 'WireWorld');
});

test('Life has no start note; the others explain their disabled starts', () => {
  assert.equal(applyRules(defaults, false, {}).help.start, undefined);
  assert.match(applyRules({...defaults, automaton: 'cyclic', palette: 'rainbow'}, false, {}).help.start, /Life patterns/);
});
