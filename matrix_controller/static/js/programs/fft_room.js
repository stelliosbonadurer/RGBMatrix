// The room's noise and what it makes of a layer's noise floor (ADR-0030). Pure, so
// node --test covers it; fft_noise_floor.js listens, sends, and draws.
//
// A reading is GET /api/v1/runtime/noise: `room` as [hz, decibels in 1 Hz] pairs over the
// whole range, and `layers`, each layer's levels (or null) before its floor. Layers that run
// get a floor from their own levels, as they are. For a layer that doesn't yet, its
// levels are worked out from the room.

import {
  GRAPH_FIELDS, NOISE_CALIBRATION_PERCENTILE, NOTES, calibratedFloorCurve, interp, projectionLayout,
} from './fft_layout.js';

const LONGEST_WINDOW = 8192;
const HANN_BINS = 1.5; // how wide one FFT bin of a Hann window hears, in bins of that window
const MEAN_DB = -1.05; // the mean level of noise, under its root mean square
const NOTES_DB = -1; // the peaks that the notes read, against all of the noise
const OVERTONES_FROM_HZ = 1000; // core/notes.py: above it notes count less
const STEPS = 48; // parts a range is added up in

const decibels = power => 10 * Math.log10(power);
const power = level => 10 ** (level / 10);
const has = (descriptor, name) => Boolean(descriptor?.fields?.some(field => field.name === name));

// What a layer's floor is: 'curve' for frequency bars, 'flat' for notes and for the ranges
// of Music automata, which share one number, or null for a layer without one.
export function floorKind(descriptor, settings) {
  if (!has(descriptor, GRAPH_FIELDS.floor)) return null;
  return has(descriptor, GRAPH_FIELDS.floorPoints) && settings[GRAPH_FIELDS.scale] !== NOTES ? 'curve' : 'flat';
}

// One layer's floor settings from its levels in each reading, by the rule of "Calibrate layer", and
// whether the background changed meanwhile: {floor, unstable}, or null without any reading.
// `context` is the bars' {sampleRate, fftSize, numBars}.
function floorFrom(readings, kind, settings, context) {
  const count = readings.find(Array.isArray)?.length || 0;
  const positions = kind === 'curve'
    ? projectionLayout(settings.min_freq, settings.max_freq, settings.weight_points,
      context.sampleRate, context.fftSize, context.numBars, settings.frequency_scale)?.positions
    : Array.from({length: count}, (_item, index) => index / Math.max(1, count - 1));
  if (!positions) return null;
  const windows = readings.filter(Array.isArray).map(levels => levels.map(mean => (mean === null ? null : {mean})));
  const fit = calibratedFloorCurve(windows, positions);
  if (!fit) return null;
  const floor = kind === 'curve'
    ? {[GRAPH_FIELDS.floor]: fit.base, [GRAPH_FIELDS.floorPoints]: fit.points}
    // One number for all of them: what keeps the loudest quiet.
    : {[GRAPH_FIELDS.floor]: Math.ceil(Math.max(...fit.targets))};
  return {floor, unstable: fit.unstable};
}

// {floor, unstable} for a layer that runs, or null.
export function measuredFloor(readings, layer, descriptor, context) {
  const kind = floorKind(descriptor, layer.settings);
  return kind && floorFrom(readings.map(reading => reading.layers?.[layer.layer_id]), kind, layer.settings, context);
}

// The room that gets saved, as [hz, level] pairs: what nine readings of ten stay under.
export function roomFrom(readings) {
  const byHz = new Map();
  for (const {room} of readings) {
    for (const [hz, level] of room || []) {
      if (!byHz.has(hz)) byHz.set(hz, []);
      byHz.get(hz).push(level);
    }
  }
  const hertz = [...byHz.keys()].sort((a, b) => a - b);
  return hertz.map(hz => {
    const levels = byHz.get(hz).sort((a, b) => a - b);
    return [hz, levels[Math.ceil(NOISE_CALIBRATION_PERCENTILE * levels.length) - 1]];
  });
}

// The samples that the layer's analysis hears a frequency with; `analyzer` is the page's launch settings.
function windowAt(hz, settings, analyzer, sampleRate) {
  const own = settings.analysis_method && settings.analysis_method !== 'shared';
  const [method, samples, cycles] = own
    ? [settings.analysis_method, settings.analysis_window, settings.window_cycles]
    : [analyzer.method, analyzer.window, analyzer.cycles];
  return method === 'per_frequency' ? Math.min(LONGEST_WINDOW, Number(cycles) * sampleRate / hz) : Number(samples);
}

// The floor for a layer that hasn't run, from the saved room's `bands`; null without a floor or a room.
export function estimatedFloor(bands, layer, descriptor, context, analyzer) {
  const {settings} = layer;
  const kind = floorKind(descriptor, settings);
  if (!kind || !bands?.length) return null;
  const xp = bands.map(([hz]) => Math.log(hz));
  const fp = bands.map(([, level]) => level);
  const density = hz => interp(Math.log(hz), xp, fp);
  // The energy from one frequency to another, as a level.
  const energy = (low, high, weight = () => 1) => {
    const step = (high - low) / STEPS;
    let sum = 0;
    for (let at = low + step / 2; at < high; at += step) sum += power(density(at)) * weight(at) * step;
    return decibels(sum);
  };
  const notes = (low, high) =>
    energy(low, high, hz => Math.min(1, OVERTONES_FROM_HZ / hz) ** 2) - decibels(12) + NOTES_DB;
  let levels;
  if (has(descriptor, 'faction_ranges')) {
    levels = settings.based_on === 'notes' ? [notes(80, 2000)]
      : settings.faction_ranges.slice(0, settings.factions).map(({low, high}) => energy(low, high));
  } else if (kind === 'flat') {
    levels = [notes(settings.min_freq, settings.max_freq)];
  } else {
    const layout = projectionLayout(settings.min_freq, settings.max_freq, settings.weight_points,
      context.sampleRate, context.fftSize, context.numBars, settings.frequency_scale);
    if (!layout) return null;
    levels = layout.centers.map((hz, bar) => {
      const width = layout.binCounts[bar] * layout.binHz;
      if (!width) return null;
      const heard = HANN_BINS * context.sampleRate / windowAt(hz, settings, analyzer, context.sampleRate);
      if (settings.aggregation === 'band_energy') return density(hz) + decibels(width);
      return density(hz) + decibels(heard) +
        (settings.aggregation === 'max' ? decibels(Math.log(Math.max(1, width / heard)) + 1) : MEAN_DB);
    });
  }
  return floorFrom([levels], kind, settings, context)?.floor ?? null;
}

// Whether two settings of a layer have the same levels before the floor, so that one floor fits both.
const HEARING = [
  GRAPH_FIELDS.min, GRAPH_FIELDS.max, GRAPH_FIELDS.scale, 'aggregation', 'analysis_method', 'analysis_window',
  'window_cycles', 'based_on', 'factions', 'faction_ranges', 'note_window', 'range_window',
];
export const hearsTheSame = (a, b) => HEARING.every(name => JSON.stringify(a[name]) === JSON.stringify(b[name]));

// A day and time in the phone's own words, for when the room was measured.
export const measuredAt = (seconds, now = new Date()) => {
  const when = new Date(seconds * 1000);
  const time = when.toLocaleTimeString([], {hour: '2-digit', minute: '2-digit'});
  return when.toDateString() === now.toDateString() ? `today at ${time}`
    : `${when.toLocaleDateString([], {day: 'numeric', month: 'short'})} at ${time}`;
};
