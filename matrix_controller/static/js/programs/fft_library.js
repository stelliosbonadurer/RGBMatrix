// The FFT Library page's rules (fft-authoring-workflow M7 part b: D-012–D-015,
// D-031, D-038, D-039). Pure, so node --test covers it; fft_library.js draws it.
//
// The page reads two things: GET /api/v1/fft-library ({presets, themes}, each
// section possibly {error, code}) and the static catalog, which holds the
// built-in Default and the built-in theme metadata. It computes theme references
// and the Default itself (D-031).

import * as fft from './fft.js';
import {noteLines, rangeLines} from './fft_notes.js';
import * as presets from './fft_presets.js';
import * as themes from './fft_themes.js';

const copy = value => JSON.parse(JSON.stringify(value));
const isObject = value => Boolean(value) && typeof value === 'object' && !Array.isArray(value);
const hasOwn = (object, key) => Object.prototype.hasOwnProperty.call(object, key);
const plural = (count, word) => `${count} ${word}${count === 1 ? '' : 's'}`;

// ---- Category memory (D-039) -----------------------------------------------------

// The library's open categories, apart from the main page's (D-032, D-021). A key
// is "preset:", "layer:", or "theme:" and a lowercased category.
export const MEMORY_KEY = 'rgbmatrix.music-fft.library-categories.v1';
export const MEMORY_KEY_MAX = 'preset:'.length + 2 * Math.max(presets.CATEGORY_MAX, themes.MAX_CATEGORY);
export const SECTIONS = ['preset', 'layer', 'theme'];
export const memoryKey = (section, groupKey) => `${SECTIONS.includes(section) ? section : 'preset'}:${groupKey}`;

// ---- The read model ----------------------------------------------------------------

const sectionError = section => {
  if (!isObject(section)) return 'the controller sent no data for it.';
  return typeof section.error === 'string' && section.error ? section.error : null;
};

// Every built-in theme the catalog describes, once, in the catalog's order. A
// custom name in the catalog (a running FFT's live themes) is left to the saved file.
function builtinThemes(structure) {
  const byName = new Map();
  for (const type of fft.layerTypes(structure)) {
    for (const item of themes.themeMetadata(structure, type.layer_type) || []) {
      if (!item || typeof item.name !== 'string' || themes.isCustomName(item.name) || byName.has(item.name)) continue;
      const source = isObject(item.copy_source) ? item.copy_source : null;
      byName.set(item.name, {
        name: item.name,
        display_name: themes.displayName(item), // its ID, but for the Mood Colors
        description: typeof item.description === 'string' ? item.description : '',
        category: typeof item.category === 'string' ? item.category : 'default',
        badge: Array.isArray(item.badge) ? item.badge : [],
        builtin: true,
        axis: source && themes.AXES.includes(source.axis) ? source.axis : null,
        stops: source && Array.isArray(source.stops) ? source.stops : null,
        overflow: source && Array.isArray(source.overflow) ? source.overflow : [],
      });
    }
  }
  return [...byName.values()];
}

// `reply` is the library body; `catalog` the static catalog, or null when it
// couldn't load (no Default, no built-in themes, settings shown raw).
// Returns {structure, defaultEntry, presets: {error, entries, limits},
// themes: {error, revision, document, items, groups}}.
export function libraryView(reply, catalog) {
  const structure = catalog?.structure || null;
  const presetSection = reply?.presets;
  const presetError = sectionError(presetSection);
  const entries = !presetError && Array.isArray(presetSection.presets) ? presetSection.presets : [];
  const limits = !presetError && isObject(presetSection.limits) ? presetSection.limits : {};
  const themeSection = reply?.themes;
  const themeError = sectionError(themeSection);
  const custom = themeError ? [] : themes.savedThemeMetadata(themeSection).map(item => ({
    name: item.name,
    display_name: item.display_name,
    description: item.description,
    category: item.category,
    badge: item.badge,
    builtin: false,
    axis: item.copy_source.axis,
    stops: item.copy_source.stops,
    overflow: item.copy_source.overflow,
  }));
  const items = [...builtinThemes(structure), ...custom];
  return {
    structure,
    defaultEntry: structure ? presets.defaultPreset(catalog) : null,
    presets: {error: presetError, entries, limits},
    themes: {
      error: themeError,
      revision: themeError ? null : themeSection.revision,
      document: themeError ? null : themeSection.document,
      items,
      groups: themes.groupThemes(items),
    },
  };
}

