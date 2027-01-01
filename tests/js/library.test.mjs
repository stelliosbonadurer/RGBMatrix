// The library's links, run by tests/test_web_pages.py.
import test from 'node:test';
import assert from 'node:assert/strict';

import * as rules from '../../matrix_controller/static/js/programs/library.js';

const bars = {layer_type: 'current-bars', settings: {gain: 1}};
const edited = {layer_type: 'current-bars', settings: {gain: 2}};
const look = {colors: {hue: 20}, moods: ['m2']};
const layer = (name, from, own = null) => ({name, visible: true, from, own});
const scene = (name, layers, mood = null) => ({id: name, name, folder: '', description: '', output_backend: 'direct', layers, mood});
const library = {
  revision: 3,
  layers: [{id: 'l1', name: 'Bass', folder: 'Bars', ...bars}, {id: 'l2', name: 'Rain', folder: '', ...bars}],
  moods: [{id: 'm1', name: 'Desert', folder: '', ...look}, {id: 'm2', name: 'Night', folder: '', colors: {hue: 200}, moods: []}],
  scenes: [
    scene('follows', [layer('one', 'l1'), layer('two', 'l1', edited)], {from: 'm1', own: null}),
    scene('edited', [layer('one', 'l1', edited)], {from: 'm1', own: {colors: {hue: 30}, moods: []}}),
    scene('alone', [{...layer('one', null, edited), visible: false}]),
  ],
};
const names = items => items.map(item => item.name);

test('a scene shows what its links lead to', () => {
  const [follows, , alone] = library.scenes;
  const shown = rules.followed(library, follows);
  assert.deepEqual(shown, {
    output_backend: 'direct',
    layers: [{name: 'one', visible: true, ...bars}, {name: 'two', visible: true, ...edited}],
    mood: look,
  });
  shown.layers[0].settings.gain = 9;
  assert.equal(library.layers[0].settings.gain, 1);
  assert.deepEqual(rules.followed(library, alone), {
    output_backend: 'direct', layers: [{name: 'one', visible: false, ...edited}], mood: null});
});

test('an Update names the scenes that change and those that do not', () => {
  const inLayers = rules.usedIn(library, 'layers', 'l1');
  assert.deepEqual([names(inLayers.following), names(inLayers.edited), inLayers.moods], [['follows'], ['edited'], []]);
  const mood = rules.usedIn(library, 'moods', 'm1');
  assert.deepEqual([names(mood.following), names(mood.edited)], [['follows'], ['edited']]);
  const next = rules.usedIn(library, 'moods', 'm2');
  assert.deepEqual([next.following, next.edited, names(next.moods)], [[], [], ['Desert']]);
  assert.deepEqual(rules.usedIn(library, 'layers', 'l2'), {following: [], edited: [], moods: []});
});

test('folders are by name, and what is in none comes last', () => {
  const items = [['b', 'Warm'], ['x', ''], ['a', 'Warm'], ['c', 'bars']].map(([name, folder]) => ({name, folder}));
  assert.deepEqual(rules.byFolder(items).map(({folder, items: inside}) => [folder, names(inside)]),
    [['bars', ['c']], ['Warm', ['a', 'b']], ['', ['x']]]);
  assert.deepEqual(rules.byFolder([]), []);
});
