// The room's noise and the floors made from it (ADR-0030), run by tests/test_web_pages.py.
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';

import * as fft from '../../matrix_controller/static/js/programs/fft.js';
import * as layoutRules from '../../matrix_controller/static/js/programs/fft_layout.js';
import * as rules from '../../matrix_controller/static/js/programs/fft_room.js';

const {structure} = JSON.parse(readFileSync(new URL('../../matrix_controller/static/fft_catalog.json', import.meta.url)));
const descriptor = type => fft.descriptorFor(structure, type);
const layer = (type, changes = {}) =>
  ({layer_id: 'one', settings: {...fft.defaultSettings(descriptor(type)), ...changes}});
const context = {sampleRate: 44100, fftSize: 8192, numBars: 64};
const analyzer = {method: 'overlapping', window: 1024, cycles: 16};
const MARGIN = layoutRules.NOISE_CALIBRATION_MARGIN_DB;
const near = (actual, expected, tolerance = 1) =>
  assert.ok(Math.abs(actual - expected) <= tolerance, `${actual}, not ${expected}`);
const flatRoom = level => [[20, level], [20000, level]];
const floorsOf = (floor, settings) => layoutRules.floorCurve(
  layoutRules.projectionLayout(settings.min_freq, settings.max_freq, settings.weight_points,
    context.sampleRate, context.fftSize, context.numBars, settings.frequency_scale).positions,
  floor.noise_floor_dbfs, floor.floor_points);
const estimate = (item, type, bands, launch = analyzer) =>
  rules.estimatedFloor(bands, item, descriptor(type), context, launch);

test('bars get a curve, notes and Music automata one number, and other layers none', () => {
  assert.equal(rules.floorKind(descriptor('current-bars'), layer('current-bars').settings), 'curve');
  assert.equal(rules.floorKind(descriptor('current-bars'), {frequency_scale: 'notes'}), 'flat');
  assert.equal(rules.floorKind(descriptor('music-automata'), layer('music-automata').settings), 'flat');
  for (const type of ['clock', 'album-art']) {
    assert.equal(rules.floorKind(descriptor(type), layer(type).settings), null);
    assert.equal(estimate(layer(type), type, flatRoom(-100)), null);
  }
  assert.equal(rules.floorKind(undefined, {}), null);
});

test('a running layer gets its floor from its own levels', () => {
  const bars = layer('current-bars');
  const readings = Array.from({length: 40}, () => ({layers: {one: Array.from({length: 64}, (_bar, bar) => (bar < 32 ? -60 : -80))}}));
  const {floor, unstable} = rules.measuredFloor(readings, bars, descriptor('current-bars'), context);
  assert.equal(unstable, false);
  const curve = floorsOf(floor, bars.settings);
  near(curve[5], -60 + MARGIN, 1.5);
  near(curve[60], -80 + MARGIN, 1.5);
  const ranges = Array.from({length: 40}, () => ({layers: {one: [-58.4, null, -75]}}));
  assert.deepEqual(rules.measuredFloor(ranges, layer('music-automata'), descriptor('music-automata'), context),
    {floor: {noise_floor_dbfs: Math.ceil(-58.4 + MARGIN)}, unstable: false});
  // The same curve and the same warning as "Calibrate layer" gives for these levels.
  const talking = Array.from({length: 40}, (_reading, index) => ({layers: {one: Array.from({length: 64}, () => (index % 4 ? -80 : -50))}}));
  const {positions} = layoutRules.projectionLayout(100, 6300, bars.settings.weight_points, 44100, 8192, 64);
  const fit = layoutRules.calibratedFloorCurve(talking.map(({layers}) => layers.one.map(mean => ({mean}))), positions);
  assert.deepEqual(rules.measuredFloor(talking, bars, descriptor('current-bars'), context),
    {floor: {noise_floor_dbfs: fit.base, floor_points: fit.points}, unstable: true});
  // Nothing heard, the layer isn't in the readings, or another number of bars.
  const silent = [{layers: {one: new Array(64).fill(null)}}];
  for (const empty of [[], [{layers: {}}], silent, ranges]) {
    assert.equal(rules.measuredFloor(empty, bars, descriptor('current-bars'), context), null);
  }
});

