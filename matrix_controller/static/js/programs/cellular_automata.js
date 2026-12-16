// Cellular automata's page rules (cellular-automata M2, D-013 to D-015). Pure, so
// node --test covers it; program.js applies the result to the form. The server
// still checks the custom rule on every launch.

export const id = 'cellular_automata';

export const SEED_MAXIMUM = 2 ** 32 - 1;

// A uniform seed in 0..2^32-1. `fill` is crypto.getRandomValues, replaceable in tests.
export function randomSeed(fill = array => crypto.getRandomValues(array)) {
  return fill(new Uint32Array(1))[0];
}

// D-013: a button beside the seed writes a fresh seed into the draft. program.js
// adds each action's button and treats its value as an edit.
export const fieldActions = {
  seed: [{label: 'New seed', value: () => randomSeed()}],
};

// Shows only the fields the chosen start and rule use (D-014, D-015). Hidden
// values are kept and still sent; the program ignores them.
export function applyRules(values) {
  const hidden = new Set();
  const library = values.start === 'library';
  if (library) {
    hidden.add('density');
    hidden.add('seed');
  } else {
    hidden.add('pattern');
  }
  if (values.rule !== 'custom') hidden.add('custom_rule');
  const help = {};
  if (values.rule === 'pattern') {
    help.rule = library
      ? "Uses the library pattern's own rule."
      : 'A random start has no pattern, so this runs Life (B3/S23).';
  }
  return {values: {...values}, mst: false, hidden, disabledChoices: {}, errors: {}, help};
}
