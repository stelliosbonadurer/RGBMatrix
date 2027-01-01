// Evolvi Music page rules (web-control-refactor M5 slice 1, D-049–D-066). Pure, so
// node --test covers it; fft_editor.js draws the page from it.
//
// A "structure" is the running snapshot's `structure` or the catalog file's
// (static/fft_catalog.json, D-049); both have the same shape. A draft layer is
// {uid, layer_id, layer_type, analyzer_id, visible, settings}; `uid` is the page's
// own handle and is never sent. Layers are kept in document (draw) order: the
// last one draws on top and is the top row of the list (D-054).

import {parseValue, sameValue} from '../model.js';
import {FREQUENCY_SCALES, convertPoints, hzAt} from './fft_layout.js';

export const id = 'fft';

export const NAME_MAX = 64;
export const LAYER_SECTION_STORAGE_KEY = 'rgbmatrix.music-fft.layer-sections.v1';
export const LAYER_SECTION_LIMIT = 8;
export const STALE_MESSAGE =
  'The layers were changed on another device. Reload the page to see them; nothing was sent.';

// ---- The structure's catalog -----------------------------------------------

export function layerTypes(structure) {
  return structure?.capabilities?.layer_types || [];
}

// What the pages call a type: its ID for one that has no name.
export const typeLabel = (structure, layerType) =>
  layerTypes(structure).find(item => item.layer_type === layerType)?.label || String(layerType);

export function descriptorFor(structure, layerType) {
  return layerTypes(structure).find(item => item.layer_type === layerType)?.settings || null;
}

// The analyzers a layer of `layerType` may read, in listed order: those whose
// type the layer type accepts (music-automata D-016). With no types to go by, all.
export function analyzerIdsFor(structure, layerType) {
  const analyzers = structure?.analyzers || [];
  const listed = structure?.available_analyzer_ids;
  const ids = Array.isArray(listed) && listed.length ? listed : analyzers.map(item => item.analyzer_id);
  const accepted = layerTypes(structure).find(item => item.layer_type === layerType)?.analyzer_types;
  const typeOf = new Map(analyzers.map(item => [item.analyzer_id, item.analyzer_type]));
  if (!Array.isArray(accepted) || !typeOf.size) return ids;
  return ids.filter(id => accepted.includes(typeOf.get(id)));
}

// pillow-bulk stays a qualification backend for tools/fft_layers.py and the Pi
// checks; the page doesn't offer it, so a scene stored with it loads as direct.
const PAGE_HIDDEN_BACKENDS = new Set(['pillow-bulk']);

export function outputBackends(structure) {
  const listed = structure?.capabilities?.output_backends;
  const offered = Array.isArray(listed) && listed.length
    ? listed
    : structure?.output_backend ? [structure.output_backend] : [];
  return offered.filter(name => !PAGE_HIDDEN_BACKENDS.has(name));
}

export function maxLayers(structure) {
  const limit = structure?.capabilities?.limits?.max_layers;
  return Number.isInteger(limit) ? limit : Infinity;
}

// The one analyzer's facts (D-009), and which of them are assumed until launch.
export function analyzerFacts(structure, assumed = []) {
  const settings = structure?.analyzers?.[0]?.settings || {};
  return {
    sampleRate: settings.sample_rate ?? null,
    fftSize: settings.fft_size ?? null,
    blockSize: settings.block_size ?? null,
    assumed: new Set(assumed),
  };
}

const SOURCE_LABELS = {'usb-mic': 'USB mic', bluetooth: 'Bluetooth phone'};
export const sourceLabel = choice => SOURCE_LABELS[choice] || choice;

export function formatHz(hz) {
  if (!Number.isFinite(hz)) return '?';
  if (hz >= 1000) return `${Number((hz / 1000).toPrecision(3))} kHz`;
  return `${Number(hz.toPrecision(3))} Hz`;
}

// ---- The analysis window (fft-analysis-window D-007, D-013) ------------------

// Analyzer settings are the launch options the Analyzer row edits: the source
// (D-050) and these. Each has a key in drafts and baselines, the launch parameter it
// is sent as, and its name in the page's text. A controller that doesn't list one
// gets no row for it and none is sent; its draft value is null.
export const ANALYZER_OPTIONS = [
  {key: 'window', name: 'analysis_window', label: 'analysis window'},
  {key: 'step', name: 'analysis_step', label: 'analysis step'},
  {key: 'method', name: 'analysis_method', label: 'analysis method'},
  {key: 'cycles', name: 'window_cycles', label: 'detail against speed'},
];

// The options this controller lists: key -> ParameterSpec.
export function analyzerSpecs(parameters) {
  const specs = {};
  for (const {key, name} of ANALYZER_OPTIONS) {
    const spec = parameters.find(parameter => parameter.name === name);
    if (spec) specs[key] = spec;
  }
  return specs;
}

// Every analyzer setting of a draft or a baseline, without the rest of it.
export function analyzerPart(draft) {
  const part = {source: draft.source ?? null};
  for (const {key} of ANALYZER_OPTIONS) part[key] = draft[key] ?? null;
  return part;
}