// The groups of one preset kind, keyed for the library's memory.
export function presetGroups(entries, kind) {
  const list = kind === presets.LAYER_KIND ? presets.layerPresets(entries) : presets.fullPresets(entries);
  const section = kind === presets.LAYER_KIND ? 'layer' : 'preset';
  return presets.groupPresets(list).map(group => ({...group, key: memoryKey(section, group.key)}));
}

export const themeGroups = view => view.themes.groups.map(group => ({...group, key: memoryKey('theme', group.key)}));

// ---- Cards ------------------------------------------------------------------------

export const kindLabel = entry =>
  (entry?.builtin ? 'Built-in scene' : presets.isLayerPreset(entry) ? 'Layer' : 'Scene');

// What a label or confirmation calls a record, where a plain "layer" could mean
// one in the draft (quick-items D-002).
export const kindNoun = entry => (presets.isLayerPreset(entry) ? 'saved layer' : 'scene');

export const layersOf = entry => (Array.isArray(entry?.structure?.layers) ? entry.structure.layers : []);

// The closed card's line: category, output, layers.
export function presetLine(entry) {
  const parts = [entry?.builtin ? presets.BUILTIN_LABEL : presets.categoryLabel(presets.categoryOf(entry))];
  const backend = entry?.structure?.output_backend;
  if (typeof backend === 'string' && backend) parts.push(`${backend} output`);
  parts.push(plural(layersOf(entry).length, 'layer'));
  return parts.join(' · ');
}

// An open card's facts as [label, value].
export function presetFacts(entry, labelOf = id => id) {
  const facts = [['Kind', kindLabel(entry)]];
  if (!entry?.builtin) facts.push(['Category', presets.categoryLabel(presets.categoryOf(entry))]);
  const backend = entry?.structure?.output_backend;
  if (typeof backend === 'string' && backend) facts.push(['Output', backend]);
  const colors = entry?.structure?.colors;
  if (colors?.source === 'map') facts.push(['Mood Colors', 'From the wheel']);
  else if (typeof colors?.theme === 'string') facts.push(['Mood Colors', themes.namedThemes({...colors, rotation_themes: colors.rotation_enabled ? colors.rotation_themes : []}).map(labelOf).join(', ')]);
  facts.push(['Layers', String(layersOf(entry).length)]);
  return facts;
}

// The editor's order: the top layer first (D-054).
export const layerRows = entry => fft.displayRows(layersOf(entry));
export const layerName = layer => (typeof layer?.layer_id === 'string' && layer.layer_id ? layer.layer_id : 'Unnamed layer');

const stable = value => {
  if (Array.isArray(value)) return value.map(stable);
  if (isObject(value)) return Object.fromEntries(Object.keys(value).sort().map(key => [key, stable(value[key])]));
  return value;
};
const byPosition = list => (Array.isArray(list) ? [...list].sort((a, b) => (a?.position ?? 0) - (b?.position ?? 0)) : list);

// Equal settings, with a point list's order ignored (the FFT sorts them).
export function sameSetting(field, a, b) {
  if (field?.type === 'points') return JSON.stringify(stable(byPosition(a))) === JSON.stringify(stable(byPosition(b)));
  return JSON.stringify(stable(a)) === JSON.stringify(stable(b));
}

const numberText = value => String(Number(value.toPrecision(6)));
export const rawText = value => (typeof value === 'string' ? value : JSON.stringify(value));

// A setting's value as shown: On/Off, a number in display units (brightness 0.55
// as 55), the value otherwise. A point list is one "position → value" line per point.
export function settingText(field, value) {
  if (field?.type === 'points') {
    const valueName = (field.item_fields || []).map(item => item.name).find(name => name !== 'position');
    if (!Array.isArray(value)) return [rawText(value)];
    return byPosition(value).map(point => {
      const position = typeof point?.position === 'number' ? numberText(point.position) : rawText(point?.position);
      const other = point?.[valueName];
      return `${position} → ${typeof other === 'number' ? numberText(other) : rawText(other)}`;
    });
  }
  if (field?.type === 'boolean' && typeof value === 'boolean') return value ? 'On' : 'Off';
  if (typeof value === 'string' && field?.choice_labels?.[value]) return field.choice_labels[value];
  if (typeof value === 'number' && Number.isFinite(value)) {
    // The unit is in the row's label, as in the editor (displayParameter).
    return numberText(field?.display?.scale ? fft.toDisplay(field, value) : value);
  }
  return rawText(value);
}

