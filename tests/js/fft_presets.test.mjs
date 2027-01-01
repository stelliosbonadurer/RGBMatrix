// Evolvi Music preset rules (web-control-refactor M5 slice 3), run by tests/test_web_pages.py.
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';

import * as fft from '../../matrix_controller/static/js/programs/fft.js';
import * as presets from '../../matrix_controller/static/js/programs/fft_presets.js';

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

function memoryStorage(initial = {}) {
  const values = new Map(Object.entries(initial));
  return {
    getItem: key => values.has(key) ? values.get(key) : null,
    setItem: (key, value) => values.set(key, value),
    removeItem: key => values.delete(key),
    value: key => values.get(key),
  };
}

test('loaded-preset memory stores only a versioned non-default ID', () => {
  const storage = memoryStorage();
  assert.equal(presets.rememberLoadedPreset(storage, 'warm-bass'), true);
  assert.deepEqual(JSON.parse(storage.value(presets.LOADED_PRESET_STORAGE_KEY)),
    {version: 1, preset_id: 'warm-bass'});
  assert.deepEqual(presets.readLoadedPresetMemory(storage),
    {presetId: 'warm-bass', invalid: false, unavailable: false});
  assert.equal(presets.forgetLoadedPreset(storage), true);
  assert.deepEqual(presets.readLoadedPresetMemory(storage),
    {presetId: null, invalid: false, unavailable: false});
  assert.equal(presets.rememberLoadedPreset(storage, presets.DEFAULT_ID), false);
});

test('loaded-preset memory distinguishes malformed and unavailable storage', () => {
  for (const raw of ['not json', '{}', '{"version":2,"preset_id":"x"}',
    '{"version":1,"preset_id":"default"}']) {
    const storage = memoryStorage({[presets.LOADED_PRESET_STORAGE_KEY]: raw});
    assert.deepEqual(presets.readLoadedPresetMemory(storage),
      {presetId: null, invalid: true, unavailable: false}, raw);
  }
  const unavailable = {getItem() { throw new Error('blocked'); }};
  assert.deepEqual(presets.readLoadedPresetMemory(unavailable),
    {presetId: null, invalid: false, unavailable: true});
  assert.equal(presets.rememberLoadedPreset(unavailable, 'x'), false);
  assert.equal(presets.forgetLoadedPreset(unavailable), false);
});

test('only a complete matching saved-preset reply can restore identity', () => {
  const layer = {layer_id: 'bars', layer_type: 'made-up', analyzer_id: 'ear', visible: true, settings: {}};
  const usable = {preset_id: 'a', name: 'A', revision: 3,
    structure: {output_backend: 'direct', layers: [layer]}};
  assert.equal(presets.rememberedPresetUsable(usable, 'a'), true);
  assert.equal(presets.rememberedPresetUsable({...usable, preset_id: 'b'}, 'a'), false);
  assert.equal(presets.rememberedPresetUsable({...usable, builtin: true}, 'a'), false);
  assert.equal(presets.rememberedPresetUsable({...usable, name: ''}, 'a'), false);
  assert.equal(presets.rememberedPresetUsable({...usable, structure: {}}, 'a'), false);
  for (const malformed of [null, [], {}, {...layer, layer_id: null}, {...layer, settings: null},
    {...layer, settings: []}]) {
    assert.equal(presets.rememberedPresetUsable(
      {...usable, structure: {...usable.structure, layers: [malformed]}}, 'a'), false);
  }
});

test('a saved layer is never a remembered loaded identity (fft-authoring-workflow D-035)', () => {
  const usable = {preset_id: 'a', name: 'A', revision: 1, structure: {output_backend: 'fast-path', layers: [stored(full)]}};
  assert.equal(presets.rememberedPresetUsable({...usable, kind: 'layer'}, 'a'), false);
  // Absence is a scene, even with one layer (D-028).
  assert.equal(presets.rememberedPresetUsable(usable, 'a'), true);
});