test('the room is what nine readings of ten stay under', () => {
  const steady = Array.from({length: 40}, (_reading, index) => ({room: [[1000, -100 + (index % 10) * 0.1], [50, -90]]}));
  assert.deepEqual(rules.roomFrom(steady), [[50, -90], [1000, -99.2]]);
  assert.deepEqual(rules.roomFrom([]), []);
  // A band that only some readings have doesn't shift the others.
  assert.deepEqual(rules.roomFrom([{room: [[50, -90], [100, -95]]}, {room: [[100, -95]]}]), [[50, -90], [100, -95]]);
});

test('a floor made from the room follows the bars\' kind and the window', () => {
  const bars = layer('current-bars');
  // In 1 Hz, and a bin of 1024 samples hears 64.6 Hz: +18.1 dB, and -1.05 for the mean.
  const mean = floorsOf(estimate(bars, 'current-bars', flatRoom(-110)), bars.settings);
  for (const floor of mean) near(floor, -110 + 18.1 - 1.05 + MARGIN, 1.5);
  // A window four times as long hears a quarter of the noise.
  const long = layer('current-bars', {analysis_method: 'overlapping', analysis_window: '4096'});
  near(floorsOf(estimate(long, 'current-bars', flatRoom(-110)), long.settings)[30], mean[30] - 6, 1.1);
  // With a window per frequency, high bars hear more of it than low ones.
  const cycles = floorsOf(estimate(bars, 'current-bars', flatRoom(-110), {method: 'per_frequency', window: 8192, cycles: 16}), bars.settings);
  near(cycles[63] - cycles[20], 10 * Math.log10((6300 / 100) ** (43 / 64)), 2);
  // Energy bars: the bar's own width, whatever the window.
  const energy = layer('current-bars', {aggregation: 'band_energy'});
  const layout = layoutRules.projectionLayout(100, 6300, energy.settings.weight_points, 44100, 8192, 64);
  near(floorsOf(estimate(energy, 'current-bars', flatRoom(-110)), energy.settings)[60],
    -110 + 10 * Math.log10(layout.binCounts[60] * layout.binHz) + MARGIN, 1.6);
  assert.ok(floorsOf(estimate(layer('current-bars', {aggregation: 'max'}), 'current-bars', flatRoom(-110)), bars.settings)[60] > mean[60] + 4);
});

test('a short window hears a hum in the bars beside it too', () => {
  const room = [[20, -110], [55, -110], [60, -80], [65, -110], [20000, -110]];
  const at = (window, hz) => {
    const bars = layer('current-bars', {min_freq: 50, max_freq: 1000, aggregation: 'band_energy',
      analysis_method: 'overlapping', analysis_window: window});
    const {centers} = layoutRules.projectionLayout(50, 1000, bars.settings.weight_points, 44100, 8192, 64);
    const near80 = centers.reduce((best, center, bar) => (Math.abs(center - hz) < Math.abs(centers[best] - hz) ? bar : best), 0);
    return floorsOf(estimate(bars, 'current-bars', room), bars.settings)[near80];
  };
  assert.ok(at('2048', 81) > at('8192', 81) + 6, `${at('2048', 81)} against ${at('8192', 81)}`);
  near(at('2048', 500), at('8192', 500), 1.5);
});

