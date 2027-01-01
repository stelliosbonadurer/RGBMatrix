// The display's shared colors (programs/fft_colors.js), on the generated catalog.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import * as colors from '../../matrix_controller/static/js/programs/fft_colors.js';
import * as fft from '../../matrix_controller/static/js/programs/fft.js';
import * as library from '../../matrix_controller/static/js/programs/fft_library.js';
import * as presets from '../../matrix_controller/static/js/programs/fft_presets.js';
import * as song from '../../matrix_controller/static/js/programs/fft_song.js';
import * as themes from '../../matrix_controller/static/js/programs/fft_themes.js';

const catalog = JSON.parse(readFileSync(new URL('../../matrix_controller/static/fft_catalog.json', import.meta.url)));
const info = catalog.structure;
const old = {...info, colors: undefined, capabilities: {...info.capabilities, colors: undefined}};
const bars = settings => ({...info.layers[0], settings: {...info.layers[0].settings, ...settings}});
const descriptorOf = type => fft.descriptorFor(info, type);

test('the shared theme can be any but the parts, and gets saved custom ones', () => {
  const fields = colors.colorsDescriptor(themes.themeInfo(info, [{name: 'my_a', category: 'custom'}], false)).fields;
  const {choices} = fields.find(field => field.name === 'theme');
  assert.ok(choices.includes('ocean') && choices.includes('my_a'));
  assert.deepEqual(choices.filter(name => colors.partThemes(info).includes(name)), []);
  assert.equal(colors.colorsDescriptor(old), null);
});

test('the pages call the parts Color 1 to 4, and layers keep their IDs', () => {
  assert.deepEqual(colors.partThemes(info).map(name => colors.partName(info, name)), ['Color 1', 'Color 2', 'Color 3', 'Color 4']);
  assert.deepEqual(colors.partThemes(info), ['display_color_1', 'display_color_2', 'display_color_3', 'display_color_4']);
  assert.equal(colors.partName(info, 'ocean'), null);
  assert.equal(colors.partName(old, 'display_color_1'), null);
  const {items} = library.libraryView({presets: {presets: []}, themes: {document: {themes: []}}}, catalog).themes;
  assert.equal(items.find(item => item.name === 'display_color_2').display_name, 'Color 2');
  assert.equal(items.find(item => item.name === 'ocean').display_name, 'ocean');
});

test('a scene without colors gets the defaults silently, and one with a lost theme says so', () => {
  const plain = presets.reconcile({backend: 'direct', layers: info.layers}, info);
  assert.deepEqual(plain.colors, info.colors);
  assert.equal(presets.hasChanges(plain.changes), false);
  const lost = presets.reconcile({backend: 'direct', layers: [], colors: {...info.colors, theme: 'my_gone',
    rotation_themes: ['warm', 'my_lost', 'display_color_1']}}, info);
  assert.equal(lost.colors.theme, 'ocean');
  assert.deepEqual(lost.colors.rotation_themes, ['warm']);
  const note = presets.reconcileNote('X', lost.changes);
  assert.match(note, /The Mood Colors' theme my_gone isn't available, so it uses ocean\./);
  assert.match(note, /my_lost isn't available, so the Mood Colors' rotation leaves it out\./);
  assert.equal('colors' in presets.reconcile({backend: 'direct', layers: []}, old), false);
});

test('an older scene keeps what was picked on the map, and only gets the setting it lacks', () => {
  const {bottom_dim: _new, blend: _newer, own_blends: _own, top_white: _newest, ...older} = {...info.colors, source: 'map', points: [{hue: 1, strength: 0.9, light: 1}], top: 'white'};
  assert.deepEqual(colors.reconcileColors(older, info).colors, {...older, bottom_dim: 0, blend: [0, 0.5, 1],
    own_blends: [null, null, null, null], top_white: 1});
  const still = Object.fromEntries(Object.entries(older).filter(([name]) => !name.startsWith('music_'))); // from before the music moved them
  assert.equal(colors.reconcileColors(still, info).colors.music_influence, 0);
  assert.deepEqual(colors.reconcileColors(still, info).colors.points, older.points);
  assert.deepEqual(colors.reconcileColors({...older, points: 'x'}, info).colors.points, info.colors.points);
});