// Restore defaults puts back the specs' defaults (D-005).
export function analyzerDefaults(sourceSpec, specs) {
  const defaults = {source: sourceSpec?.default};
  for (const {key} of ANALYZER_OPTIONS) defaults[key] = specs[key]?.default;
  return analyzerPart(defaults);
}

// The analyzer settings a run was launched with: `fallback`'s where it names none.
export function analyzerLaunched(launched, specs, fallback) {
  const part = {source: launched?.audio_source ?? fallback.source};
  for (const {key, name} of ANALYZER_OPTIONS) {
    part[key] = specs[key] ? launched?.[name] ?? fallback[key] : null;
  }
  return analyzerPart(part);
}

// The analyzer settings (keys) that differ between two drafts.
export function analyzerChanges(a, b) {
  const [one, two] = [analyzerPart(a), analyzerPart(b)];
  return Object.keys(one).filter(key => one[key] !== two[key]);
}

// The launch options for `api.run` and the argv preview.
export function analyzerValues(draft, specs) {
  const values = {audio_source: draft.source};
  for (const {key, name} of ANALYZER_OPTIONS) if (specs[key]) values[name] = draft[key];
  return values;
}

const precise = number => Number(number.toPrecision(3));

// New samples between overlapping analyses on a controller too old to list a step,
// where it was always this. Separate windows move on by their own length.
export const HOP_SAMPLES = 512;

const METHOD_LABELS = {overlapping: 'Overlapping windows', separate: 'Separate windows', per_frequency: 'Window per frequency'};
export const methodLabel = method => METHOD_LABELS[method] || String(method);

// The help under each option is a list: {choice, text} for one of its choices, and
// {text} for what holds for all of them.
const relaunches = programName => ({text: `Changing it relaunches ${programName}.`});

// The bullets a controller's choices need: [name or null, text].
export function helpBullets(help, choices, label) {
  return help
    .filter(({choice}) => choice === undefined || choices.includes(choice))
    .map(({choice, text}) => [choice === undefined ? null : label(choice), text]);
}

export function methodHelp(programName) {
  return [
    {choice: 'overlapping', text: 'a new analysis after every step, reusing the sound before it. Smooth at every window length.'},
    {choice: 'separate', text: 'each analysis waits for a whole window of new sound, so long windows move in visible steps. Same frequency detail as overlapping.'},
    {choice: PER_FREQUENCY, text: 'long windows for bass, so close notes stay apart, and short ones for treble, so it reacts quickly. Overlaps too, and does the most work.'},
    relaunches(programName),
  ];
}

// A window per frequency holds `cycles` periods, within these sizes
// (core/frequency_windows.py).
export const PER_FREQUENCY = 'per_frequency';
const SHORTEST_WINDOW = 512;
const LONGEST_WINDOW = 8192;

// Whether the page shows an option: each method has settings it doesn't use.
export function analyzerOptionApplies(key, method) {
  if (key === 'cycles') return method === PER_FREQUENCY;
  if (key === 'window') return method !== PER_FREQUENCY;
  return true;
}

const CYCLE_LABELS = {8: 'Faster', 16: 'Balanced', 32: 'More detail'};
export const cyclesLabel = cycles => CYCLE_LABELS[cycles] ? `${CYCLE_LABELS[cycles]} · ${cycles} cycles` : `${cycles} cycles`;

// The line under the choices: where the longest window ends and the shortest begins.
export function cyclesLine(cycles, rate, {rateAssumed = false, step} = {}) {
  if (!Number.isFinite(cycles)) return '';
  if (!(Number.isFinite(rate) && rate > 0)) return `${cycles} periods of each frequency in its window.`;
  const edge = samples => formatHz((cycles * rate) / samples);
  return `${LONGEST_WINDOW} samples up to ${edge(LONGEST_WINDOW)}, shrinking to ${SHORTEST_WINDOW} from ` +
    `${edge(SHORTEST_WINDOW)} up, ${precise(rate / (step ?? HOP_SAMPLES))} analyses per second` +
    `${rateAssumed ? ' (rate assumed until launch)' : ''}.`;
}

export function cyclesHelp(programName) {
  return [
    {choice: 8, text: 'the shortest windows. Reacts soonest, with wider peaks.'},
    {choice: 16, text: 'between the two.'},
    {choice: 32, text: 'the longest windows. Tells nearby notes apart best, with narrower peaks, but reacts later.'},
    {text: 'Cycles are how many periods of a frequency its window holds.'},
    {text: 'Background noise reads higher where windows are shorter, so a noise floor may need adjusting.'},
    relaunches(programName),
  ];
}

export function stepHelp(programName) {
  return [
    {choice: 256, text: 'updates the picture more often, for twice the analysis work.'},
    {choice: 512, text: 'half as many updates, for less work.'},
    {text: 'The step is how much new sound arrives between analyses. It doesn\'t change the frequency detail.'},
    {text: 'Separate windows don\'t use it.'},
    relaunches(programName),
  ];
}

