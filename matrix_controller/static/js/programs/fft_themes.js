// Custom FFT themes on the page (fft-themes M3): the rules behind the themes
// editor (fft_themes_editor.js) and the Theme choices (fft_editor.js). The FFT's
// own parser, my_programs/fft_program/themes/custom.py, is the final check
// (D-047); these limits mirror it (D-008, D-009, D-012) so the page can say what
// is wrong before sending.

import {colorToHex, hexToColor} from '../model.js';

export const FILE_NAME = 'themes';
export const PREFIX = 'my_';
export const SUFFIX_MAX = 29;
export const MAX_THEMES = 32;
export const MIN_STOPS = 2;
export const MAX_STOPS = 16;
export const MAX_OVERFLOW = 4;
export const MAX_DESCRIPTION = 80;
export const MAX_CATEGORY = 40;
export const MAX_DOCUMENT_BYTES = 48 * 1024;
export const AXES = ['height', 'column'];
export const AXIS_LABELS = {height: 'By height (bottom to top)', column: 'By column (left to right)'};
export const CATEGORY_LABELS = {default: 'Default', default_vice: 'Default Vice', custom: 'Custom'};

const NAME_PATTERN = /^my_[a-z0-9_]{1,29}$/;
const SUFFIX_PATTERN = /^[a-z0-9_]{1,29}$/;
const NEW_STOPS = [{position: 0, color: [0, 64, 255]}, {position: 1, color: [255, 0, 128]}];
const CATEGORY_TRIM = /^[ \t\r\n\f\v]+|[ \t\r\n\f\v]+$/g;

export const isCustomName = name => typeof name === 'string' && NAME_PATTERN.test(name);

const copy = value => JSON.parse(JSON.stringify(value));

export const categoryValue = value => (typeof value === 'string' ? value.replace(CATEGORY_TRIM, '') : '');
export const categoryLabel = category => (
  Object.hasOwn(CATEGORY_LABELS, category) ? CATEGORY_LABELS[category] : category
);

// ---- Theme choices (D-013, D-014) ----------------------------------------------

// The names launches would register: the saved file's, or none when it can't be
// used (launches then use the tracked default, which has none of its own).
export function savedThemeMetadata(snapshot) {
  if (!snapshot || snapshot.error) return [];
  const list = snapshot.document?.themes;
  if (!Array.isArray(list)) return [];
  return list.filter(theme => isCustomName(theme?.name)).map(theme => {
    const category = categoryValue(theme.category ?? 'custom') || 'custom';
    const stops = copy(Array.isArray(theme.stops) ? theme.stops : []);
    return {
      name: theme.name,
      description: typeof theme.description === 'string' ? theme.description : '',
      category,
      category_label: categoryLabel(category),
      badge: stops,
      copy_source: {
        axis: AXES.includes(theme.axis) ? theme.axis : 'height',
        stops: copy(stops),
        overflow: copy(Array.isArray(theme.overflow) ? theme.overflow : []),
      },
    };
  });
}

export const savedThemeNames = snapshot => savedThemeMetadata(snapshot).map(theme => theme.name);

function themeField(descriptor) {
  return (descriptor?.fields || []).find(field => field.name === 'theme' && field.type === 'choice') || null;
}

// The structure with every layer type's Theme choices extended by custom metadata,
// so fields, reconcile (D-064), presets, and later badges see one list. The
// structure's names come first. Saved metadata replaces a same-named live record,
// because it describes what the next launch will load; live-only names remain.
export function withThemeChoices(structure, themes) {
  const types = structure?.capabilities?.layer_types;
  if (!Array.isArray(types) || !themes.length) return structure;
  const metadata = themes.filter(theme => typeof theme === 'object' && isCustomName(theme?.name));
  const names = themes.map(theme => typeof theme === 'string' ? theme : theme?.name).filter(isCustomName);
  return {
    ...structure,
    capabilities: {
      ...structure.capabilities,
      layer_types: types.map(type => {
        const field = themeField(type?.settings);
        if (!field) return type;
        const choices = [...field.choices, ...names.filter(name => !field.choices.includes(name))];
        const incoming = new Map(metadata.map(theme => [theme.name, theme]));
        const known = new Set((field.choice_metadata || []).map(theme => theme.name));
        const choice_metadata = [
          ...(field.choice_metadata || []).map(theme => (
            incoming.has(theme.name) ? copy(incoming.get(theme.name)) : theme
          )),
          ...metadata.filter(theme => !known.has(theme.name)).map(copy),
        ];
        return {
          ...type,
          settings: {
            ...type.settings,
            fields: type.settings.fields.map(other => (
              other === field ? {...field, choices, choice_metadata} : other
            )),
          },
        };
      }),
    },
  };
}