test('preset recovery clears only invalid or confirmed-missing identity', () => {
  const remembered = {presetId: 'a', invalid: false, unavailable: false};
  assert.deepEqual(presets.rememberedPresetListAction(remembered, [], false),
    {action: 'wait', reason: null, presetId: 'a'});
  assert.deepEqual(presets.rememberedPresetListAction(remembered, [], true),
    {action: 'clear', reason: 'missing', presetId: 'a'});
  assert.deepEqual(presets.rememberedPresetListAction(remembered, [{preset_id: 'a'}], true),
    {action: 'fetch', reason: null, presetId: 'a'});
  assert.deepEqual(presets.rememberedPresetListAction({presetId: null, invalid: true}, [], true),
    {action: 'clear', reason: 'invalid', presetId: null});
});

test('preset names follow the store rules, and Default is the built-in name', () => {
  const list = [{preset_id: 'a', name: 'Warm bass'}, {preset_id: 'b', name: 'Treble'}];
  assert.equal(presets.nameError('  ', list), 'Give it a name.');
  assert.equal(presets.nameError('x'.repeat(64), list), null);
  assert.match(presets.nameError('x'.repeat(65), list), /at most 64/);
  assert.equal(presets.nameError('😀'.repeat(64), list), null); // characters, not UTF-16 units
  assert.match(presets.nameError('bad\u0007name', list), /control/);
  assert.match(presets.nameError('bad\u0085name', list), /control/); // C1, as unicodedata Cc
  assert.equal(presets.nameError(' WARM BASS ', list), 'Another scene or saved layer has this name.');
  assert.equal(presets.nameError('warm bass', list, {excludeId: 'a'}), null);
  assert.match(presets.nameError('default', list), /built-in/);
  assert.match(presets.nameError('ab', list, {max: 1}), /at most 1/);
});

test('descriptions allow line breaks and at most 200 characters', () => {
  assert.equal(presets.descriptionError(''), null);
  assert.equal(presets.descriptionError(' Low end\nfor the kick '), null);
  assert.equal(presets.descriptionError(`${'x'.repeat(200)}  `), null);
  assert.match(presets.descriptionError('x'.repeat(201)), /at most 200/);
  assert.match(presets.descriptionError('one\ttwo'), /line breaks/);
  assert.match(presets.descriptionError('one\rtwo'), /line breaks/);
});

test('reconcile fills, drops, falls back, locks, and says what changed (D-064)', () => {
  const content = {
    backend: 'old-path',
    layers: [
      stored({tint: 'blue', retired: 1, gone: 2}, {analyzer_id: 'old-ear'}),
      stored(full, {layer_id: 'two', layer_type: 'sparkles'}),
      stored(full, {layer_id: 'three', visible: false}),
    ],
  };
  const result = presets.reconcile(content, info);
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
  const note = presets.reconcileNote('Warm bass', result.changes, {saveTo: 'Warm bass'});
  assert.match(note, /^Warm bass predates 3 settings \(Width, Glow, Marks\); they use their defaults\./);
  assert.match(note, /retired, gone are no longer settings/);
  assert.match(note, /unknown type \(sparkles\)/);
  assert.match(note, /Save to Warm bass to keep them\.$/);
  assert.doesNotMatch(presets.reconcileNote('Default', result.changes), /Save to/);
  // Nothing to say, nothing said.
  const clean = presets.reconcile({backend: 'slow-path', layers: [stored({...full, glow: false})]}, info);
  assert.equal(presets.hasChanges(clean.changes), false);
  assert.equal(presets.reconcileNote('Warm bass', clean.changes, {saveTo: 'Warm bass'}), '');
});

test('a loaded output sets its fixed values and keeps the replaced ones (D-061)', () => {
  const result = presets.reconcile({backend: 'slow-path', layers: [stored(full)]}, info);
  assert.equal(result.layers[0].settings.glow, false);
  assert.deepEqual(result.replaced, [{glow: true}]);
  assert.deepEqual(result.changes.fixed, ['Glow']);
  assert.match(presets.reconcileNote('X', result.changes, {backend: 'slow-path'}), /slow-path fixes Glow, so it was set\./);
  const layer = presets.reconcileLayer(stored(full), info, 'fast-path');
  assert.deepEqual([layer.layer.settings.glow, layer.fixed], [true, []]);
  assert.deepEqual(presets.reconcileLayer(stored(full, {layer_type: 'x'}), info, 'fast-path'), {layer: null, layerType: 'x'});
  // A layer type whose descriptor lists no fields keeps no settings (review finding 8).
  const bare = {...info, capabilities: {...info.capabilities, layer_types: [{layer_type: 'made-up', settings: {}}]}};
  const result2 = presets.reconcileLayer(stored({tint: 'red'}), bare, 'fast-path');
  assert.deepEqual([result2.layer.settings, result2.dropped], [{}, ['tint']]);
});