// One window of `samples` real samples at `rate` Hz: its length, how many analyses
// a second holds, and the frequency detail ≈ fs/N.
// Null without a usable rate.
export function windowTiming(samples, rate, {method, step} = {}) {
  if (!(Number.isFinite(samples) && samples > 0 && Number.isFinite(rate) && rate > 0)) return null;
  const hop = method === 'separate' ? samples : Math.min(samples, step ?? HOP_SAMPLES);
  return {ms: (1000 * samples) / rate, perSecond: rate / hop, detailHz: rate / samples};
}

const formatMs = ms => `${precise(ms)} ms`;

// A choice's label: "2048 · 46.4 ms", or just the samples without a rate.
export function windowChoiceLabel(samples, rate) {
  const timing = windowTiming(samples, rate);
  return timing ? `${samples} · ${formatMs(timing.ms)}` : String(samples);
}

// The line under the choices, for the draft's window.
export function windowLine(samples, rate, {rateAssumed = false, method, step} = {}) {
  const timing = windowTiming(samples, rate, {method, step});
  if (!timing) return Number.isFinite(samples) ? `${samples} samples per analysis.` : '';
  const text = `${samples} samples at ${formatHz(rate)}: ${formatMs(timing.ms)} per analysis, ` +
    `${precise(timing.perSecond)} analyses per second, frequency detail ≈ ${formatHz(timing.detailHz)}`;
  return `${text}${rateAssumed ? ' (rate assumed until launch)' : ''}.`;
}

// The read-only fact: "2048 samples · 46.4 ms", marked when it isn't the running
// window (D-013).
export function windowFact(samples, rate, {untilLaunch = false} = {}) {
  if (!Number.isFinite(samples)) return '—';
  const timing = windowTiming(samples, rate);
  const text = timing ? `${samples} samples · ${formatMs(timing.ms)}` : `${samples} samples`;
  return untilLaunch ? `${text} (until launch)` : text;
}

export function windowHelp(programName) {
  return [
    {choice: 512, text: 'reacts fastest. Nearby frequencies blur together.'},
    {choice: 1024, text: 'twice the detail of 512, still quick.'},
    {choice: 2048, text: 'a middle ground between detail and speed.'},
    {choice: 4096, text: 'narrow peaks. Short hits start to smear.'},
    {choice: 8192, text: 'the finest detail and the slowest to react.'},
    {text: 'The window is how much real sound each analysis looks at. Bars, frequency ranges, and weighting stay where they are.'},
    {text: 'The transform is always 8192 points; filling a shorter window with zeros smooths the picture but adds no detail.'},
    {text: 'With mean or max, background noise reads about 3 dB lower each time the window doubles, so a floor curve may need adjusting.'},
    relaunches(programName),
  ];
}

// ---- Draft layers ------------------------------------------------------------

const copy = value => (value === undefined ? undefined : JSON.parse(JSON.stringify(value)));

// The structure.set document (D-015): draw order, names trimmed, no page handles.
// `colors` are the display's shared ones, left out where the controller has none.
export function structureDocument(backend, layers, colors = null) {
  return {
    output_backend: backend,
    layers: layers.map(layer => ({
      layer_id: String(layer.layer_id).trim(),
      layer_type: layer.layer_type,
      analyzer_id: layer.analyzer_id,
      visible: layer.visible,
      settings: copy(layer.settings),
    })),
    ...(colors ? {colors: copy(colors)} : {}),
  };
}

// The list shows the top layer first (D-054): row r is document index n - 1 - r.
export const displayRows = layers => [...layers].reverse();
export const indexOfRow = (count, row) => count - 1 - row;

// Moves the layer at document index `index` by `delta` places in the document
// (+1 is one row up the list). Returns a new array; out-of-range moves are no-ops.
export function moveLayer(layers, index, delta) {
  const target = index + delta;
  if (index < 0 || index >= layers.length || target < 0 || target >= layers.length) return [...layers];
  const next = [...layers];
  const [layer] = next.splice(index, 1);
  next.splice(target, 0, layer);
  return next;
}

// ---- Names (D-057; the server's rules, structural_control._name) -----------

const CONTROL_CHARACTER = /[\u0000-\u001f\u007f]/u;

export function nameError(name, otherNames) {
  const trimmed = String(name ?? '').trim();
  if (!trimmed) return 'Give the layer a name.';
  if ([...trimmed].length > NAME_MAX) return `Use at most ${NAME_MAX} characters.`;
  if (CONTROL_CHARACTER.test(trimmed)) return 'Remove the control characters from the name.';
  if (otherNames.some(other => String(other).trim() === trimmed)) return 'Another layer has this name.';
  return null;
}

export const typeWord = layerType =>
  String(layerType).split('-').filter(Boolean).at(-1) || 'layer';

// "bars 2" for a second layer, then the next number no layer uses.
export function freeName(layerType, names) {
  const word = typeWord(layerType);
  const taken = new Set(names.map(name => String(name).trim()));
  for (let number = names.length + 1; ; number += 1) {
    const candidate = `${word} ${number}`;
    if (!taken.has(candidate)) return candidate;
  }
}

