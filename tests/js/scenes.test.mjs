// Between the library and a structure (programs/scenes.js), on the generated catalog.
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import * as fft from '../../matrix_controller/static/js/programs/fft.js';
import * as rules from '../../matrix_controller/static/js/programs/library.js';
import * as scenes from '../../matrix_controller/static/js/programs/scenes.js';

const {structure: info} = JSON.parse(readFileSync(new URL('../../matrix_controller/static/fft_catalog.json', import.meta.url)));
const BACKEND = 'direct';
const [model] = info.layers;
const bars = (more = {}) => ({layer_type: model.layer_type, settings: {...structuredClone(model.settings), ...more}});
const colors = (more = {}) => ({...structuredClone(info.colors), source: 'map', ...more});
const keep = (layer, options) => scenes.layerContent(layer, info, BACKEND, options);
const mood = (id, name, one, moods = []) => ({id, name, folder: '', colors: one, moods});
const at = hue => colors({points: [{hue, strength: 0.9, light: 0.8}]});
const library = {
  revision: 1,
  layers: [{id: 'l1', name: 'Bass', folder: '', ...keep(bars({gain: 2}))}, {id: 'l2', name: 'Mine', folder: '', ...keep(bars({noise_floor_from: 'own', noise_floor_dbfs: -50}))}],
  moods: [mood('m1', 'Warm', at(40), ['m2', 'm3']), mood('m2', 'Cold', at(250)), mood('m3', 'Sea', colors({source: 'theme'}))],
  scenes: [],
};
const same = scenes.comparer(library, info, BACKEND);
const link = (name, from, content, kind = 'layers') => ({name, visible: true, ...rules.linkTo(library, kind, from, content, same)});

test('a layer is saved without the floor that the room gives it, and the room never edits it', () => {
  const saved = library.layers[0].settings;
  assert.ok(!('noise_floor_dbfs' in saved) && !('floor_points' in saved) && saved.noise_floor_from === 'room');
  assert.equal(library.layers[1].settings.noise_floor_dbfs, -50);
  const measured = bars({gain: 2, noise_floor_dbfs: -81, floor_points: [{position: 0, offset_db: 4}]});
  assert.equal(rules.stateOf(link('a', 'l1', measured)), 'linked');
  assert.equal(rules.stateOf(link('a', 'l1', bars({gain: 3}))), 'edited');
  assert.equal(rules.stateOf(link('a', 'l1', bars({gain: 2, noise_floor_from: 'own'}))), 'edited');
  assert.equal(rules.stateOf(link('a', 'l2', bars({noise_floor_from: 'own', noise_floor_dbfs: -51}))), 'edited');
  assert.equal(rules.stateOf(link('a', null, measured)), 'own');
  assert.equal(rules.stateOf(link('a', 'gone', measured)), 'own'); // deleted elsewhere
});

test('a setting that came after the layer was saved is no edit, nor is the order of points', () => {
  const {gain: _gain, ...older} = keep(bars()).settings;
  assert.ok(same('layers', {layer_type: model.layer_type, settings: older}, bars()));
  const points = [{position: 0, weight: 1}, {position: 1, weight: 2}];
  assert.ok(same('layers', bars({weight_points: points}), bars({weight_points: points.toReversed()})));
});

test('what the output fixes is saved as it was before', () => {
  const backend = 'pillow-bulk';
  const {brightness: fixed} = fft.constraintsFor(fft.descriptorFor(info, model.layer_type), backend);
  const layer = bars({brightness: fixed});
  const saved = options => scenes.layerContent(layer, info, backend, options).settings.brightness;
  assert.equal(saved({unlocked: {brightness: 0.4}}), 0.4);
  assert.equal(saved({saved: bars({brightness: 0.3})}), 0.3);
  assert.equal(saved({saved: bars({brightness: 0.3}), unlocked: {brightness: 0.4}}), 0.4);
  assert.equal(saved(), fixed);
  assert.ok(scenes.comparer(library, info, backend)('layers', bars({brightness: 0.3}), layer)); // both show the same there
});

test('a mood keeps which moods its big moments go to, and its colors are alike but for rounding', () => {
  const running = scenes.moodColors(library, library.moods[0], info).colors;
  assert.deepEqual(running.music_moods.map(({name}) => name), ['Cold']); // one from a theme has no place to go to
  assert.deepEqual(Object.keys(running.music_moods[0]).sort(), ['name', ...info.capabilities.colors.look].sort());
  const content = scenes.moodContent(library, running, info);
  assert.deepEqual(content.moods, ['m2']);
  assert.ok(!('music_moods' in content.colors));
  assert.ok(same('moods', library.moods[0], content));
  assert.ok(same('moods', library.moods[0], {...content, colors: at(40.003)}));
  assert.ok(!same('moods', library.moods[0], {...content, moods: []}));
  assert.ok(!same('moods', library.moods[0], {...content, colors: at(41)}));
  // Renamed since, or not saved here at all.
  const [entry] = running.music_moods;
  assert.equal(scenes.moodOfEntry(library, {...entry, name: 'Ice'}, info).id, 'm2');
  assert.equal(scenes.moodOfEntry(library, {...entry, name: 'Ice', points: [{hue: 3, strength: 1, light: 1}]}, info), null);
});

