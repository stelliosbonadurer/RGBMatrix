// Evolvi Music page rules (web-control-refactor M5 slice 1), run by tests/test_web_pages.py.
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';

import {parseValue} from '../../matrix_controller/static/js/model.js';
import * as fft from '../../matrix_controller/static/js/programs/fft.js';
import {convertPoints} from '../../matrix_controller/static/js/programs/fft_layout.js';

const catalog = JSON.parse(readFileSync(new URL('../../matrix_controller/static/fft_catalog.json', import.meta.url)));

// A made-up layer type: no field name below is one the FFT uses (criterion 8).
const madeUp = {
  groups: [{id: 'shape', label: 'Shape'}, {id: 'color', label: 'Color'}],
  fields: [
    {name: 'tint', label: 'Tint', group: 'color', type: 'choice', choices: ['red', 'blue', 'cycle'], default: 'red'},
    {name: 'cycle_rate', label: 'Cycle rate', group: 'color', type: 'number', min: 0, max: 4, default: 1,
      shown_when: {field: 'tint', values: ['cycle']}},
    {name: 'width', label: 'Width', group: 'shape', type: 'integer', min: 1, max: 8, default: 2},
    {name: 'glow', label: 'Glow', group: 'shape', type: 'boolean', default: true},
    {name: 'loose', label: 'Loose', type: 'boolean', default: false},
  ],
  backend_constraints: {'slow-path': {glow: false, tint: 'blue'}},
};

let uid = 0;
const nextUid = () => `u${++uid}`;
const layer = (name, settings = {}, extra = {}) => ({
  uid: nextUid(), layer_id: name, layer_type: 'made-up', analyzer_id: 'a', visible: true,
  settings: {...fft.defaultSettings(madeUp), ...settings}, ...extra,
});

test('the catalog has the shape the page reads', () => {
  const structure = catalog.structure;
  assert.equal(fft.maxLayers(structure), 16);
  assert.deepEqual(structure.capabilities.output_backends, ['direct', 'pillow-bulk']);
  assert.deepEqual(fft.outputBackends(structure), ['direct'], 'the page does not offer pillow-bulk');
  const facts = fft.analyzerFacts(structure, catalog.assumed_until_launch);
  assert.deepEqual([facts.sampleRate, facts.fftSize, facts.blockSize], [44100, 8192, 512]);
  assert.ok(facts.assumed.has('sample_rate'));
  assert.deepEqual(fft.layerTypes(structure).map(item => item.layer_type), ['current-bars', 'notes', 'music-automata', 'clock', 'album-art']);
  assert.deepEqual(['current-bars', 'clock', 'unheard-of'].map(type => fft.typeLabel(structure, type)),
    ['Frequency Bars', 'Clock', 'unheard-of']);
  const descriptor = fft.descriptorFor(structure, 'current-bars');
  const groups = fft.settingGroups(descriptor);
  assert.deepEqual(groups.map(group => group.label), ['Analysis', 'Range & weighting', 'Level', 'Look', 'Peaks', 'Motion', 'Dynamic theme', 'Particles']);
  assert.deepEqual(groups[0].fields.map(field => field.label), ['Listen to', 'Split strength', 'Analysis', 'Window (samples)', 'Detail against speed']);
  assert.deepEqual(groups[1].fields.map(field => field.label), ['Min Hz', 'Max Hz', 'Spacing', 'Floor', 'Base floor (dBFS)', 'Floor points', 'Bar aggregation', 'Weighting points']);
  assert.deepEqual(groups[2].fields.map(field => field.label), ['Auto level', 'Headroom', 'Attack (s)', 'Release (s)', 'Max auto boost (dB)', 'Gain', 'Response curve']);
  assert.deepEqual(groups[3].fields.map(field => field.label).slice(-2), ['Rolling average (columns)', 'Average strength']);
  // The default layer is every descriptor default.
  assert.deepEqual(structure.layers[0].settings, fft.defaultSettings(descriptor));
});

test('the list shows the top layer first (D-054)', () => {
  const layers = ['bottom', 'middle', 'top'];
  assert.deepEqual(fft.displayRows(layers), ['top', 'middle', 'bottom']);
  assert.equal(fft.indexOfRow(3, 0), 2);
  assert.equal(fft.indexOfRow(3, 2), 0);
  assert.deepEqual(layers, ['bottom', 'middle', 'top']); // not mutated
});

test('moves are one place, and the ends stay put', () => {
  const layers = ['a', 'b', 'c'];
  assert.deepEqual(fft.moveLayer(layers, 0, 1), ['b', 'a', 'c']); // ▲ on the bottom row
  assert.deepEqual(fft.moveLayer(layers, 2, -1), ['a', 'c', 'b']); // ▼ on the top row
  assert.deepEqual(fft.moveLayer(layers, 2, 1), ['a', 'b', 'c']);
  assert.deepEqual(fft.moveLayer(layers, 0, -1), ['a', 'b', 'c']);
  assert.deepEqual(layers, ['a', 'b', 'c']);
});

test('names follow the server rules (D-057)', () => {
  assert.equal(fft.nameError('bass', ['treble']), null);
  assert.equal(fft.nameError('  bass  ', []), null); // sent trimmed
  assert.match(fft.nameError('', []), /name/);
  assert.match(fft.nameError('   ', []), /name/);
  assert.equal(fft.nameError('x'.repeat(64), []), null);
  assert.match(fft.nameError('x'.repeat(65), []), /64/);
  assert.equal(fft.nameError('🎵'.repeat(64), []), null); // characters, not UTF-16 units
  assert.match(fft.nameError('a\u0007b', []), /control/);
  assert.match(fft.nameError('a\u007fb', []), /control/);
  assert.match(fft.nameError('bass', ['bass ']), /Another/);
  assert.equal(fft.nameError('Bass', ['bass']), null); // the server compares exactly
});

test('new layers get a free name from their type', () => {
  assert.equal(fft.typeWord('current-bars'), 'bars');
  assert.equal(fft.freeName('current-bars', ['current-bars']), 'bars 2');
  assert.equal(fft.freeName('current-bars', ['current-bars', 'bars 2']), 'bars 3');
  assert.equal(fft.freeName('current-bars', ['bars 2', 'bars 3']), 'bars 4');
  assert.equal(fft.freeName('current-bars', []), 'bars 1');
});