// ---- Settings from the descriptor (D-053) ----------------------------------

const PARAMETER_TYPES = {choice: 'enum', boolean: 'bool', number: 'float', integer: 'int'};

// A descriptor field in the ParameterSpec shape that createField and parseValue use.
export function settingParameter(field) {
  return {
    name: field.name,
    label: field.label,
    type: PARAMETER_TYPES[field.type] || 'string',
    choices: field.choices,
    choiceLabels: field.choice_labels,
    choiceHelp: field.choice_help,
    minimum: field.min,
    maximum: field.max,
    description: field.help || '',
    default: field.default,
  };
}

// A number field with `display: {scale, unit, step}` is shown and typed in display
// units: the stored value times `scale`, in whole multiples of `step` (layer
// brightness 0.55 as 55 %, fft-frequency-projection D-036). The page sends the typed
// value divided by `scale`; the runtime checks only the stored range, so a stored
// value off the step (0.37 from an API caller) shows as 37 and reads as an error
// until it is edited.
export const toDisplay = (field, value) => {
  const scale = field?.display?.scale;
  if (!scale || typeof value !== 'number' || !Number.isFinite(value)) return value;
  return Number((value * scale).toPrecision(12));
};

// The ParameterSpec the page draws a display field with: whole numbers in display
// units, the unit in the label ("Layer brightness (%)").
export function displayParameter(field) {
  const parameter = settingParameter(field);
  if (!field?.display) return parameter;
  return {
    ...parameter,
    label: `${field.label || field.name} (${field.display.unit})`,
    type: 'int',
    minimum: toDisplay(field, field.min),
    maximum: toDisplay(field, field.max),
    default: toDisplay(field, field.default),
  };
}

// The typed text of a display field as {value, error}, `value` in stored units.
export function readDisplay(field, raw) {
  const parameter = displayParameter(field);
  const {value, error} = parseValue(parameter, raw);
  const scale = field?.display?.scale || 1;
  const stored = Number.isFinite(value) ? value / scale : value;
  if (error) return {value: stored, error};
  const step = field?.display?.step;
  if (step && value % step !== 0) {
    return {value: stored, error: `${parameter.label} must be a multiple of ${step}.`};
  }
  return {value: stored, error: null};
}

// The descriptor's fields under its groups, in the groups' order. A field whose
// group isn't listed goes under a trailing "Other" heading.
export function settingGroups(descriptor) {
  const groups = (descriptor?.groups || []).map(group => ({id: group.id, label: group.label, fields: []}));
  const byId = new Map(groups.map(group => [group.id, group]));
  const other = {id: '', label: 'Other', fields: []};
  for (const field of descriptor?.fields || []) (byId.get(field.group) || other).fields.push(field);
  return [...groups, other].filter(group => group.fields.length);
}

// The bars descriptor's seven semantic groups are presented in four larger tools
// without changing field ownership; an unknown group in it goes under Appearance.
const BARS_SECTIONS = [
  {id: 'analysis', label: 'Analysis',
    help: 'The sound this layer reads, before its range and weighting.'},
  {id: 'range', label: 'Range & weighting'},
  {id: 'level', label: 'Level',
    help: 'Overall bar height, the same for every frequency: auto level, then gain, then response curve.'},
  {id: 'appearance', label: 'Appearance'},
  {id: 'particles', label: 'Particles'},
];
const BARS_SECTION_OF_GROUP = new Map([
  ['analysis', 'analysis'], ['range', 'range'], ['level', 'level'],
  ['look', 'appearance'], ['peaks', 'appearance'], ['motion', 'appearance'], ['dynamic', 'appearance'],
  ['particles', 'particles'],
]);
const SECTION_KEYS_MAX = 16;

// The bars Range section in signal order: which bars, then what is removed from
// each, then how bands are balanced. Level then sets the overall height. A range
// field not listed here goes under the first part.
export const BARS_RANGE_PARTS = Object.freeze([
  {id: 'range', label: 'Range', fields: ['min_freq', 'max_freq', 'frequency_scale', 'aggregation'],
    help: 'Which frequencies the bars cover, and how the FFT bins in each bar combine.'},
  {id: 'floor', label: 'Noise floor', fields: ['noise_floor_from', 'noise_floor_dbfs', 'floor_points'],
    help: 'Background level removed from every bar first, so the panel stays dark in a quiet room.'},
  {id: 'weighting', label: 'Weighting', fields: ['weight_points'],
    help: 'Boosts or cuts frequency bands against each other. It changes the balance, not the ' +
      'overall height: Level sets that, after weighting, for every bar alike.'},
]);

// Which part of the bars Range section a field sits in.
export function rangePartOf(name) {
  return (BARS_RANGE_PARTS.find(part => part.fields.includes(name)) || BARS_RANGE_PARTS[0]).id;
}