// One layer's settings (D-038): the editor's sections, holding only the
// fields that apply to its own values, each row {name, label, text, changed,
// missing}; `text` is an array for a point or theme list. `labelOf` names a theme ID. A setting or layer type this
// catalog doesn't describe is listed raw in `unknown`. Returns {known, sections, unknown}.
export function layerDetail(layer, structure, labelOf = id => id) {
  const settings = isObject(layer?.settings) ? layer.settings : {};
  const descriptor = fft.descriptorFor(structure, layer?.layer_type);
  if (!descriptor) {
    return {known: false, sections: [], unknown: Object.entries(settings).map(([name, value]) => ({name, text: rawText(value)}))};
  }
  const names = new Set((descriptor.fields || []).map(field => field.name));
  const sections = fft.layerSections(descriptor).map(section => ({
    id: section.id,
    label: section.label,
    rows: section.fields
      .filter(field => fft.isShown(field, {...defaults(descriptor), ...settings}, descriptor.fields))
      .map(field => {
        const missing = !hasOwn(settings, field.name);
        const value = missing ? field.default : settings[field.name];
        const count = settings[field.count_field] ?? defaults(descriptor)[field.count_field];
        const label = field.display?.unit ? `${field.label || field.name} (${field.display.unit})` : field.label || field.name;
        return {
          name: field.name,
          label,
          text: field.type === 'notes' && Array.isArray(value)
            ? noteLines(value, field.notes, count)
            : field.type === 'ranges' && Array.isArray(value)
            ? rangeLines(value, count)
            : field.type === 'themes' && Array.isArray(value)
            ? (value.length ? value.map(name => labelOf(rawText(name))) : 'None')
            : themes.THEME_FIELDS.includes(field.name) && typeof value === 'string' ? labelOf(value) : settingText(field, value),
          changed: !missing && !sameSetting(field, value, field.default),
          missing,
        };
      }),
  })).filter(section => section.rows.length);
  const unknown = Object.entries(settings).filter(([name]) => !names.has(name)).map(([name, value]) => ({name, text: rawText(value)}));
  return {known: true, sections, unknown};
}

export function unknownLayerText(detail, layerType) {
  if (detail?.known && !detail.unknown?.length) return null;
  return detail?.known
    ? 'Unknown to this FFT version; loading the layer drops these settings:'
    : `Unknown to this FFT version: layer type ${layerType ?? '?'}. Its settings are shown as saved below.`;
}

function defaults(descriptor) {
  return Object.fromEntries((descriptor.fields || []).map(field => [field.name, field.default]));
}

// ---- Themes -----------------------------------------------------------------------

export const themeKindLabel = item => (item?.builtin ? 'Built-in theme' : 'Custom theme');
export const axisLabel = axis => themes.AXIS_LABELS[axis] || 'Not listed';

// Name the fallback in a delete warning only when every layer type that has a
// theme uses the same one (`current-bars` -> `ocean`; `music-automata` has no
// theme). A type with a different default must not make the warning misleading.
export function sharedFallbackTheme(structure) {
  const types = fft.layerTypes(structure)
    .filter(type => (type.settings?.fields || []).some(field => field.name === 'theme'));
  const defaults = types.map(type => themes.themeDefault(structure, type.layer_type));
  return types.length && defaults.every(name => typeof name === 'string' && name && name === defaults[0])
    ? defaults[0]
    : null;
}

// The closed theme card's line. A custom theme's ID shows when its name is another,
// because names may repeat (quick-items D-018).
export const themeLine = item => [item.builtin ? 'Built-in' : 'Custom', themes.categoryLabel(item.category),
  ...(item.builtin || item.display_name === item.name ? [] : [item.name])].join(' · ');

// What the page calls a theme ID: the display name of its last read that had it, or
// the ID. `labels` is the page's Map; keepThemeLabels adds a read to it.
export const themeLabel = (labels, id) => labels.get(id) ?? id;
export function keepThemeLabels(labels, view) {
  for (const item of view.themes.items) labels.set(item.name, item.display_name);
}

// A stop as shown: "0.33 · 155, 60, 15".
export const stopText = stop => `${typeof stop?.position === 'number' ? numberText(stop.position) : '?'} · ${
  Array.isArray(stop?.color) ? themes.colorText(stop.color) : '?'}`;

