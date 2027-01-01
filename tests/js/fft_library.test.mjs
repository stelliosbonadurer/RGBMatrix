// Library rules (fft-authoring-workflow M7 part b), run by tests/test_web_pages.py.
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';

import * as fft from '../../matrix_controller/static/js/programs/fft.js';
import * as library from '../../matrix_controller/static/js/programs/fft_library.js';
import * as presets from '../../matrix_controller/static/js/programs/fft_presets.js';
import {CHANNEL_NAME, savedKind} from '../../matrix_controller/static/js/fft_saved_assets.js';

const catalog = JSON.parse(readFileSync(new URL('../../matrix_controller/static/fft_catalog.json', import.meta.url)));
const structure = catalog.structure;
const defaultLayer = structure.layers[0];
const copy = value => JSON.parse(JSON.stringify(value));

const layerWith = (layerId, settings = {}) => ({...copy(defaultLayer), layer_id: layerId, settings: {...copy(defaultLayer.settings), ...settings}});
const record = (id, name, {kind, category, layers = [layerWith('bars')], revision = 1} = {}) => {
  const entry = {preset_id: id, name, description: '', revision, structure: {output_backend: 'direct', layers}};
  if (kind) entry.kind = kind;
  if (category) entry.category = category;
  return entry;
};
const customTheme = (name, category) => {
  const theme = {name, description: 'Mine', axis: 'column', stops: [{position: 0, color: [1, 2, 3]}, {position: 1, color: [250, 0, 9]}], overflow: []};
  if (category !== undefined) theme.category = category;
  return theme;
};
const snapshot = themes => ({revision: 4, source: 'stored', document: {themes}, error: null});

test('memory keys are per section and bounded', () => {
  assert.equal(library.memoryKey('preset', 'party'), 'preset:party');
  assert.equal(library.memoryKey('layer', 'party'), 'layer:party');
  assert.equal(library.memoryKey('theme', 'custom'), 'theme:custom');
  assert.equal(library.memoryKey('bogus', 'x'), 'preset:x');
  assert.equal(library.MEMORY_KEY, 'rgbmatrix.music-fft.library-categories.v1');
  assert.notEqual(library.MEMORY_KEY, presets.CATEGORY_MEMORY_KEY);
  assert.ok(library.MEMORY_KEY_MAX >= 'preset:'.length + 80);
});

test('the view splits sections, keeps each section error apart, and adds the built-ins', () => {
  const reply = {
    presets: {presets: [record('a', 'Party', {category: 'Shows'}), record('b', 'Glow', {kind: 'layer'})], limits: {max_presets: 32}},
    themes: snapshot([customTheme('my_sun'), customTheme('my_sea', 'Water')]),
  };
  const view = library.libraryView(reply, catalog);
  assert.equal(view.defaultEntry.builtin, true);
  assert.equal(view.presets.error, null);
  assert.equal(view.presets.entries.length, 2);
  assert.equal(view.themes.revision, 4);
  const names = view.themes.items.map(item => item.name);
  for (const name of ['ocean', 'vice_city', 'my_sun', 'my_sea']) assert.ok(names.includes(name), name);
  assert.equal(new Set(names).size, names.length);
  const ocean = view.themes.items.find(item => item.name === 'ocean');
  assert.equal(ocean.builtin, true);
  const sun = view.themes.items.find(item => item.name === 'my_sun');
  assert.deepEqual([sun.builtin, sun.category, sun.axis, sun.stops.length], [false, 'custom', 'column', 2]);
  // Mood Colors, Default, Default Vice, Album Cover, and Notes lead, then Custom, then the rest.
  assert.deepEqual(view.themes.groups.map(group => group.label).slice(0, 6), ['Mood Colors', 'Default', 'Default Vice', 'Album Cover', 'Notes', 'Custom']);
  assert.ok(library.themeGroups(view).every(group => group.key.startsWith('theme:')));
  assert.match(library.statusLine(view), /^2 of 32 saved \(1 scene, 1 layer\) · 2 custom themes$/);

  const broken = library.libraryView({
    presets: {error: 'the preset store is unusable', code: 'preset_store_unavailable'},
    themes: {revision: null, document: {themes: []}, error: 'custom themes file is unusable'},
  }, catalog);
  assert.equal(broken.presets.error, 'the preset store is unusable');
  assert.deepEqual(broken.presets.entries, []);
  assert.equal(broken.themes.error, 'custom themes file is unusable');
  assert.ok(broken.themes.items.length > 0 && broken.themes.items.every(item => item.builtin));
  assert.match(library.statusLine(broken), /Saved scenes and layers unavailable · custom themes unavailable/);

  const noCatalog = library.libraryView(reply, null);
  assert.equal(noCatalog.defaultEntry, null);
  assert.ok(noCatalog.themes.items.every(item => !item.builtin));
  assert.ok(library.libraryView({}, catalog).presets.error);
});