// The structure's Theme choices without custom names: a stopped run's loaded
// themes are not what the next launch registers (review finding 1).
function withoutCustomThemes(structure) {
  const types = structure?.capabilities?.layer_types;
  if (!Array.isArray(types)) return structure;
  return {
    ...structure,
    capabilities: {
      ...structure.capabilities,
      layer_types: types.map(type => {
        const field = themeField(type?.settings);
        if (!field || !field.choices.some(isCustomName)) return type;
        const choices = field.choices.filter(name => !isCustomName(name));
        const choice_metadata = (field.choice_metadata || []).filter(theme => !isCustomName(theme.name));
        return {
          ...type,
          settings: {
            ...type.settings,
            fields: type.settings.fields.map(other => (
              other === field ? {...field, choices, choice_metadata} : other
            )),
          },
        };
      }),
    },
  };
}

// The structure the page draws from: the saved names added to its Theme
// choices, and a run's loaded custom themes kept only while that run is `live`.
export function themeInfo(structure, saved, live) {
  return withThemeChoices(live ? structure : withoutCustomThemes(structure), saved);
}

// The Theme choices of one layer type in `structure`, or null without a theme field.
export function themeChoices(structure, layerType) {
  const types = structure?.capabilities?.layer_types || [];
  const type = types.find(item => item.layer_type === layerType);
  return themeField(type?.settings)?.choices || null;
}

export function themeMetadata(structure, layerType) {
  const types = structure?.capabilities?.layer_types || [];
  const type = types.find(item => item.layer_type === layerType);
  return themeField(type?.settings)?.choice_metadata || null;
}

export function themeDefault(structure, layerType) {
  const types = structure?.capabilities?.layer_types || [];
  const type = types.find(item => item.layer_type === layerType);
  return themeField(type?.settings)?.default ?? null;
}

// ---- The categorized picker (fft-authoring-workflow M4, D-020–D-023) -------------

export const CATEGORY_STORAGE_KEY = 'rgbmatrix.music-fft.theme-categories.v1';
export const CATEGORY_MEMORY_LIMIT = 64;
const CATEGORY_KEY_MAX = 2 * MAX_CATEGORY; // lowercasing can lengthen a few code points
const OTHER_CATEGORY = 'Other';
// Built-in labels lead, in their stable order; every other group sorts after them.
const LEADING_KEYS = Object.values(CATEGORY_LABELS).map(label => label.toLowerCase());

// D-022: themes group by their displayed label, ignoring case, so `default_vice`,
// `Default Vice`, and `DEFAULT VICE` are one group. Saved spellings never change.
export const categoryKey = category => categoryLabel(categoryValue(category) || 'custom').toLowerCase();

// `items` are {name, category, ...} in display order. Returns [{key, label, themes}]
// with Default, Default Vice, and Custom first, then the rest by key; items keep
// their order inside a group. A heading is the built-in label when one applies,
// otherwise the first item's spelling.
export function groupThemes(items) {
  const groups = new Map();
  for (const item of items || []) {
    const raw = typeof item?.category === 'string' ? item.category : 'custom';
    const key = categoryKey(raw);
    if (!groups.has(key)) {
      const leading = LEADING_KEYS.indexOf(key);
      const label = leading >= 0 ? Object.values(CATEGORY_LABELS)[leading] : categoryLabel(categoryValue(raw) || 'custom');
      groups.set(key, {key, label, themes: []});
    }
    groups.get(key).themes.push(item);
  }
  const rank = key => (LEADING_KEYS.includes(key) ? LEADING_KEYS.indexOf(key) : LEADING_KEYS.length);
  return [...groups.values()].sort((a, b) => rank(a.key) - rank(b.key) || (a.key < b.key ? -1 : a.key > b.key ? 1 : 0));
}

// The picker's groups for one Theme field: each choice once, described by its
// metadata. A choice without metadata (an older descriptor) still appears, in
// Custom when it is a custom name and Other otherwise, with an empty badge.
export function themeGroups(choices, metadata) {
  const byName = new Map();
  for (const item of metadata || []) {
    if (item && typeof item.name === 'string' && !byName.has(item.name)) byName.set(item.name, item);
  }
  const seen = new Set();
  const items = [];
  for (const name of choices || []) {
    if (typeof name !== 'string' || seen.has(name)) continue;
    seen.add(name);
    const item = byName.get(name);
    items.push({
      name,
      description: typeof item?.description === 'string' ? item.description : '',
      category: typeof item?.category === 'string' ? item.category : (isCustomName(name) ? 'custom' : OTHER_CATEGORY),
      badge: Array.isArray(item?.badge) ? item.badge : [],
    });
  }
  return groupThemes(items);
}

