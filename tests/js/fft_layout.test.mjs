// Evolvi Music layer graph rules (web-control-refactor M5 slice 2), run by
// tests/test_web_pages.py.
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';

import * as fft from '../../matrix_controller/static/js/programs/fft.js';
import * as rules from '../../matrix_controller/static/js/programs/fft_layout.js';

const read = path => JSON.parse(readFileSync(new URL(path, import.meta.url)));
const fixture = read('../fixtures/projection_layout_vectors.json');
const catalog = read('../../matrix_controller/static/fft_catalog.json');
const close = (actual, expected, tolerance, message) =>
  assert.ok(Math.abs(actual - expected) <= tolerance, `${message}: ${actual} vs ${expected}`);

test('projectionLayout matches the Python formula on every fixture case (criterion 1)', () => {
  assert.ok(fixture.cases.length >= 7);
  // Log cases carry no frequency_scale; undefined takes the 'log' default.
  assert.ok(fixture.cases.some(entry => entry.input.frequency_scale === 'linear'));
  for (const item of fixture.cases) {
    const input = item.input;
    const layout = rules.projectionLayout(input.min_freq, input.max_freq, input.weight_points,
      input.sample_rate, input.fft_size, input.num_bars, input.frequency_scale);
    assert.equal(layout.edges.length, item.edges.length, input.name);
    layout.edges.forEach((edge, index) =>
      close(edge, item.edges[index], 1e-12 * item.edges[index], `${input.name} edge ${index}`));
    layout.weights.forEach((weight, index) =>
      close(weight, item.weights[index], 1e-12, `${input.name} weight ${index}`));
    assert.deepEqual(layout.binCounts, item.bin_counts, input.name);
  }
});

test('the narrow fixture range has bars with no FFT bin', () => {
  const item = fixture.cases.find(entry => entry.input.name === 'narrow-range-with-empty-bars');
  const input = item.input;
  const layout = rules.projectionLayout(input.min_freq, input.max_freq, input.weight_points,
    input.sample_rate, input.fft_size, input.num_bars);
  assert.equal(rules.emptyBars(layout), item.bin_counts.filter(count => count === 0).length);
  assert.ok(rules.emptyBars(layout) > 0);
});

test('linear spacing follows D-019 and fills the bass range (fft-frequency-projection M2)', () => {
  const item = fixture.cases.find(entry => entry.input.name === 'linear-bass-range-has-no-empty-bars');
  const input = item.input;
  const layout = rules.projectionLayout(input.min_freq, input.max_freq, input.weight_points,
    input.sample_rate, input.fft_size, input.num_bars, 'linear');
  assert.equal(rules.emptyBars(layout), 0);
  const log = rules.projectionLayout(input.min_freq, input.max_freq, input.weight_points,
    input.sample_rate, input.fft_size, input.num_bars, 'log');
  assert.equal(rules.emptyBars(log), 17);
  const width = (input.max_freq - input.min_freq) / input.num_bars;
  layout.edges.slice(1).forEach((edge, index) =>
    close(edge - layout.edges[index], width, 1e-9, `linear bar ${index} width`));
  layout.positions.forEach((position, index) =>
    close(position, (layout.centers[index] - input.min_freq) / (input.max_freq - input.min_freq), 1e-15,
      `linear position ${index}`));
  assert.deepEqual([...rules.FREQUENCY_SCALES], ['log', 'linear']);
});

test('projectionLayout refuses inputs that make no layout', () => {
  const points = [{position: 0, weight: 1}];
  assert.equal(rules.projectionLayout(500, 500, points, 44100, 8192, 64), null);
  assert.equal(rules.projectionLayout(0, 500, points, 44100, 8192, 64), null);
  assert.equal(rules.projectionLayout(100, 500, [], 44100, 8192, 64), null);
  assert.equal(rules.projectionLayout(100, 500, points, null, 8192, 64), null);
  assert.equal(rules.projectionLayout(100, 500, points, 44100, 8192, 64, 'mel'), null);
});

test('binContext uses the snapshot while it is the current run, else assumes (criterion 2)', () => {
  const catalogLayout = catalog.structure.bin_layout;
  const snapshotLayout = {...catalogLayout, sample_rate: 48000, num_bars: 128};
  const live = rules.binContext({snapshotLayout, catalogLayout, assumedUntilLaunch: catalog.assumed_until_launch});
  assert.deepEqual([live.sampleRate, live.fftSize, live.numBars, live.assumed.size], [48000, 8192, 128, 0]);

  const switched = rules.binContext({snapshotLayout, catalogLayout, sourceChanged: true});
  assert.equal(switched.sampleRate, 44100);
  assert.deepEqual([...switched.assumed], ['sample_rate']);

  const before = rules.binContext({catalogLayout, assumedUntilLaunch: catalog.assumed_until_launch,
    matrixValues: {led_cols: 32, led_chain: 3}});
  assert.deepEqual([before.sampleRate, before.fftSize, before.numBars], [44100, 8192, 96]);
  assert.deepEqual([...before.assumed].sort(), ['num_bars', 'sample_rate']);

  // Before a run the rate is assumed even if the catalog stopped saying so.
  assert.ok(rules.binContext({catalogLayout}).assumed.has('sample_rate'));
  for (const matrixValues of [null, {led_cols: 64}, {led_cols: 0, led_chain: 1}, {led_cols: '64', led_chain: 1}]) {
    const fallback = rules.binContext({catalogLayout, assumedUntilLaunch: catalog.assumed_until_launch, matrixValues});
    assert.equal(fallback.numBars, catalogLayout.num_bars, JSON.stringify(matrixValues));
  }
  assert.equal(rules.nyquistOf(before), 22050);
  assert.equal(rules.nyquistOf(rules.binContext()), null);
});