test('new layers use the requested level and motion defaults', () => {
  const descriptor = fft.descriptorFor(catalog.structure, 'current-bars');
  const settings = fft.defaultSettings(descriptor);
  assert.deepEqual({
    gain: settings.gain,
    response: settings.response_curve,
    headroom: settings.auto_level_headroom,
    attack: settings.auto_level_attack_seconds,
    release: settings.auto_level_release_seconds,
    rise: settings.smoothing_rise_seconds,
    fall: settings.smoothing_fall_seconds,
  }, {gain: 1.5, response: 1, headroom: 2, attack: 20, release: 10, rise: 0.2, fall: 0.2});
});

test('the sent document is in draw order with trimmed names and no page handles', () => {
  const layers = [layer(' low '), layer('high', {}, {visible: false})];
  const document = fft.structureDocument('direct', layers);
  assert.deepEqual(document.layers.map(item => item.layer_id), ['low', 'high']);
  assert.equal(document.output_backend, 'direct');
  assert.equal(document.layers[1].visible, false);
  assert.ok(document.layers.every(item => !('uid' in item)));
  document.layers[0].settings.width = 9;
  assert.equal(layers[0].settings.width, 2); // a copy
});

test('settings come only from the descriptor, under its groups (D-053)', () => {
  const groups = fft.settingGroups(madeUp);
  assert.deepEqual(groups.map(group => [group.label, group.fields.map(field => field.name)]),
    [['Shape', ['width', 'glow']], ['Color', ['tint', 'cycle_rate']], ['Other', ['loose']]]);
  const width = fft.settingParameter(madeUp.fields[2]);
  assert.deepEqual([width.type, width.minimum, width.maximum, width.label], ['int', 1, 8, 'Width']);
  assert.equal(parseValue(width, '9').error, 'Width must be at most 8.');
  assert.equal(fft.settingParameter(madeUp.fields[0]).type, 'enum');
  assert.equal(fft.settingParameter(madeUp.fields[3]).type, 'bool');
  assert.equal(fft.settingParameter(madeUp.fields[1]).type, 'float');
  const cycle = madeUp.fields[1];
  assert.equal(fft.isShown(cycle, {tint: 'red'}), false);
  assert.equal(fft.isShown(cycle, {tint: 'cycle'}), true);
  assert.equal(fft.isShown(madeUp.fields[2], {}), true);
});

test('the eight descriptor groups become the five authoring sections without losing a field', () => {
  const descriptor = fft.descriptorFor(catalog.structure, 'current-bars');
  const sections = fft.layerSections(descriptor);
  assert.deepEqual(sections.map(section => section.label), ['Analysis', 'Range & weighting', 'Level', 'Appearance', 'Particles']);
  assert.deepEqual(sections[0].fields.map(field => field.name), ['sound_part', 'sound_part_strength', 'analysis_method', 'analysis_window', 'window_cycles']);
  assert.deepEqual(sections[1].fields.map(field => field.group), Array(8).fill('range'));
  assert.deepEqual(sections[2].fields.map(field => field.group), Array(7).fill('level'));
  assert.deepEqual([...new Set(sections[3].fields.map(field => field.group))], ['look', 'peaks', 'motion', 'dynamic']);
  assert.deepEqual(sections.flatMap(section => section.fields.map(field => field.name)).sort(),
    descriptor.fields.map(field => field.name).sort());
  // The particle theme needs both particles on and their color set to theme.
  const particleTheme = descriptor.fields.find(field => field.name === 'particle_theme');
  const shows = (on, color) => fft.isShown(particleTheme, {particles_enabled: on, particle_color: color}, descriptor.fields);
  assert.deepEqual([shows(true, 'theme'), shows(false, 'theme'), shows(true, 'white')], [true, false, false]);
  // The dynamic settings show for the Theme, or for a rotation that is on and lists one.
  const speed = descriptor.fields.find(field => field.name === 'dynamic_cycle_speed');
  const cycles = (theme, on, list) => fft.isShown(speed, {theme, rotation_enabled: on, rotation_themes: list}, descriptor.fields);
  assert.deepEqual([cycles('dynamic', false, []), cycles('ocean', true, ['warm', 'dynamic']),
    cycles('ocean', false, ['dynamic']), cycles('ocean', true, ['warm'])], [true, true, false, false]);
  // An unknown group in a bars descriptor stays editable under Appearance.
  const barsPlus = {...descriptor, groups: [...descriptor.groups, {id: 'sparkle', label: 'Sparkle'}],
    fields: [...descriptor.fields, {name: 'twinkle', label: 'Twinkle', group: 'sparkle', type: 'boolean', default: false}]};
  assert.equal(fft.layerSections(barsPlus)[3].fields.at(-1).name, 'twinkle');
});

test('another layer type shows its own groups as sections, never an empty one (D-018)', () => {
  assert.deepEqual(fft.layerSections(madeUp).map(section => [section.id, section.label, section.fields.map(field => field.name)]),
    [['shape', 'Shape', ['width', 'glow']], ['color', 'Color', ['tint', 'cycle_rate']], ['other', 'Other', ['loose']]]);
  const automata = fft.layerSections(fft.descriptorFor(catalog.structure, 'music-automata'));
  assert.deepEqual(automata.map(section => section.label), ['Factions', 'Automaton', 'New cells', 'Listening']);
  assert.deepEqual(fft.defaultLayerSectionState(automata), {factions: true, automaton: false, spawns: false, listening: false});
  // The clock's Look group must not reuse a bars group id, or it would get bars sections.
  assert.deepEqual(fft.layerSections(fft.descriptorFor(catalog.structure, 'clock')).map(section => section.label),
    ['Time', 'Look', 'Placement']);
  assert.deepEqual(fft.layerSections(fft.descriptorFor(catalog.structure, 'album-art')).map(section => section.label),
    ['Look', 'Placement']);
  // Memory keeps these ids; a name that was a bars layer falls back to the default.
  const open = {factions: false, automaton: true, spawns: false, listening: false};
  const states = {swarm: open, bars: {range: true, level: false, appearance: true}};
  assert.deepEqual(fft.layerSectionState(states, 'swarm', automata), open);
  assert.deepEqual(fft.layerSectionState(states, 'bars', automata), {...open, factions: true, automaton: false});
  assert.deepEqual(fft.reconcileLayerSectionStates(states, [{name: 'swarm 2', previousName: 'swarm'}]),
    {'swarm 2': open});
});

