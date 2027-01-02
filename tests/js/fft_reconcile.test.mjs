// What was saved against what the running FFT offers (programs/fft_reconcile.js), run by tests/test_web_pages.py.
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';

import * as fft from '../../matrix_controller/static/js/programs/fft.js';
import * as rules from '../../matrix_controller/static/js/programs/fft_reconcile.js';

const catalog = JSON.parse(readFileSync(new URL('../../matrix_controller/static/fft_catalog.json', import.meta.url)));

// A made-up layer type and structure: no name below is one the FFT uses (D-061).
const descriptor = {
  groups: [{id: 'shape', label: 'Shape'}],
  fields: [
    {name: 'tint', label: 'Tint', group: 'shape', type: 'choice', choices: ['red', 'blue'], default: 'red'},
    {name: 'width', label: 'Width', group: 'shape', type: 'integer', min: 1, max: 8, default: 2},
    {name: 'glow', label: 'Glow', group: 'shape', type: 'boolean', default: true},
    {name: 'marks', label: 'Marks', group: 'shape', type: 'points', default: [{position: 0, weight: 1}]},
  ],
  backend_constraints: {'slow-path': {glow: false}},
};
const info = {
  output_backend: 'fast-path',
  available_analyzer_ids: ['ear'],
  capabilities: {
    layer_types: [{layer_type: 'made-up', settings: descriptor}],
    output_backends: ['fast-path', 'slow-path'],
    limits: {max_layers: 8},
  },
};
const descriptorOf = type => fft.descriptorFor(info, type);
const stored = (settings, extra = {}) => ({
  layer_id: 'one', layer_type: 'made-up', analyzer_id: 'ear', visible: true, settings, ...extra,
});
const full = {tint: 'blue', width: 3, glow: true, marks: [{position: 0, weight: 2}]};

test('reconcile fills, drops, falls back, locks, and says what changed (D-064)', () => {
  const content = {
    backend: 'old-path',
    layers: [
      stored({tint: 'blue', retired: 1, gone: 2}, {analyzer_id: 'old-ear'}),
      stored(full, {layer_id: 'two', layer_type: 'sparkles'}),
      stored(full, {layer_id: 'three', visible: false}),
    ],
  };
  const result = rules.reconcile(content, info);
  assert.equal(result.backend, 'fast-path');
  assert.equal('source' in result, false);
  assert.deepEqual(result.layers.map(layer => layer.layer_id), ['one', 'three']);
  assert.deepEqual(result.layers[0].settings, {tint: 'blue', width: 2, glow: true, marks: [{position: 0, weight: 1}]});
  assert.equal(result.layers[0].analyzer_id, 'ear');
  assert.equal(result.layers[1].visible, false);
  assert.deepEqual(result.changes.filled, ['Width', 'Glow', 'Marks']);
  assert.deepEqual(result.changes.dropped, ['retired', 'gone']);
  assert.deepEqual(result.changes.droppedTypes, ['sparkles']);
  assert.deepEqual(result.changes.backend, {from: 'old-path', to: 'fast-path'});
  assert.equal('source' in result.changes, false);
  assert.equal(result.changes.analyzer, 'ear');
  const note = rules.reconcileNote('Warm bass', result.changes);
  assert.match(note, /^Warm bass predates 3 settings \(Width, Glow, Marks\); they use their defaults\./);
  assert.match(note, /retired, gone are no longer settings/);
  assert.match(note, /unknown type \(sparkles\)/);
  // Nothing to say, nothing said.
  const clean = rules.reconcile({backend: 'slow-path', layers: [stored({...full, glow: false})]}, info);
  assert.equal(rules.reconcileNote('Warm bass', clean.changes), '');
});

test('a loaded output sets its fixed values and keeps the replaced ones (D-061)', () => {
  const result = rules.reconcile({backend: 'slow-path', layers: [stored(full)]}, info);
  assert.equal(result.layers[0].settings.glow, false);
  assert.deepEqual(result.replaced, [{glow: true}]);
  assert.deepEqual(result.changes.fixed, ['Glow']);
  assert.match(rules.reconcileNote('X', result.changes, {backend: 'slow-path'}), /slow-path fixes Glow, so it was set\./);
  const layer = rules.reconcileLayer(stored(full), info, 'fast-path');
  assert.deepEqual([layer.layer.settings.glow, layer.fixed], [true, []]);
  assert.deepEqual(rules.reconcileLayer(stored(full, {layer_type: 'x'}), info, 'fast-path'), {layer: null, layerType: 'x'});
  // A layer type whose descriptor lists no fields keeps no settings (review finding 8).
  const bare = {...info, capabilities: {...info.capabilities, layer_types: [{layer_type: 'made-up', settings: {}}]}};
  const result2 = rules.reconcileLayer(stored({tint: 'red'}), bare, 'fast-path');
  assert.deepEqual([result2.layer.settings, result2.dropped], [{}, ['tint']]);
});

