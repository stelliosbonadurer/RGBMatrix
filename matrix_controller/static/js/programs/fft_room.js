// The room's noise and what it makes of a layer's noise floor (ADR-0030, ADR-0031). Pure, so
// node --test covers it; fft_noise_floor.js listens, sends, and draws.
//
// A reading is GET /api/v1/runtime/noise: `room` as [hz, decibels in 1 Hz] pairs over the
// whole range, and `layers`, each layer's levels (or null) before its floor. Layers that run
// get a floor from their own levels, as they are. For a layer that doesn't yet, its
// levels are worked out from the room.

import {
  GRAPH_FIELDS, NOISE_CALIBRATION_PERCENTILE, calibratedFloorCurve, interp, projectionLayout,
} from './fft_layout.js';

const LONGEST_WINDOW = 8192;
const HANN_BINS = 1.5; // how wide one FFT bin of a Hann window hears, in bins of that window
const MEAN_DB = -1.05; // the mean level of noise, under its root mean square
const NOTES_DB = -1; // the peaks that the notes read, against all of the noise
const OVERTONES_FROM_HZ = 1000; // core/notes.py: above it notes count less
const KEY = 2 ** (1 / 12); // from one key to the next
const STEPS = 48; // parts a range is added up in

// How much of a tone a Hann window hears this many of its bins away: [bins, part], adding up to 1.
// A short window spreads a hum over the frequencies beside it.
const SPREAD = (() => {
  const offsets = Array.from({length: 33}, (_item, index) => (index - 16) / 8);
  const heard = offsets.map(at => (at === 0 ? 1 : Math.abs(at) === 1 ? 0.25
    : (Math.sin(Math.PI * at) / (Math.PI * at * (1 - at * at))) ** 2));
  const all = heard.reduce((sum, part) => sum + part, 0);
  return offsets.map((at, index) => [at, heard[index] / all]);
})();

const decibels = power => 10 * Math.log10(power);
const power = level => 10 ** (level / 10);
const has = (descriptor, name) => Boolean(descriptor?.fields?.some(field => field.name === name));

// The layer keeps the floor that was set by hand, whatever the room.
export const ownFloor = settings => settings[GRAPH_FIELDS.floorFrom] === 'own';

const FLOOR_FIELDS = [GRAPH_FIELDS.floor, GRAPH_FIELDS.floorPoints];
export const floorOf = settings => Object.fromEntries(
  FLOOR_FIELDS.filter(name => Object.hasOwn(settings, name)).map(name => [name, settings[name]]));

// What a layer's floor is: 'curve' for Frequency Bars, 'flat' for Notes and Music Automata,
// where everything heard shares one number, or null for a layer without one.
export function floorKind(descriptor) {
  if (!has(descriptor, GRAPH_FIELDS.floor)) return null;
  return has(descriptor, GRAPH_FIELDS.floorPoints) ? 'curve' : 'flat';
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
  const kind = floorKind(descriptor);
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

// The [method, window, cycles] of the layer's own analysis, or the shared one from the page's launch settings.
function analysisOf(settings, analyzer) {
  const own = settings.analysis_method && settings.analysis_method !== 'shared';
  return own ? [settings.analysis_method, settings.analysis_window, settings.window_cycles]
    : [analyzer.method, analyzer.window, analyzer.cycles];
}

// The samples that the layer's analysis hears a frequency with.
function windowAt(hz, settings, analyzer, sampleRate) {
  const [method, samples, cycles] = analysisOf(settings, analyzer);
  return method === 'per_frequency' ? Math.min(LONGEST_WINDOW, Number(cycles) * sampleRate / hz) : Number(samples);
}

// The floor for a layer that hasn't run, from the saved room's `bands`; null without a floor or a room.
export function estimatedFloor(bands, layer, descriptor, context, analyzer) {
  const {settings} = layer;
  const kind = floorKind(descriptor);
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
  const keys = ({min_freq: low, max_freq: high, note_window: window}) => {
    const bin = context.sampleRate / Number(window);
    const found = [];
    for (let hz = low * KEY ** 0.5; hz < high; hz *= KEY) {
      const half = Math.max(hz * (KEY ** 0.5 - 1), bin * HANN_BINS / 2); // no key is narrower than one bin hears
      found.push(energy(Math.max(1, hz - half), hz + half, at => Math.min(1, OVERTONES_FROM_HZ / at) ** 2) + NOTES_DB);
    }
    return found;
  };
  let levels;
  if (has(descriptor, 'faction_ranges')) {
    levels = settings.based_on === 'notes' ? [notes(80, 2000)]
      : settings.faction_ranges.slice(0, settings.factions).map(({low, high}) => energy(low, high));
  } else if (kind === 'flat') {
    // The staff hears every key by itself, so the loudest key's noise sets its floor.
    levels = settings.display === 'staff' ? keys(settings) : [notes(settings.min_freq, settings.max_freq)];
  } else {
    const layout = projectionLayout(settings.min_freq, settings.max_freq, settings.weight_points,
      context.sampleRate, context.fftSize, context.numBars, settings.frequency_scale);
    if (!layout) return null;
    levels = layout.centers.map((hz, bar) => {
      const width = layout.binCounts[bar] * layout.binHz;
      if (!width) return null;
      const bin = context.sampleRate / windowAt(hz, settings, analyzer, context.sampleRate);
      const heard = HANN_BINS * bin;
      const level = decibels(SPREAD.reduce((sum, [at, part]) => sum + part * power(density(Math.max(1, Math.abs(hz + at * bin)))), 0));
      if (settings.aggregation === 'band_energy') return level + decibels(width);
      return level + decibels(heard) +
        (settings.aggregation === 'max' ? decibels(Math.log(Math.max(1, width / heard)) + 1) : MEAN_DB);
    });
  }
  return floorFrom([levels], kind, settings, context)?.floor ?? null;
}

// The same for any two layers of a type with the same levels before the floor, so that one floor
// fits both. `analyzer` is the launch settings, with the audio source.
const HEARING = [
  GRAPH_FIELDS.min, GRAPH_FIELDS.max, GRAPH_FIELDS.scale, 'aggregation', 'based_on', 'factions', 'faction_ranges',
  'note_window', 'range_window', 'display',
];
export const hearing = (settings, analyzer) => JSON.stringify([
  analyzer.source, analysisOf(settings, analyzer), HEARING.map(name => settings[name] ?? null)]);

// The floor that a layer has from the room, or null where it stays as it is: it's the layer's own, or no
// room was measured. `running` is {layers, analyzer}, what runs and with which launch settings. Where one
// of those hears the same, its floor is taken: that one was measured.
export function roomFloor(layer, descriptor, {running, bands, context, analyzer}) {
  const {settings, layer_type: type} = layer;
  if (ownFloor(settings) || !floorKind(descriptor)) return null;
  const heard = hearing(settings, analyzer);
  const same = running?.layers.find(other => other.layer_type === type && !ownFloor(other.settings) &&
    hearing(other.settings, running.analyzer) === heard);
  return same ? floorOf(same.settings) : estimatedFloor(bands, layer, descriptor, context, analyzer);
}

// A day and time in the phone's own words, for when the room was measured.
export const measuredAt = (seconds, now = new Date()) => {
  const when = new Date(seconds * 1000);
  const time = when.toLocaleTimeString([], {hour: '2-digit', minute: '2-digit'});
  return when.toDateString() === now.toDateString() ? `today at ${time}`
    : `${when.toLocaleDateString([], {day: 'numeric', month: 'short'})} at ${time}`;
};