test('colors go in scenes and structures, not in a saved layer, and count as changes', () => {
  assert.deepEqual(fft.structureDocument('direct', [], info.colors).colors, info.colors);
  assert.equal('colors' in fft.structureDocument('direct', []), false);
  const draft = {backend: 'direct', layers: [], colors: info.colors};
  const key = (content, fallback) => presets.contentKey(content, descriptorOf, fallback);
  assert.equal(key(draft), key({backend: 'direct', layers: []}, info.colors)); // an older scene isn't edited
  assert.notEqual(key(draft), key({...draft, colors: {...info.colors, scheme: 'opposite'}}, info.colors));
  const base = {source: null, ...draft};
  const changed = {...base, colors: {...info.colors, scheme: 'opposite', rotation_themes: ['warm']}};
  const {total, content} = fft.draftChanges(base, changed);
  assert.deepEqual([total, content, fft.draftChanges(base, {...base, colors: structuredClone(info.colors)}).total], [2, 2, 0]);
});

test('a layer has a part through its theme, or its particles while they show', () => {
  const has = settings => colors.takesPart(bars(settings), info);
  assert.equal(has({}), false);
  assert.equal(has({theme: 'display_color_2'}), true);
  assert.equal(has({particle_theme: 'display_color_3', particle_color: 'theme', particles_enabled: true}), true);
  assert.equal(has({particle_theme: 'display_color_3', particle_color: 'theme', particles_enabled: false}), false);
});

test('Quick Change lists the themes of the visible layers, the top layer first', () => {
  const layer = (name, settings, visible = true) => ({...bars(settings), uid: name, layer_id: name, visible});
  const art = {...info.layers[0], uid: 'art', layer_id: 'art', layer_type: 'album-art', settings: {}};
  const list = colors.layerThemes([
    layer('low', {theme: 'warm', rotation_enabled: true, rotation_themes: ['ocean', 'warm']}),
    art,
    layer('off', {}, false),
    layer('mid', {theme: 'display_color_2', rotation_enabled: true, rotation_themes: ['ocean']}),
    layer('high', {particles_enabled: true, particle_color: 'theme', particle_theme: 'forest'}),
  ], info);
  assert.deepEqual(list.map(({uid, field, theme, label, note}) => [uid, field, theme, label, note]), [
    ['high', 'theme', bars({}).settings.theme, 'high', ''],
    ['high', 'particle_theme', 'forest', 'high (particles)', ''],
    ['mid', 'theme', 'display_color_2', 'mid', ''],
    ['low', 'theme', 'warm', 'low', 'Rotates with 1 more theme'],
  ]);
});

test('Quick Change lists an automata layer\'s factions, as many as it has', () => {
  const settings = {...fft.defaultSettings(descriptorOf('music-automata')), factions: 2, faction_2_theme: 'warm'};
  const layer = {uid: 'cells', layer_id: 'cells', layer_type: 'music-automata', visible: true, settings};
  assert.deepEqual(colors.layerThemes([layer], info).map(({field, theme, label}) => [field, theme, label]), [
    ['faction_1_theme', 'display_color_1', 'cells (faction 1)'],
    ['faction_2_theme', 'warm', 'cells (faction 2)'],
  ]);
  assert.equal(colors.takesPart(layer, info), true);
  assert.equal(colors.takesPart({...layer, settings: {...settings, factions: 1, faction_1_theme: 'warm'}}, info), false);
});