test('the scales invert', () => {
  const strip = rules.stripScale(400, 100, 6300, 22050);
  assert.deepEqual([strip.low, strip.high], [20, 22050]);
  for (const frequency of [20, 100, 1234, 22050]) close(strip.f(strip.x(frequency)), frequency, 1e-9 * frequency, 'strip');
  const wide = rules.stripScale(400, 10, 30000, 22050);
  assert.deepEqual([wide.low, wide.high], [10, 30000]);

  const detail = rules.detailScale(400);
  for (const weight of [0.1, 0.45, 1, 10, 100]) close(detail.w(detail.y(weight)), weight, 1e-9 * weight, 'detail');
  assert.equal(detail.w(detail.y(0)), 0);
  assert.equal(detail.y(0.05), detail.logBottom);
  close(detail.p(detail.x(0.37)), 0.37, 1e-12, 'position');

  // The floor graph: the detail graph's x, linear dBFS on y (D-031).
  const floor = rules.floorGraphScale(400);
  assert.deepEqual([floor.left, floor.right], [detail.left, detail.right]);
  for (const position of [0, 0.37, 1]) assert.equal(floor.x(position), detail.x(position));
  for (const value of [-120, -65, -42.5, -20]) close(floor.db(floor.y(value)), value, 1e-9, 'floor');
  assert.equal(floor.y(-120), floor.bottom);
  assert.equal(floor.y(-20), floor.top);
  assert.equal(floor.y(-200), floor.bottom); // clamped to the axis
  close(floor.y(-70), (floor.top + floor.bottom) / 2, 1e-9, 'floor midpoint');
  // The noise floor's tab sits in the margin, out of reach of a point at 0.
  assert.ok(floor.baseX > 0 && floor.left - floor.baseX >= 16);
});

test('range ends drag within 20 Hz to Nyquist at 3 significant figures (criterion 3)', () => {
  const range = {minFreq: 100, maxFreq: 6300, top: 22050};
  assert.deepEqual(rules.setMin(123.456, range), {min_freq: 123});
  assert.deepEqual(rules.setMin(5, range), {min_freq: 20});
  assert.deepEqual(rules.setMin(9000, range), {min_freq: 6000});
  assert.deepEqual(rules.setMax(30000, range), {max_freq: 22050}); // never rounded up past Nyquist
  assert.deepEqual(rules.setMax(50, range), {max_freq: 105});
  assert.deepEqual(rules.setMax(7777, range), {max_freq: 7780});
  // The order wins over the strip's ends.
  assert.deepEqual(rules.setMin(10, {minFreq: 5, maxFreq: 18}), {min_freq: 17.1});
  assert.equal(rules.setMax(30000, {minFreq: 22000, top: 22050}).max_freq, 22050);
  // Rounding never breaks the 1.05 ratio: it rounds inward at the bound.
  assert.deepEqual(rules.setMax(10, {minFreq: 1003, top: 22050}), {max_freq: 1060});
  assert.deepEqual(rules.setMin(99999, {maxFreq: 6310}), {min_freq: 6000});
  // `top` is the field's maximum when that is below Nyquist (a 96 kHz source).
  assert.deepEqual(rules.setMax(60000, {minFreq: 100, top: 24000}), {max_freq: 24000});
  // Min Hz at or above `top` leaves Max Hz alone.
  assert.deepEqual(rules.setMax(30000, {minFreq: 23000, top: 22050}), {});
  assert.deepEqual(rules.setMax(30000, {minFreq: 1000}), {max_freq: 30000});
});

test('sig3Toward rounds inward past floating-point noise only', () => {
  assert.equal(rules.sig3Toward(6009.52, -1), 6000);
  assert.equal(rules.sig3Toward(1053.15, 1), 1060);
  assert.equal(rules.sig3Toward(100 * 1.05, 1), 105); // 105.00000000000001
  assert.equal(rules.sig3Toward(17.1428, -1), 17.1);
  assert.equal(rules.sig3Toward(99.96, -1), 99.9);
});