test('layer disclosure memory defaults, migrates names, prunes removed layers, and stays bounded', () => {
  assert.deepEqual(fft.defaultLayerSectionState(), {analysis: false, range: false, level: false, appearance: false, particles: false});
  const old = {bass: {range: true, level: false, appearance: true},
    gone: {range: false, level: true, appearance: false}};
  const next = fft.reconcileLayerSectionStates(old, [
    {name: 'low bass', previousName: 'bass'},
    {name: 'treble'},
  ]);
  assert.deepEqual(next, {
    'low bass': {range: true, level: false, appearance: true},
    treble: {analysis: false, range: false, level: false, appearance: false, particles: false},
  });
  const many = Array.from({length: 12}, (_item, index) => ({name: `layer ${index}`}));
  assert.equal(Object.keys(fft.reconcileLayerSectionStates({}, many)).length, 8);
});

test('layer disclosure storage round-trips valid state and ignores malformed records', () => {
  const values = new Map();
  const storage = {
    getItem: key => values.has(key) ? values.get(key) : null,
    setItem: (key, value) => values.set(key, value),
  };
  const states = {bass: {range: true, level: true, appearance: false}};
  assert.equal(fft.writeLayerSectionStates(storage, states), true);
  assert.deepEqual(fft.readLayerSectionStates(storage), states);
  assert.deepEqual(fft.layerSectionState(states, 'missing'), {analysis: false, range: false, level: false, appearance: false, particles: false});
  for (const raw of ['not json', '{}', '{"version":2,"layers":{}}',
    '{"version":1,"layers":{"bass":{"range":"yes"}}}', '{"version":1,"layers":{"bass":{}}}']) {
    values.set(fft.LAYER_SECTION_STORAGE_KEY, raw);
    assert.deepEqual(fft.readLayerSectionStates(storage), {}, raw);
  }
  const unavailable = {getItem() { throw new Error('blocked'); }, setItem() { throw new Error('blocked'); }};
  assert.deepEqual(fft.readLayerSectionStates(unavailable), {});
  assert.equal(fft.writeLayerSectionStates(unavailable, states), false);
});

test('the range must increase, as the server requires (criterion 9)', () => {
  const labelOf = name => ({min_freq: 'Min Hz', max_freq: 'Max Hz'})[name];
  assert.deepEqual(fft.crossFieldErrors({min_freq: 8000, max_freq: 6300}, labelOf),
    {max_freq: 'Max Hz must be greater than Min Hz.'});
  assert.deepEqual(fft.crossFieldErrors({min_freq: 6300, max_freq: 6300}, labelOf),
    {max_freq: 'Max Hz must be greater than Min Hz.'});
  assert.deepEqual(fft.crossFieldErrors({min_freq: 100, max_freq: 6300}), {});
  // An unparsable field has its own error; no second one is added.
  assert.deepEqual(fft.crossFieldErrors({min_freq: NaN, max_freq: 6300}), {});
  assert.deepEqual(fft.crossFieldErrors({}), {});
});

test('a hidden field keeps its value in the sent document', () => {
  const hidden = layer('a', {tint: 'red', cycle_rate: 3.5});
  assert.equal(fft.isShown(madeUp.fields[1], hidden.settings), false);
  assert.equal(fft.structureDocument('direct', [hidden]).layers[0].settings.cycle_rate, 3.5);
});

test('a constrained backend sets and locks its fields; switching back restores them (D-061)', () => {
  const descriptorOf = () => madeUp;
  assert.deepEqual([...fft.lockedNames(madeUp, 'slow-path')], ['glow', 'tint']);
  assert.equal(fft.lockedNames(madeUp, 'fast-path').size, 0);
  const layers = [layer('a', {glow: true, tint: 'cycle'}), layer('b', {glow: false, tint: 'blue'})];
  const locked = fft.switchBackend(layers, descriptorOf, {}, 'slow-path');
  assert.deepEqual(locked.layers.map(item => [item.settings.glow, item.settings.tint]), [[false, 'blue'], [false, 'blue']]);
  assert.deepEqual(locked.changes.map(change => change.name), ['tint', 'glow']);
  assert.deepEqual(locked.stash[layers[0].uid], {glow: true, tint: 'cycle'});
  assert.equal(locked.layers[0].settings.width, 2); // unconstrained fields untouched

  const back = fft.switchBackend(locked.layers, descriptorOf, locked.stash, 'fast-path');
  assert.deepEqual(back.layers.map(item => [item.settings.glow, item.settings.tint]), [[true, 'cycle'], [false, 'blue']]);
  assert.deepEqual(back.stash, {});

  // After a send the stash is gone, so switching back keeps the fixed values.
  const afterSend = fft.switchBackend(locked.layers, descriptorOf, {}, 'fast-path');
  assert.deepEqual(afterSend.layers[0].settings.tint, 'blue');
  assert.deepEqual(afterSend.changes, []);
});

test('a constraint removed from the descriptor disappears from the page', () => {
  const fewer = {...madeUp, backend_constraints: {'slow-path': {glow: false}}};
  const result = fft.switchBackend([layer('a', {tint: 'cycle'})], () => fewer, {}, 'slow-path');
  assert.equal(result.layers[0].settings.tint, 'cycle');
  assert.deepEqual([...fft.lockedNames(fewer, 'slow-path')], ['glow']);
});

test('a layer added under a constrained backend starts locked and restores to defaults', () => {
  const {settings, replaced} = fft.lockLayer(fft.defaultSettings(madeUp), madeUp, 'slow-path');
  assert.deepEqual([settings.glow, settings.tint], [false, 'blue']);
  assert.deepEqual(replaced, {glow: true, tint: 'red'});
  const added = {...layer('new'), settings};
  const back = fft.switchBackend([added], () => madeUp, {[added.uid]: replaced}, 'fast-path');
  assert.deepEqual([back.layers[0].settings.glow, back.layers[0].settings.tint], [true, 'red']);
});

