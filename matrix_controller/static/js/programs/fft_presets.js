// Evolvi Music scenes and saved layers on the page (web-control-refactor M5 slice 3:
// D-063, D-064, D-070–D-072). Pure, so node --test covers it;
// fft_preset_controls.js draws it. The code says preset for either; people read
// scene for a whole page and (saved) layer for one layer (quick-items D-001, D-002).
//
// A stored preset is {preset_id, name, description, kind, category, revision,
// structure} (matrix_controller/presets.py). The page reads one shape from it, "content":
// {backend, layers, colors}, the last undefined in one saved before the display had
// shared colors, and in a saved layer. Presets hold no analyzer settings (fft-analysis-window
// D-004): a stored `parameters`, such as an old audio_source, is ignored
// (D-010), and bodies never send one.

import {reconcileColors} from './fft_colors.js';
import * as fft from './fft.js';
import {THEME_FIELDS, themeChoices} from './fft_themes.js';

export const DEFAULT_ID = 'default';
export const DEFAULT_NAME = 'Default';
export const DEFAULT_DESCRIPTION = 'The built-in layer and output.';

// The store's own limits (presets.py); the list reply's `limits` overrides them.
export const NAME_MAX = 64;
export const DESCRIPTION_MAX = 200;
export const PRESET_LIMIT = 32;
export const LOADED_PRESET_STORAGE_KEY = 'rgbmatrix.music-fft.loaded-preset.v1';

// Python's unicodedata category Cc: C0, DEL, and C1.
const CONTROL = /[\u0000-\u001f\u007f-\u009f]/u;
const CONTROL_BUT_NEWLINE = /[\u0000-\u0009\u000b-\u001f\u007f-\u009f]/u;

// The store compares names with casefold(); toLowerCase is close, and the
// store's name_conflict reply covers the rest.
const fold = text => String(text).trim().toLowerCase();
const length = text => [...text].length;
const copy = value => (value === undefined ? undefined : JSON.parse(JSON.stringify(value)));
const hasOwn = (object, key) => Object.prototype.hasOwnProperty.call(object, key);

// ---- Browser-local loaded identity (fft-authoring-workflow D-001) ----------

// Browser storage is optional: privacy settings, quota, or an opaque origin can
// make even getItem throw. An invalid record is distinguished from unavailable
// storage so the page can explain why it forgot an identity.
export function readLoadedPresetMemory(storage) {
  if (!storage) return {presetId: null, invalid: false, unavailable: true};
  let raw;
  try {
    raw = storage.getItem(LOADED_PRESET_STORAGE_KEY);
  } catch (_error) {
    return {presetId: null, invalid: false, unavailable: true};
  }
  if (raw === null) return {presetId: null, invalid: false, unavailable: false};
  try {
    const record = JSON.parse(raw);
    const presetId = typeof record?.preset_id === 'string' ? record.preset_id.trim() : '';
    if (record?.version !== 1 || !presetId || presetId === DEFAULT_ID) throw new Error('invalid');
    return {presetId, invalid: false, unavailable: false};
  } catch (_error) {
    return {presetId: null, invalid: true, unavailable: false};
  }
}

export function rememberLoadedPreset(storage, presetId) {
  const id = String(presetId ?? '').trim();
  if (!storage || !id || id === DEFAULT_ID) return false;
  try {
    storage.setItem(LOADED_PRESET_STORAGE_KEY, JSON.stringify({version: 1, preset_id: id}));
    return true;
  } catch (_error) {
    return false;
  }
}

export function forgetLoadedPreset(storage) {
  if (!storage) return false;
  try {
    storage.removeItem(LOADED_PRESET_STORAGE_KEY);
    return true;
  } catch (_error) {
    return false;
  }
}

// A remembered target must be a complete saved scene reply before it becomes
// the comparison/Save-to identity; a saved layer is never loaded (D-035). This
// does not reconcile or apply its content.
export function rememberedPresetUsable(preset, presetId) {
  return Boolean(preset && preset.preset_id === presetId && preset.preset_id !== DEFAULT_ID && !preset.builtin &&
    typeof preset.name === 'string' && preset.name.trim() && Number.isInteger(preset.revision) && preset.revision >= 0 &&
    preset.kind !== LAYER_KIND && preset.structure && typeof preset.structure === 'object' &&
    typeof preset.structure.output_backend === 'string' && Array.isArray(preset.structure.layers) &&
    preset.structure.layers.every(layer => layer && typeof layer === 'object' && !Array.isArray(layer) &&
      typeof layer.layer_id === 'string' && typeof layer.layer_type === 'string' &&
      typeof layer.analyzer_id === 'string' && typeof layer.visible === 'boolean' &&
      layer.settings && typeof layer.settings === 'object' && !Array.isArray(layer.settings)));
}