test('the band slides at a constant ratio and stops at the strip ends', () => {
  const range = {minFreq: 100, maxFreq: 1000, top: 22050};
  assert.deepEqual(rules.slideRange(Math.log10(2), range), {min_freq: 200, max_freq: 2000});
  assert.deepEqual(rules.slideRange(-3, range), {min_freq: 20, max_freq: 200});
  const top = rules.slideRange(3, range);
  assert.equal(top.max_freq, 22050);
  close(top.min_freq, 2205, 5, 'min at the top');
  // A range already outside may stay but not move further out.
  assert.deepEqual(rules.slideRange(-1, {minFreq: 10, maxFreq: 100, top: 22050}), {min_freq: 10, max_freq: 100});
  assert.deepEqual(rules.slideRange(1, {minFreq: 1000, maxFreq: 24000, top: 22050}), {min_freq: 1000, max_freq: 24000});
});

test('arrow keys nudge range ends by a semitone, or an octave with Shift', () => {
  const range = {minFreq: 100, maxFreq: 6300, top: 22050};
  assert.deepEqual(rules.nudgeRange('min', true, false, range), {min_freq: 106});
  assert.deepEqual(rules.nudgeRange('min', false, true, range), {min_freq: 50});
  assert.deepEqual(rules.nudgeRange('max', true, true, range), {max_freq: 12600});
  assert.deepEqual(rules.nudgeRange('band', true, true, range), {min_freq: 200, max_freq: 12600});
  assert.deepEqual(rules.nudgeRange('other', true, true, range), {});
});

test('the noise floor tab drags and nudges on the floor axis (criterion 5, D-031)', () => {
  // Whole dB on a drag; 1 dB, or 5 with Shift, on a nudge; inside -120 to -20.
  const floor = rules.floorGraphScale(400);
  assert.equal(rules.dragBase(floor.bottom + 50, floor), -120);
  assert.equal(rules.dragBase(floor.top - 50, floor), -20);
  assert.equal(rules.dragBase(floor.y(-64.6), floor), -65);
  assert.equal(rules.nudgeBase(-65, true, false), -64);
  assert.equal(rules.nudgeBase(-65, false, true), -70);
  assert.equal(rules.nudgeBase(-22, true, true), -20);
  assert.equal(rules.nudgeBase(-119.5, false, false), -120);
  assert.equal(rules.GRAPH_FIELDS.floor, 'noise_floor_dbfs');
  assert.equal(rules.GRAPH_FIELDS.floorPoints, 'floor_points');
  assert.deepEqual({...rules.POINT_FIELDS}, {weight_points: 'weight', floor_points: 'offset_db'});
});

test('floorCurve matches the Python floor on every fixture floor case (M5 criterion 6)', () => {
  assert.equal(fixture.floor_cases.length, 4);
  for (const item of fixture.floor_cases) {
    const input = item.input;
    const layout = rules.projectionLayout(input.min_freq, input.max_freq, [{position: 0, weight: 1}],
      input.sample_rate, input.fft_size, input.num_bars, input.frequency_scale);
    const floors = rules.floorCurve(layout.positions, input.noise_floor_dbfs, input.floor_points);
    assert.equal(floors.length, item.floor_dbfs.length, input.name);
    floors.forEach((value, index) => close(value, item.floor_dbfs[index], 1e-9, `${input.name} bar ${index}`));
  }
  // Both clamps and a flat floor are exercised.
  const all = fixture.floor_cases.flatMap(item => item.floor_dbfs);
  assert.ok(all.includes(-20) && all.includes(-120));
  // No points is flat at the base, like one point at 0 dB.
  assert.deepEqual(rules.floorCurve([0, 0.5, 1], -65, []), [-65, -65, -65]);
  assert.deepEqual(rules.floorCurve([0, 0.5, 1], -65, [{position: 0.3, offset_db: 0}]), [-65, -65, -65]);
});

// 40 quarter-second windows of `count` bars; `level(bar, window)` is each mean.
const calibrationWindows = (count, level, length = 40) =>
  Array.from({length}, (_unused, w) => Array.from({length: count}, (_bar, b) => {
    const mean = level(b, w);
    return mean === null ? null : {mean, peak: mean + 6};
  }));
const evenPositions = count => Array.from({length: count}, (_unused, index) => (index + 0.5) / count);
const fittedFloor = (fit, positions) => rules.floorCurve(positions, fit.base, fit.points);
const MARGIN = rules.NOISE_CALIBRATION_MARGIN_DB;

test('calibration gives every bar its own target and fits a curve at or near it (auto-noise-floor D-004)', () => {
  const positions = evenPositions(64);
  // Broadband noise falling from -60 to -90 dBFS, with a steady hum in bar 5.
  const level = (b, w) => (b === 5 ? -48 : -60 - 30 * b / 63) + (w % 4) * 0.5;
  const fit = rules.calibratedFloorCurve(calibrationWindows(64, level), positions);
  assert.equal(fit.samples, 40);
  assert.equal(fit.unstable, false);
  assert.equal(fit.clamped, false);
  assert.ok(fit.points.length >= 3 && fit.points.length <= 16, `${fit.points.length} points`);
  // The 90th percentile of 0, 0.5, 1, 1.5 dB ripple is +1.5, plus the headroom.
  assert.equal(fit.targets[0], -60 + 1.5 + MARGIN);
  const floor = fittedFloor(fit, positions);
  fit.targets.forEach((target, index) => {
    assert.ok(floor[index] >= target - rules.NOISE_CALIBRATION_FIT_DB - 1e-9, `bar ${index} under its target`);
  });
  // The hum keeps its own point instead of being smoothed away.
  assert.ok(floor[5] >= -48 + 1.5 + MARGIN - rules.NOISE_CALIBRATION_FIT_DB);
  assert.ok(floor[20] < floor[5] - 10);
  // Base is the targets' median; points are whole dB and sorted, positions 3 decimals.
  assert.ok(Number.isInteger(fit.base));
  for (const point of fit.points) {
    assert.ok(Number.isInteger(point.offset_db) && point.offset_db >= -100 && point.offset_db <= 100);
    assert.equal(point.position, Math.round(point.position * 1000) / 1000);
  }
  assert.deepEqual(fit.points.map(point => point.position), [...fit.points.map(point => point.position)].sort((a, b) => a - b));
});