test('a part hides the layer\'s own rotation', () => {
  const fields = descriptorOf('current-bars').fields;
  const shown = (name, settings) => fft.isShown(fields.find(field => field.name === name), bars(settings).settings, fields);
  assert.equal(shown('rotation_enabled', {}), true);
  assert.equal(shown('rotation_enabled', {theme: 'display_color_1'}), false);
  assert.equal(shown('rotation_seconds', {theme: 'display_color_1', rotation_enabled: true}), false);
  assert.equal(shown('rotation_seconds', {rotation_enabled: true}), true);
});

test('a part needs the song and a relaunch when the shared colors do', () => {
  const part = bars({theme: 'display_color_3'});
  const needs = (extra, layer = part) => song.needsSong(layer, info, {...info.colors, ...extra});
  assert.equal(needs({}), false);
  assert.equal(needs({theme: 'album'}), true);
  assert.equal(needs({theme: 'album'}, bars({})), false);
  assert.equal(needs({rotation_enabled: true, rotation_themes: ['warm'], rotation_change: 'song'}), true);
  assert.equal(needs({rotation_enabled: false, rotation_themes: ['album']}), false);
  assert.equal(themes.themesNeedRelaunch(true, [part], {...info.colors, theme: 'my_a'}), true);
  assert.equal(themes.themesNeedRelaunch(true, [part], info.colors), false);
});

test('errors, fallbacks, and theme references name the Mood Colors', () => {
  assert.deepEqual(fft.locateError('structure.colors.rotation_themes'), {target: 'colors', field: 'rotation_themes'});
  assert.deepEqual(fft.locateError('structure.colors'), {target: 'colors', field: null});
  assert.equal(themes.fallbackNote([
    {theme: 'my_a', path: 'structure.colors.theme'}, {theme: 'my_b', path: 'structure.colors.rotation_themes'}]),
  "my_a isn't saved on the Pi, so the Mood Colors use ocean. my_b isn't saved on the Pi, so the Mood Colors leave it out of their rotation.");
  const scene = {preset_id: 's', name: 'S', structure: {output_backend: 'direct', layers: [], colors: {...info.colors, theme: 'my_a'}}};
  assert.deepEqual(library.themeReferences([scene], 'my_a')[0].layers, ['the Mood Colors']);
  assert.deepEqual(library.presetFacts(scene).find(([label]) => label === 'Mood Colors'), ['Mood Colors', 'my_a']);
});

test('what the Color Driver placed travels with the colors, and its theme asks for nothing', () => {
  const placed = {points: [{hue: 10, strength: 1, light: 1}, {hue: 200, strength: 0.5, light: 0.6}], top: 'free',
    top_distance: 30, angles: [-10, 20, 30], bottom_dim: 0.3, blend: [0.1, 0.2, 0.9], own_blends: [null, [0, 0.2, 1], null, null], top_white: 0.6,
    music_influence: 0.4, music_loudness: false, music_loudness_returns: false, music_tone: true, music_hue: 'notes', music_tone_returns: false,
    music_moments: true, music_moments_to: 'moods', music_moods: [{name: 'A'}], music_moments_return: false, music_return_seconds: 5, drift: 'jump', drift_speed: 9, drift_jump_seconds: 20, drift_jump_random: true,
    music_moments_on_beat: false, music_beat: true, music_beat_moves: 'strength', music_beat_amount: 0.3, music_beat_delay_ms: -20};
  assert.deepEqual(colors.placedNames(info).sort(), Object.keys(placed).sort());
  const kept = value => colors.reconcileColors({...info.colors, ...value}, info).colors;
  assert.deepEqual(kept(placed), {...info.colors, ...placed});
  for (const bad of [{points: undefined}, {points: []}, {points: [{hue: 1}]}, {points: 'x'}, {top: 1}, {angles: ['1']}]) {
    assert.deepEqual(kept({...placed, ...bad}), info.colors); // all of it or none: they belong together
  }
  const {theme, scheme} = info.colors; // a scene from before the map
  assert.deepEqual(colors.reconcileColors({theme, scheme}, info).colors, info.colors);
  const mapped = {...info.colors, source: 'map', theme: 'album', rotation_enabled: true, rotation_themes: ['warm'], rotation_change: 'song'};
  assert.equal(song.needsSong(bars({theme: 'display_color_1'}), info, mapped), false);
  assert.equal(song.needsSong(bars({theme: 'display_color_1'}), info, {...mapped, source: 'theme'}), true);
  const {fields} = colors.colorsDescriptor(info);
  assert.deepEqual(fields.filter(field => fft.isShown(field, mapped, fields)).map(field => field.name), ['source']);
  assert.deepEqual(library.presetFacts({structure: {colors: mapped, layers: []}}).find(([label]) => label === 'Mood Colors'),
    ['Mood Colors', 'From the wheel']);
});