test('weighting points: curve, add, duplicates (D-021, D-060)', () => {
  const points = [{position: 0.6, weight: 4}, {position: 0, weight: 1}, {position: 1, weight: 10}];
  assert.equal(fft.curveWeight(points, -1), 1);
  assert.equal(fft.curveWeight(points, 0.3), 2.5);
  assert.equal(fft.curveWeight(points, 2), 10);
  const added = fft.addPoint(points);
  assert.deepEqual(added.points.map(point => point.position), [0, 0.3, 0.6, 1]);
  assert.equal(added.index, 1);
  assert.equal(added.points[1].weight, 2.5);
  // The range ends count as gap edges, and positions round to 0.001.
  const single = fft.addPoint([{position: 0.9, weight: 2}]);
  assert.deepEqual(single.points, [{position: 0.45, weight: 2}, {position: 0.9, weight: 2}]);
  const catalogPoints = fft.descriptorFor(catalog.structure, 'current-bars').fields
    .find(field => field.name === 'weight_points').default;
  const third = fft.addPoint(catalogPoints).points[4];
  assert.equal(third.position, 0.8);
  assert.equal(third.weight, Number(fft.curveWeight(catalogPoints, 0.8).toPrecision(3)));
  assert.deepEqual([...fft.duplicatePositions([0, 0.5, 0, NaN, 0.5])], [2, 4]);
  assert.equal(Math.round(fft.positionHz(100, 6400, 0.5)), 800);
  assert.equal(Math.round(fft.positionHz(100, 6400, 0.5, 'log')), 800);
  assert.equal(fft.positionHz(100, 6400, 0.5, 'linear'), 3250); // fft-frequency-projection D-019
});

test('point bounds come from the descriptor', () => {
  const field = fft.descriptorFor(catalog.structure, 'current-bars').fields.find(item => item.name === 'weight_points');
  const [position, weight] = field.item_fields.map(fft.settingParameter);
  assert.equal(parseValue(position, '1.5').error, 'Position must be at most 1.');
  assert.equal(parseValue(position, '-0.1').error, 'Position must be at least 0.');
  assert.equal(parseValue(weight, '100').error, null);
  assert.equal(parseValue(weight, '101').error, 'Weight must be at most 100.');
  assert.deepEqual([field.min_items, field.max_items], [1, 16]);
});

test('unsent changes count each edit once (D-052)', () => {
  const a = layer('a');
  const b = layer('b');
  const baseline = {source: 'usb-mic', backend: 'direct', layers: [a, b]};
  assert.equal(fft.draftChanges(baseline, baseline).total, 0);
  const edited = {...b, layer_id: 'bee', settings: {...b.settings, width: 5, glow: false}};
  const added = layer('c');
  const draft = {source: 'bluetooth', backend: 'slow-path', layers: [edited, added]};
  const changes = fft.draftChanges(baseline, draft);
  assert.deepEqual(changes.rows, {[b.uid]: 3, [added.uid]: 'new'});
  assert.deepEqual([changes.added, changes.removed, changes.order, changes.analyzer, changes.backend],
    [1, 1, false, ['source'], true]);
  assert.equal(changes.total, 3 + 1 + 1 + 1 + 1);
  const swapped = fft.draftChanges(baseline, {...baseline, layers: [b, a]});
  assert.deepEqual([swapped.order, swapped.total], [true, 1]);
  assert.equal(fft.draftChanges(baseline, {...baseline, layers: [a, {...b, visible: false}]}).total, 1);
  assert.equal(fft.draftChanges(baseline, {...baseline, layers: [a, {...b, layer_id: ' b '}]}).total, 0);
});

test('the analysis window is one unsent change, and Load counts only output and layers (fft-analysis-window D-014)', () => {
  const a = layer('a');
  const baseline = {source: 'usb-mic', window: 512, backend: 'direct', layers: [a]};
  const windowOnly = fft.draftChanges(baseline, {...baseline, window: 2048});
  assert.deepEqual([windowOnly.analyzer, windowOnly.total, windowOnly.content], [['window'], 1, 0]);
  const analyzerOnly = fft.draftChanges(baseline, {...baseline, source: 'bluetooth', window: 2048});
  assert.deepEqual([analyzerOnly.total, analyzerOnly.content], [2, 0]);
  const mixed = fft.draftChanges(baseline, {...baseline, window: 4096, backend: 'slow-path', layers: [a, layer('b')]});
  assert.deepEqual([mixed.total, mixed.content], [3, 2]);
  // A page whose controller lists no window has none on either side.
  const none = {source: 'usb-mic', backend: 'direct', layers: [a]};
  assert.deepEqual([fft.draftChanges(none, {...none, window: null}).analyzer, fft.draftChanges(none, none).total], [[], 0]);
});

test('the window reads in samples and time at the page rate (fft-analysis-window D-007, D-013)', () => {
  const windowSpec = {name: 'analysis_window', choices: [512, 2048], default: 512};
  const specs = fft.analyzerSpecs([windowSpec]);
  const defaults = {source: 'usb-mic', window: 512, step: null, method: null, cycles: null};
  assert.deepEqual(fft.analyzerDefaults({default: 'usb-mic'}, specs), defaults);
  assert.deepEqual(fft.analyzerDefaults({default: 'usb-mic'}, {}), {...defaults, window: null});
  // Restore defaults has nothing to do only when every setting is already the default (D-005).
  assert.deepEqual(fft.analyzerChanges({source: 'usb-mic', window: 512}, defaults), []);
  assert.deepEqual(fft.analyzerChanges({source: 'bluetooth', window: 2048}, defaults), ['source', 'window']);
  // Launch options: the window only when the controller lists it (criterion 8).
  assert.deepEqual(fft.analyzerValues({source: 'bluetooth', window: 2048}, specs),
    {audio_source: 'bluetooth', analysis_window: 2048});
  assert.deepEqual(fft.analyzerValues({source: 'usb-mic', window: null}, {}), {audio_source: 'usb-mic'});
  assert.deepEqual([512, 1024, 2048, 4096, 8192].map(n => fft.windowChoiceLabel(n, 44100)),
    ['512 · 11.6 ms', '1024 · 23.2 ms', '2048 · 46.4 ms', '4096 · 92.9 ms', '8192 · 186 ms']);
  assert.equal(fft.windowChoiceLabel(2048, null), '2048');
  assert.equal(fft.windowLine(512, 44100),
    '512 samples at 44.1 kHz: 11.6 ms per analysis, 86.1 analyses per second, frequency detail ≈ 86.1 Hz.');
  assert.equal(fft.windowLine(8192, 48000, {rateAssumed: true}),
    '8192 samples at 48 kHz: 171 ms per analysis, 93.8 analyses per second, frequency detail ≈ 5.86 Hz (rate assumed until launch).');
  assert.equal(fft.windowLine(1024, null), '1024 samples per analysis.');
  assert.equal(fft.windowFact(2048, 44100), '2048 samples · 46.4 ms');
  assert.equal(fft.windowFact(2048, 44100, {untilLaunch: true}), '2048 samples · 46.4 ms (until launch)');
  assert.equal(fft.windowFact(null, 44100), '—');
  const help = fft.windowHelp('Evolvi Music');
  const text = help.map(item => item.text).join('\n');
  assert.match(text, /how much real sound each analysis looks at\./);
  assert.match(text, /always 8192 points; filling a shorter window with zeros smooths the picture but adds no detail\./);
  assert.match(text, /about 3 dB lower each time the window doubles/);
  assert.match(text, /Changing it relaunches Evolvi Music\.$/);
  // One bullet for each choice the controller lists, then what holds for all.
  const bullets = fft.helpBullets(help, [512, 2048], String);
  assert.deepEqual(bullets.map(([name]) => name), ['512', '2048', null, null, null, null]);
});