test('the catalog and a snapshot shaped like it reconcile unchanged', () => {
  const structure = catalog.structure;
  const content = {backend: structure.output_backend, layers: structure.layers};
  const result = presets.reconcile(content, structure);
  assert.equal(presets.hasChanges(result.changes), false);
  assert.deepEqual(result.layers, structure.layers);
});

test('a layer saved before seconds-based timing drops its per-call keys and fills the new ones (fft-level-controls D-016, D-023)', () => {
  const structure = catalog.structure;
  const current = structure.layers[0].settings;
  const retired = {peak_fall_speed: 0.2, peak_hold_frames: 20, smoothing_rise: 0.6, smoothing_fall: 0.3};
  const renamed = ['peak_hold_seconds', 'peak_fall_rate', 'smoothing_rise_seconds', 'smoothing_fall_seconds',
    'auto_level', 'auto_level_headroom', 'auto_level_attack_seconds', 'auto_level_release_seconds'];
  const old = Object.fromEntries(Object.entries(current).filter(([name]) => !renamed.includes(name)));
  const saved = {...structure.layers[0], settings: {...old, ...retired, gain: 2}};
  const content = {backend: structure.output_backend, layers: [saved]};
  const result = presets.reconcile(content, structure);
  assert.deepEqual([...result.changes.dropped].sort(), Object.keys(retired).sort());
  const labels = new Map(fft.descriptorFor(structure, 'current-bars').fields.map(field => [field.name, field.label]));
  assert.deepEqual([...result.changes.filled].sort(), renamed.map(name => labels.get(name)).sort());
  const settings = result.layers[0].settings;
  for (const name of renamed) assert.deepEqual(settings[name], current[name]); // the defaults
  assert.equal(settings.gain, 2); // kept
  const note = presets.reconcileNote('Warm bass', result.changes);
  assert.match(note, /smoothing_rise/);
});

test('a layer saved with the raw noise floor drops it and fills the dBFS floor and max auto boost (fft-level-controls D-030, D-035)', () => {
  const structure = catalog.structure;
  const current = structure.layers[0].settings;
  const added = ['noise_floor_dbfs', 'auto_level_max_boost_db'];
  const old = Object.fromEntries(Object.entries(current).filter(([name]) => !added.includes(name)));
  const saved = {...structure.layers[0], settings: {...old, noise_floor: 0.3, gain: 2}};
  const content = {backend: structure.output_backend, layers: [saved]};
  const result = presets.reconcile(content, structure);
  assert.deepEqual(result.changes.dropped, ['noise_floor']);
  const labels = new Map(fft.descriptorFor(structure, 'current-bars').fields.map(field => [field.name, field.label]));
  assert.deepEqual([...result.changes.filled].sort(), added.map(name => labels.get(name)).sort());
  const settings = result.layers[0].settings;
  assert.equal(settings.noise_floor_dbfs, -65);
  assert.equal(settings.auto_level_max_boost_db, 68);
  assert.equal(settings.gain, 2);
  assert.match(presets.reconcileNote('Warm bass', result.changes), /noise_floor/);
});

test('a layer saved before floor points fills the flat floor and nothing else (fft-frequency-projection M5 criterion 10)', () => {
  const structure = catalog.structure;
  const current = structure.layers[0].settings;
  const {floor_points: _floor, ...old} = current;
  const saved = {...structure.layers[0], settings: {...old, noise_floor_dbfs: -58, frequency_scale: 'linear'}};
  const content = {backend: structure.output_backend, layers: [saved]};
  const result = presets.reconcile(content, structure);
  assert.deepEqual(result.changes.dropped, []);
  assert.deepEqual(result.changes.filled, ['Floor points']);
  const settings = result.layers[0].settings;
  assert.deepEqual(settings.floor_points, [{position: 0, offset_db: 0}]);
  assert.deepEqual({...settings, floor_points: undefined}, {...saved.settings, floor_points: undefined});
});

