// What was saved, against what the running FFT offers (web-control-refactor D-064): the settings it
// lacks get their defaults, and the page says what changed. Pure, so node --test covers it.
//
// "Content" is what the page edits and a scene holds: {backend, layers, colors}, the last undefined
// where there are none, as in a saved layer.

import {reconcileColors} from './fft_colors.js';
import * as fft from './fft.js';
import {THEME_FIELDS, themeChoices} from './fft_themes.js';

const copy = value => (value === undefined ? undefined : JSON.parse(JSON.stringify(value)));
const hasOwn = (object, key) => Object.prototype.hasOwnProperty.call(object, key);

// ---- Comparing ----------------------------------------------------------------

function stable(value) {
  if (Array.isArray(value)) return value.map(stable);
  if (value && typeof value === 'object') {
    return Object.fromEntries(Object.keys(value).sort().map(key => [key, stable(value[key])]));
  }
  return value;
}

// A comparison key for content: names trimmed, object keys sorted, and each
// points setting sorted by position (the FFT child returns them sorted), so a
// send whose reply matches what was saved compares equal. Content without
// shared colors counts as having `defaultColors`.
export function contentKey(content, descriptorOf, defaultColors = null) {
  const layers = (content?.layers || []).map(layer => {
    const settings = {...(layer.settings || {})};
    for (const field of descriptorOf(layer.layer_type)?.fields || []) {
      if (field.type === 'points' && Array.isArray(settings[field.name])) {
        settings[field.name] = fft.sortedPoints(settings[field.name]);
      }
    }
    return {
      layer_id: String(layer.layer_id ?? '').trim(),
      layer_type: layer.layer_type,
      analyzer_id: layer.analyzer_id,
      visible: layer.visible,
      settings,
    };
  });
  return JSON.stringify(stable({backend: content?.backend ?? null, layers, colors: content?.colors ?? defaultColors}));
}

// ---- Reconciling with the descriptor (D-064) -----------------------------------

// One stored layer against `info`'s descriptor, under `backend`'s fixed values.
// Returns {layer: null, layerType} for a layer type `info` doesn't list, else the
// layer (no uid), the values the lock replaced (for the D-061 stash), and what
// changed: settings filled from defaults, settings dropped, fixed values set,
// choices the descriptor no longer lists (a deleted custom theme, fft-themes
// D-013) set to their default or, in a rotation, left out, and the analyzer when its own isn't available.
export function reconcileLayer(stored, info, backend) {
  const descriptor = fft.descriptorFor(info, stored?.layer_type);
  if (!descriptor) return {layer: null, layerType: stored?.layer_type};
  const given = stored.settings && typeof stored.settings === 'object' ? stored.settings : {};
  const fields = descriptor.fields || [];
  const known = new Set(fields.map(field => field.name));
  const settings = {};
  const filled = [];
  const unavailable = [];
  for (const field of fields) {
    if (hasOwn(given, field.name) && field.type === 'choice' && Array.isArray(field.choices) &&
        !field.choices.includes(given[field.name])) {
      settings[field.name] = copy(field.default);
      unavailable.push({field: field.name, label: field.label || field.name, from: given[field.name], to: field.default});
    } else if (field.type === 'themes' && Array.isArray(given[field.name])) {
      const choices = themeChoices(info, stored.layer_type) || [];
      settings[field.name] = given[field.name].filter(name => choices.includes(name));
      for (const from of given[field.name].filter(name => !choices.includes(name))) {
        unavailable.push({field: field.name, label: field.label || field.name, from, to: null});
      }
    } else if (hasOwn(given, field.name)) {
      settings[field.name] = copy(given[field.name]);
    } else {
      settings[field.name] = copy(field.default);
      filled.push(field.label || field.name);
    }
  }
  const dropped = Object.keys(given).filter(name => !known.has(name));
  const before = settings;
  const locked = fft.lockLayer(before, descriptor, backend);
  const labels = new Map(fields.map(field => [field.name, field.label || field.name]));
  const fixed = Object.keys(locked.replaced)
    .filter(name => JSON.stringify(before[name]) !== JSON.stringify(locked.settings[name]))
    .map(name => labels.get(name) || name);
  const ids = fft.analyzerIdsFor(info, stored.layer_type);
  const analyzer = ids.length && !ids.includes(stored.analyzer_id) ? ids[0] : null;
  return {
    layer: {
      layer_id: String(stored.layer_id ?? ''),
      layer_type: stored.layer_type,
      analyzer_id: analyzer ?? stored.analyzer_id,
      visible: typeof stored.visible === 'boolean' ? stored.visible : true,
      settings: locked.settings,
    },
    replaced: locked.replaced,
    filled,
    dropped,
    fixed,
    unavailable,
    analyzer,
  };
}