test('built-ins drawn by code have a badge but no color list', () => {
  const view = library.libraryView({presets: {presets: []}, themes: snapshot([])}, catalog);
  const dynamic = view.themes.items.find(item => item.name === 'dynamic');
  assert.equal(dynamic.stops, null);
  assert.ok(dynamic.badge.length > 0);
  const copyable = view.themes.items.filter(item => item.builtin && item.stops);
  assert.ok(copyable.length > 0);
  for (const item of copyable) assert.ok(item.axis === 'height' || item.axis === 'column', item.name);
});

test('the delete warning names a fallback only when all layer types share it', () => {
  // music-automata has themes for its factions but no Theme, so it doesn't count.
  assert.ok(fft.layerTypes(structure).some(type => type.layer_type === 'music-automata'));
  const mixed = copy(structure);
  assert.equal(library.sharedFallbackTheme(mixed), null); // Notes begin with a theme of their own
  mixed.capabilities.layer_types = mixed.capabilities.layer_types.filter(type => type.layer_type !== 'notes');
  assert.equal(library.sharedFallbackTheme(mixed), 'ocean');
  const other = copy(mixed.capabilities.layer_types[0]);
  other.layer_type = 'future-layer';
  other.settings.fields.find(field => field.name === 'theme').default = 'vice_city';
  mixed.capabilities.layer_types.push(other);
  assert.equal(library.sharedFallbackTheme(mixed), null);
  delete mixed.capabilities.layer_types.at(-1).settings.fields.find(field => field.name === 'theme').default;
  assert.equal(library.sharedFallbackTheme(mixed), null);
  assert.equal(library.sharedFallbackTheme(null), null);
});

test('preset groups split the kinds and key them apart', () => {
  const entries = [record('a', 'A', {category: 'Shows'}), record('b', 'B', {kind: 'layer', category: 'shows'}), record('c', 'C')];
  const full = library.presetGroups(entries, 'preset');
  assert.deepEqual(full.map(group => [group.key, group.label, group.presets.map(entry => entry.name)]),
    [['preset:shows', 'Shows', ['A']], ['preset:uncategorized', 'Uncategorized', ['C']]]);
  const layers = library.presetGroups(entries, presets.LAYER_KIND);
  assert.deepEqual(layers.map(group => [group.key, group.presets.map(entry => entry.name)]), [['layer:shows', ['B']]]);
});

test('cards describe kind, category, output, and layers top first', () => {
  const entry = record('a', 'Party', {category: 'Shows', layers: [layerWith('bottom'), layerWith('top')]});
  assert.equal(library.presetLine(entry), 'Shows · direct output · 2 layers');
  assert.deepEqual(library.presetFacts(entry), [['Kind', 'Scene'], ['Category', 'Shows'], ['Output', 'direct'], ['Layers', '2']]);
  assert.deepEqual(library.layerRows(entry).map(library.layerName), ['top', 'bottom']);
  const layer = record('b', 'Glow', {kind: 'layer'});
  assert.equal(library.presetLine(layer), 'Uncategorized · direct output · 1 layer');
  assert.equal(library.kindLabel(layer), 'Layer');
  const builtin = presets.defaultPreset(catalog);
  assert.equal(library.kindLabel(builtin), 'Built-in scene');
  assert.equal(library.presetFacts(builtin)[1][0], 'Output');
  assert.match(library.presetLine(builtin), /^Built-in · /);
});

test('layer details follow the editor sections and show only applicable fields', () => {
  const detail = library.layerDetail(defaultLayer, structure);
  assert.equal(detail.known, true);
  assert.deepEqual(detail.sections.map(section => section.label), ['Analysis', 'Range & weighting', 'Level', 'Appearance', 'Particles']);
  const rows = detail.sections.flatMap(section => section.rows);
  assert.ok(rows.every(row => !row.changed && !row.missing));
  const names = rows.map(row => row.name);
  assert.ok(!names.includes('peak_hold_seconds'), 'peak fields apply only with peaks on');
  assert.ok(!names.includes('particle_kick'), 'particle fields apply only with particles on');
  assert.ok(!names.includes('dynamic_cycle_speed'), 'dynamic fields apply only to dynamic themes');
  assert.deepEqual(detail.unknown, []);

  const changed = library.layerDetail(layerWith('x', {brightness: 0.55, peak_enabled: true, theme: 'dynamic'}), structure);
  const byName = Object.fromEntries(changed.sections.flatMap(section => section.rows).map(row => [row.name, row]));
  assert.equal(byName.brightness.text, '55');
  assert.match(byName.brightness.label, /\(%\)$/);
  assert.equal(byName.brightness.changed, true);
  assert.equal(byName.peak_enabled.text, 'On');
  assert.ok(byName.peak_hold_seconds && !byName.peak_hold_seconds.changed);
  assert.ok(byName.dynamic_cycle_speed);
  assert.equal(byName.gradient.text, 'Off');
});

