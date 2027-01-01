// The Library's small pictures of scenes (programs/scene_picture.js), on the generated catalog.
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import * as fft from '../../matrix_controller/static/js/programs/fft.js';
import {SIZE, colorAt, pictureOf} from '../../matrix_controller/static/js/programs/scene_picture.js';

const {structure: info} = JSON.parse(readFileSync(new URL('../../matrix_controller/static/fft_catalog.json', import.meta.url)));
const layer = (type, more = {}, visible = true) => ({name: type, visible, layer_type: type,
  settings: {...fft.defaultSettings(fft.descriptorFor(info, type)), ...more}});
const red = [{position: 0, color: [200, 0, 0]}, {position: 1, color: [200, 0, 0]}];
const draw = (...layers) => pictureOf(layers, () => [red]);
const lit = pixels => pixels.filter((value, index) => index % 4 === 0 && value > 0).length;

test('every layer type has a picture, the same each time, and a hidden layer none', () => {
  for (const {layer_type: type} of fft.layerTypes(info)) {
    const pixels = draw(layer(type));
    assert.equal(pixels.length, SIZE * SIZE * 4);
    assert.ok(lit(pixels) > 60, type);
    assert.deepEqual(pixels, draw(layer(type)));
    assert.equal(lit(draw(layer(type, {}, false))), 0);
  }
  assert.equal(lit(draw({name: 'x', visible: true, layer_type: 'gone', settings: {}})), 0);
});

test('a picture shows the brightness, the range, and which layer is on top', () => {
  const top = pixels => Math.max(...pixels.filter((_value, index) => index % 4 === 0));
  assert.deepEqual([top(draw(layer('current-bars'))), top(draw(layer('current-bars', {brightness: 0.5})))], [200, 100]);
  assert.notDeepEqual(draw(layer('current-bars')), draw(layer('current-bars', {min_freq: 2000})));
  assert.deepEqual(draw(layer('current-bars'), layer('album-art')), draw(layer('album-art')));
});

test('a color between two stops is between them', () => {
  const stops = [{position: 0.2, color: [0, 0, 0]}, {position: 0.6, color: [100, 40, 0]}];
  assert.deepEqual([0, 0.4, 1].map(place => colorAt(stops, place).map(Math.round)), [[0, 0, 0], [50, 20, 0], [100, 40, 0]]);
});
