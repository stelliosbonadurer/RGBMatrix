// Cellular automata's Brian's Brain and cyclic automaton on the page
// (cellular-automata M6, C5 to C8; D-032 to D-035).
import test from 'node:test';
import assert from 'node:assert/strict';

import * as board from '../../matrix_controller/static/js/programs/ca_board.js';
import * as palettes from '../../matrix_controller/static/js/programs/ca_palettes.js';
import {
  applyLive,
  applyRules,
  createLiveController,
} from '../../matrix_controller/static/js/programs/cellular_automata.js';

const defaults = {
  automaton: 'life', start: 'random', pattern: 'classic/glider', saved_pattern: '', rule: 'pattern',
  custom_rule: 'B3/S23', cyclic_colors: 12, cyclic_threshold: 1, cyclic_neighborhood: 'von-neumann',
  density: 30, seed: 0, speed: 10, palette: 'white', age_mode: false,
};
const running = {visualization_id: 'cellular_automata', state: 'running', run_id: 7};
const snap = (extra = {}) => ({
  run_id: 7, revision: 3,
  state: {generation: 3, paused: false, reason: null, steps_back: 3, edited: false, rule: 'B2/S/C3',
    palette: 'electric', age_mode: false, automaton: 'brians-brain', states: 3, ...extra},
});

function fakeApi(reply) {
  const calls = [];
  return {
    calls,
    runtime: async () => {
      calls.push(['runtime']);
      return reply('runtime');
    },
    runtimeAction: async (runId, revision, action, args) => {
      calls.push([action, args, revision]);
      return reply(action, args);
    },
  };
}

// ---- C7: fields per automaton ----

test("Brian's Brain hides Life's rule and the cyclic fields, keeps density and age mode", () => {
  const result = applyRules({...defaults, automaton: 'brians-brain'}, false, {});
  assert.deepEqual([...result.hidden].sort(),
    ['ant_count', 'ant_rule', 'custom_rule', 'cyclic_colors', 'cyclic_neighborhood', 'cyclic_threshold', 'elementary_rule', 'pattern', 'rule', 'saved_pattern', 'starter']);
  assert.equal(result.values.palette, 'electric', 'moved to its first palette');
  assert.deepEqual(result.disabledChoices.start, ['one-cell', 'library', 'starter']);
  assert.deepEqual(result.disabledChoices.palette,
    ['white', 'green', 'amber', 'ember', 'rainbow', 'ocean', 'sunset', 'classic', 'copper', 'circuit', 'mono', 'heat', 'aurora', 'snow', 'phosphor', 'rose']);
  assert.equal(result.help.rule, undefined);
  assert.deepEqual(result.errors, {});
});

test('the cyclic automaton shows its fields and hides density and age mode', () => {
  const result = applyRules({...defaults, automaton: 'cyclic', palette: 'ocean'}, false, {});
  for (const name of ['cyclic_colors', 'cyclic_threshold', 'cyclic_neighborhood', 'seed']) assert.ok(!result.hidden.has(name), name);
  for (const name of ['density', 'age_mode', 'rule', 'custom_rule']) assert.ok(result.hidden.has(name), name);
  assert.equal(result.values.palette, 'ocean', 'its own palette is kept');
  assert.ok(result.disabledChoices.palette.includes('electric'));
  assert.ok(!result.disabledChoices.palette.includes('custom'));
});

test('a library start moves to random for an automaton other than Life', () => {
  const result = applyRules({...defaults, automaton: 'cyclic', start: 'library'}, false, {});
  assert.equal(result.values.start, 'random');
  assert.match(result.help.start, /Life patterns/);
  assert.equal(applyRules({...defaults, start: 'library'}, false, {}).values.start, 'library');
  assert.deepEqual(applyRules(defaults, false, {}).disabledChoices.start, ['one-cell', 'starter']);
});