// A descriptor with none of the bars groups (another layer type) shows its own
// groups as the sections (music-automata D-018). An empty section is never shown.
export function layerSections(descriptor) {
  const groups = settingGroups(descriptor);
  if (!groups.some(group => BARS_SECTION_OF_GROUP.has(group.id))) {
    return groups.map(group => ({id: group.id || 'other', label: group.label, fields: group.fields}));
  }
  const sections = BARS_SECTIONS.map(section => ({...section, fields: []}));
  const byId = new Map(sections.map(section => [section.id, section]));
  for (const group of groups) {
    byId.get(BARS_SECTION_OF_GROUP.get(group.id) || 'appearance').fields.push(...group.fields);
  }
  return sections.filter(section => section.fields.length);
}

// Which sections start open: none for bars, else the first section.
export function defaultLayerSectionState(sections = BARS_SECTIONS) {
  const ids = sections.map(section => section.id);
  const open = ids.includes('appearance') ? null : ids[0];
  return Object.fromEntries(ids.map(id => [id, id === open]));
}

// A remembered state is an object of section id -> open (any ids, so every layer
// type's sections can be kept; D-018).
function normalizedLayerSectionState(value) {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return null;
  const entries = Object.entries(value);
  if (!entries.length || entries.length > SECTION_KEYS_MAX) return null;
  if (!entries.every(([id, open]) => id && id.length <= NAME_MAX && typeof open === 'boolean')) return null;
  return Object.fromEntries(entries);
}

// Returns a plain object so callers can reconcile it without retaining browser
// Storage objects. Invalid/unavailable storage safely behaves like no memory.
export function readLayerSectionStates(storage) {
  if (!storage) return {};
  let raw;
  try {
    raw = storage.getItem(LAYER_SECTION_STORAGE_KEY);
  } catch (_error) {
    return {};
  }
  if (raw === null) return {};
  try {
    const record = JSON.parse(raw);
    if (record?.version !== 1 || !record.layers || typeof record.layers !== 'object' || Array.isArray(record.layers)) {
      return {};
    }
    const result = [];
    const seen = new Set();
    for (const [name, state] of Object.entries(record.layers)) {
      const key = String(name).trim();
      const normalized = normalizedLayerSectionState(state);
      if (!key || [...key].length > NAME_MAX || !normalized || seen.has(key) || result.length >= LAYER_SECTION_LIMIT) continue;
      seen.add(key);
      result.push([key, normalized]);
    }
    return Object.fromEntries(result);
  } catch (_error) {
    return {};
  }
}

// The open state of each of `sections` (the bars sections by default): remembered
// where known, else the default.
export function layerSectionState(states, name, sections = BARS_SECTIONS) {
  const stored = normalizedLayerSectionState(states?.[String(name ?? '').trim()]);
  const fallback = defaultLayerSectionState(sections);
  return Object.fromEntries(sections.map(({id}) => [id, typeof stored?.[id] === 'boolean' ? stored[id] : fallback[id]]));
}

// `layers` are the currently drawn identities. `previousName` migrates a rename;
// `state` is the live disclosure state when the DOM already exists. Only this
// bounded current set is retained, which prunes removed layers.
export function reconcileLayerSectionStates(states, layers) {
  const result = [];
  const seen = new Set();
  for (const layer of layers || []) {
    const name = String(layer?.name ?? '').trim();
    if (!name || [...name].length > NAME_MAX || seen.has(name) || result.length >= LAYER_SECTION_LIMIT) {
      continue;
    }
    const prior = String(layer?.previousName ?? '').trim();
    const state = normalizedLayerSectionState(layer?.state) ||
      normalizedLayerSectionState(states?.[prior]) || normalizedLayerSectionState(states?.[name]) ||
      defaultLayerSectionState();
    seen.add(name);
    result.push([name, state]);
  }
  return Object.fromEntries(result);
}

export function writeLayerSectionStates(storage, states) {
  if (!storage) return false;
  const layers = reconcileLayerSectionStates({}, Object.entries(states || {}).map(([name, state]) => ({name, state})));
  try {
    storage.setItem(LAYER_SECTION_STORAGE_KEY, JSON.stringify({version: 1, layers}));
    return true;
  } catch (_error) {
    return false;
  }
}

// With the descriptor's `fields`, a field under a hidden one is hidden too. A list
// setting holds a value when it lists it, and a condition's `or` is a second one that
// will do.
export function isShown(field, settings, fields = []) {
  return !field.shown_when || conditionHolds(field.shown_when, settings, fields);
}

function conditionHolds(condition, settings, fields) {
  const above = fields.find(other => other.name === condition.field);
  const held = settings?.[condition.field];
  const holds = value => (Array.isArray(held) ? held.includes(value) : sameValue(held, value));
  // `except` holds for every value but those it lists.
  const met = condition.except ? !condition.except.some(holds) : (condition.values || []).some(holds);
  return (met && (!above || isShown(above, settings, fields))) ||
    Boolean(condition.or && conditionHolds(condition.or, settings, fields));
}