test('point lists show one sorted line per point and ignore order when comparing', () => {
  const field = structure.capabilities.layer_types[0].settings.fields.find(item => item.name === 'weight_points');
  const shuffled = [...field.default].reverse();
  assert.equal(library.sameSetting(field, shuffled, field.default), true);
  const text = library.settingText(field, shuffled);
  assert.equal(text.length, field.default.length);
  assert.equal(text[0], `0 → ${field.default[0].weight}`);
  const detail = library.layerDetail(layerWith('x', {weight_points: shuffled}), structure);
  const row = detail.sections.flatMap(section => section.rows).find(item => item.name === 'weight_points');
  assert.equal(row.changed, false);
  assert.ok(Array.isArray(row.text));
});

test('unknown settings, unknown types, and missing settings are shown, not dropped', () => {
  const layer = layerWith('x', {sparkle: 3});
  delete layer.settings.gain;
  const detail = library.layerDetail(layer, structure);
  assert.deepEqual(detail.unknown, [{name: 'sparkle', text: '3'}]);
  assert.match(library.unknownLayerText(detail, layer.layer_type), /drops these settings/);
  const gain = detail.sections.flatMap(section => section.rows).find(row => row.name === 'gain');
  assert.equal(gain.missing, true);
  assert.equal(gain.changed, false);

  const alien = library.layerDetail({layer_id: 'a', layer_type: 'fireworks', settings: {burst: 'big', count: 2}}, structure);
  assert.equal(alien.known, false);
  assert.deepEqual(alien.unknown, [{name: 'burst', text: 'big'}, {name: 'count', text: '2'}]);
  const emptyAlien = library.layerDetail({layer_id: 'b', layer_type: 'fireworks', settings: {}}, structure);
  assert.equal(emptyAlien.known, false);
  assert.deepEqual(emptyAlien.unknown, []);
  assert.match(library.unknownLayerText(emptyAlien, 'fireworks'), /layer type fireworks/);
  assert.equal(library.unknownLayerText(library.layerDetail(defaultLayer, structure), defaultLayer.layer_type), null);
  assert.equal(library.layerDetail(defaultLayer, null).known, false);
});