test('Life keeps its fields and palettes', () => {
  const result = applyRules(defaults, false, {});
  assert.equal(result.values.palette, 'white');
  assert.ok(!result.hidden.has('rule') && !result.hidden.has('age_mode') && !result.hidden.has('density'));
  assert.deepEqual(result.disabledChoices.palette, ['electric', 'flame', 'neon', 'rainbow', 'ocean', 'sunset', 'classic', 'copper', 'circuit', 'mono', 'heat', 'aurora', 'snow', 'phosphor', 'rose']);
});

test('a cyclic threshold above the neighborhood is an error', () => {
  const cyclic = {...defaults, automaton: 'cyclic', palette: 'rainbow'};
  assert.match(applyRules({...cyclic, cyclic_threshold: 5}, false, {}).errors.cyclic_threshold, /At most 4 with von Neumann/);
  assert.deepEqual(applyRules({...cyclic, cyclic_threshold: 5, cyclic_neighborhood: 'moore'}, false, {}).errors, {});
  // Hidden for Life, so it doesn't block a Life launch.
  assert.deepEqual(applyRules({...defaults, cyclic_threshold: 8}, false, {}).errors, {});
});

// ---- C5/C7: states and notation ----

test('states and rules follow the automaton', () => {
  assert.equal(board.statesFor(defaults), 2);
  assert.equal(board.statesFor({...defaults, automaton: 'brians-brain'}), 3);
  assert.equal(board.statesFor({...defaults, automaton: 'cyclic', cyclic_colors: 7}), 7);
  assert.equal(board.statesFor({...defaults, automaton: 'cyclic', cyclic_colors: 'x'}), 16);
  assert.equal(board.chosenRule({...defaults, automaton: 'brians-brain'}), 'B2/S/C3');
  assert.equal(board.chosenRule({...defaults, automaton: 'cyclic', cyclic_colors: 9, cyclic_threshold: 3, cyclic_neighborhood: 'moore'}), 'R1/T3/C9/NM');
  assert.equal(board.chosenRule({...defaults, rule: 'highlife'}), 'B36/S23');
});

test('multi-state boards round-trip through RLE with letters', () => {
  const b = board.createBoard(8, 8);
  board.paint(b, 1, 1, 1);
  board.paint(b, 2, 1, 2);
  board.paint(b, 3, 3, 15);
  const text = board.encodeRle(b, 'R1/T1/C16/NN');
  assert.match(text, /rule = R1\/T1\/C16\/NN/);
  const back = board.decodeRle(text);
  assert.equal(board.maxState(back), 15);
  assert.deepEqual(Array.from(board.placeCentered(back, 3, 3).cells), [1, 2, 0, 0, 0, 0, 0, 0, 15]);
});

// ---- C6: palettes ----

test("each automaton's palettes give its roles", () => {
  for (const [automaton, named] of Object.entries(palettes.BUILTIN)) {
    for (const [name, colors] of Object.entries(named)) assert.ok(palettes.isPalette(colors, automaton), `${automaton} ${name}`);
    assert.deepEqual(palettes.customColors(null, automaton), Object.values(named)[0]);
  }
  assert.ok(!palettes.isPalette(palettes.BUILTIN.life.white, 'cyclic'));
  assert.deepEqual(palettes.paletteNames('brians-brain'), ['electric', 'flame', 'neon', 'custom']);
  assert.deepEqual(palettes.allPaletteNames(),
    ['white', 'green', 'amber', 'ember', 'electric', 'flame', 'neon', 'rainbow', 'ocean', 'sunset', 'classic', 'copper', 'circuit', 'mono', 'heat', 'aurora', 'snow', 'phosphor', 'rose', 'custom']);
  assert.deepEqual(palettes.roleLabels('brians-brain').firing, 'Firing');
  assert.ok(palettes.hasAgeMode('brians-brain') && !palettes.hasAgeMode('cyclic'));
});