test('flat noise needs few points, and one loud window does not move the 90th percentile', () => {
  const positions = evenPositions(64);
  const fit = rules.calibratedFloorCurve(calibrationWindows(64, (_b, w) => (w === 7 ? -30 : -70)), positions);
  assert.equal(fit.base, -70 + MARGIN);
  assert.ok(fit.points.length <= 2);
  assert.ok(fit.points.every(point => point.offset_db === 0));
  assert.equal(fit.unstable, false);
});

test('calibration warns when background changes during the recording', () => {
  const positions = evenPositions(16);
  const noisy = rules.calibratedFloorCurve(calibrationWindows(16, (_b, w) => (w % 5 === 0 ? -40 : -70)), positions);
  assert.equal(noisy.unstable, true);
  const wandering = rules.calibratedFloorCurve(calibrationWindows(16, (_b, w) => -80 + (w % 10) * 2), positions);
  assert.equal(wandering.unstable, true);
});

test('empty bars follow their neighbors, and mismatched or empty readings give no curve', () => {
  const positions = evenPositions(8);
  const fit = rules.calibratedFloorCurve(calibrationWindows(8, b => (b === 0 || b === 3 ? null : -70)), positions);
  assert.equal(fit.targets[0], -70 + MARGIN);
  assert.equal(fit.targets[3], -70 + MARGIN);
  assert.equal(rules.calibratedFloorCurve([], positions), null);
  assert.equal(rules.calibratedFloorCurve(calibrationWindows(7, () => -70), positions), null);
  assert.equal(rules.calibratedFloorCurve(calibrationWindows(8, () => null), positions), null);
  assert.equal(rules.calibratedFloorCurve(calibrationWindows(8, () => -70), []), null);
});

test('a 90 dB span fits without lifting the quiet bars (auto-noise-floor D-008)', () => {
  const positions = evenPositions(32);
  const fit = rules.calibratedFloorCurve(calibrationWindows(32, b => (b < 16 ? -25 : -115)), positions);
  assert.equal(fit.clamped, false);
  const floor = fittedFloor(fit, positions);
  assert.ok(floor[0] >= Math.min(-20, -25 + MARGIN) - rules.NOISE_CALIBRATION_FIT_DB, `loud bar floor ${floor[0]}`);
  assert.ok(floor[31] <= -115 + MARGIN + rules.NOISE_CALIBRATION_OVER_DB, `quiet bar floor ${floor[31]}`);
  // Targets clamp to the floor axis.
  const loud = rules.calibratedFloorCurve(calibrationWindows(4, () => -10), evenPositions(4));
  assert.ok(loud.targets.every(value => value === -20));
  assert.equal(loud.base, -20);
});

test('floor points drag and nudge in whole dB within the offsets and the axis (criterion 8, D-031, auto-noise-floor D-008)', () => {
  // ±100 dB spans the whole axis, so the axis is what bounds a point.
  assert.deepEqual(rules.offsetBounds(-65), {low: -55, high: 45});
  assert.deepEqual(rules.offsetBounds(-30), {low: -90, high: 10});
  assert.deepEqual(rules.offsetBounds(-110), {low: -10, high: 90});
  assert.deepEqual(rules.offsetBounds(-65.5), {low: -54, high: 45});
  assert.deepEqual(rules.offsetBounds(-25.5), {low: -94, high: 5});
  assert.deepEqual(rules.offsetBounds(-120), {low: 0, high: 100});
  const points = [{id: 1, position: 0, offset_db: 0}, {id: 2, position: 0.5, offset_db: 3}];
  const bounds = rules.pointBounds(points, 2);
  assert.deepEqual(rules.dragFloorPoint(0.6666, -58.6, -65, bounds), {position: 0.667, offset_db: 6});
  assert.deepEqual(rules.dragFloorPoint(0.5, -10, -65, bounds), {position: 0.5, offset_db: 45});
  assert.deepEqual(rules.dragFloorPoint(0.5, -10, -30, bounds), {position: 0.5, offset_db: 10});
  assert.deepEqual(rules.dragFloorPoint(0.5, -200, -110, bounds), {position: 0.5, offset_db: -10});
  assert.deepEqual(rules.dragFloorPoint(0.0, -65.2, -65, bounds), {position: 0.001, offset_db: 0});
  const point = points[1];
  assert.deepEqual(rules.nudgeFloorPoint(point, 'ArrowUp', false, bounds, -65), {position: 0.5, offset_db: 4});
  assert.deepEqual(rules.nudgeFloorPoint(point, 'ArrowDown', true, bounds, -65), {position: 0.5, offset_db: -2});
  assert.deepEqual(rules.nudgeFloorPoint(point, 'ArrowUp', true, bounds, -25), {position: 0.5, offset_db: 5});
  assert.deepEqual(rules.nudgeFloorPoint(point, 'ArrowRight', false, bounds, -65), {position: 0.51, offset_db: 3});
  assert.deepEqual(rules.nudgeFloorPoint(point, 'ArrowLeft', true, bounds, -65), {position: 0.4, offset_db: 3});
  assert.equal(rules.nudgeFloorPoint(point, 'Enter', false, bounds, -65), null);
  // A typed offset of +0.5 nudges in 1 dB steps from where it is.
  assert.deepEqual(rules.nudgeFloorPoint({position: 0.2, offset_db: 0.5}, 'ArrowDown', false, bounds, -65),
    {position: 0.2, offset_db: -0.5});
});