// The one rule between two settings (normalize_current_bars_settings): the range
// must be increasing. Reported on max_freq, as the server does. `labelOf` names a
// field for the message.
export function crossFieldErrors(settings, labelOf = name => name) {
  const {min_freq: minimum, max_freq: maximum} = settings || {};
  if (Number.isFinite(minimum) && Number.isFinite(maximum) && maximum <= minimum) {
    return {max_freq: `${labelOf('max_freq')} must be greater than ${labelOf('min_freq')}.`};
  }
  return {};
}

// The exact frequency with digit grouping, for the Nyquist value (22,050 Hz).
export const exactHz = hz => `${Number(hz.toFixed(2)).toLocaleString('en-US')} Hz`;

// Max Hz against half the sample rate (D-069). `context` is
// fft_layout.binContext's. With a known rate it is an error, as the Pi refuses
// the update; with an assumed rate a warning, and launching stays allowed.
// Exactly Nyquist passes: the server refuses only a higher value.
export function nyquistIssue(maxFreq, context, label = 'Max Hz') {
  const rate = context?.sampleRate;
  if (!Number.isFinite(maxFreq) || !Number.isFinite(rate) || maxFreq <= rate / 2) return null;
  const nyquist = exactHz(rate / 2);
  if (context.assumed?.has('sample_rate')) {
    return {
      level: 'warning',
      message: `Above ${nyquist}, the Nyquist frequency at the assumed ${formatHz(rate)} sample rate. ` +
        `If the source runs at ${formatHz(rate)}, the Pi refuses this layer at launch and runs the default layer.`,
    };
  }
  return {level: 'error', message: `${label} must be at most ${nyquist}, the Nyquist frequency at ${formatHz(rate)}.`};
}

export function defaultSettings(descriptor) {
  return Object.fromEntries((descriptor?.fields || []).map(field => [field.name, copy(field.default)]));
}

// What "Restore default" puts in curve `field` (fft-frequency-projection D-008,
// D-018): the default a new layer gets, in the layer's `scale`. Defaults are log
// curves, so on another scale each point keeps its Hz through convertPoints over
// `range` [minHz, maxHz] (D-014), and "reset, then switch" equals "switch, then
// reset". A copy; null when the scale is unknown or needs a range it hasn't got.
export function restoredPoints(field, scale, range) {
  const points = copy(field?.default || []);
  if (scale === 'log') return points;
  if (!FREQUENCY_SCALES.includes(scale) || !(range?.[0] > 0 && range[1] > range[0])) return null;
  return convertPoints(points, range[0], range[1], 'log', scale);
}

// Whether two point lists are the same points, in any order: each position and
// its `field` value equal (D-035).
export function samePoints(a, b, field = 'weight') {
  if (!Array.isArray(a) || !Array.isArray(b) || a.length !== b.length) return false;
  const [left, right] = [sortedPoints(a), sortedPoints(b)];
  return left.every((point, index) =>
    point.position === right[index].position && point[field] === right[index][field]);
}

// ---- Output backend lock (D-061) -------------------------------------------

export function constraintsFor(descriptor, backend) {
  return descriptor?.backend_constraints?.[backend] || {};
}

export function lockedNames(descriptor, backend) {
  return new Set(Object.keys(constraintsFor(descriptor, backend)));
}

// Sets one layer's fixed values for `backend`. Returns the new settings and the
// values the lock replaced, which a later switch restores.
export function lockLayer(settings, descriptor, backend) {
  const next = {...settings};
  const replaced = {};
  for (const [name, value] of Object.entries(constraintsFor(descriptor, backend))) {
    if (!Object.prototype.hasOwnProperty.call(next, name)) continue;
    replaced[name] = copy(next[name]);
    next[name] = copy(value);
  }
  return {settings: next, replaced};
}

// Moves every layer from `from`'s fixed values to `to`'s. `stash` maps a layer uid
// to the values a lock replaced; leaving a backend restores them first. Returns
// the new layers and stash, and each value that changed: [{uid, name, from, to}].
export function switchBackend(layers, descriptorOf, stash, to) {
  const nextStash = {};
  const changes = [];
  const nextLayers = layers.map(layer => {
    const before = layer.settings;
    const restored = {...before, ...copy(stash[layer.uid] || {})};
    const {settings, replaced} = lockLayer(restored, descriptorOf(layer.layer_type), to);
    if (Object.keys(replaced).length) nextStash[layer.uid] = replaced;
    for (const name of Object.keys(settings)) {
      if (!sameJson(before[name], settings[name])) {
        changes.push({uid: layer.uid, name, from: before[name], to: settings[name]});
      }
    }
    return {...layer, settings};
  });
  return {layers: nextLayers, stash: nextStash, changes};
}

// ---- Weighting points (D-021, D-060) ---------------------------------------

export const sortedPoints = points => [...points].sort((a, b) => a.position - b.position);