test('cyclic colors sample the loop of stops; state colors and previews per automaton', () => {
  const stops = palettes.BUILTIN.cyclic.rainbow;
  assert.deepEqual(palettes.cyclicColors(stops, 4), [stops.stop1, stops.stop2, stops.stop3, stops.stop4]);
  const eight = palettes.cyclicColors(stops, 8);
  assert.deepEqual(eight.filter((_c, index) => index % 2 === 0), palettes.cyclicColors(stops, 4));
  assert.equal(new Set(palettes.cyclicColors(stops, 16)).size, 16);
  assert.deepEqual(palettes.stateColors('cyclic', stops, 6), palettes.cyclicColors(stops, 6));
  const brain = palettes.BUILTIN['brians-brain'].neon;
  assert.deepEqual(palettes.stateColors('brians-brain', brain, 3), [brain.dead, brain.firing, brain.dying]);
  assert.deepEqual(palettes.previewStrip(brain, false, 'brians-brain'), [brain.firing, brain.dying]);
  const aged = palettes.previewStrip(brain, true, 'brians-brain');
  assert.deepEqual(aged.slice(0, 3), [brain.firing, brain.dying, brain.trail]);
  assert.equal(aged.length, 2 + palettes.TRAIL_GENERATIONS);
  assert.deepEqual(palettes.previewStrip(stops, true, 'cyclic', 5), palettes.cyclicColors(stops, 5));
});

// ---- C8: live changes only for the run's automaton ----

test("a palette change is sent only when the form's automaton is the run's", async () => {
  const api = fakeApi((action, args) => (action === 'runtime' ? snap() : snap({palette: args.palette})));
  const shared = {values: {...defaults, automaton: 'life'}};
  const controller = createLiveController({api, shared});
  await controller.noticeStatus(running);
  api.calls.length = 0;
  assert.equal(await applyLive({palette: 'green', age_mode: false}, shared), false);
  assert.deepEqual(api.calls, []);
  shared.values = {...defaults, automaton: 'brians-brain', palette: 'neon'};
  assert.equal(await applyLive({palette: 'neon', age_mode: true}, shared), true);
  assert.deepEqual(api.calls, [['set_palette', {palette: 'neon', age_mode: true}, null]]);
});

test("back on the run's automaton, the form takes the run's palette, not the first (M6 review)", async () => {
  const api = fakeApi(() => snap({palette: 'flame'}));
  const shared = {values: {...defaults, automaton: 'brians-brain'}};
  const controller = createLiveController({api, shared});
  await controller.noticeStatus(running);
  assert.equal(applyRules({...defaults, automaton: 'brians-brain', palette: 'white'}, false, shared).values.palette, 'flame');
  assert.equal(applyRules({...defaults, automaton: 'cyclic', palette: 'white'}, false, shared).values.palette, 'rainbow');
});

test('before the first snapshot the guard uses the launch parameters (M6 review)', async () => {
  const api = fakeApi(() => {
    throw new Error('not connected yet');
  });
  const shared = {values: {...defaults, automaton: 'life'}};
  const controller = createLiveController({api, shared});
  await controller.noticeStatus({...running, parameters: {automaton: 'cyclic'}});
  assert.equal(controller.runAutomaton(), 'cyclic');
  assert.equal(await applyLive({palette: 'green', age_mode: false}, shared), false);
  assert.ok(!api.calls.some(call => call[0] === 'set_palette'));
});

test("custom sends the run's automaton's saved colors", async () => {
  const custom = {dead: '#101010', firing: '#ff0000', dying: '#00ff00', trail: '#0000ff'};
  const api = fakeApi((action, args) => (action === 'runtime' ? snap() : snap({palette: args.palette})));
  const shared = {values: {...defaults, automaton: 'life'}, savedDocument: {patterns: [], palettes: {'brians-brain': custom}}};
  const controller = createLiveController({api, shared});
  await controller.noticeStatus(running);
  await controller.setPalette('custom', false);
  assert.deepEqual(api.calls.at(-1)[1], {palette: 'custom', age_mode: false, colors: custom});
});