test('a layer saved before curve, rolling average, and aggregation fills their defaults and names them (fft-level-controls D-040)', () => {
  const structure = catalog.structure;
  const current = structure.layers[0].settings;
  const added = ['response_curve', 'average_window', 'average_strength', 'aggregation'];
  const old = Object.fromEntries(Object.entries(current).filter(([name]) => !added.includes(name)));
  const saved = {...structure.layers[0], settings: {...old, gain: 2}};
  const content = {backend: structure.output_backend, layers: [saved]};
  const result = presets.reconcile(content, structure);
  assert.deepEqual(result.changes.dropped, []);
  const labels = new Map(fft.descriptorFor(structure, 'current-bars').fields.map(field => [field.name, field.label]));
  assert.deepEqual([...result.changes.filled].sort(), added.map(name => labels.get(name)).sort());
  const settings = result.layers[0].settings;
  assert.equal(settings.response_curve, 1);
  assert.equal(settings.average_window, 'off');
  assert.equal(settings.average_strength, 1);
  assert.equal(settings.aggregation, 'mean');
  assert.equal(settings.gain, 2);
  assert.match(presets.reconcileNote('Warm bass', result.changes), /Response curve/);
});

test('a layer saved before layer brightness fills 1.0 and keeps the rest (fft-frequency-projection D-009)', () => {
  const structure = catalog.structure;
  const {brightness: _brightness, ...old} = structure.layers[0].settings;
  const saved = {...structure.layers[0], settings: {...old, gain: 2, theme: 'warm'}};
  const content = {backend: structure.output_backend, layers: [saved]};
  const result = presets.reconcile(content, structure);
  assert.deepEqual(result.changes.dropped, []);
  assert.deepEqual(result.changes.filled, ['Layer brightness']);
  const settings = result.layers[0].settings;
  assert.equal(settings.brightness, 1);
  assert.deepEqual({...settings, brightness: undefined}, {...saved.settings, brightness: undefined});
  // A complete saved layer keeps its own brightness.
  const dim = {...structure.layers[0], settings: {...structure.layers[0].settings, brightness: 0.35}};
  const kept = presets.reconcile({...content, layers: [dim]}, structure);
  assert.deepEqual(kept.changes.filled, []);
  assert.equal(kept.layers[0].settings.brightness, 0.35);
});

test('a layer saved before this project fills its scale, floor, and brightness, and nothing else (fft-frequency-projection M9)', () => {
  const structure = catalog.structure;
  const added = ['frequency_scale', 'floor_points', 'brightness'];
  const old = Object.fromEntries(Object.entries(structure.layers[0].settings).filter(([name]) => !added.includes(name)));
  const saved = {...structure.layers[0], settings: {...old, gain: 2.5, theme: 'forest'}};
  const content = {backend: structure.output_backend, layers: [saved]};
  const result = presets.reconcile(content, structure);
  assert.deepEqual(result.changes.dropped, []);
  const labels = new Map(fft.descriptorFor(structure, 'current-bars').fields.map(field => [field.name, field.label]));
  assert.deepEqual([...result.changes.filled].sort(), added.map(name => labels.get(name)).sort());
  const settings = result.layers[0].settings;
  assert.equal(settings.frequency_scale, 'log');
  assert.deepEqual(settings.floor_points, [{position: 0, offset_db: 0}]);
  assert.equal(settings.brightness, 1);
  for (const name of Object.keys(saved.settings)) assert.deepEqual(settings[name], saved.settings[name], name);
});

test('Default is the catalog layer and output, with no analyzer settings (D-070, fft-analysis-window D-004)', () => {
  const preset = presets.defaultPreset(catalog);
  assert.equal(preset.preset_id, presets.DEFAULT_ID);
  assert.equal(preset.builtin, true);
  assert.equal('parameters' in preset, false);
  assert.equal(preset.description, 'The built-in layer and output.');
  assert.equal(preset.structure.output_backend, catalog.structure.output_backend);
  assert.deepEqual(preset.structure.layers, catalog.structure.layers);
  assert.notEqual(preset.structure.layers, catalog.structure.layers); // a copy
  assert.deepEqual(presets.storedContent(preset), {backend: catalog.structure.output_backend, layers: preset.structure.layers, colors: catalog.structure.colors});
});