// The group that holds `name`, or null.
export const groupOf = (groups, name) => (groups || []).find(group => group.themes.some(item => item.name === name)) || null;

function normalizedCategoryKeys(list) {
  if (!Array.isArray(list)) return [];
  const result = [];
  for (const key of list) {
    if (typeof key !== 'string' || !key || [...key].length > CATEGORY_KEY_MAX) continue;
    const at = result.indexOf(key);
    if (at >= 0) result.splice(at, 1);
    result.push(key);
  }
  return result.slice(-CATEGORY_MEMORY_LIMIT);
}

// D-021: the open category keys, shared by every picker in this browser. Only
// open keys are kept (unseen and closed are the same); the most recently opened
// survive the bound. Missing, malformed, or blocked storage means none are open.
export function readOpenCategories(storage) {
  if (!storage) return [];
  try {
    const raw = storage.getItem(CATEGORY_STORAGE_KEY);
    if (raw === null) return [];
    const record = JSON.parse(raw);
    return record?.version === 1 ? normalizedCategoryKeys(record.open) : [];
  } catch (_error) {
    return [];
  }
}

export function writeOpenCategories(storage, open) {
  if (!storage) return false;
  try {
    storage.setItem(CATEGORY_STORAGE_KEY, JSON.stringify({version: 1, open: normalizedCategoryKeys([...(open || [])])}));
    return true;
  } catch (_error) {
    return false;
  }
}

// `open` with `key` opened (moved to the newest place) or closed.
export function withCategoryOpen(open, key, isOpen) {
  const rest = normalizedCategoryKeys(open).filter(other => other !== key);
  return isOpen ? normalizedCategoryKeys([...rest, key]) : rest;
}

// The headings the picker would show for these items, for the editor's category
// suggestions (D-024); Custom is always offered.
export const categorySuggestions = items => groupThemes([{category: 'custom'}, ...(items || [])]).map(group => group.label);

// ---- New theme from a source (D-009, D-023) ---------------------------------------

// A free custom name for a copy of `source`: my_<built-in> or my_<suffix>_copy,
// then _2, _3, ... on a clash, cut to the suffix limit.
export function copyName(source, taken) {
  const text = String(source ?? '');
  let base = isCustomName(text) ? `${nameSuffix(text)}_copy`
    : text.toLowerCase().replace(/[^a-z0-9_]+/g, '_').replace(/^_+|_+$/g, '');
  if (!base) base = 'theme';
  const used = new Set(taken);
  for (let number = 1; ; number += 1) {
    const tail = number === 1 ? '' : `_${number}`;
    const name = `${PREFIX}${base.slice(0, SUFFIX_MAX - tail.length)}${tail}`;
    if (!used.has(name)) return name;
  }
}

// An independent editable theme copied from `source` ({name, category, axis,
// stops, overflow}): every color list deep-copied, the category kept exactly.
export function copyTheme(source, taken) {
  const description = `Copy of ${source.name}`;
  return {
    name: copyName(source.name, taken),
    description: [...description].slice(0, MAX_DESCRIPTION).join(''),
    category: typeof source.category === 'string' ? source.category : 'custom',
    axis: AXES.includes(source.axis) ? source.axis : 'height',
    stops: copy(Array.isArray(source.stops) ? source.stops : []),
    overflow: copy(Array.isArray(source.overflow) ? source.overflow : []),
  };
}

// What New theme can start from: every draft custom theme (unsaved edits too),
// then every built-in with an exact copy source. `excluded` names the built-ins
// that have none (code or animated themes). Each source is {name, category,
// description, badge, axis, stops, overflow}.
export function themeSources(builtinMetadata, draftThemes) {
  const sources = (draftThemes || []).map(theme => ({
    name: theme.name,
    category: theme.category,
    description: theme.description,
    badge: theme.stops,
    axis: theme.axis,
    stops: theme.stops,
    overflow: theme.overflow,
  }));
  const excluded = [];
  const seen = new Set();
  for (const item of builtinMetadata || []) {
    if (!item || typeof item.name !== 'string' || isCustomName(item.name) || seen.has(item.name)) continue;
    seen.add(item.name);
    const source = item.copy_source;
    if (!source || typeof source !== 'object') {
      excluded.push(item.name);
      continue;
    }
    sources.push({
      name: item.name,
      category: item.category,
      description: item.description,
      badge: Array.isArray(item.badge) ? item.badge : source.stops,
      axis: source.axis,
      stops: source.stops,
      overflow: source.overflow,
    });
  }
  return {sources, excluded};
}

