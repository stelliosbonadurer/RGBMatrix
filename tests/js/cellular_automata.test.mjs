// Cellular automata's page rules (cellular-automata M2, A5).
import test from 'node:test';
import assert from 'node:assert/strict';

import {
  SEED_MAXIMUM,
  applyRules,
  fieldActions,
  id,
  randomSeed,
} from '../../matrix_controller/static/js/programs/cellular_automata.js';

const defaults = {
  automaton: 'life',
  start: 'random',
  pattern: 'classic/glider',
  rule: 'pattern',
  custom_rule: 'B3/S23',
  density: 30,
  seed: 0,
  speed: 10,
  palette: 'white',
};

test('the module answers for the registry id', () => {
  assert.equal(id, 'cellular_automata');
});

test('a random start hides the pattern and the custom rule', () => {
  const result = applyRules(defaults);
  assert.deepEqual([...result.hidden].sort(), ['custom_rule', 'pattern']);
  assert.match(result.help.rule, /Life/);
  assert.deepEqual(result.values, defaults);
  assert.equal(result.mst, false);
  assert.deepEqual(result.errors, {});
});

test('a library start hides density and seed and shows the pattern', () => {
  const result = applyRules({...defaults, start: 'library'});
  assert.deepEqual([...result.hidden].sort(), ['custom_rule', 'density', 'seed']);
  assert.match(result.help.rule, /pattern's own rule/);
});

test('the custom rule shows only for custom', () => {
  assert.ok(!applyRules({...defaults, rule: 'custom'}).hidden.has('custom_rule'));
  for (const rule of ['pattern', 'life', 'highlife', 'day-and-night', 'seeds', 'maze']) {
    assert.ok(applyRules({...defaults, rule}).hidden.has('custom_rule'), rule);
  }
  assert.equal(applyRules({...defaults, rule: 'life'}).help.rule, undefined);
});

test('rules never change a value, so hidden choices are kept', () => {
  const values = {...defaults, start: 'library', seed: 77, density: 12, custom_rule: 'B36/S23'};
  assert.deepEqual(applyRules(values).values, values);
});

test('New seed is the one field action, on seed', () => {
  assert.deepEqual(Object.keys(fieldActions), ['seed']);
  assert.equal(fieldActions.seed.length, 1);
  assert.equal(fieldActions.seed[0].label, 'New seed');
  const value = fieldActions.seed[0].value();
  assert.ok(Number.isInteger(value) && value >= 0 && value <= SEED_MAXIMUM, String(value));
});

test('randomSeed covers the whole seed range', () => {
  assert.equal(SEED_MAXIMUM, 4294967295);
  assert.equal(randomSeed(array => array.fill(0)), 0);
  assert.equal(randomSeed(array => array.fill(SEED_MAXIMUM)), SEED_MAXIMUM);
  assert.equal(randomSeed(array => array.fill(123)), 123);
});