test('preset bodies and content carry no analyzer settings (fft-analysis-window D-004, D-010)', () => {
  // A draft's source and window never reach a create or replace body.
  const body = presets.presetBody({name: 'x', description: '', source: 'line', window: 2048, backend: 'b', layers: []});
  assert.deepEqual(Object.keys(body).sort(), ['category', 'description', 'name', 'structure']);
  // A legacy preset's stored parameters are ignored, silently.
  const legacy = {name: 'Old', parameters: {audio_source: 'bluetooth'}, structure: {output_backend: 'fast-path', layers: [stored(full)]}};
  const content = presets.storedContent(legacy);
  assert.deepEqual(Object.keys(content).sort(), ['backend', 'layers']);
  const result = presets.reconcile(content, info);
  assert.equal(presets.hasChanges(result.changes), false);
  assert.equal(presets.reconcileNote('Old', result.changes, {saveTo: 'Old'}), '');
  // The "edited" comparison ignores the analyzer settings.
  const draft = {source: 'line', window: 4096, backend: 'fast-path', layers: [stored(full)]};
  assert.equal(presets.contentKey(draft, descriptorOf), presets.contentKey(content, descriptorOf));
});

test('content keys ignore point order, key order, names\' spaces, and page handles', () => {
  const draft = {
    backend: 'fast-path',
    layers: [{uid: 'u1', ...stored({...full, marks: [{weight: 1, position: 1}, {position: 0, weight: 2}]}, {layer_id: ' one '})}],
  };
  const body = presets.presetBody({name: ' Warm ', description: ' low\n', ...draft});
  assert.deepEqual([body.name, body.description, 'parameters' in body], ['Warm', 'low', false]);
  assert.equal(body.structure.layers[0].layer_id, 'one');
  assert.equal('uid' in body.structure.layers[0], false);
  // The child returns points sorted; the reply still matches the preset.
  const reply = JSON.parse(JSON.stringify(body));
  reply.structure.layers[0].settings.marks.reverse();
  const saved = presets.storedContent(body);
  assert.equal(presets.contentKey(draft, descriptorOf), presets.contentKey(saved, descriptorOf));
  assert.equal(presets.contentKey(presets.storedContent(reply), descriptorOf), presets.contentKey(saved, descriptorOf));
  const edited = {...draft, layers: [{...draft.layers[0], settings: {...draft.layers[0].settings, width: 4}}]};
  assert.notEqual(presets.contentKey(edited, descriptorOf), presets.contentKey(saved, descriptorOf));
  assert.notEqual(presets.contentKey({...draft, backend: 'slow-path'}, descriptorOf), presets.contentKey(saved, descriptorOf));
});

test('a copied layer keeps its name unless another layer has it', () => {
  assert.equal(presets.copyName('bars 1', ['bars 2']), 'bars 1');
  assert.equal(presets.copyName(' bars 1 ', ['bars 1']), 'bars 1 2');
  assert.equal(presets.copyName('bars 1', ['bars 1', 'bars 1 2']), 'bars 1 3');
  assert.equal(presets.copyName('', ['layer']), 'layer 2');
  const long = 'x'.repeat(64);
  const named = presets.copyName(long, [long]);
  assert.equal(named, `${'x'.repeat(62)} 2`);
  assert.equal(fft.nameError(named, [long]), null);
});

test('the selector, the save guard, and the failure messages', () => {
  const entry = {preset_id: 'a', name: 'Warm bass'};
  assert.equal(presets.optionLabel(entry, {loadedId: 'a', edited: true}), 'Warm bass · edited');
  assert.equal(presets.optionLabel(entry, {loadedId: 'a', edited: false}), 'Warm bass');
  assert.equal(presets.optionLabel(entry, {loadedId: 'b', edited: true}), 'Warm bass');

  assert.equal(presets.saveBlocked({}), null);
  assert.equal(presets.saveBlocked({draftValid: false}), 'Fix the marked fields before saving.');
  assert.equal(presets.saveBlocked({creating: true, count: 32, limit: 32}),
    '32 of 32 scenes and saved layers are saved. Delete one to save another.');
  assert.equal(presets.saveBlocked({creating: false, count: 32, limit: 32}), null);
  assert.equal(presets.saveBlocked({storeError: 'x'}), 'Saved scenes and layers are unavailable.');

  assert.match(presets.failureText({status: 404}, 'Warm bass', 'load'), /deleted on another device/);
  assert.equal(presets.failureText({status: 409, code: 'revision_conflict'}, 'Warm bass', 'save'),
    'Warm bass was changed on another device. Reload the page to see it; nothing was saved.');
  assert.equal(presets.failureText({status: 400, code: 'limit_exceeded'}, 'X', 'save'),
    'The Pi holds the most scenes and saved layers it can. Delete one to save another.');
  assert.equal(presets.failureText({status: 503, message: 'preset file can\'t be read'}, 'X', 'delete'),
    'Could not delete X: preset file can\'t be read');
});