export function excludedNote(names) {
  if (!Array.isArray(names) || !names.length) return '';
  return names.length === 1
    ? `${names[0]} is drawn by code, so it has no color stops to copy.`
    : `${listText(names)} are drawn by code, so they have no color stops to copy.`;
}

// D-018: a run started with a different saved themes file and a layer uses a
// custom theme, so only a relaunch shows it (FFT loads themes at launch, D-005).
export function themesNeedRelaunch(themesChanged, layers) {
  return Boolean(themesChanged) && layers.some(layer => isCustomName(layer.settings?.theme));
}

const listText = items => (items.length === 1 ? items[0]
  : `${items.slice(0, -1).join(', ')} and ${items.at(-1)}`);

// The page message for layers that use the default theme instead of theirs:
// after a launch (the child's theme_fallbacks, D-013) or after a save removed a
// theme an unsent layer used (D-017). Each item is {layer_id, theme}.
export function fallbackNote(items, fallback = 'ocean') {
  if (!Array.isArray(items) || !items.length) return '';
  const byTheme = new Map();
  for (const item of items) {
    const theme = String(item.theme);
    if (!byTheme.has(theme)) byTheme.set(theme, []);
    byTheme.get(theme).push(String(item.layer_id || '').trim() || '(no name)');
  }
  return [...byTheme].map(([theme, layers]) =>
    `${theme} isn't saved on the Pi, so ${layers.length === 1 ? 'layer' : 'layers'} ${listText(layers)} ` +
    `${layers.length === 1 ? 'uses' : 'use'} ${fallback}.`).join(' ');
}

// ---- The document (D-008, D-015) ---------------------------------------------------

export function newTheme(taken) {
  const used = new Set(taken);
  let number = 1;
  while (used.has(`${PREFIX}theme_${number}`)) number += 1;
  return {
    name: `${PREFIX}theme_${number}`,
    description: '',
    category: 'custom',
    axis: 'height',
    stops: copy(NEW_STOPS),
    overflow: [],
  };
}

// A copy of `document` in the editor's shape. Anything unexpected becomes
// something the editor can draw; the parser still checks what is saved.
export function editable(document) {
  const themes = Array.isArray(document?.themes) ? document.themes : [];
  const stopsOf = list => (Array.isArray(list) ? list : []).map(stop => ({
    position: typeof stop?.position === 'number' ? stop.position : 0,
    color: Array.isArray(stop?.color) && stop.color.length === 3 ? stop.color.map(Number) : [0, 0, 0],
  }));
  return {
    themes: themes.map(theme => ({
      name: typeof theme?.name === 'string' ? theme.name : '',
      description: typeof theme?.description === 'string' ? theme.description : '',
      category: categoryValue(theme?.category ?? 'custom') || 'custom',
      axis: AXES.includes(theme?.axis) ? theme.axis : 'height',
      stops: stopsOf(theme?.stops),
      overflow: (Array.isArray(theme?.overflow) ? theme.overflow : []).map(stopsOf),
    })),
  };
}

// The suffix the name input shows (the my_ prefix is drawn in front of it).
export const nameSuffix = name => (String(name).startsWith(PREFIX) ? String(name).slice(PREFIX.length) : String(name));

// A new stop in the widest gap, colored as the gradient is there. Returns the
// list unchanged when it is full.
export function addStop(stops) {
  if (stops.length >= MAX_STOPS) return stops;
  let gap = 0;
  for (let index = 1; index < stops.length; index += 1) {
    if (stops[index].position - stops[index - 1].position > stops[gap + 1].position - stops[gap].position) gap = index - 1;
  }
  const low = stops[gap];
  const high = stops[gap + 1];
  const position = Math.round(((low.position + high.position) / 2) * 1000) / 1000;
  const color = low.color.map((channel, index) => Math.round((channel + high.color[index]) / 2));
  return [...stops.slice(0, gap + 1), {position, color}, ...stops.slice(gap + 1)];
}

// The ends are fixed at 0 and 1 (themes/color_stops.py), so only inner stops go.
export const canRemoveStop = (stops, index) => stops.length > MIN_STOPS && index > 0 && index < stops.length - 1;