// Linear between points, flat beyond the first and last (config/weighting.py), for
// the point field `field`; `empty` with no points.
export function curveValue(points, position, field = 'weight', empty = 1) {
  const sorted = sortedPoints(points);
  if (!sorted.length) return empty;
  if (position <= sorted[0].position) return sorted[0][field];
  const last = sorted.at(-1);
  if (position >= last.position) return last[field];
  for (let index = 1; index < sorted.length; index += 1) {
    const right = sorted[index];
    if (position <= right.position) {
      const left = sorted[index - 1];
      const span = right.position - left.position;
      if (span === 0) return right[field];
      return left[field] + (right[field] - left[field]) * ((position - left.position) / span);
    }
  }
  return last[field];
}

export const curveWeight = (points, position) => curveValue(points, position, 'weight', 1);

const roundPosition = value => Math.round(value * 1000) / 1000;
const roundWeight = value => (value === 0 ? 0 : Number(value.toPrecision(3)));
const roundOffset = value => Math.round(value * 10) / 10 || 0;

// A new point in the middle of the widest gap (the range ends count), on the
// current curve (D-060). `field` is the point's value: `weight` (3 significant
// figures) or a floor point's `offset_db` (0.1 dB). Returns the sorted points and
// the new point's index.
export function addPoint(points, minimum = 0, maximum = 1, field = 'weight') {
  const sorted = sortedPoints(points);
  const edges = [minimum, ...sorted.map(point => point.position), maximum];
  let best = 0;
  for (let index = 1; index < edges.length - 1; index += 1) {
    if (edges[index + 1] - edges[index] > edges[best + 1] - edges[best]) best = index;
  }
  const position = roundPosition((edges[best] + edges[best + 1]) / 2);
  const point = field === 'weight'
    ? {position, weight: roundWeight(curveWeight(sorted, position))}
    : {position, [field]: roundOffset(curveValue(sorted, position, field, 0))};
  const next = sortedPoints([...sorted, point]);
  return {points: next, index: next.indexOf(point)};
}

// Indices whose position repeats an earlier point's: the server names the later
// one (canonical_weight_points).
export function duplicatePositions(positions) {
  const seen = new Set();
  const duplicates = new Set();
  positions.forEach((position, index) => {
    if (!Number.isFinite(position)) return;
    if (seen.has(position)) duplicates.add(index);
    seen.add(position);
  });
  return duplicates;
}

// The frequency at a weight point's position under the layer's scale (D-019).
export const positionHz = (minHz, maxHz, position, scale = 'log') => hzAt(position, minHz, maxHz, scale);

// ---- Unsent changes (D-052) -------------------------------------------------

function sameJson(a, b) {
  return sameValue(a, b) || JSON.stringify(a) === JSON.stringify(b);
}

// What differs between a layer and its loaded version: 'layer_id', 'visible',
// and each settings name.
export function layerChanges(base, layer) {
  const changed = [];
  if (String(layer.layer_id).trim() !== base.layer_id) changed.push('layer_id');
  if (layer.visible !== base.visible) changed.push('visible');
  const names = new Set([...Object.keys(base.settings || {}), ...Object.keys(layer.settings || {})]);
  for (const name of names) {
    if (!sameJson(base.settings?.[name], layer.settings?.[name])) changed.push(name);
  }
  return changed;
}

// `baseline` and `draft` are {source, window, backend, layers}. Each changed
// source, window, backend, shared color, order, added layer, removed layer, and layer
// field is one change. `content` counts only what loading a preset replaces: the output,
// the colors, and the layers, not the analyzer settings (fft-analysis-window D-004, D-014).
export function draftChanges(baseline, draft) {
  const baseByUid = new Map(baseline.layers.map(layer => [layer.uid, layer]));
  const draftUids = new Set(draft.layers.map(layer => layer.uid));
  const rows = {};
  let total = 0;
  let added = 0;
  for (const layer of draft.layers) {
    const base = baseByUid.get(layer.uid);
    if (!base) {
      rows[layer.uid] = 'new';
      added += 1;
      continue;
    }
    rows[layer.uid] = layerChanges(base, layer).length;
    total += rows[layer.uid];
  }
  const removed = baseline.layers.filter(layer => !draftUids.has(layer.uid)).length;
  const kept = draft.layers.filter(layer => baseByUid.has(layer.uid)).map(layer => layer.uid);
  const keptBefore = baseline.layers.filter(layer => draftUids.has(layer.uid)).map(layer => layer.uid);
  const order = kept.some((uid, index) => uid !== keptBefore[index]);
  const analyzer = analyzerChanges(baseline, draft);
  const backend = draft.backend !== baseline.backend;
  const colors = !baseline.colors || !draft.colors ? 0
    : Object.keys(draft.colors).filter(name => !sameJson(baseline.colors[name], draft.colors[name])).length;
  total += added + removed + (order ? 1 : 0) + (backend ? 1 : 0) + colors;
  const content = total;
  total += analyzer.length;
  return {total, content, rows, added, removed, order, analyzer, backend, colors};
}

// ---- Bar mappings (D-066) ---------------------------------------------------