// ---- Kinds and categories (fft-authoring-workflow D-028–D-035) -------------------

test('kind is read from the record, never guessed from its layers (D-028)', () => {
  const one = {preset_id: 'a', name: 'One layer', revision: 0};
  const layer = {preset_id: 'b', name: 'Layer', revision: 0, kind: 'layer'};
  const other = {preset_id: 'c', name: 'Other', revision: 0, kind: 'preset', category: 'Bass'};
  assert.equal(presets.isLayerPreset(one), false);
  assert.equal(presets.isLayerPreset(layer), true);
  assert.deepEqual(presets.fullPresets([one, layer, other]).map(entry => entry.preset_id), ['a', 'c']);
  assert.deepEqual(presets.layerPresets([one, layer, other]).map(entry => entry.preset_id), ['b']);
  assert.equal(presets.categoryOf(one), 'uncategorized');
  assert.equal(presets.categoryOf(other), 'Bass');
  assert.equal(presets.fullPresets(undefined).length, 0);
});

test('categories follow the store rule: pinned trim set, 1-40 code points, no control characters (D-030)', () => {
  assert.equal(presets.categoryText(' \t Bass \n\f\v\r'), 'Bass');
  assert.equal(presets.categoryText('\u00a0Bass\u00a0'), '\u00a0Bass\u00a0'); // not in the store's trim set
  assert.equal(presets.categoryText(7), '');
  assert.equal(presets.categoryError(''), null); // empty saves as Uncategorized
  assert.equal(presets.categoryError('   '), null);
  assert.equal(presets.categoryError('x'.repeat(40)), null);
  assert.equal(presets.categoryError(` ${'x'.repeat(40)} `), null);
  assert.match(presets.categoryError('x'.repeat(41)), /at most 40/);
  assert.equal(presets.categoryError('😀'.repeat(40)), null); // code points, not UTF-16 units
  assert.match(presets.categoryError('😀'.repeat(41)), /at most 40/);
  assert.match(presets.categoryError('a\u0007b'), /control/);
  assert.match(presets.categoryError('a\nb'), /control/);
  assert.match(presets.categoryError('a\u0085b'), /control/);
  assert.match(presets.categoryError('x'.repeat(11), {max: 10}), /at most 10/);
  assert.equal(presets.bodyCategory('  '), 'uncategorized');
  assert.equal(presets.bodyCategory(' Bass '), 'Bass');
  assert.equal(presets.bodyCategory(undefined), 'uncategorized');
  // A form starts empty only for the stored default, and keeps any other spelling.
  assert.equal(presets.categoryInput({}), '');
  assert.equal(presets.categoryInput({category: 'uncategorized'}), '');
  assert.equal(presets.categoryInput({category: 'Uncategorized'}), 'Uncategorized');
  assert.equal(presets.categoryInput({category: 'Bass'}), 'Bass');
});

test('preset groups ignore case, keep the first spelling, sort by key, and put Uncategorized last (D-032)', () => {
  const entries = [
    {preset_id: '1', name: 'A', category: 'warm'},
    {preset_id: '2', name: 'B'},
    {preset_id: '3', name: 'C', category: 'Bass'},
    {preset_id: '4', name: 'D', category: 'WARM'},
    {preset_id: '5', name: 'E', category: 'Uncategorized'},
    {preset_id: '6', name: 'F', category: 'ambient'},
  ];
  const groups = presets.groupPresets(entries);
  assert.deepEqual(groups.map(group => [group.key, group.label, group.presets.map(entry => entry.preset_id)]), [
    ['ambient', 'ambient', ['6']],
    ['bass', 'Bass', ['3']],
    ['warm', 'warm', ['1', '4']],
    ['uncategorized', 'Uncategorized', ['2', '5']],
  ]);
  assert.deepEqual(presets.groupPresets([]), []);
  assert.equal(presets.categoryLabel('uncategorized'), 'Uncategorized');
  assert.equal(presets.categoryLabel(' Bass '), 'Bass');
  // Suggestions come from both kinds and leave out Uncategorized (D-035).
  assert.deepEqual(presets.categorySuggestions([...entries, {preset_id: '7', name: 'G', kind: 'layer', category: 'Drums'}]),
    ['ambient', 'Bass', 'Drums', 'warm']);
});