test('Music automata takes the loudest of its ranges, and only of the factions it has', () => {
  const room = [[20, -80], [250, -80], [260, -110], [20000, -110]];
  const ranges = [{low: 2000, high: 10000}, {low: 300, high: 600}, {low: 50, high: 200}];
  const two = estimate(layer('music-automata', {based_on: 'ranges', factions: 2, faction_ranges: ranges}), 'music-automata', room);
  near(two.noise_floor_dbfs, -110 + 10 * Math.log10(8000) + MARGIN);
  const three = estimate(layer('music-automata', {based_on: 'ranges', factions: 3, faction_ranges: ranges}), 'music-automata', room);
  assert.ok(three.noise_floor_dbfs > two.noise_floor_dbfs + 5);
  assert.ok(Number.isInteger(estimate(layer('music-automata', {based_on: 'notes'}), 'music-automata', room).noise_floor_dbfs));
});

test('digital silence and a loud room stay inside what a floor can be', () => {
  for (const [level, expected] of [[-190, -120], [0, -20]]) {
    assert.equal(estimate(layer('music-automata'), 'music-automata', flatRoom(level)).noise_floor_dbfs, expected);
    const bars = layer('current-bars');
    for (const floor of floorsOf(estimate(bars, 'current-bars', flatRoom(level)), bars.settings)) near(floor, expected, 0);
  }
  for (const none of [null, undefined, []]) assert.equal(estimate(layer('current-bars'), 'current-bars', none), null);
});

test('one floor fits two layers only when they hear the same', () => {
  const same = (a, b, launch = analyzer) => rules.hearing(a, analyzer) === rules.hearing(b, launch);
  const {settings} = layer('music-automata');
  assert.ok(same(settings, {...settings, speed: 20, noise_floor_dbfs: -40, noise_floor_from: 'own'}));
  assert.ok(!same(settings, {...settings, faction_ranges: []}));
  const bars = layer('current-bars').settings;
  assert.ok(same(bars, {...bars, weight_points: [], floor_points: []}));
  assert.ok(!same(bars, {...bars, max_freq: 200}));
  // The shared window counts for a layer that uses it, and the source for all.
  const longer = {...analyzer, window: 4096};
  const own = {...bars, analysis_method: 'overlapping', analysis_window: '2048'};
  assert.ok(!same(bars, bars, longer));
  assert.ok(same(own, own, longer));
  assert.ok(!same(own, own, {...analyzer, source: 'bluetooth'}));
});

test('a floor from the room is the running layer\'s where that hears the same, or made for it', () => {
  const type = 'current-bars';
  const item = changes => ({...layer(type, changes), layer_type: type});
  const measured = {noise_floor_dbfs: -71, floor_points: [{position: 0, offset_db: 2}]};
  const room = {bands: flatRoom(-110), context, analyzer, running: {layers: [item(measured)], analyzer}};
  const floor = (changes, extra = {}) => rules.roomFloor(item(changes), descriptor(type), {...room, ...extra});
  const made = estimate(layer(type), type, flatRoom(-110));
  assert.equal(fft.defaultSettings(descriptor(type)).noise_floor_from, 'room');
  assert.deepEqual(floor({gain: 2}), measured);
  assert.deepEqual(floor({max_freq: 200}), estimate(layer(type, {max_freq: 200}), type, flatRoom(-110)));
  // What runs was measured with another window, has its own floor, or is another type.
  assert.deepEqual(floor({}, {running: {layers: [item(measured)], analyzer: {...analyzer, window: 4096}}}), made);
  assert.deepEqual(floor({}, {running: {layers: [item({...measured, noise_floor_from: 'own'})], analyzer}}), made);
  assert.deepEqual(floor({}, {running: {layers: [{...item(measured), layer_type: 'music-automata'}], analyzer}}), made);
  assert.deepEqual(floor({}, {running: undefined}), made);
  // It stays as it is: its own, or no room was measured.
  assert.equal(floor({noise_floor_from: 'own'}), null);
  assert.equal(floor({max_freq: 200}, {bands: undefined}), null);
  assert.equal(rules.roomFloor({...layer('clock'), layer_type: 'clock'}, descriptor('clock'), room), null);
});