test('a scale switch converts floor points like weight points (M5 criterion 9, D-014)', () => {
  const floor = [{position: 0, offset_db: 6}, {position: 0.3, offset_db: -4}, {position: 1, offset_db: 2}];
  const weights = [{position: 0, weight: 1}, {position: 0.3, weight: 2}, {position: 1, weight: 3}];
  const convertedFloor = rules.convertPoints(floor, 100, 6300, 'log', 'linear');
  const convertedWeights = rules.convertPoints(weights, 100, 6300, 'log', 'linear');
  assert.deepEqual(convertedFloor.map(point => point.position), convertedWeights.map(point => point.position));
  assert.deepEqual(convertedFloor.map(point => point.offset_db), [6, -4, 2]);
  assert.deepEqual(floor[1], {position: 0.3, offset_db: -4}); // the input is unchanged
});

test('a dragged point stays between its neighbors (criterion 6)', () => {
  const points = [{id: 1, position: 0, weight: 1}, {id: 2, position: 0.5, weight: 2}, {id: 3, position: 0.4, weight: 3}];
  assert.deepEqual(rules.pointBounds(points, 2), {low: 0.401, high: 1});
  assert.deepEqual(rules.pointBounds(points, 3), {low: 0.001, high: 0.499});
  assert.deepEqual(rules.pointBounds(points, 1), {low: 0, high: 0.399});
  const bounds = rules.pointBounds(points, 3);
  assert.deepEqual(rules.dragPoint(0.9, 3.14159, bounds), {position: 0.499, weight: 3.14});
  assert.deepEqual(rules.dragPoint(0.12345, 0, bounds), {position: 0.123, weight: 0});
  assert.deepEqual(rules.dragPoint(-1, 500, bounds), {position: 0.001, weight: 100});
  assert.deepEqual(rules.dragPoint(0.2, 0.01, bounds), {position: 0.2, weight: 0.1});
  // Neighbors typed under 0.002 apart leave no room: the point keeps its place.
  const tight = [{id: 1, position: 0.5}, {id: 2, position: 0.5005}, {id: 3, position: 0.501}];
  const tightBounds = rules.pointBounds(tight, 2);
  assert.ok(tightBounds.low > tightBounds.high);
  assert.deepEqual(rules.dragPoint(0.7, 1, tightBounds, 0.5005), {position: 0.5005, weight: 1});
  assert.deepEqual(rules.nudgePoint({position: 0.5005, weight: 1}, 'ArrowRight', false, tightBounds),
    {position: 0.5005, weight: 1});
});

test('arrow keys nudge points; other keys are not used', () => {
  const bounds = {low: 0, high: 0.5};
  const point = {position: 0.3, weight: 1};
  assert.deepEqual(rules.nudgePoint(point, 'ArrowRight', false, bounds), {position: 0.31, weight: 1});
  assert.deepEqual(rules.nudgePoint(point, 'ArrowRight', true, bounds), {position: 0.4, weight: 1});
  assert.deepEqual(rules.nudgePoint({position: 0.45, weight: 1}, 'ArrowRight', true, bounds), {position: 0.5, weight: 1});
  assert.deepEqual(rules.nudgePoint(point, 'ArrowLeft', true, bounds), {position: 0.2, weight: 1});
  assert.deepEqual(rules.nudgePoint(point, 'ArrowUp', false, bounds), {position: 0.3, weight: 1.1});
  assert.deepEqual(rules.nudgePoint(point, 'ArrowDown', true, bounds), {position: 0.3, weight: 0.5});
  assert.deepEqual(rules.nudgePoint({position: 0.3, weight: 0}, 'ArrowUp', false, bounds), {position: 0.3, weight: 0.1});
  assert.deepEqual(rules.nudgePoint({position: 0.3, weight: 0.105}, 'ArrowDown', false, bounds), {position: 0.3, weight: 0});
  assert.deepEqual(rules.nudgePoint({position: 0.3, weight: 90}, 'ArrowUp', true, bounds), {position: 0.3, weight: 100});
  assert.equal(rules.nudgePoint(point, 'Enter', false, bounds), null);
});