test('preset category memory keys full and layer groups apart (D-032)', () => {
  assert.equal(presets.categoryMemoryKey('preset', 'bass'), 'preset:bass');
  assert.equal(presets.categoryMemoryKey('layer', 'bass'), 'layer:bass');
  assert.equal(presets.categoryMemoryKey(undefined, 'bass'), 'preset:bass');
  assert.equal(presets.CATEGORY_MEMORY_KEY, 'rgbmatrix.music-fft.preset-categories.v1');
  assert.ok(presets.categoryMemoryKey('preset', 'x'.repeat(80)).length <= presets.CATEGORY_MEMORY_KEY_MAX);
});

test('bodies always send the category and only a saved-layer create sends kind (D-029, D-035)', () => {
  const draft = {backend: 'fast-path', layers: [stored(full)]};
  const fullBody = presets.presetBody({name: 'Warm', description: '', ...draft});
  assert.equal(fullBody.category, 'uncategorized');
  assert.equal('kind' in fullBody, false);
  const named = presets.presetBody({name: 'Warm', description: '', category: ' Bass ', ...draft});
  assert.equal(named.category, 'Bass');
  assert.equal('kind' in presets.presetBody({name: 'Warm', description: '', kind: 'preset', ...draft}), false);
  const layerBody = presets.presetBody({name: 'Kick', description: '', kind: 'layer', ...draft});
  assert.equal(layerBody.kind, 'layer');
  assert.equal(layerBody.structure.layers.length, 1);
});

// ---- Updating a saved layer (quick-items M2) ---------------------------------------

const saved = (preset_id, name, extra = {}) => ({preset_id, name, kind: 'layer', category: 'uncategorized', revision: 1, ...extra});

test('update targets: the source first and once, the rest by category, never a scene (quick-items D-004)', () => {
  const entries = [saved('a', 'Warm bass', {category: 'Bass'}), saved('b', 'Kick', {category: 'Bass'}), saved('c', 'Air'),
    {preset_id: 's', name: 'Scene', kind: 'preset', category: 'Bass', revision: 1}];
  const ids = groups => groups.map(group => [group.label, group.presets.map(entry => entry.preset_id)]);
  const own = presets.updateTargets(entries, 'a');
  assert.equal(own.source.preset_id, 'a');
  assert.deepEqual(ids(own.groups), [['Bass', ['b']], ['Uncategorized', ['c']]]);
  // No source, a deleted source, or a scene's ID: every saved layer, no source.
  for (const id of [undefined, 'gone', 's']) {
    const none = presets.updateTargets(entries, id);
    assert.equal(none.source, null);
    assert.deepEqual(ids(none.groups), [['Bass', ['a', 'b']], ['Uncategorized', ['c']]]);
  }
  assert.equal(presets.updateLabel(entries[0], {source: true}), 'Update "Warm bass" (this layer came from it)');
  assert.equal(presets.updateLabel(entries[1]), 'Update "Kick"');
});

test('an update expects the source\'s own revision, or the one listed for another target (quick-items D-006)', () => {
  const entry = saved('a', 'Warm bass', {revision: 4});
  assert.equal(presets.pinnedRevision({presetId: 'a', revision: 2}, entry), 2);
  assert.equal(presets.pinnedRevision({presetId: 'b', revision: 2}, entry), 4);
  assert.equal(presets.pinnedRevision(undefined, entry), 4);
});

test('sources follow only this page\'s own send (quick-items D-005)', () => {
  const sources = new Map([['u1', {presetId: 'a', revision: 1}]]);
  const sent = [{uid: 'u1', layer_id: ' bars ', layer_type: 't'}, {uid: 'u2', layer_id: 'air', layer_type: 't'}];
  const reply = [{uid: 'u3', layer_id: 'bars', layer_type: 't'}, {uid: 'u4', layer_id: 'air', layer_type: 't'}];
  assert.deepEqual([...presets.carriedSources(sources, sent, reply)], [['u3', {presetId: 'a', revision: 1}]]);
  assert.equal(presets.carriedSources(sources, null, reply).size, 0);
  assert.equal(presets.carriedSources(sources, sent, reply.slice(0, 1)).size, 0);
  assert.equal(presets.carriedSources(sources, sent, [...reply].reverse()).size, 0);
  assert.equal(presets.carriedSources(sources, sent, [{...reply[0], layer_type: 'x'}, reply[1]]).size, 0);
});