test('bar mappings are counted over every layer (D-066)', () => {
  const settings = {min_freq: 100, max_freq: 6300, noise_floor_dbfs: -65, weight_points: [{position: 0, weight: 1}, {position: 1, weight: 2}]};
  const same = {...settings, weight_points: [...settings.weight_points].reverse(), theme: 'warm'};
  const hidden = {...settings, min_freq: 2000};
  const layers = [{settings, visible: true}, {settings: same, visible: true}];
  assert.equal(fft.mappingCount(layers), 1);
  const more = [...layers, {settings: hidden, visible: false}, {settings: {...settings, noise_floor_dbfs: -50}, visible: true}];
  assert.equal(fft.mappingCount(more), 3);
  // A layer type without a frequency range takes no bar mapping (music-automata M1).
  const dots = {layer_type: 'test-dots', settings: {color: 'red', count: 4}, visible: true};
  assert.equal(fft.mappingCount([...layers, dots]), 1);
});

test('aggregation splits a bar mapping; response curve and rolling average do not (fft-level-controls D-012, D-040)', () => {
  const settings = {min_freq: 100, max_freq: 6300, noise_floor_dbfs: -65, aggregation: 'mean',
    weight_points: [{position: 0, weight: 1}], response_curve: 1, average_window: 'off', average_strength: 1};
  const shaped = {...settings, response_curve: 0.5, average_window: '5', average_strength: 0.8};
  assert.equal(fft.mappingCount([{settings}, {settings: shaped}]), 1);
  const energy = {...settings, aggregation: 'band_energy'};
  const loudest = {...settings, aggregation: 'max'};
  assert.equal(fft.mappingCount([{settings}, {settings: energy}, {settings: loudest}]), 3);
});

test('frequency scale splits a bar mapping; a missing scale is log (fft-frequency-projection D-019, D-014)', () => {
  const settings = {min_freq: 100, max_freq: 6300, noise_floor_dbfs: -65, aggregation: 'mean',
    weight_points: [{position: 0, weight: 1}], frequency_scale: 'log'};
  const linear = {...settings, frequency_scale: 'linear'};
  const {frequency_scale: _scale, ...older} = settings;
  assert.equal(fft.mappingCount([{settings}, {settings: linear}]), 2);
  assert.equal(fft.mappingCount([{settings}, {settings: older}]), 1);
});

test('floor points split a bar mapping; missing ones are flat (fft-frequency-projection D-015)', () => {
  const settings = {min_freq: 100, max_freq: 6300, noise_floor_dbfs: -65, aggregation: 'mean',
    weight_points: [{position: 0, weight: 1}], frequency_scale: 'log',
    floor_points: [{position: 0, offset_db: 0}]};
  const shaped = {...settings, floor_points: [{position: 1, offset_db: 6}, {position: 0, offset_db: -6}]};
  const reordered = {...settings, floor_points: [...shaped.floor_points].reverse()};
  const {floor_points: _floor, ...older} = settings;
  assert.equal(fft.mappingCount([{settings}, {settings: shaped}]), 2);
  assert.equal(fft.mappingCount([{settings: shaped}, {settings: reordered}]), 1);
  assert.equal(fft.mappingCount([{settings}, {settings: older}]), 1);
  // Moving the single flat point is still a different curve to the runtime.
  assert.equal(fft.mappingCount([{settings}, {settings: {...settings, floor_points: [{position: 0.5, offset_db: 0}]}}]), 2);
});

test("a layer's own analysis splits a bar mapping by the settings its method uses", () => {
  const settings = {min_freq: 100, max_freq: 6300, analysis_method: 'shared', analysis_window: '1024', window_cycles: '16'};
  const count = (...changes) => fft.mappingCount(changes.map(change => ({settings: {...settings, ...change}})));
  const {analysis_method: _m, analysis_window: _w, window_cycles: _c, ...older} = settings;
  assert.equal(fft.mappingCount([{settings}, {settings: older}, {settings: {...settings, analysis_window: '512'}}]), 1);
  assert.equal(count({}, {analysis_method: 'overlapping'}, {analysis_method: 'overlapping', window_cycles: '32'}), 2);
  assert.equal(count({analysis_method: 'overlapping'}, {analysis_method: 'overlapping', analysis_window: '512'},
    {analysis_method: 'separate'}, {analysis_method: 'per_frequency'},
    {analysis_method: 'per_frequency', analysis_window: '512'}, {analysis_method: 'per_frequency', window_cycles: '8'}), 5);
});

test('listening to a part of the sound splits a bar mapping, by its strength too', () => {
  const settings = {min_freq: 100, max_freq: 6300, sound_part: 'everything', sound_part_strength: 0.5};
  const count = (...changes) => fft.mappingCount(changes.map(change => ({settings: {...settings, ...change}})));
  assert.equal(count({}, {sound_part_strength: 1}, {sound_part: 'drums', sound_part_strength: 0}, {sound_part: undefined}), 1);
  assert.equal(count({}, {sound_part: 'drums'}, {sound_part: 'held'}, {sound_part: 'drums', sound_part_strength: 1},
    {sound_part: 'drums', analysis_method: 'overlapping'}), 5);
  const descriptor = fft.descriptorFor(catalog.structure, 'current-bars');
  const strength = descriptor.fields.find(field => field.name === 'sound_part_strength');
  assert.equal(fft.isShown(strength, {sound_part: 'everything'}), false);
  assert.equal(fft.isShown(strength, {sound_part: 'held'}), true);
});