// A failed list cannot prove deletion, so it retains the memory for a later page
// load. Only a successful list that omits the ID clears it as missing.
export function rememberedPresetListAction(memory, entries, listed) {
  if (memory?.invalid) return {action: 'clear', reason: 'invalid', presetId: null};
  const presetId = memory?.presetId || null;
  if (!presetId) return {action: 'none', reason: null, presetId: null};
  if (!listed) return {action: 'wait', reason: null, presetId};
  if (!(entries || []).some(entry => entry.preset_id === presetId)) {
    return {action: 'clear', reason: 'missing', presetId};
  }
  return {action: 'fetch', reason: null, presetId};
}

// ---- Names and descriptions (presets.py rules) -----------------------------

export const NAME_TAKEN = 'Another scene or saved layer has this name.';

// `presets` are the list entries; `excludeId` is the preset being renamed. The
// built-in Default keeps its name to itself (a page rule; the store allows it).
export function nameError(name, presets, {excludeId = null, max = NAME_MAX} = {}) {
  const trimmed = String(name ?? '').trim();
  if (!trimmed) return 'Give it a name.';
  if (length(trimmed) > max) return `Use at most ${max} characters.`;
  if (CONTROL.test(trimmed)) return 'Remove the control characters from the name.';
  if (fold(trimmed) === fold(DEFAULT_NAME)) return `${DEFAULT_NAME} is the built-in entry. Choose another name.`;
  if (presets.some(preset => preset.preset_id !== excludeId && fold(preset.name) === fold(trimmed))) {
    return NAME_TAKEN;
  }
  return null;
}

export function descriptionError(text, {max = DESCRIPTION_MAX} = {}) {
  const trimmed = String(text ?? '').trim();
  if (length(trimmed) > max) return `Use at most ${max} characters.`;
  if (CONTROL_BUT_NEWLINE.test(trimmed)) return 'Use only text and line breaks.';
  return null;
}

// ---- Kinds and categories (fft-authoring-workflow D-028–D-030, D-032–D-035) -----

export const CATEGORY_MAX = 40;
export const LAYER_KIND = 'layer';
export const UNCATEGORIZED = 'uncategorized';
export const UNCATEGORIZED_LABEL = 'Uncategorized';
export const BUILTIN_LABEL = 'Built-in';
// The open preset categories in this browser (D-032), kept like the theme
// categories (D-021) under their own key. A memory key is "preset:" or "layer:"
// and a lowercased category, which can lengthen a few code points.
export const CATEGORY_MEMORY_KEY = 'rgbmatrix.music-fft.preset-categories.v1';
export const CATEGORY_MEMORY_KEY_MAX = 'preset:'.length + 2 * CATEGORY_MAX;
export const categoryMemoryKey = (kind, groupKey) => `${kind === LAYER_KIND ? LAYER_KIND : 'preset'}:${groupKey}`;

// presets.py trims exactly these, not every Unicode space.
const CATEGORY_TRIM = /^[ \t\r\n\f\v]+|[ \t\r\n\f\v]+$/g;
export const categoryText = value => (typeof value === 'string' ? value.replace(CATEGORY_TRIM, '') : '');

// Absence is a scene in Uncategorized; kind is never guessed from layers (D-028).
export const isLayerPreset = entry => entry?.kind === LAYER_KIND;
export const categoryOf = entry => (typeof entry?.category === 'string' && entry.category ? entry.category : UNCATEGORIZED);
export const categoryKey = category => (categoryText(category) || UNCATEGORIZED).toLowerCase();
export const fullPresets = entries => (entries || []).filter(entry => !isLayerPreset(entry));
export const layerPresets = entries => (entries || []).filter(isLayerPreset);

// The heading a category shows: Uncategorized, or its first spelling.
export const categoryLabel = category =>
  (categoryKey(category) === UNCATEGORIZED ? UNCATEGORIZED_LABEL : categoryText(category));

// Empty is allowed: it saves as Uncategorized.
export function categoryError(text, {max = CATEGORY_MAX} = {}) {
  const trimmed = categoryText(String(text ?? ''));
  if (!trimmed) return null;
  if (length(trimmed) > max) return `Use at most ${max} characters.`;
  if (CONTROL.test(trimmed)) return 'Remove the control characters from the category.';
  return null;
}

// What a body sends for a form's category text.
export const bodyCategory = text => categoryText(String(text ?? '')) || UNCATEGORIZED;