test('a scene is edited by what belongs to it, and is the same again when that is set back', () => {
  const scene = {output_backend: BACKEND, layers: [link('a', 'l1', bars({gain: 2})), link('b', null, bars())],
    mood: rules.linkTo(library, 'moods', 'm2', {colors: at(250), moods: []}, same)};
  const is = change => rules.sameScene(library, scene, {...scene, ...change}, same);
  const first = change => ({layers: [{...scene.layers[0], ...change}, scene.layers[1]]});
  assert.ok(is({}));
  assert.ok(is(first({own: bars({gain: 2})}))); // a version of its own that is the same
  for (const change of [{layers: scene.layers.toReversed()}, {layers: scene.layers.slice(1)}, first({name: 'c'}), first({visible: false}),
    first({own: bars({gain: 4})}), first({from: 'l2'}), {mood: null}, {mood: {from: 'm1', own: null}}, {output_backend: 'pillow-bulk'}]) {
    assert.ok(!is(change), JSON.stringify(change).slice(0, 80));
  }
});

test('the draft of a scene has its links, without layers of a type that is gone', () => {
  const scene = {output_backend: BACKEND, mood: {from: 'm1', own: null}, layers: [
    {name: 'old', visible: true, from: null, own: {layer_type: 'gone', settings: {}}},
    {name: 'a', visible: false, from: 'l1', own: null}, {name: 'b', visible: true, from: null, own: keep(bars({gain: 5}))}]};
  const draft = scenes.sceneDraft(library, scene, info);
  assert.deepEqual(draft.layers.map(({layer_id: name, visible, settings}) => [name, visible, settings.gain]), [['a', false, 2], ['b', true, 5]]);
  assert.deepEqual(draft.from, ['l1', null]);
  assert.deepEqual(draft.changes.droppedTypes, ['gone']);
  assert.deepEqual(draft.changes.filled, []); // the room's floor isn't missing
  assert.equal(draft.colors.points[0].hue, 40);
  assert.equal(draft.colors.music_moods.length, 1);
  assert.equal(scenes.sceneDraft(library, {...scene, mood: null}, info).colors.source, info.capabilities.colors.fields.find(({name}) => name === 'source').default);
});

test('what runs is a scene with its links worked out, and the built-in one is its own', () => {
  const layers = [{...bars({gain: 2}), layer_id: ' low ', visible: true}, {...bars({gain: 7}), layer_id: 'high', visible: false}];
  const now = scenes.sceneOf(library, info, {backend: BACKEND, layers, colors: at(40)},
    {mood: 'm2', layer: ({layer_id: name}) => (name === ' low ' ? 'l1' : undefined)}, same);
  assert.deepEqual(now.layers.map(link => [link.name, link.visible, rules.stateOf(link)]), [['low', true, 'linked'], ['high', false, 'own']]);
  assert.equal(rules.stateOf(now.mood), 'edited');
  const builtIn = scenes.defaultScene(library, info, info);
  assert.deepEqual([builtIn.layers.map(rules.stateOf), rules.stateOf(builtIn.mood)], [['own'], 'own']);
  assert.ok(rules.sameScene(library, builtIn, scenes.defaultScene(library, info, info), same));
});

test('a theme is used where it shows: not behind a switch that is off, nor by colors from the wheel', () => {
  const saved = {
    layers: [{name: 'shows', ...keep(bars({theme: 'aurora'}))}, {name: 'off', ...keep(bars({particle_theme: 'aurora', rotation_themes: ['aurora']}))},
      {name: 'rotates', ...keep(bars({rotation_enabled: true, rotation_themes: ['warm', 'aurora']}))}],
    moods: [{name: 'wheel', colors: colors({theme: 'aurora'})}, {name: 'theme', colors: colors({source: 'theme', theme: 'aurora'})},
      {name: 'rotation off', colors: colors({source: 'theme', rotation_themes: ['aurora']})}],
    scenes: [{name: 'follows', layers: [{from: 'l1', own: null}], mood: {from: 'm1', own: null}},
      {name: 'own', layers: [{from: 'l1', own: bars({theme: 'aurora'})}], mood: null},
      {name: 'own mood', layers: [], mood: {from: null, own: {colors: colors({source: 'theme', theme: 'aurora'})}}}],
  };
  const uses = scenes.themeUses(saved, 'aurora', info);
  assert.deepEqual(Object.values(uses).map(items => items.map(({name}) => name)), [['shows', 'rotates'], ['theme'], ['own', 'own mood']]);
  assert.deepEqual(scenes.themeUsers(saved, 'aurora', info), ['shows (layer)', 'rotates (layer)', 'theme (mood)', 'own (scene)', 'own mood (scene)']);
});

test('a layer has the stops of its themes, with Color 1 to 4 from the mood', () => {
  const ocean = [{position: 0, color: [0, 0, 9]}, {position: 1, color: [9, 9, 9]}];
  const find = scenes.stopsWith(at(40), info, () => ocean);
  assert.equal(find('ocean'), ocean);
  assert.notDeepEqual(find('display_color_1'), ocean);
  assert.deepEqual(scenes.themeOf(bars({theme: 'ocean'}), info), ['ocean']);
  assert.deepEqual(scenes.themeOf({layer_type: 'gone', settings: {theme: 'ocean'}}, info), []);
  const automata = {layer_type: 'music-automata', settings: fft.defaultSettings(fft.descriptorFor(info, 'music-automata'))};
  assert.deepEqual(scenes.themeOf(automata, info), ['display_color_1', 'display_color_2', 'display_color_3']);
});
