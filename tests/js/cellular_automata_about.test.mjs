// Cellular automata's longer explanations (ca_about.js): every automaton has a
// "How it works", every setting it shows has a fold-out, and the text follows the
// chosen automaton.
import test from 'node:test';
import assert from 'node:assert/strict';

import {AUTOMATON_ABOUT, fieldDetails} from '../../matrix_controller/static/js/programs/ca_about.js';
import {applyRules} from '../../matrix_controller/static/js/programs/cellular_automata.js';

const AUTOMATA = ['life', 'brians-brain', 'cyclic', 'wireworld', 'langtons-ant', 'elementary'];
const SETTINGS = [
  'automaton', 'start', 'pattern', 'starter', 'saved_pattern', 'rule', 'custom_rule',
  'cyclic_colors', 'cyclic_threshold', 'cyclic_neighborhood', 'ant_rule', 'ant_count',
  'elementary_rule', 'density', 'seed', 'speed', 'palette', 'age_mode',
];
const base = {
  automaton: 'life', start: 'random', pattern: 'classic/glider', starter: 'clock', saved_pattern: '',
  rule: 'pattern', custom_rule: 'B3/S23', cyclic_colors: 12, cyclic_threshold: 1,
  cyclic_neighborhood: 'von-neumann', ant_rule: 'RL', ant_count: 1, elementary_rule: 30,
  density: 30, seed: 0, speed: 10, palette: 'white', age_mode: false,
};

test('every automaton explains how it works', () => {
  assert.deepEqual(Object.keys(AUTOMATON_ABOUT).sort(), [...AUTOMATA].sort());
  for (const automaton of AUTOMATA) {
    const {automaton: about} = fieldDetails({automaton});
    assert.equal(about.summary, 'How it works');
    assert.equal(about.paragraphs, AUTOMATON_ABOUT[automaton]);
    assert.ok(about.paragraphs.length >= 2, automaton);
  }
});

test('every setting an automaton shows has a longer explanation', () => {
  for (const automaton of AUTOMATA) {
    for (const start of ['random', 'one-cell', 'library', 'starter', 'saved']) {
      const result = applyRules({...base, automaton, start, palette: undefined});
      for (const name of SETTINGS.filter(setting => !result.hidden.has(setting))) {
        const detail = result.details[name];
        assert.ok(detail, `${automaton}/${start}: ${name}`);
        assert.ok(detail.summary);
        assert.ok(detail.paragraphs.length > 0 && detail.paragraphs.every(text => text.length > 20), `${automaton}: ${name}`);
      }
    }
  }
});

test('the explanations follow the chosen automaton', () => {
  assert.match(fieldDetails({automaton: 'wireworld'}).start.paragraphs.join(' '), /no random start/);
  assert.match(fieldDetails({automaton: 'elementary'}).density.paragraphs.join(' '), /first row/);
  assert.match(fieldDetails({automaton: 'brians-brain'}).density.paragraphs.join(' '), /firing/);
  assert.match(fieldDetails({automaton: 'cyclic'}).palette.paragraphs[0], /gradient/);
  assert.match(fieldDetails({automaton: 'life'}).age_mode.paragraphs[0], /32 generations/);
  assert.equal(fieldDetails({automaton: 'cyclic'}).age_mode, undefined);
  assert.match(fieldDetails({automaton: 'nonsense'}).automaton.paragraphs[0], /alive or dead/);
});

test('no explanation contains the six-zero color', () => {
  const text = JSON.stringify(AUTOMATA.map(automaton => fieldDetails({automaton})));
  assert.equal(text.includes('0'.repeat(6)), false);
});