// A form's starting text for a record: empty for the stored default, otherwise
// its own spelling, so saving the form unchanged keeps it.
export const categoryInput = entry => (categoryOf(entry) === UNCATEGORIZED ? '' : categoryOf(entry));

// `entries` in display order. Returns [{key, label, presets}]: groups by
// category ignoring case, alphabetical by key, Uncategorized last; entries keep
// their order inside a group (D-032).
export function groupPresets(entries) {
  const groups = new Map();
  for (const entry of entries || []) {
    const category = categoryOf(entry);
    const key = categoryKey(category);
    if (!groups.has(key)) groups.set(key, {key, label: categoryLabel(category), presets: []});
    groups.get(key).presets.push(entry);
  }
  const last = key => (key === UNCATEGORIZED ? 1 : 0);
  return [...groups.values()].sort((a, b) => last(a.key) - last(b.key) || (a.key < b.key ? -1 : a.key > b.key ? 1 : 0));
}

// The categories a form suggests: every named one, from both kinds (D-035).
export const categorySuggestions = entries =>
  groupPresets(entries).filter(group => group.key !== UNCATEGORIZED).map(group => group.label);

// ---- The built-in Default (D-070) ----------------------------------------------

// The catalog's default layer and output; the analyzer settings stay as they are.
export function defaultPreset(catalog) {
  const structure = catalog?.structure || {};
  return {
    preset_id: DEFAULT_ID,
    name: DEFAULT_NAME,
    description: DEFAULT_DESCRIPTION,
    revision: 0,
    builtin: true,
    structure: {output_backend: structure.output_backend, layers: copy(structure.layers || []),
      ...(structure.colors ? {colors: copy(structure.colors)} : {})},
  };
}

// ---- Content -------------------------------------------------------------------

// What a stored preset holds, in the draft's shape.
export function storedContent(preset) {
  return {
    backend: preset?.structure?.output_backend ?? null,
    layers: Array.isArray(preset?.structure?.layers) ? preset.structure.layers : [],
    ...(preset?.structure?.colors ? {colors: preset.structure.colors} : {}),
  };
}

// The create/replace body for a draft's content (D-071: name and description).
// Every body sends its category, since a replace resets an omitted one (D-029);
// only a saved-layer create sends `kind` (a replace with `kind` is refused).
export function presetBody({name, description, category, kind, backend, layers, colors}) {
  const body = {
    name: String(name ?? '').trim(),
    description: String(description ?? '').trim(),
    category: bodyCategory(category),
    structure: fft.structureDocument(backend, layers, colors),
  };
  if (kind === LAYER_KIND) body.kind = LAYER_KIND;
  return body;
}

function stable(value) {
  if (Array.isArray(value)) return value.map(stable);
  if (value && typeof value === 'object') {
    return Object.fromEntries(Object.keys(value).sort().map(key => [key, stable(value[key])]));
  }
  return value;
}

// A comparison key for content: names trimmed, object keys sorted, and each
// points setting sorted by position (the FFT child returns them sorted), so a
// send whose reply matches the preset compares equal (criterion 6). Content without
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

export function hasChanges(changes) {
  return Boolean(changes.filled.length || changes.dropped.length || changes.fixed.length ||
    changes.droppedTypes.length || changes.unavailable?.length || changes.analyzer || changes.backend);
}

const count = (number, word) => `${number} ${word}${number === 1 ? '' : 's'}`;
const list = items => items.join(', ');

// The note after a Load or an Add (D-064): what the page changed, and, for a
// saved scene, how to keep it. `subject` names it ("Warm bass", "bars 1").
export function reconcileNote(subject, changes, {saveTo = null, backend = null, themeLabel = id => id} = {}) {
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
      parts.push(`${themeLabel(String(item.from))} isn't available, so ${item.colors ? 'the display colors\'' : 'its'} rotation leaves it out.`);
      continue;
    }
    const from = THEME_FIELDS.includes(item.field) ? themeLabel(String(item.from)) : String(item.from);
    parts.push(`${item.colors ? 'The display colors\'' : 'Its'} ${item.label.toLowerCase()} ${from} isn't available, so it uses ${String(item.to)}.`);
  }
  if (changes.analyzer) parts.push(`It now uses the ${changes.analyzer} analyzer.`);
  if (changes.fixed.length) {
    parts.push(`${backend ?? 'The output'} fixes ${list(changes.fixed)}, so ${changes.fixed.length === 1 ? 'it was' : 'they were'} set.`);
  }
  if (parts.length && saveTo) parts.push(`Save to ${saveTo} to keep them.`);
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