const unique = items => [...new Set(items)];
const sameChoice = (a, b) => JSON.stringify(a) === JSON.stringify(b);

// Stored content against `info`: an unknown output falls back to the first
// listed, and each layer as above. `replaced[i]` is the lock's replaced values
// for `layers[i]`.
export function reconcile(content, info) {
  const backends = fft.outputBackends(info);
  const backend = backends.includes(content?.backend) ? content.backend : backends[0] ?? null;
  const layers = [];
  const replaced = [];
  const changes = {
    filled: [], dropped: [], fixed: [], droppedTypes: [], unavailable: [], analyzer: null,
    backend: backend === (content?.backend ?? null) ? null : {from: content?.backend ?? null, to: backend},
  };
  for (const stored of content?.layers || []) {
    const result = reconcileLayer(stored, info, backend);
    if (!result.layer) {
      changes.droppedTypes.push(String(result.layerType));
      continue;
    }
    layers.push(result.layer);
    replaced.push(result.replaced);
    changes.filled.push(...result.filled);
    changes.dropped.push(...result.dropped);
    changes.fixed.push(...result.fixed);
    for (const item of result.unavailable) {
      if (!changes.unavailable.some(other => other.label === item.label && sameChoice(other.from, item.from))) {
        changes.unavailable.push(item);
      }
    }
    changes.analyzer ||= result.analyzer;
  }
  const {colors, unavailable} = reconcileColors(content?.colors, info);
  changes.unavailable.push(...unavailable.map(item => ({...item, colors: true})));
  for (const key of ['filled', 'dropped', 'fixed', 'droppedTypes']) changes[key] = unique(changes[key]);
  return {backend, layers, replaced, changes, ...(colors ? {colors} : {})};
}

const count = (number, word) => `${number} ${word}${number === 1 ? '' : 's'}`;
const list = items => items.join(', ');

// The note after a Load or an Add: what the page changed, or '' for nothing. `subject`
// names it ("Warm bass", "bars 1").
export function reconcileNote(subject, changes, {backend = null, themeLabel = id => id} = {}) {
  const parts = [];
  if (changes.filled.length) {
    const one = changes.filled.length === 1;
    parts.push(`${subject} predates ${count(changes.filled.length, 'setting')} (${list(changes.filled)}); ` +
      `${one ? 'it uses its default' : 'they use their defaults'}.`);
  }
  if (changes.dropped.length) {
    const one = changes.dropped.length === 1;
    parts.push(`${list(changes.dropped)} ${one ? 'is' : 'are'} no longer ${one ? 'a setting' : 'settings'}, ` +
      `so ${one ? 'it was' : 'they were'} dropped.`);
  }
  if (changes.droppedTypes.length) {
    parts.push(`Layers of an unknown type (${list(changes.droppedTypes)}) were left out.`);
  }
  if (changes.backend) {
    parts.push(`Its output ${changes.backend.from ?? '(none)'} isn't available, so it uses ${changes.backend.to}.`);
  }
  for (const item of changes.unavailable || []) {
    if (item.to === null) {
      parts.push(`${themeLabel(String(item.from))} isn't available, so ${item.colors ? 'the Mood Colors\'' : 'its'} rotation leaves it out.`);
      continue;
    }
    const from = THEME_FIELDS.includes(item.field) ? themeLabel(String(item.from)) : String(item.from);
    parts.push(`${item.colors ? 'The Mood Colors\'' : 'Its'} ${item.label.toLowerCase()} ${from} isn't available, so it uses ${String(item.to)}.`);
  }
  if (changes.analyzer) parts.push(`It now uses the ${changes.analyzer} analyzer.`);
  if (changes.fixed.length) {
    parts.push(`${backend ?? 'The output'} fixes ${list(changes.fixed)}, so ${changes.fixed.length === 1 ? 'it was' : 'they were'} set.`);
  }
  return parts.join(' ');
}

// ---- Naming an added layer (D-070) ------------------------------------------------

// The layer's own name, or "name 2", "name 3", … when another layer has it,
// within the layer-name limit.
export function copyName(name, taken) {
  const base = String(name ?? '').trim() || 'layer';
  const used = new Set(taken.map(other => String(other).trim()));
  if (!used.has(base)) return base;
  for (let number = 2; ; number += 1) {
    const suffix = ` ${number}`;
    const stem = [...base].slice(0, fft.NAME_MAX - suffix.length).join('').trimEnd();
    const candidate = `${stem}${suffix}`;
    if (!used.has(candidate)) return candidate;
  }
}