// Every layer of a saved scene or layer whose Theme, particle theme, or rotation names `name`,
// and the scene's Mood Colors when they do: [{preset_id, name, kind, layers}],
// in list order, `layers` named in the editor's order.
export function themeReferences(entries, name) {
  const result = [];
  for (const entry of entries || []) {
    const layers = layerRows(entry).filter(layer => themes.namedThemes(layer?.settings).includes(name)).map(layerName);
    if (themes.namedThemes(entry?.structure?.colors).includes(name)) layers.push('the Mood Colors');
    if (layers.length) result.push({preset_id: entry.preset_id, name: entry.name, kind: presets.isLayerPreset(entry) ? presets.LAYER_KIND : 'preset', layers});
  }
  return result;
}

// The custom-theme delete confirmation (D-015): who uses it, that they are kept
// and fall back on Load, and that a running FFT keeps it until relaunch.
export function deleteThemeText(name, references, {presetsUsable = true, fallback = 'the default theme'} = {}) {
  const lines = [`Delete theme ${name}? This can't be undone.`];
  if (!presetsUsable) {
    lines.push("The saved scenes and layers can't be read right now, so the ones that use this theme can't be listed.");
  } else if (!references.length) {
    lines.push('No saved scene or layer uses it.');
  } else {
    lines.push(references.length === 1
      ? `1 saved scene or layer uses it. It is kept, and its layers switch to ${fallback}, or leave it out of their rotation, when loaded:`
      : `${references.length} saved scenes and layers use it. They are kept, and their layers switch to ${fallback}, or leave it out of their rotation, when loaded:`);
    for (const reference of references) {
      lines.push(`• ${reference.name} (${kindNoun(reference)}): ${reference.layers.join(', ')}`);
    }
  }
  lines.push('A running Evolvi Music keeps it until it next launches.');
  return lines.join('\n');
}

export function deletePresetText(entry) {
  return `Delete ${kindNoun(entry)} ${entry.name}? This can't be undone.`;
}

// The themes document with one theme left out, or with one theme's category
// changed. Every other entry is sent back exactly as it was read.
export function withoutTheme(document, name) {
  const next = isObject(document) ? copy(document) : {};
  next.themes = (Array.isArray(next.themes) ? next.themes : []).filter(theme => theme?.name !== name);
  return next;
}

export function withThemeCategory(document, name, category) {
  const next = isObject(document) ? copy(document) : {};
  next.themes = (Array.isArray(next.themes) ? next.themes : []).map(theme => (theme?.name === name ? {...theme, category} : theme));
  return next;
}

// ---- Category forms ------------------------------------------------------------------

// A theme's category follows the FFT's parser (custom.py): trimmed, at most 40
// code points. Empty saves as Custom.
export function themeCategoryError(text) {
  const trimmed = themes.categoryValue(String(text ?? ''));
  if ([...trimmed].length > themes.MAX_CATEGORY) return `Use at most ${themes.MAX_CATEGORY} characters.`;
  return null;
}
export const themeBodyCategory = text => themes.categoryValue(String(text ?? '')) || 'custom';
export const themeCategoryInput = item => (themes.categoryKey(item?.category) === 'custom' ? '' : item.category);

// ---- Replies -------------------------------------------------------------------------

const VERBS = {category: ['change the category of', 'changed'], delete: ['delete', 'deleted']};

// The message for a failed change. `action` is 'category' or 'delete'.
export function failureText(error, subject, action, {conflictSubject = subject} = {}) {
  const [verb, done] = VERBS[action] || [action, 'changed'];
  if (error?.status === 404) return `${subject} is no longer on the Pi. The library is refreshed.`;
  if (error?.status === 409 || error?.code === 'revision_conflict') {
    return `${conflictSubject} changed somewhere else first, so nothing was ${done}. The library is refreshed; try again.`;
  }
  return `Could not ${verb} ${subject}: ${error?.message || 'the request failed.'}`;
}

// The header's line about saved records.
export function statusLine(view) {
  const parts = [];
  if (view.presets.error) parts.push('Saved scenes and layers unavailable');
  else {
    const max = Number.isInteger(view.presets.limits.max_presets) ? view.presets.limits.max_presets : presets.PRESET_LIMIT;
    const layers = presets.layerPresets(view.presets.entries).length;
    parts.push(`${view.presets.entries.length} of ${max} saved (${plural(view.presets.entries.length - layers, 'scene')}, ${plural(layers, 'layer')})`);
  }
  const custom = view.themes.items.filter(item => !item.builtin).length;
  parts.push(view.themes.error ? 'custom themes unavailable' : plural(custom, 'custom theme'));
  return parts.join(' · ');
}