test('a new floor point lands in the widest gap on the offset curve at 0.1 dB (D-031)', () => {
  const points = [{position: 0, offset_db: -6}, {position: 1, offset_db: 6.25}];
  const {points: next, index} = fft.addPoint(points, 0, 1, 'offset_db');
  assert.deepEqual(next[index], {position: 0.5, offset_db: 0.1});
  assert.deepEqual(Object.keys(next[index]), ['position', 'offset_db']);
  const flat = fft.addPoint([{position: 0, offset_db: 0}], 0, 1, 'offset_db');
  assert.deepEqual(flat.points[flat.index], {position: 0.5, offset_db: 0});
  assert.equal(fft.curveValue([], 0.5, 'offset_db', 0), 0);
});

test('the average strength shows only while there is an average, in percent', () => {
  const descriptor = fft.descriptorFor(catalog.structure, 'current-bars');
  const strength = descriptor.fields.find(field => field.name === 'average_strength');
  const wide = descriptor.fields.find(field => field.name === 'average_window');
  assert.equal(wide.type, 'choice');
  assert.equal(fft.isShown(strength, {average_window: 'off'}), false);
  assert.equal(fft.isShown(strength, {average_window: '3'}), true);
  assert.equal(fft.isShown(strength, {average_window: '33'}), true);
  assert.deepEqual(fft.readDisplay(strength, '55'), {value: 0.55, error: null});
});

test('error paths map to the layer and field that holds them', () => {
  assert.deepEqual(fft.locateError('structure.output_backend'), {target: 'backend'});
  assert.deepEqual(fft.locateError('structure.layers'), {target: 'list'});
  assert.deepEqual(fft.locateError('structure'), {target: 'page'});
  assert.deepEqual(fft.locateError(undefined), {target: 'page'});
  assert.deepEqual(fft.locateError('structure.layers[3].layer_id'), {target: 'layer', index: 3, field: 'layer_id'});
  assert.deepEqual(fft.locateError('structure.layers[0].settings.max_freq'),
    {target: 'layer', index: 0, field: 'max_freq', point: null, pointField: null});
  assert.deepEqual(fft.locateError('structure.layers[1].settings.weight_points[2].position'),
    {target: 'layer', index: 1, field: 'weight_points', point: 2, pointField: 'position'});
  assert.deepEqual(fft.locateError('structure.layers[1].settings'), {target: 'layer', index: 1, field: null});
  assert.deepEqual(fft.locateError('structure.layers[1]'), {target: 'layer', index: 1, field: null});
});

test('Send update relaunches only for the source or the matrix settings (D-062)', () => {
  const status = {state: 'running', visualization_id: 'fft', parameters: {audio_source: 'usb-mic'}};
  assert.deepEqual(fft.relaunchReasons({status, draft: {source: 'usb-mic'}, specs: {}, matrixChanged: false}), []);
  const both = fft.relaunchReasons({status, draft: {source: 'bluetooth'}, specs: {}, matrixChanged: true});
  assert.deepEqual(both, ['the audio source changed', 'the matrix settings changed since launch']);
  assert.equal(fft.relaunchText('Evolvi Music', both),
    'Relaunches Evolvi Music: the audio source changed and the matrix settings changed since launch.');
  assert.equal(fft.relaunchText('Evolvi Music', []), '');
});

test('Send update relaunches for a changed analysis window (fft-analysis-window D-003)', () => {
  const windowSpecs = {window: {default: 512}};
  const status = {state: 'running', visualization_id: 'fft', parameters: {audio_source: 'usb-mic', analysis_window: 512}};
  assert.deepEqual(fft.relaunchReasons({status, draft: {source: 'usb-mic', window: 512}, specs: windowSpecs, matrixChanged: false}), []);
  const reasons = fft.relaunchReasons({status, draft: {source: 'bluetooth', window: 2048}, specs: windowSpecs, matrixChanged: true});
  assert.deepEqual(reasons, ['the audio source changed', 'the analysis window changed', 'the matrix settings changed since launch']);
  assert.deepEqual(fft.relaunchReasons({status, draft: {source: 'usb-mic', window: 4096}, specs: windowSpecs, matrixChanged: false}),
    ['the analysis window changed']);
  // A run launched without the window, or a page that doesn't edit it, adds no reason.
  const older = {...status, parameters: {audio_source: 'usb-mic'}};
  assert.deepEqual(fft.relaunchReasons({status: older, draft: {source: 'usb-mic', window: 2048}, specs: windowSpecs, matrixChanged: false}), []);
  assert.deepEqual(fft.relaunchReasons({status, draft: {source: 'usb-mic'}, specs: {}, matrixChanged: false}), []);
});

test('the step and method are launch options, unsent changes, and relaunch reasons', () => {
  const specs = fft.analyzerSpecs([
    {name: 'audio_source', default: 'usb-mic'}, {name: 'analysis_window', default: 512},
    {name: 'analysis_method', default: 'overlapping'}, {name: 'analysis_step', default: 512},
  ]);
  const defaults = fft.analyzerDefaults({default: 'usb-mic'}, specs);
  assert.deepEqual(defaults, {source: 'usb-mic', window: 512, step: 512, method: 'overlapping', cycles: null});
  const draft = {source: 'usb-mic', window: 2048, step: 256, method: 'separate', cycles: null};
  const values = {audio_source: 'usb-mic', analysis_window: 2048, analysis_step: 256, analysis_method: 'separate'};
  assert.deepEqual(fft.analyzerValues(draft, specs), values);
  const baseline = {...defaults, backend: 'direct', layers: []};
  const changes = fft.draftChanges(baseline, {...baseline, ...draft});
  assert.deepEqual([changes.analyzer, changes.total, changes.content], [['window', 'step', 'method'], 3, 0]);
  const status = {parameters: {...values, analysis_step: 512, analysis_method: 'overlapping'}};
  assert.deepEqual(fft.relaunchReasons({status, draft, specs, matrixChanged: false}),
    ['the analysis step changed', 'the analysis method changed']);
  // A page loading a run takes its settings, and the defaults where it names none.
  assert.deepEqual(fft.analyzerLaunched(values, specs, defaults), draft);
  assert.deepEqual(fft.analyzerLaunched({audio_source: 'bluetooth'}, specs, defaults), {...defaults, source: 'bluetooth'});
  // An older controller lists neither, so neither is kept, sent, or a reason.
  const older = fft.analyzerSpecs([{name: 'analysis_window', default: 512}]);
  assert.deepEqual(fft.analyzerLaunched(values, older, defaults), {source: 'usb-mic', window: 2048, step: null, method: null, cycles: null});
  assert.deepEqual(fft.relaunchReasons({status, draft, specs: older, matrixChanged: false}), []);
});