test('the influence says how far each effect that is on goes, by the panel\'s numbers', () => {
  const source = readFileSync(new URL('../../my_programs/fft_program/core/color_motion.py', import.meta.url), 'utf8');
  const pair = name => source.match(new RegExp(`^${name} = ([\\d.]+), ([\\d.]+)`, 'm')).slice(1).map(Number);
  assert.deepEqual([[colors.REACH.strength, colors.REACH.hue], colors.REACH.jump],
    [pair('STRENGTH_SHIFT, HUE_SHIFT'), pair('JUMP_MIN, JUMP_MAX')]);
  assert.deepEqual(Object.values(colors.REACH.beat), pair('PULSE_HUE, PULSE_STRENGTH'));
  const now = {music_influence: 0.5, music_loudness: true, music_tone: true, music_hue: 'tone', music_tone_returns: true, music_moments: true, music_moments_to: 'turn', music_moods: [], scheme: 'triad'};
  assert.deepEqual(colors.musicReach(now), [
    ['Loudness', 'loud parts are up to 20 % bolder, quiet parts as much softer.'],
    ['Hue', 'bright sound turns them up to 20° round the wheel toward orange, dark sound toward blue.'],
    ['Big moments', 'each one turns them 45 to 90° round the wheel.']]);
  const moment = change => colors.musicReach({...now, music_loudness: false, music_tone: false, ...change})[0][1];
  assert.match(moment({scheme: 'free'}), /each color by its own 45 to 90°/);
  assert.match(moment({music_moments_to: 'random'}), /new colors, at any influence/);
  assert.match(moment({music_moments_to: 'moods', music_moods: [{name: 'A'}]}), /to a mood/);
  assert.match(moment({music_moments_to: 'moods'}), /turns them/); // none is marked
  const notes = {...now, music_loudness: false, music_moments: false, music_hue: 'notes'};
  assert.match(colors.musicReach(notes)[0][1], /^they turn up to 20°/);
  assert.match(colors.musicReach({...notes, music_tone_returns: false})[0][1], /all the way .* 20° a second/);
  const beat = {...now, music_loudness: false, music_tone: false, music_moments: false, music_beat: true, music_beat_amount: 0.5};
  assert.deepEqual(colors.musicReach({...beat, music_beat_moves: 'hue'}), [['Beat', 'each beat turns them 15° round the wheel and back.']]);
  assert.match(colors.musicReach({...beat, music_beat_moves: 'strength'})[0][1], /up to 15 % softer/);
  assert.deepEqual(colors.musicReach({...now, music_influence: 0}), []);
});

test('a relaunch keeps the steered colors, unless others were chosen on the page', () => {
  const running = {...info.colors, source: 'map'};
  const look = {points: [{hue: 9, strength: 1, light: 1}], scheme: 'triad', blend: [0.2, 0.6, 1]};
  const report = {source: 'map', look};
  assert.deepEqual(colors.withSteered({...running}, running, report), {...running, ...look});
  const scene = {...running, points: [{hue: 77, strength: 1, light: 1}]};
  assert.equal(colors.withSteered(scene, running, report), scene);
  for (const [mine, theirs] of [[{...running, source: 'theme'}, report], [running, {...report, source: 'theme'}], [running, null], [null, report]]) {
    assert.equal(colors.withSteered(mine, running, theirs), mine);
  }
});