test('Max Hz above Nyquist is an error with a known rate and a warning when assumed (D-069)', () => {
  const known = {sampleRate: 44100, assumed: new Set()};
  const assumed = {sampleRate: 44100, assumed: new Set(['sample_rate'])};
  assert.equal(fft.nyquistIssue(22050, known), null); // the server refuses only a higher value
  assert.equal(fft.nyquistIssue(6300, assumed), null);
  const error = fft.nyquistIssue(22051, known, 'Max Hz');
  assert.equal(error.level, 'error');
  assert.match(error.message, /Max Hz must be at most 22,050 Hz/);
  const warning = fft.nyquistIssue(24000, assumed);
  assert.equal(warning.level, 'warning');
  assert.match(warning.message, /22,050 Hz.*assumed 44\.1 kHz/);
  assert.equal(fft.nyquistIssue(Number.NaN, known), null);
  assert.equal(fft.nyquistIssue(24000, {sampleRate: null, assumed: new Set()}), null);
});

test('axis ticks are 1-2-5 steps', () => {
  assert.deepEqual(rules.NICE_HZ.slice(0, 6), [1, 2, 5, 10, 20, 50]);
  assert.equal(rules.NICE_HZ.at(-1), 50000);
  assert.deepEqual([20, 500, 1000, 20000].map(rules.hzTick), ['20', '500', '1k', '20k']);
});

// ---- fft-frequency-projection M3: the scale-aware graph and editor ---------------

const scaleOf = input => input.frequency_scale ?? 'log';

test('Hz and positions follow the Python layout on every fixture case (M3 criterion 1)', () => {
  for (const item of fixture.cases) {
    const input = item.input;
    const scale = scaleOf(input);
    const xp = item.canonical_weight_points.map(point => point.position);
    const fp = item.canonical_weight_points.map(point => point.weight);
    for (let index = 0; index < item.edges.length - 1; index += 1) {
      const center = (item.edges[index] + item.edges[index + 1]) / 2; // Python's center
      const position = rules.positionAt(center, input.min_freq, input.max_freq, scale);
      // Python's weight at Python's position pins the position.
      close(rules.interp(position, xp, fp), item.weights[index], 1e-12, `${input.name} weight ${index}`);
      close(rules.hzAt(position, input.min_freq, input.max_freq, scale), center, 1e-9 * center,
        `${input.name} Hz ${index}`);
    }
  }
  assert.ok(Number.isNaN(rules.hzAt(0.5, 100, 200, 'mel')));
  assert.ok(Number.isNaN(rules.positionAt(150, 100, 200, null)));
  assert.equal(rules.GRAPH_FIELDS.scale, 'frequency_scale');
});

const withIds = positions => positions.map((position, index) => ({id: index + 1, position, weight: index + 0.5}));
const positionsOf = points => points.map(point => point.position);

test('a scale switch keeps each point\'s Hz with the fewest decimals (D-014, D-028)', () => {
  const points = withIds([0, 0.1, 0.3, 0.6, 1]);
  const linear = rules.convertPoints(points, 100, 6300, 'log', 'linear');
  assert.deepEqual(positionsOf(linear), [0, 0.00828, 0.03977, 0.1776, 1]);
  assert.deepEqual(linear.map(point => [point.id, point.weight]), points.map(point => [point.id, point.weight]));
  assert.deepEqual(positionsOf(points), [0, 0.1, 0.3, 0.6, 1], 'the input is unchanged');
  assert.deepEqual(positionsOf(rules.convertPoints(linear, 100, 6300, 'linear', 'log')), [0, 0.1, 0.3, 0.6, 1]);
  linear.forEach((point, index) => {
    const before = rules.hzAt(points[index].position, 100, 6300, 'log');
    close(rules.hzAt(point.position, 100, 6300, 'linear'), before, 0.0005 * before, `point ${index} Hz`);
  });
  // 3 decimals would put this point on 0, a duplicate the runtime refuses.
  assert.deepEqual(positionsOf(rules.convertPoints(withIds([0, 0.01, 1]), 20, 20000, 'log', 'linear')),
    [0, 0.000072, 1]);
  assert.deepEqual(positionsOf(rules.convertPoints(points, 100, 6300, 'log', 'log')), positionsOf(points));
});