// ---- The selector ------------------------------------------------------------------

// "Warm bass · edited" while the draft differs from the loaded preset (D-063).
export function optionLabel(entry, {loadedId = null, edited = false} = {}) {
  return entry.preset_id === loadedId && edited ? `${entry.name} · edited` : entry.name;
}

export const STORE_UNAVAILABLE = 'Saved scenes and layers are unavailable.';

// Why saving is refused now, or null. `draftValid` covers the layers being saved.
export function saveBlocked({storeError = null, draftValid = true, creating = false, count = 0, limit = PRESET_LIMIT}) {
  if (storeError) return STORE_UNAVAILABLE;
  if (!draftValid) return 'Fix the marked fields before saving.';
  if (creating && count >= limit) return `${count} of ${limit} scenes and saved layers are saved. Delete one to save another.`;
  return null;
}

// ---- Updating a saved layer (quick-items D-004–D-008) -------------------------------

// A draft layer's source is {presetId, revision}: the saved layer it was last loaded
// from or saved to, and the revision it had then, or that a reported conflict showed.
// Sources are kept per layer handle (uid) and only for this page.

// The save form's choices after New saved layer: the source first, then the other
// saved layers by category. No scene is a target, and a deleted source is left out.
export function updateTargets(entries, sourceId) {
  const list = layerPresets(entries);
  const source = list.find(entry => entry.preset_id === sourceId) || null;
  return {source, groups: groupPresets(list.filter(entry => entry !== source))};
}

export const updateLabel = (entry, {source = false} = {}) =>
  `Update "${entry.name}"${source ? ' (this layer came from it)' : ''}`;

// The revision an update of `entry` expects (quick-items D-006): the one the source had when
// this layer was loaded or saved, else the one listed when it was chosen.
export function pinnedRevision(source, entry) {
  return source?.presetId === entry.preset_id ? source.revision : entry.revision;
}

// The sources after this page's own send, whose reply draws new rows: `sent` and
// `layers` are in the same order, and a reply that isn't what was sent keeps none.
export function carriedSources(sources, sent, layers) {
  const carried = new Map();
  if (!sent || sent.length !== layers.length) return carried;
  const name = layer => String(layer.layer_id ?? '').trim();
  if (sent.some((layer, index) => name(layer) !== name(layers[index]) || layer.layer_type !== layers[index].layer_type)) {
    return carried;
  }
  sent.forEach((layer, index) => {
    if (sources.has(layer.uid)) carried.set(layers[index].uid, sources.get(layer.uid));
  });
  return carried;
}

// The replace body that puts `layer`'s values in the saved layer `current`, keeping
// its name, description, category, and the layer name inside it (quick-items D-007). Null when
// `current` isn't a saved layer.
export function updateBody(current, layer, backend) {
  const stored = current?.structure?.layers;
  if (!isLayerPreset(current) || !Array.isArray(stored) || stored.length !== 1) return null;
  const structure = fft.structureDocument(backend, [layer]);
  if (typeof stored[0]?.layer_id === 'string') structure.layers[0].layer_id = stored[0].layer_id;
  return {name: current.name, description: current.description || '', category: categoryOf(current), structure};
}

// Why a layer can't replace a saved one now, or null: the output fixes some of its
// settings, so what it shows isn't what the user chose (quick-items D-008).
export function updateBlocked(descriptor, backend) {
  const fixed = fft.lockedNames(descriptor, backend);
  if (!fixed.size) return null;
  const labels = (descriptor.fields || []).filter(field => fixed.has(field.name)).map(field => field.label || field.name);
  return `${backend} fixes ${list(labels)}, so an update would replace their saved values. ` +
    'Save a new layer instead.';
}

// The message for a failed preset request. `kind` is 'load', 'save', 'edit', 'delete',
// or 'update' (a saved layer's values).
export function failureText(error, name, kind) {
  if (error?.status === 404) return `${name} was deleted on another device. The list is refreshed.`;
  if (error?.code === 'revision_conflict' && kind === 'update') {
    return `${name} was changed since you last had it here, so nothing was saved. Your edits are still on the page. ` +
      'Choose it again to replace the newer version.';
  }
  if (error?.code === 'revision_conflict') {
    return `${name} was changed on another device. Reload the page to see it; nothing was saved.`;
  }
  if (error?.code === 'limit_exceeded') return 'The Pi holds the most scenes and saved layers it can. Delete one to save another.';
  const verb = {load: 'load', save: 'save', edit: 'change', delete: 'delete', update: 'update'}[kind] || kind;
  return `Could not ${verb} ${name}: ${error?.message || 'the request failed.'}`;
}