test('theme references name every saved preset layer that uses the theme', () => {
  const entries = [
    record('a', 'Party', {layers: [layerWith('low', {theme: 'my_sun'}), layerWith('high', {theme: 'ocean'}), layerWith('top', {theme: 'my_sun'})]}),
    record('b', 'Glow', {kind: 'layer', layers: [layerWith('glow', {theme: 'my_sun'})]}),
    record('c', 'Plain'),
  ];
  const references = library.themeReferences(entries, 'my_sun');
  assert.deepEqual(references, [
    {preset_id: 'a', name: 'Party', kind: 'preset', layers: ['top', 'low']},
    {preset_id: 'b', name: 'Glow', kind: 'layer', layers: ['glow']},
  ]);
  const text = library.deleteThemeText('my_sun', references, {fallback: 'the default theme (ocean)'});
  assert.match(text, /^Delete theme my_sun\?/);
  assert.match(text, /2 saved scenes and layers use it\. They are kept, and their layers switch to the default theme \(ocean\), or leave it out of their rotation, when loaded:/);
  assert.match(text, /• Party \(scene\): top, low/);
  assert.match(text, /• Glow \(saved layer\): glow/);
  assert.match(text, /A running Evolvi Music keeps it until it next launches\./);
  assert.match(library.deleteThemeText('my_sun', references.slice(1)), /\n1 saved scene or layer uses it\. It is kept, and its layers switch /);
  assert.deepEqual(library.themeReferences([record('d', 'Turns', {layers: [layerWith('mid', {theme: 'ocean', rotation_themes: ['warm', 'my_sun']})]})], 'my_sun').map(item => item.layers), [['mid']]);
  assert.match(library.deleteThemeText('my_sun', []), /No saved scene or layer uses it\./);
  assert.match(library.deleteThemeText('my_sun', [], {presetsUsable: false}), /can't be listed/);
  assert.equal(library.deletePresetText(entries[1]), "Delete saved layer Glow? This can't be undone.");
  assert.equal(library.deletePresetText(entries[0]), "Delete scene Party? This can't be undone.");
});

test('Library rules use a renamed theme\'s name, its ID where names may repeat, and its last name once deleted (quick-items D-016, D-018)', () => {
  const named = (id, name) => ({...customTheme(id), display_name: name});
  const view = library.libraryView({
    presets: {presets: [], limits: {}},
    themes: snapshot([named('my_a', 'Dusk'), named('my_b', 'Dusk'), customTheme('my_sun')]),
  }, catalog);
  const item = id => view.themes.items.find(theme => theme.name === id);
  assert.equal(item('my_a').display_name, 'Dusk');
  assert.equal(library.themeLine(item('my_a')), 'Custom · Custom · my_a');
  assert.equal(library.themeLine(item('my_b')), 'Custom · Custom · my_b');
  assert.equal(library.themeLine(item('my_sun')), 'Custom · Custom');
  assert.equal(library.themeLine(item('ocean')), 'Built-in · Default');
  const labels = new Map();
  library.keepThemeLabels(labels, view);
  const labelOf = id => library.themeLabel(labels, id);
  assert.deepEqual(['my_b', 'ocean', 'my_gone'].map(labelOf), ['Dusk', 'ocean', 'my_gone']);
  const rows = library.layerDetail(layerWith('bars', {theme: 'my_a'}), structure, labelOf).sections.flatMap(section => section.rows);
  const row = rows.find(entry => entry.name === 'theme');
  assert.deepEqual([row.text, row.changed], ['Dusk', true]);
  const emptied = library.libraryView({presets: {presets: [], limits: {}}, themes: snapshot([])}, catalog);
  library.keepThemeLabels(labels, emptied);
  assert.equal(labelOf('my_a'), 'Dusk');
  assert.equal(library.themeLabel(new Map(), 'my_a'), 'my_a');
  // A category change sends the display name back as read.
  assert.equal(library.withThemeCategory(view.themes.document, 'my_a', 'Night').themes[0].display_name, 'Dusk');
});

test('theme document edits change one theme and send the rest back as read', () => {
  const odd = {name: 'my_odd', stops: [], extra: 'kept as read'};
  const document = {themes: [customTheme('my_sun'), odd, customTheme('my_sea', 'Water')]};
  const before = copy(document);
  const removed = library.withoutTheme(document, 'my_sun');
  assert.deepEqual(removed, {themes: [odd, customTheme('my_sea', 'Water')]});
  const moved = library.withThemeCategory(document, 'my_sea', 'Ocean things');
  assert.equal(moved.themes[2].category, 'Ocean things');
  assert.deepEqual(moved.themes.slice(0, 2), before.themes.slice(0, 2));
  assert.deepEqual(document, before, 'the read document is not changed');
  assert.deepEqual(library.withoutTheme(null, 'x'), {themes: []});
});

test('theme categories follow the parser: trimmed, 40 code points, empty is custom', () => {
  assert.equal(library.themeCategoryError(''), null);
  assert.equal(library.themeCategoryError(' Water '), null);
  assert.equal(library.themeCategoryError('é'.repeat(40)), null);
  assert.match(library.themeCategoryError('x'.repeat(41)), /at most 40/);
  assert.equal(library.themeBodyCategory('  Water\t'), 'Water');
  assert.equal(library.themeBodyCategory(' '), 'custom');
  assert.equal(library.themeCategoryInput({category: 'custom'}), '');
  assert.equal(library.themeCategoryInput({category: 'Water'}), 'Water');
});

test('failures say what happened and never claim success', () => {
  assert.match(library.failureText({status: 404}, 'Party', 'delete'), /no longer on the Pi\. The library is refreshed\./);
  assert.match(library.failureText({status: 409, code: 'revision_conflict'}, 'Party', 'category'),
    /changed somewhere else first, so nothing was changed\. The library is refreshed; try again\./);
  assert.match(library.failureText({status: 409}, 'my_sun', 'delete'), /nothing was deleted/);
  assert.match(library.failureText({status: 409}, 'my_sun', 'delete', {conflictSubject: 'The custom themes file'}),
    /^The custom themes file changed somewhere else first/);
  assert.equal(library.failureText({status: 400, message: 'category is too long'}, 'Party', 'category'),
    'Could not change the category of Party: category is too long');
});

test('stops and theme lines read plainly', () => {
  assert.equal(library.stopText({position: 0.33, color: [155, 60, 15]}), '0.33 · 155, 60, 15');
  assert.equal(library.themeLine({builtin: false, category: 'custom'}), 'Custom · Custom');
  assert.equal(library.themeLine({builtin: true, category: 'default_vice'}), 'Built-in · Default Vice');
  assert.equal(library.axisLabel('height'), 'By height (bottom to top)');
});

test('saved-asset messages carry only a known kind', () => {
  assert.equal(CHANNEL_NAME, 'rgbmatrix.music-fft.saved-assets');
  assert.equal(savedKind({kind: 'presets'}), 'presets');
  assert.equal(savedKind({kind: 'themes'}), 'themes');
  for (const data of [null, 'presets', {kind: 'other'}, {}, []]) assert.equal(savedKind(data), null);
});