test('the update rate follows the step and method; the detail does not', () => {
  const rate = options => fft.windowLine(2048, 44100, options);
  assert.match(rate({method: 'separate', step: 256}), /46\.4 ms per analysis, 21\.5 analyses per second, .*21\.5 Hz/);
  assert.match(rate({method: 'overlapping', step: 512}), /46\.4 ms per analysis, 86\.1 analyses per second, .*21\.5 Hz/);
  assert.match(rate({method: 'overlapping', step: 256}), /46\.4 ms per analysis, 172 analyses per second, .*21\.5 Hz/);
  assert.equal(rate({}), rate({step: 512}));
  assert.equal(fft.windowLine(512, 44100, {method: 'separate'}), fft.windowLine(512, 44100));
  assert.equal(fft.methodLabel('separate'), 'Separate windows');
  assert.equal(fft.methodLabel('later'), 'later');
});

test('a window per frequency has its own setting in place of the window', () => {
  assert.deepEqual(['window', 'step', 'method', 'cycles'].filter(key => fft.analyzerOptionApplies(key, 'per_frequency')),
    ['step', 'method', 'cycles']);
  for (const method of ['overlapping', 'separate', null]) {
    assert.deepEqual(['window', 'step', 'method', 'cycles'].filter(key => fft.analyzerOptionApplies(key, method)),
      ['window', 'step', 'method']);
  }
  assert.equal(fft.cyclesLine(16, 44100, {step: 256}),
    '8192 samples up to 86.1 Hz, shrinking to 512 from 1.38 kHz up, 172 analyses per second.');
  assert.match(fft.cyclesLine(8, 48000, {rateAssumed: true}), /46\.9 Hz.*750 Hz.*93\.8 analyses.*assumed until launch/);
  assert.equal(fft.cyclesLine(16, null), '16 periods of each frequency in its window.');
  assert.deepEqual([8, 16, 32, 5].map(fft.cyclesLabel),
    ['Faster · 8 cycles', 'Balanced · 16 cycles', 'More detail · 32 cycles', '5 cycles']);
});

test('row summaries and Hz formatting', () => {
  assert.deepEqual(fft.layerSummary({visible: true, settings: {theme: 'ocean', min_freq: 100, max_freq: 6300}}), ['100 Hz–6.3 kHz', 'ocean']);
  assert.deepEqual(fft.layerSummary({visible: false, settings: {theme: 'warm', min_freq: 40, max_freq: 250}}), ['40 Hz–250 Hz', 'warm · hidden']);
  assert.equal(fft.formatHz(44100), '44.1 kHz');
  assert.equal(fft.formatHz(1234.5), '1.23 kHz');
  assert.equal(fft.sourceLabel('usb-mic'), 'USB mic');
  assert.equal(fft.sourceLabel('other'), 'other');
});

// ---- Restore default (fft-frequency-projection M7, D-008, D-018, D-035) ----------

const curveField = name => fft.descriptorFor(catalog.structure, 'current-bars').fields.find(field => field.name === name);
const logHz = (position, low, high) => low * (high / low) ** position;
const linearHz = (position, low, high) => low + position * (high - low);

test('a restored curve on a log layer is the new-layer default, as a copy (D-018)', () => {
  for (const name of ['weight_points', 'floor_points']) {
    const field = curveField(name);
    const restored = fft.restoredPoints(field, 'log', null);
    assert.deepEqual(restored, field.default);
    assert.deepEqual(restored, fft.defaultSettings(fft.descriptorFor(catalog.structure, 'current-bars'))[name]);
    restored[0].position = 0.5;
    assert.equal(field.default[0].position, 0);
  }
});

test('a restored curve on a linear layer keeps each default point at its Hz (D-018, D-014)', () => {
  const field = curveField('weight_points');
  const restored = fft.restoredPoints(field, 'linear', [100, 6300]);
  assert.deepEqual(restored.map(point => point.position), [0, 0.00828, 0.03977, 0.1776, 1]); // D-028 rounding
  assert.deepEqual(restored.map(point => point.weight), field.default.map(point => point.weight));
  restored.forEach((point, index) => {
    const wanted = logHz(field.default[index].position, 100, 6300);
    assert.ok(Math.abs(linearHz(point.position, 100, 6300) - wanted) <= 0.0005 * wanted);
  });
  // The flat floor's one point sits at the range end, which no scale moves.
  assert.deepEqual(fft.restoredPoints(curveField('floor_points'), 'linear', [100, 6300]), [{position: 0, offset_db: 0}]);
});

test('reset then switch equals switch then reset, both ways (D-018)', () => {
  for (const name of ['weight_points', 'floor_points']) {
    const field = curveField(name);
    for (const range of [[100, 6300], [20, 500], [40, 16000]]) {
      const onLinear = fft.restoredPoints(field, 'linear', range);
      // Reset on log, then switch to linear == switch to linear, then reset.
      assert.deepEqual(convertPoints(fft.restoredPoints(field, 'log', range), ...range, 'log', 'linear'), onLinear);
      // Reset on linear, then switch to log == switch to log, then reset.
      assert.deepEqual(convertPoints(onLinear, ...range, 'linear', 'log').map(point => point.position),
        field.default.map(point => point.position));
    }
  }
});

test('a restored curve needs a known scale, and a range on linear', () => {
  const field = curveField('weight_points');
  assert.equal(fft.restoredPoints(field, 'linear', null), null);
  assert.equal(fft.restoredPoints(field, 'linear', [6300, 100]), null);
  assert.equal(fft.restoredPoints(field, 'linear', [0, 100]), null);
  assert.equal(fft.restoredPoints(field, 'mel', [100, 6300]), null);
  assert.deepEqual(fft.restoredPoints(field, 'log', [6300, 100]), field.default);
});