// The CSS gradient a stop list previews as: linear in RGB, like build_lut.
// `axis` 'height' runs bottom to top, 'column' left to right.
export function gradientCss(stops, axis = 'column') {
  const parts = stops
    .filter(stop => Number.isFinite(stop.position) && Array.isArray(stop.color))
    .map(stop => `${colorToHex(stop.color.map(channel => Math.max(0, Math.min(255, Math.round(channel) || 0))))} ` +
      `${Math.max(0, Math.min(1, stop.position)) * 100}%`);
  if (parts.length < 2) return 'none';
  return `linear-gradient(${axis === 'height' ? 'to top' : 'to right'}, ${parts.join(', ')})`;
}

export {colorToHex, hexToColor};

// Python's json.dumps(separators=(",", ":")) escapes every UTF-16 unit outside
// space..~ as \uXXXX (six bytes); JSON.stringify leaves most of them raw. The
// short escapes (\n, \t, ...) are the same length in both.
export function compactSize(document) {
  const text = JSON.stringify(document);
  let extra = 0;
  for (let index = 0; index < text.length; index += 1) {
    const code = text.charCodeAt(index);
    if (code >= 0x7f) extra += 5;
  }
  return text.length + extra;
}

function stopListError(stops, where) {
  if (!Array.isArray(stops) || stops.length < MIN_STOPS || stops.length > MAX_STOPS) {
    return `${where} needs ${MIN_STOPS} to ${MAX_STOPS} colors.`;
  }
  let previous = -Infinity;
  for (const stop of stops) {
    if (typeof stop.position !== 'number' || !Number.isFinite(stop.position) || stop.position < 0 || stop.position > 1) {
      return `${where}: each position must be a number from 0 to 1.`;
    }
    if (stop.position < previous) return `${where}: positions must not decrease from top to bottom.`;
    previous = stop.position;
    if (!Array.isArray(stop.color) || stop.color.length !== 3 ||
        stop.color.some(channel => !Number.isInteger(channel) || channel < 0 || channel > 255)) {
      return `${where}: each color must be a valid color.`;
    }
  }
  if (stops[0].position !== 0 || stops.at(-1).position !== 1) return `${where} must start at 0 and end at 1.`;
  return null;
}

// The draft's problems, keyed `index.name`, `index.description`, `index.stops`,
// `index.overflow.n` (n from 0), and `document` for the whole file.
export function themeErrors(document) {
  const errors = {};
  const themes = document.themes;
  if (themes.length > MAX_THEMES) errors.document = `At most ${MAX_THEMES} themes.`;
  const seen = new Set();
  themes.forEach((theme, index) => {
    const suffix = nameSuffix(theme.name);
    if (!theme.name.startsWith(PREFIX) || !SUFFIX_PATTERN.test(suffix)) {
      errors[`${index}.name`] = `Use 1 to ${SUFFIX_MAX} lowercase letters, digits, or underscores after ${PREFIX}.`;
    } else if (seen.has(theme.name)) {
      errors[`${index}.name`] = `Another theme is already called ${theme.name}.`;
    }
    seen.add(theme.name);
    // Python counts code points, not UTF-16 units.
    if ([...theme.description].length > MAX_DESCRIPTION) {
      errors[`${index}.description`] = `At most ${MAX_DESCRIPTION} characters.`;
    }
    const rawCategory = theme.category ?? 'custom';
    const category = categoryValue(rawCategory);
    if (typeof rawCategory !== 'string' || !category || [...category].length > MAX_CATEGORY) {
      errors[`${index}.category`] = `Use 1 to ${MAX_CATEGORY} characters.`;
    } else if (rawCategory !== category) {
      errors[`${index}.category`] = 'Remove whitespace at the start or end.';
    }
    const stopsError = stopListError(theme.stops, 'Colors');
    if (stopsError) errors[`${index}.stops`] = stopsError;
    if (theme.overflow.length > MAX_OVERFLOW) errors[`${index}.overflow`] = `At most ${MAX_OVERFLOW} overflow color lists.`;
    theme.overflow.forEach((stops, layer) => {
      const error = stopListError(stops, `Overflow ${layer + 1}`);
      if (error) errors[`${index}.overflow.${layer}`] = error;
    });
  });
  if (!errors.document) {
    const size = compactSize(document);
    if (size > MAX_DOCUMENT_BYTES) {
      errors.document = `The themes are too large to save (${size} of ${MAX_DOCUMENT_BYTES} bytes). Remove some colors or themes.`;
    }
  }
  return errors;
}

// How many themes differ from the saved file: one per edited, added, or removed theme.
export function changedThemeCount(draft, saved) {
  const a = draft?.themes || [];
  const b = editable(saved).themes;
  let count = Math.abs(a.length - b.length);
  for (let index = 0; index < Math.min(a.length, b.length); index += 1) {
    if (JSON.stringify(a[index]) !== JSON.stringify(b[index])) count += 1;
  }
  return count;
}