test('the catalog and a snapshot shaped like it reconcile unchanged', () => {
  const structure = catalog.structure;
  const content = {backend: structure.output_backend, layers: structure.layers};
  const result = rules.reconcile(content, structure);
  assert.equal(rules.reconcileNote('Default', result.changes), '');
  assert.deepEqual(result.layers, structure.layers);
});

test('a layer saved before some settings were there fills their defaults and names them', () => {
  const structure = catalog.structure;
  const current = structure.layers[0].settings;
  const added = ['response_curve', 'average_window', 'average_strength', 'aggregation'];
  const old = Object.fromEntries(Object.entries(current).filter(([name]) => !added.includes(name)));
  const saved = {...structure.layers[0], settings: {...old, gain: 2}};
  const content = {backend: structure.output_backend, layers: [saved]};
  const result = rules.reconcile(content, structure);
  assert.deepEqual(result.changes.dropped, []);
  const labels = new Map(fft.descriptorFor(structure, 'current-bars').fields.map(field => [field.name, field.label]));
  assert.deepEqual([...result.changes.filled].sort(), added.map(name => labels.get(name)).sort());
  const settings = result.layers[0].settings;
  assert.equal(settings.response_curve, 1);
  assert.equal(settings.average_window, 'off');
  assert.equal(settings.average_strength, 1);
  assert.equal(settings.aggregation, 'mean');
  assert.equal(settings.gain, 2);
  assert.match(rules.reconcileNote('Warm bass', result.changes), /Response curve/);
});

test('content keys ignore point order, key order, names\' spaces, and page handles', () => {
  const layer = stored({...full, marks: [{weight: 1, position: 1}, {position: 0, weight: 2}]});
  const draft = {backend: 'fast-path', layers: [{uid: 'u1', ...layer, layer_id: ' one '}]};
  const saved = {layers: [{...layer, settings: {...layer.settings, marks: layer.settings.marks.toReversed()}}], backend: 'fast-path'};
  const key = content => rules.contentKey(content, descriptorOf);
  assert.equal(key(draft), key(saved)); // the FFT returns points sorted
  assert.notEqual(key({...draft, layers: [{...layer, settings: {...layer.settings, width: 4}}]}), key(saved));
  assert.notEqual(key({...draft, backend: 'slow-path'}), key(saved));
});

test('a copied layer keeps its name unless another layer has it', () => {
  assert.equal(rules.copyName('bars 1', ['bars 2']), 'bars 1');
  assert.equal(rules.copyName(' bars 1 ', ['bars 1']), 'bars 1 2');
  assert.equal(rules.copyName('bars 1', ['bars 1', 'bars 1 2']), 'bars 1 3');
  assert.equal(rules.copyName('', ['layer']), 'layer 2');
  const long = 'x'.repeat(64);
  const named = rules.copyName(long, [long]);
  assert.equal(named, `${'x'.repeat(62)} 2`);
  assert.equal(fft.nameError(named, [long]), null);
});

test('a reconciled layer moves to an analyzer its type accepts (music-automata D-016)', () => {
  const structure = catalog.structure;
  const bars = {...structure.layers[0], analyzer_id: 'music-signals'};
  const result = rules.reconcileLayer(bars, structure, structure.output_backend);
  assert.equal(result.layer.analyzer_id, 'main-audio');
  assert.equal(result.analyzer, 'main-audio');
  const kept = rules.reconcileLayer(structure.layers[0], structure, structure.output_backend);
  assert.equal(kept.analyzer, null);
});

test('a rotation keeps its order and leaves out a theme that is gone', () => {
  const real = catalog.structure;
  const layer = {...real.layers[0], settings: {...real.layers[0].settings, rotation_themes: ['warm', 'my_gone', 'ocean']}};
  const result = rules.reconcile({backend: real.output_backend, layers: [layer]}, real);
  assert.deepEqual(result.layers[0].settings.rotation_themes, ['warm', 'ocean']);
  assert.match(rules.reconcileNote('Scene', result.changes), /my_gone isn't available, so its rotation leaves it out\./);
  assert.notEqual(rules.contentKey({layers: [layer]}, () => ({fields: []})),
    rules.contentKey({layers: [result.layers[0]]}, () => ({fields: []})));
});