test('the reset button compares curves by their points, in any order (D-035)', () => {
  const field = curveField('weight_points');
  const restored = fft.restoredPoints(field, 'linear', [100, 6300]);
  assert.ok(fft.samePoints(restored, fft.restoredPoints(field, 'linear', [100, 6300])));
  assert.ok(fft.samePoints([...restored].reverse(), restored));
  // The log default on a linear layer is not its restored default.
  assert.ok(!fft.samePoints(field.default, restored));
  assert.ok(!fft.samePoints(restored.map((point, index) => (index === 2 ? {...point, weight: 2.02} : point)), restored));
  assert.ok(!fft.samePoints(restored.slice(1), restored));
  // A typed list that doesn't parse is never the default.
  assert.ok(!fft.samePoints(restored.map((point, index) => (index === 1 ? {...point, position: null} : point)), restored));
  assert.ok(!fft.samePoints(null, restored));
  const floor = [{position: 0, offset_db: 0}];
  assert.ok(fft.samePoints([{position: 0, offset_db: 0}], floor, 'offset_db'));
  assert.ok(!fft.samePoints([{position: 0, offset_db: -3}], floor, 'offset_db'));
});

// ---- Layer brightness in percent (fft-frequency-projection D-017, D-036) ------

const brightnessField = () => fft.descriptorFor(catalog.structure, 'current-bars').fields
  .find(field => field.name === 'brightness');

test('the brightness field is a Look field shown in percent, default 100', () => {
  const field = brightnessField();
  assert.equal(field.group, 'look');
  assert.deepEqual([field.min, field.max, field.default], [0.1, 1, 1]);
  assert.deepEqual(field.display, {scale: 100, unit: '%', step: 5});
  const parameter = fft.displayParameter(field);
  assert.equal(parameter.label, 'Layer brightness (%)');
  assert.equal(parameter.type, 'int');
  assert.deepEqual([parameter.minimum, parameter.maximum, parameter.default], [10, 100, 100]);
  assert.equal(fft.defaultSettings(fft.descriptorFor(catalog.structure, 'current-bars')).brightness, 1);
  assert.equal(catalog.structure.layers[0].settings.brightness, 1);
});

test('brightness shows as a whole percent and reads back as the stored value', () => {
  const field = brightnessField();
  for (const [stored, shown] of [[1, 100], [0.1, 10], [0.55, 55], [0.15, 15], [0.35, 35], [0.37, 37]]) {
    assert.equal(fft.toDisplay(field, stored), shown);
  }
  for (let percent = 10; percent <= 100; percent += 5) {
    const result = fft.readDisplay(field, String(percent));
    assert.equal(result.error, null, `${percent}`);
    assert.equal(result.value, percent / 100);
    assert.equal(fft.toDisplay(field, result.value), percent);
  }
  assert.deepEqual(fft.readDisplay(field, ' 75 '), {value: 0.75, error: null});
  // A field without a display hint is unchanged.
  const gain = fft.descriptorFor(catalog.structure, 'current-bars').fields.find(f => f.name === 'gain');
  assert.deepEqual(fft.displayParameter(gain), fft.settingParameter(gain));
  assert.equal(fft.toDisplay(gain, 1.5), 1.5);
});

test('brightness off the 5 % step, out of range, or not a whole number is an error', () => {
  const field = brightnessField();
  const cases = [
    ['37', /multiple of 5/],
    ['5', /at least 10/],
    ['0', /at least 10/],
    ['105', /at most 100/],
    ['55.5', /whole number/],
    ['0.5', /whole number/],
    ['', /whole number/],
    ['abc', /whole number/],
  ];
  for (const [raw, message] of cases) {
    const result = fft.readDisplay(field, raw);
    assert.match(result.error || '', message, raw);
    assert.match(result.error, /^Layer brightness \(%\)/, raw);
  }
  // The stored value still tracks the typed number, so the change marker works.
  assert.equal(fft.readDisplay(field, '37').value, 0.37);
});

test('brightness is presentation: it never changes the bar mapping', () => {
  const settings = catalog.structure.layers[0].settings;
  assert.equal(fft.mappingKey({...settings, brightness: 0.2}), fft.mappingKey(settings));
});

test('pillow-bulk fixes brightness at 100 % and a switch back restores it (D-038)', () => {
  const descriptor = fft.descriptorFor(catalog.structure, 'current-bars');
  assert.ok(fft.lockedNames(descriptor, 'pillow-bulk').has('brightness'));
  assert.ok(!fft.lockedNames(descriptor, 'direct').has('brightness'));
  const settings = {...catalog.structure.layers[0].settings, brightness: 0.4};
  const {settings: locked, replaced} = fft.lockLayer(settings, descriptor, 'pillow-bulk');
  assert.equal(locked.brightness, 1);
  assert.equal(replaced.brightness, 0.4);
  assert.equal(fft.toDisplay(brightnessField(), locked.brightness), 100);
});

test('a layer gets the first listed analyzer its type accepts (music-automata D-016)', () => {
  const structure = catalog.structure;
  assert.deepEqual(structure.available_analyzer_ids, ['main-audio', 'music-signals']);
  assert.deepEqual(fft.analyzerIdsFor(structure, 'current-bars'), ['main-audio']);
  assert.deepEqual(fft.analyzerIdsFor(structure, 'clock'), ['main-audio']);
  // A type that reads signals, listed after main-audio, still gets music-signals.
  const withSignals = {
    ...structure,
    capabilities: {
      ...structure.capabilities,
      layer_types: [...structure.capabilities.layer_types,
        {layer_type: 'reads-signals', analyzer_types: ['music-signals'], settings: {}}],
    },
  };
  assert.deepEqual(fft.analyzerIdsFor(withSignals, 'reads-signals'), ['music-signals']);
  // Without types to go by, every listed analyzer.
  assert.deepEqual(fft.analyzerIdsFor({available_analyzer_ids: ['ear']}, 'made-up'), ['ear']);
  assert.deepEqual(fft.analyzerIdsFor(structure, 'unknown-type'), ['main-audio', 'music-signals']);
});