test('converted points stay in order and leave unusable positions alone', () => {
  // Both points round to 0.03065 at 5 decimals and tie at 6, so they keep their exact values.
  const close2 = rules.convertPoints(withIds([0.5, 0.5000001]), 20, 20000, 'log', 'linear');
  assert.ok(close2[1].position > close2[0].position);
  assert.notEqual(close2[0].position, 0.03065);
  const odd = rules.convertPoints([{id: 1, position: Number.NaN, weight: 1}, {id: 2, position: 1.5, weight: 1},
    {id: 3, position: 0.5, weight: 1}], 100, 6300, 'log', 'linear');
  assert.ok(Number.isNaN(odd[0].position));
  assert.equal(odd[1].position, 1.5);
  assert.ok(odd[2].position > 0 && odd[2].position < 0.5);
  // A duplicate stays a duplicate, also where the order guard steps in (review finding 1).
  assert.deepEqual(positionsOf(rules.convertPoints(withIds([0, 0.3, 0.3, 1]), 100, 6300, 'log', 'linear')),
    [0, 0.03977, 0.03977, 1]);
  const tight = positionsOf(rules.convertPoints(withIds([0, 0.000096, 0.000096, 1]), 1182.35, 59981, 'log', 'linear'));
  assert.equal(tight[1], tight[2]);
  assert.ok(tight[1] > 0 && tight[1] < 1);
  assert.deepEqual(positionsOf(rules.convertPoints(withIds([0.2]), 100, 6300, 'log', 'mel')), [0.2]);
  assert.deepEqual(positionsOf(rules.convertPoints(withIds([0.2]), 100, 100, 'log', 'linear')), [0.2]);
  // Deterministic sweep: strictly increasing, within 0.05 % of the Hz, and back again.
  let seed = 7;
  const next = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  for (let trial = 0; trial < 400; trial += 1) {
    const low = [20, 50, 100, 200][trial % 4];
    const high = low * [1.5, 5, 63, 1000][Math.floor(trial / 4) % 4];
    const [from, to] = trial % 2 ? ['linear', 'log'] : ['log', 'linear'];
    const start = [...new Set([0, 1, ...Array.from({length: 6}, () => Math.round(next() * 1000) / 1000)])]
      .sort((a, b) => a - b);
    const moved = rules.convertPoints(withIds(start), low, high, from, to);
    moved.slice(1).forEach((point, index) => assert.ok(point.position > moved[index].position, `trial ${trial}`));
    moved.forEach((point, index) => {
      const frequency = rules.hzAt(start[index], low, high, from);
      close(rules.hzAt(point.position, low, high, to), frequency, 0.0005 * frequency, `trial ${trial} point ${index}`);
    });
    // Back again: the same position, or at most one 0.001 step from it (D-028).
    const back = positionsOf(rules.convertPoints(moved, low, high, to, from));
    back.forEach((position, index) => close(position, start[index], 0.001 + 1e-12, `trial ${trial} back ${index}`));
  }
});

test('linear detail ticks are multiples of one 1-2-5 step (D-027)', () => {
  // The graph also drops 6k: it is within 62 px of the 6.3k end label.
  assert.deepEqual(rules.linearTicks(100, 6300, 448), [1000, 2000, 3000, 4000, 5000, 6000]);
  assert.deepEqual(rules.linearTicks(20, 500, 448), [100, 200, 300, 400]);
  assert.deepEqual(rules.linearTicks(100, 105, 448), [101, 102, 103, 104]);
  assert.deepEqual(rules.linearTicks(1000, 1001, 30), []);
});

const weightsOf = points => points.map(point => point.weight);

test('the flat shape is every bar at 1, on any range', () => {
  for (const given of [['log', [100, 6300]], ['linear', null]]) {
    assert.deepEqual(new Set(weightsOf(rules.weightShape('flat', ...given, 'mean'))), new Set([1]));
  }
});

test('the balanced shape makes up for how loud music is along the range', () => {
  const of = (...given) => weightsOf(rules.weightShape('balanced', ...given));
  // Energy in equal parts of an octave: 4 dB at 100 Hz, 2 at 800, -8 at 6400.
  const energy = of('log', [100, 6400], 'band_energy');
  assert.deepEqual([energy[0], energy[2], energy[4]], [0.794, 1, 3.16]);
  // The mean loses 3 dB more an octave, and the maximum 2, over 3 octaves each way.
  const mean = of('log', [100, 6400], 'mean');
  assert.deepEqual([mean[0], mean[2], mean[4]], [0.282, 1, 8.91]);
  const max = of('log', [100, 6400], 'max');
  assert.ok(energy[4] < max[4] && max[4] < mean[4]);
  // Every bar of a linear layer holds as many bins, so there they are alike.
  assert.deepEqual(of('linear', [100, 6400], 'band_energy'), of('linear', [100, 6400], 'mean'));
  for (const weights of [energy, mean, max, of('log', [555, 6300], 'band_energy')]) {
    assert.deepEqual(weights, [...weights].sort((a, b) => a - b));
  }
});

test('on a linear layer the balanced points keep their Hz, and it needs a range', () => {
  const places = rules.weightShape('balanced', 'linear', [100, 1600], 'mean').map(point => point.position);
  assert.deepEqual(places.map(place => Math.round(100 + 1500 * place)), [100, 200, 400, 800, 1600]);
  assert.equal(rules.weightShape('balanced', 'log', null, 'mean'), null);
  assert.equal(rules.weightShape('balanced', 'linear', [500, 100], 'mean'), null);
});