// Layers with the same analysis, range, scale, noise floor and floor points, aggregation,
// and weighting points share one bucketing of the spectrum
// (core/analyzer_registry.py); hidden layers count too. Every other setting, such
// as the response curve and spread, is per layer and free. A missing scale is log
// and missing floor points are flat, as reconcile fills them
// (fft-frequency-projection D-014, D-015).
const FLAT_FLOOR = Object.freeze([Object.freeze({position: 0, offset_db: 0})]);

// A layer's own analysis (core/layer_analysis.py): the settings its method uses. A
// missing one is the Analyzer section's. Listening to a part of the sound splits it too.
function analysisKey({analysis_method: method = 'shared', analysis_window: samples, window_cycles: cycles,
  sound_part: part = 'everything', sound_part_strength: strength = 0} = {}) {
  const windows = method === 'shared' ? [] : [method, method === PER_FREQUENCY ? cycles : samples];
  const heard = part === 'everything' || !strength ? [] : [part, strength];
  return windows.length + heard.length ? [...windows, ...heard] : null;
}

export function mappingKey(settings) {
  const points = sortedPoints(settings?.weight_points || []).map(point => [point.position, point.weight]);
  const floor = sortedPoints(settings?.floor_points || FLAT_FLOOR).map(point => [point.position, point.offset_db]);
  return JSON.stringify([
    settings?.min_freq, settings?.max_freq, settings?.noise_floor_dbfs, settings?.aggregation, points,
    settings?.frequency_scale ?? 'log', floor, analysisKey(settings),
  ]);
}

// Only a layer with a frequency range takes a bar mapping; another layer type
// (music-automata M1) reads the spectrum without one and costs none here.
const mappedLayers = layers => layers.filter(layer =>
  layer.settings && Object.hasOwn(layer.settings, 'min_freq'));

export function mappingCount(layers) {
  return new Set(mappedLayers(layers).map(layer => mappingKey(layer.settings))).size;
}

// ---- Submit (D-062) ---------------------------------------------------------

// Why Send update must relaunch: a launch option or the matrix settings changed.
// `themes`: a layer uses a custom theme and the saved themes changed since launch
// (fft-themes D-018); FFT loads themes only at launch (D-005). The analysis options
// are launch-owned too (fft-analysis-window D-003). One the page doesn't edit, or the
// run wasn't launched with, adds no reason.
export function relaunchReasons({status, draft, specs, matrixChanged, themes = false}) {
  const reasons = [];
  const launched = status?.parameters;
  if (launched?.audio_source !== undefined && launched.audio_source !== draft.source) {
    reasons.push('the audio source changed');
  }
  for (const {key, name, label} of ANALYZER_OPTIONS) {
    if (specs[key] && launched?.[name] !== undefined && launched[name] !== draft[key]) {
      reasons.push(`the ${label} changed`);
    }
  }
  if (matrixChanged) reasons.push('the matrix settings changed since launch');
  if (themes) reasons.push('the custom themes changed since launch');
  return reasons;
}

export function relaunchText(programName, reasons) {
  return reasons.length ? `Relaunches ${programName}: ${reasons.join(' and ')}.` : '';
}

// Where a rejected document's error belongs. `path` is the server's, e.g.
// structure.layers[2].settings.weight_points[1].position; indices are the sent
// document's.
export function locateError(path) {
  const text = String(path || '');
  if (text === 'structure.output_backend') return {target: 'backend'};
  if (text === 'structure.layers') return {target: 'list'};
  const color = /^structure\.colors(?:\.([a-z_]+))?/.exec(text);
  if (color) return {target: 'colors', field: color[1] || null};
  const layer = /^structure\.layers\[(\d+)\](?:\.(.+))?$/.exec(text);
  if (!layer) return {target: 'page'};
  const index = Number(layer[1]);
  const rest = layer[2] || '';
  if (rest === 'layer_id') return {target: 'layer', index, field: 'layer_id'};
  const setting = /^settings\.([A-Za-z_][A-Za-z0-9_]*)(?:\[(\d+)\](?:\.([A-Za-z_]+))?)?$/.exec(rest);
  if (setting) {
    return {
      target: 'layer',
      index,
      field: setting[1],
      point: setting[2] === undefined ? null : Number(setting[2]),
      pointField: setting[3] || null,
    };
  }
  return {target: 'layer', index, field: null};
}

// One closed row's summary (D-052), one line each: range, then theme, with
// "hidden" on the last line. `labelOf` names a theme ID (quick-items D-016).
export function layerSummary(layer, labelOf = id => id) {
  const settings = layer.settings || {};
  const lines = [];
  if (Number.isFinite(settings.min_freq) && Number.isFinite(settings.max_freq)) {
    lines.push(`${formatHz(settings.min_freq)}–${formatHz(settings.max_freq)}`);
  }
  if (typeof settings.theme === 'string') lines.push(labelOf(settings.theme));
  if (Number.isInteger(settings.factions)) lines.push(`${settings.factions} faction${settings.factions === 1 ? '' : 's'}`);
  if (!layer.visible) {
    if (lines.length) lines[lines.length - 1] += ' · hidden';
    else lines.push('hidden');
  }
  return lines;
}