test('an update body keeps the record\'s names, description, and category (quick-items D-007)', () => {
  const current = {...saved('a', 'Warm bass', {category: 'Bass', description: 'low', revision: 3}),
    structure: {output_backend: 'slow-path', layers: [stored({...full, width: 1}, {layer_id: 'bars'})]}};
  const layer = {uid: 'u1', ...stored(full, {layer_id: 'bars 2', visible: false})};
  const body = presets.updateBody(current, layer, 'fast-path');
  assert.deepEqual(body, {name: 'Warm bass', description: 'low', category: 'Bass', structure: {
    output_backend: 'fast-path', layers: [stored(full, {layer_id: 'bars', visible: false})]}});
  assert.equal('kind' in body, false);
  assert.equal(presets.updateBody({...current, kind: 'preset'}, layer, 'fast-path'), null);
  assert.equal(presets.updateBody({...current, structure: {layers: []}}, layer, 'fast-path'), null);
  assert.equal(presets.updateBody(null, layer, 'fast-path'), null);
});

test('an update is refused only while the output fixes the layer\'s settings (quick-items D-008)', () => {
  assert.equal(presets.updateBlocked(descriptor, 'fast-path'), null);
  assert.equal(presets.updateBlocked(undefined, 'fast-path'), null);
  assert.match(presets.updateBlocked(descriptor, 'slow-path'), /^slow-path fixes Glow, so an update would replace/);
});

test('a refused update says nothing was saved and never to reload (quick-items D-006)', () => {
  const text = presets.failureText({status: 409, code: 'revision_conflict'}, 'Warm bass', 'update');
  assert.match(text, /^Warm bass was changed .* nothing was saved\. .*Choose it again/);
  assert.doesNotMatch(text, /reload/i);
  assert.equal(presets.failureText({status: 503, message: 'no.'}, 'Warm bass', 'update'), 'Could not update Warm bass: no.');
});

test('a reconciled layer moves to an analyzer its type accepts (music-automata D-016)', () => {
  const structure = catalog.structure;
  const bars = {...structure.layers[0], analyzer_id: 'music-signals'};
  const result = presets.reconcileLayer(bars, structure, structure.output_backend);
  assert.equal(result.layer.analyzer_id, 'main-audio');
  assert.equal(result.analyzer, 'main-audio');
  const kept = presets.reconcileLayer(structure.layers[0], structure, structure.output_backend);
  assert.equal(kept.analyzer, null);
});

test('a saved layer of the old Music automata becomes a new one with the defaults (ADR-0025)', () => {
  const structure = catalog.structure;
  const old = {layer_id: 'swarm', layer_type: 'music-automata', analyzer_id: 'music-signals', visible: false,
    settings: {bass_color: 'orange', bass_speed_min: 8}};
  const {layer, dropped} = presets.reconcileLayer(old, structure, structure.output_backend);
  assert.deepEqual([layer.layer_id, layer.analyzer_id, layer.visible], ['swarm', 'main-audio', false]);
  assert.deepEqual(layer.settings, fft.defaultSettings(fft.descriptorFor(structure, 'music-automata')));
  assert.deepEqual(dropped, ['bass_color', 'bass_speed_min']);
});

test('a rotation keeps its order and leaves out a theme that is gone', () => {
  const real = catalog.structure;
  const layer = {...real.layers[0], settings: {...real.layers[0].settings, rotation_themes: ['warm', 'my_gone', 'ocean']}};
  const result = presets.reconcile({backend: real.output_backend, layers: [layer]}, real);
  assert.deepEqual(result.layers[0].settings.rotation_themes, ['warm', 'ocean']);
  assert.match(presets.reconcileNote('Scene', result.changes), /my_gone isn't available, so its rotation leaves it out\./);
  assert.notEqual(presets.contentKey({layers: [layer]}, () => ({fields: []})),
    presets.contentKey({layers: [result.layers[0]]}, () => ({fields: []})));
});