test('the arrows move the curve up and to the left, or down and to the right', () => {
  const rising = [{position: 0, weight: 1}, {position: 0.5, weight: 2}, {position: 1, weight: 10}];
  // 3 dB is 1.41 times. The first place is now the curve at 0.05, and the last stays level.
  assert.deepEqual(rules.shiftWeights(rising, 1),
    [{position: 0, weight: 1.55}, {position: 0.45, weight: 2.83}, {position: 0.95, weight: 14.1}]);
  assert.deepEqual(rules.shiftWeights(rising, -1),
    [{position: 0.05, weight: 0.708}, {position: 0.55, weight: 1.42}, {position: 1, weight: 6.51}]);
});

test('a moved curve stays on the graph, with places of its own, and off stays off', () => {
  const given = rules.weightShape('balanced', 'log', [100, 6300], 'mean');
  for (let steps = -40; steps <= 40; steps += 1) {
    const moved = rules.shiftWeights(given, steps);
    assert.ok(moved.length >= 1 && moved.length <= given.length, `${steps}`);
    assert.equal(new Set(moved.map(point => point.position)).size, moved.length);
    for (const {position, weight} of moved) {
      assert.ok(position >= 0 && position <= 1 && weight >= rules.WEIGHT_AXIS[0] && weight <= rules.WEIGHT_AXIS[1], `${steps}`);
    }
  }
  assert.deepEqual(rules.shiftWeights([{position: 0.2, weight: 0}], 3), [{position: 0.05, weight: 0}]);
});

test('the widest range keeps the balanced weights on the graph', () => {
  const weights = weightsOf(rules.weightShape('balanced', 'log', [20, 22050], 'mean'));
  assert.ok(weights.every(weight => weight >= rules.WEIGHT_AXIS[0] && weight <= rules.WEIGHT_AXIS[1]), String(weights));
});

test('the hatching caption follows D-020', () => {
  assert.equal(rules.hatchCaption(0, 64, 5.383), '');
  const text = '45 of 64 bars are hatched: each is narrower than the 5.4 Hz spacing between FFT bins, ' +
    'so it holds no bin and measures nothing.';
  assert.equal(rules.hatchCaption(45, 64, 5.383), text);
  assert.equal(rules.hatchCaption(45, 64, 5.383, false), text);
  assert.equal(rules.hatchCaption(45, 64, 5.383, true),
    `${text} The rolling average can still light them on the panel from their neighbors.`);
});

test('the meter draws only for the running layout (fft-frequency-projection D-032)', () => {
  const applied = {min_freq: 100, max_freq: 6300, frequency_scale: 'log', aggregation: 'mean',
    noise_floor_dbfs: -65, floor_points: [{position: 0, offset_db: 0}], weight_points: []};
  assert.equal(rules.meterState(null, applied), 'unsent');
  assert.equal(rules.meterState(applied, {...applied}), 'live');
  // Floor and weight edits never hide it: levels are taken before both.
  assert.equal(rules.meterState(applied, {...applied, noise_floor_dbfs: -50,
    floor_points: [{position: 0.5, offset_db: 10}], weight_points: [{position: 0, weight: 3}]}), 'live');
  for (const [name, value] of [['min_freq', 120], ['max_freq', 5000], ['frequency_scale', 'linear'],
    ['aggregation', 'max']]) {
    assert.equal(rules.meterState(applied, {...applied, [name]: value}), 'changed', name);
  }
  assert.deepEqual([...rules.METER_FIELDS], ['min_freq', 'max_freq', 'frequency_scale', 'aggregation']);
  assert.equal(rules.METER_POLL_MS, 250);
  for (const state of ['live', 'changed', 'unsent']) assert.ok(rules.METER_NOTES[state]);
});

test('meter marks are a mean column and a peak tick per bar, held to the axis (D-033)', () => {
  const scale = rules.floorGraphScale(400);
  const count = 4;
  const width = (scale.right - scale.left) / count;
  const bars = [{peak: -40, mean: -60}, null, {peak: 0, mean: -150}, {peak: -70, mean: -70}];
  const marks = rules.meterMarks(bars, scale, count);
  assert.deepEqual(marks.map(mark => mark.index), [0, 2, 3]);
  const [first, clamped] = marks;
  assert.ok(Math.abs(first.column.width - width / 2) < 1e-9);
  assert.ok(Math.abs(first.column.x - (scale.left + width / 4)) < 1e-9);
  assert.equal(first.column.y, scale.y(-60));
  assert.equal(first.column.y + first.column.height, scale.bottom);
  assert.equal(first.tick.y, scale.y(-40));
  assert.ok(first.tick.x1 >= scale.left && first.tick.x2 <= scale.left + width);
  // Above -20 sits on the top edge; below -120 on the bottom.
  assert.equal(clamped.tick.y, scale.top);
  assert.equal(clamped.column.y, scale.bottom);
  assert.equal(clamped.column.height, 0);
  // A reading for another bar count, or none, draws nothing.
  assert.deepEqual(rules.meterMarks(bars, scale, 5), []);
  assert.deepEqual(rules.meterMarks(null, scale, 4), []);
  assert.deepEqual(rules.meterMarks([], scale, 0), []);
});
