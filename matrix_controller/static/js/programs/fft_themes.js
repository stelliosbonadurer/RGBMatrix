// Custom FFT themes on the page (fft-themes M3): the rules behind the themes
// editor (fft_themes_editor.js) and the Theme choices (fft_editor.js). The FFT's
// own parser, my_programs/fft_program/themes/custom.py, is the final check
// (D-047); these limits mirror it (D-008, D-009, D-012) so the page can say what
// is wrong before sending.

import {colorToHex, hexToColor} from '../model.js';

export const FILE_NAME = 'themes';
export const PREFIX = 'my_';
export const MAX_THEMES = 32;
export const MIN_STOPS = 2;
export const MAX_STOPS = 16;
export const MAX_OVERFLOW = 4;
export const MAX_DESCRIPTION = 80;
export const MAX_CATEGORY = 40;
export const MAX_DISPLAY_NAME = 40;
export const MAX_DOCUMENT_BYTES = 48 * 1024;
export const AXES = ['height', 'column'];
export const AXIS_LABELS = {height: 'By height (bottom to top)', column: 'By column (left to right)'};
export const CATEGORY_LABELS = {shared: 'Display Colors', default: 'Default', default_vice: 'Default Vice', album: 'Album Cover', notes: 'Notes', custom: 'Custom'};

const NAME_PATTERN = /^my_[a-z0-9_]{1,29}$/;
const NEW_STOPS = [{position: 0, color: [0, 64, 255]}, {position: 1, color: [255, 0, 128]}];
const TEXT_TRIM = /^[ \t\r\n\f\v]+|[ \t\r\n\f\v]+$/g;
const CONTROL = /[\u0000-\u001f\u007f-\u009f]/; // Unicode Cc, as Python's unicodedata

export const isCustomName = name => typeof name === 'string' && NAME_PATTERN.test(name);

const copy = value => JSON.parse(JSON.stringify(value));

const trimmed = value => (typeof value === 'string' ? value.replace(TEXT_TRIM, '') : '');
export const categoryValue = trimmed;

// quick-items D-016: a custom theme's `name` is its permanent ID, the value layers
// store; `display_name` is what the pages call it. Without one it shows its ID, as
// a built-in shows its name.
export const nameValue = trimmed;
export const displayName = theme => trimmed(theme?.display_name) || String(theme?.name ?? '');
export const categoryLabel = category => (
  Object.hasOwn(CATEGORY_LABELS, category) ? CATEGORY_LABELS[category] : category
);

// The name and, when it is another text, the ID: for a choice or a confirmation where
// two themes may have the same name (D-018).
export const nameWithId = theme => (displayName(theme) === theme?.name ? theme.name : `${displayName(theme)} (${theme?.name})`);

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
      display_name: displayName(theme),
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

// The settings that name a theme: the layer's, and its particles' own.
export const THEME_FIELDS = Object.freeze(['theme', 'particle_theme']);
// The setting that lists themes, in order: a layer's rotation. Its choices are the
// Theme field's.
export const THEME_LIST_FIELD = 'rotation_themes';
const isThemeField = field => THEME_FIELDS.includes(field.name) && field.type === 'choice';

// Every theme a layer's settings name, in use or not.
export function namedThemes(settings) {
  const list = settings?.[THEME_LIST_FIELD];
  return [...THEME_FIELDS.map(name => settings?.[name]), ...(Array.isArray(list) ? list : [])]
    .filter(name => typeof name === 'string');
}

// A theme list with one moved by `delta` places, unless that leaves the list.
export function moveTheme(names, index, delta) {
  const to = index + delta;
  if (to < 0 || to >= names.length) return names;
  const next = [...names];
  next.splice(to, 0, ...next.splice(index, 1));
  return next;
}

// The layer's own Theme field. It alone carries choice_metadata; every theme field has
// the same choices.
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
              other === field ? {...field, choices, choice_metadata}
                : isThemeField(other) ? {...other, choices} : other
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
              other === field ? {...field, choices, choice_metadata}
                : isThemeField(other) ? {...other, choices} : other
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
// with Display Colors, Default, Default Vice, Album Cover, Notes, and Custom first, then the rest by key; items keep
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
      display_name: displayName(item || {name}),
      description: typeof item?.description === 'string' ? item.description : '',
      category: typeof item?.category === 'string' ? item.category : (isCustomName(name) ? 'custom' : OTHER_CATEGORY),
      badge: Array.isArray(item?.badge) ? item.badge : [],
    });
  }
  return groupThemes(items);
}

// The group that holds `name`, or null.
export const groupOf = (groups, name) => (groups || []).find(group => group.themes.some(item => item.name === name)) || null;

function normalizedCategoryKeys(list, keyMax = CATEGORY_KEY_MAX) {
  if (!Array.isArray(list)) return [];
  const result = [];
  for (const key of list) {
    if (typeof key !== 'string' || !key || [...key].length > keyMax) continue;
    const at = result.indexOf(key);
    if (at >= 0) result.splice(at, 1);
    result.push(key);
  }
  return result.slice(-CATEGORY_MEMORY_LIMIT);
}

// D-021: the open category keys, shared by every picker in this browser. Only
// open keys are kept (unseen and closed are the same); the most recently opened
// survive the bound. Missing, malformed, or blocked storage means none are open.
// `memoryKey` and `keyMax` let another list keep its own record the same way
// (the preset categories, fft-authoring-workflow D-032).
export function readOpenCategories(storage, {memoryKey = CATEGORY_STORAGE_KEY, keyMax = CATEGORY_KEY_MAX} = {}) {
  if (!storage) return [];
  try {
    const raw = storage.getItem(memoryKey);
    if (raw === null) return [];
    const record = JSON.parse(raw);
    return record?.version === 1 ? normalizedCategoryKeys(record.open, keyMax) : [];
  } catch (_error) {
    return [];
  }
}

export function writeOpenCategories(storage, open, {memoryKey = CATEGORY_STORAGE_KEY, keyMax = CATEGORY_KEY_MAX} = {}) {
  if (!storage) return false;
  try {
    storage.setItem(memoryKey, JSON.stringify({version: 1, open: normalizedCategoryKeys([...(open || [])], keyMax)}));
    return true;
  } catch (_error) {
    return false;
  }
}

// `open` with `key` opened (moved to the newest place) or closed.
export function withCategoryOpen(open, key, isOpen, {keyMax = CATEGORY_KEY_MAX} = {}) {
  const rest = normalizedCategoryKeys(open, keyMax).filter(other => other !== key);
  return isOpen ? normalizedCategoryKeys([...rest, key], keyMax) : rest;
}

// The headings the picker would show for these items, for the editor's category
// suggestions (D-024); Custom is always offered.
export const categorySuggestions = items => groupThemes([{category: 'custom'}, ...(items || [])]).map(group => group.label);

// ---- New theme from a source (D-009, D-023) ---------------------------------------

// Eight random bytes. Not randomUUID: the page is served over plain HTTP.
const randomBytes = () => globalThis.crypto.getRandomValues(new Uint8Array(8));

// A new theme's permanent ID (quick-items D-017): my_ and 16 hex digits no theme in
// `existing` has.
export function newId(existing, bytes = randomBytes) {
  const used = new Set((existing || []).map(theme => theme.name));
  for (;;) {
    const id = `${PREFIX}${[...bytes()].map(byte => byte.toString(16).padStart(2, '0')).join('')}`;
    if (!used.has(id)) return id;
  }
}

// `<text><tail>`, cut in `text` to the display name limit.
const fitName = (text, tail) => {
  const stem = [...text].slice(0, MAX_DISPLAY_NAME - [...tail].length).join('');
  return `${stem.replace(TEXT_TRIM, '')}${tail}`;
};

// A starting display name: `<text><ending>`, then with 2, 3, ... after it while a
// theme in `existing` shows the same name ignoring case. Names may repeat (D-018);
// this only keeps the page from starting two alike.
export function freeDisplayName(text, existing, ending = '') {
  const used = new Set((existing || []).map(theme => displayName(theme).toLowerCase()));
  const base = trimmed(String(text ?? '').replace(new RegExp(CONTROL, 'g'), ' ')) || 'Theme';
  for (let number = 1; ; number += 1) {
    const name = fitName(base, number === 1 ? ending : `${ending} ${number}`);
    if (!used.has(name.toLowerCase())) return name;
  }
}

// An independent editable theme copied from `source` ({name, display_name, category,
// axis, stops, overflow}): every color list deep-copied, the category kept exactly.
// `existing` is the draft's themes.
export function copyTheme(source, existing) {
  const description = `Copy of ${displayName(source)}`;
  return {
    name: newId(existing),
    display_name: freeDisplayName(displayName(source), existing, ' copy'),
    description: [...description].slice(0, MAX_DESCRIPTION).join(''),
    category: typeof source.category === 'string' ? source.category : 'custom',
    axis: AXES.includes(source.axis) ? source.axis : 'height',
    stops: copy(Array.isArray(source.stops) ? source.stops : []),
    overflow: copy(Array.isArray(source.overflow) ? source.overflow : []),
  };
}

// What New theme can start from: every draft custom theme (unsaved edits too),
// then every built-in with an exact copy source. `excluded` names the built-ins
// that have none (code or animated themes). Each source is {name, display_name,
// category, description, badge, axis, stops, overflow}.
export function themeSources(builtinMetadata, draftThemes) {
  const sources = (draftThemes || []).map(theme => ({
    name: theme.name,
    display_name: displayName(theme),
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
      display_name: item.name,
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
// `colors` are the display's shared ones, when a layer shows them.
export function themesNeedRelaunch(themesChanged, layers, colors = null) {
  return Boolean(themesChanged) && [...layers.map(layer => layer.settings), colors]
    .some(settings => namedThemes(settings).some(isCustomName));
}

const listText = items => (items.length === 1 ? items[0]
  : `${items.slice(0, -1).join(', ')} and ${items.at(-1)}`);

// The page message for layers that use the default theme instead of theirs:
// after a launch (the child's theme_fallbacks, D-013) or after a save removed a
// theme an unsent layer used (D-017). Each item is {layer_id, theme}; `labelOf`
// names a theme ID. One whose `path` ends in the theme list was left out of a rotation, and
// one under structure.colors is of the display's shared colors.
export function fallbackNote(items, fallback = 'ocean', labelOf = id => id) {
  if (!Array.isArray(items) || !items.length) return '';
  const groups = new Map();
  for (const item of items) {
    const theme = String(item.theme);
    const listed = String(item.path || '').endsWith(THEME_LIST_FIELD);
    const shared = String(item.path || '').startsWith('structure.colors');
    const key = `${listed} ${shared} ${theme}`;
    if (!groups.has(key)) groups.set(key, {theme, listed, shared, layers: []});
    groups.get(key).layers.push(String(item.layer_id || '').trim() || '(no name)');
  }
  return [...groups.values()].map(({theme, listed, shared, layers}) => {
    if (shared) {
      return `${labelOf(theme)} isn't saved on the Pi, so the display colors ` +
        `${listed ? 'leave it out of their rotation' : `use ${fallback}`}.`;
    }
    const one = layers.length === 1;
    const what = listed ? `${one ? 'leaves' : 'leave'} it out of the rotation` : `${one ? 'uses' : 'use'} ${fallback}`;
    return `${labelOf(theme)} isn't saved on the Pi, so ${one ? 'layer' : 'layers'} ${listText(layers)} ${what}.`;
  }).join(' ');
}

// ---- The document (D-008, D-015) ---------------------------------------------------

export function newTheme(existing) {
  const used = new Set((existing || []).map(theme => displayName(theme).toLowerCase()));
  let number = 1;
  while (used.has(`theme ${number}`)) number += 1;
  return {
    name: newId(existing),
    display_name: `Theme ${number}`,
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
      display_name: trimmed(theme?.display_name) || (typeof theme?.name === 'string' ? theme.name : ''),
      description: typeof theme?.description === 'string' ? theme.description : '',
      category: categoryValue(theme?.category ?? 'custom') || 'custom',
      axis: AXES.includes(theme?.axis) ? theme.axis : 'height',
      stops: stopsOf(theme?.stops),
      overflow: (Array.isArray(theme?.overflow) ? theme.overflow : []).map(stopsOf),
    })),
  };
}

// The document to save: a display name that is only the theme's ID is left out, so a
// file without a chosen name still loads in versions that don't know the field (D-016).
export function savedDocument(draft) {
  return {
    ...draft,
    themes: draft.themes.map(theme => {
      if (theme.display_name !== theme.name) return theme;
      const {display_name: _same, ...rest} = theme;
      return rest;
    }),
  };
}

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

// ---- Color tools (fft-authoring-workflow M5, D-005–D-007, D-010, D-011, D-026, D-027)

const clamp = (value, low, high) => Math.min(high, Math.max(low, value));
const round3 = value => Math.round(value * 1000) / 1000;
const round2 = value => Math.round(value * 100) / 100;

const TEXT_TRIPLET = /^\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*$/;
const TEXT_RGB = /^\s*rgb\s*\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*\)\s*$/i;
const TEXT_HEX = /^\s*#?([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})\s*$/i;

export const COLOR_TEXT_HELP = 'Use 255, 46, 136, rgb(255, 46, 136), or #FF2E88, with each value 0 to 255.';

// D-026: `R, G, B`, `rgb(R, G, B)`, `#RRGGBB`, or `RRGGBB`, ignoring case and
// harmless whitespace. Returns [r, g, b] or null; never a partial color.
export function parseColorText(text) {
  if (typeof text !== 'string') return null;
  const hex = TEXT_HEX.exec(text);
  if (hex) return hex.slice(1).map(part => Number.parseInt(part, 16));
  const decimal = TEXT_TRIPLET.exec(text) || TEXT_RGB.exec(text);
  if (!decimal) return null;
  const color = decimal.slice(1).map(Number);
  return color.every(channel => channel <= 255) ? color : null;
}

// The one display form for a color's text field.
export const colorText = color => color.join(', ');

function rgbToHsl(color) {
  const [r, g, b] = color.map(channel => clamp(channel, 0, 255) / 255);
  const max = Math.max(r, g, b);
  const min = Math.min(r, g, b);
  const lightness = (max + min) / 2;
  if (max === min) return [0, 0, lightness];
  const delta = max - min;
  const saturation = lightness > 0.5 ? delta / (2 - max - min) : delta / (max + min);
  let hue;
  if (max === r) hue = (g - b) / delta + (g < b ? 6 : 0);
  else if (max === g) hue = (b - r) / delta + 2;
  else hue = (r - g) / delta + 4;
  return [hue * 60, saturation, lightness];
}

function hueChannel(p, q, t) {
  const turn = t < 0 ? t + 1 : t > 1 ? t - 1 : t;
  if (turn < 1 / 6) return p + (q - p) * 6 * turn;
  if (turn < 1 / 2) return q;
  if (turn < 2 / 3) return p + (q - p) * (2 / 3 - turn) * 6;
  return p;
}

function hslToRgb(hue, saturation, lightness) {
  if (saturation === 0) return [lightness, lightness, lightness];
  const q = lightness < 0.5 ? lightness * (1 + saturation) : lightness + saturation - lightness * saturation;
  const p = 2 * lightness - q;
  const h = hue / 360;
  return [hueChannel(p, q, h + 1 / 3), hueChannel(p, q, h), hueChannel(p, q, h - 1 / 3)];
}

// D-007: `color` with its HSL hue turned by `degrees`, saturation and lightness
// kept. Only the final channels are rounded. A gray (R = G = B) has no hue and
// comes back unchanged.
export function rotateHue(color, degrees) {
  const [hue, saturation, lightness] = rgbToHsl(color);
  if (saturation === 0) return color.map(channel => clamp(Math.round(channel), 0, 255));
  const turned = (((hue + degrees) % 360) + 360) % 360;
  return hslToRgb(turned, saturation, lightness).map(channel => clamp(Math.round(channel * 255), 0, 255));
}

export const complementColor = color => rotateHue(color, 180);

// D-006: whether Copy and Complement can add a point beside stop `index`: room
// below the cap, and finite positions for it and the neighbor the midpoint uses.
export function canDeriveStop(stops, index) {
  if (!Array.isArray(stops) || stops.length < MIN_STOPS || stops.length >= MAX_STOPS) return false;
  if (!Number.isInteger(index) || index < 0 || index >= stops.length) return false;
  const other = index === stops.length - 1 ? index - 1 : index + 1;
  return Number.isFinite(stops[index].position) && Number.isFinite(stops[other].position);
}

// A new stop of `color` beside stop `index`: after it, halfway to the next, or
// before the last stop, halfway from the previous. The position is rounded to 3
// decimals like addStop, then kept between the two neighbors so rounding never
// breaks the order. Returns the list unchanged when canDeriveStop says no.
export function deriveStop(stops, index, color) {
  if (!canDeriveStop(stops, index)) return stops;
  const last = index === stops.length - 1;
  const at = last ? index : index + 1;
  const low = stops[at - 1].position;
  const high = stops[at].position;
  const position = clamp(round3((low + high) / 2), Math.min(low, high), Math.max(low, high));
  return [...stops.slice(0, at), {position, color: [...color]}, ...stops.slice(at)];
}

// D-011: the generated-theme harmonies and their hue offsets, in stop order.
export const HARMONIES = {
  complementary: {label: 'Complementary', offsets: [0, 180]},
  analogous: {label: 'Analogous', offsets: [-30, 0, 30]},
  triadic: {label: 'Triadic', offsets: [0, 120, 240]},
};

// Evenly spaced stops, each the source color turned by its offset (never a
// rotation of a rotation).
export function harmonyStops(color, harmony) {
  const {offsets} = HARMONIES[harmony];
  const last = offsets.length - 1;
  return offsets.map((offset, index) => ({
    position: index === last ? 1 : round3(index / last),
    color: rotateHue(color, offset),
  }));
}

// A new, independent theme generated from color `number` (from 1) of `theme`:
// its category kept exactly, its axis, no overflow, and a starting name such as
// "Dusk triadic". `existing` is the draft's themes; `theme` is not changed.
export function harmonyTheme(theme, number, color, harmony, existing) {
  const {label} = HARMONIES[harmony];
  const description = `${label} from ${displayName(theme)} color ${number}`;
  return {
    name: newId(existing),
    display_name: freeDisplayName(displayName(theme), existing, ` ${harmony}`),
    description: [...description].slice(0, MAX_DESCRIPTION).join(''),
    category: typeof theme.category === 'string' ? theme.category : 'custom',
    axis: AXES.includes(theme.axis) ? theme.axis : 'height',
    stops: harmonyStops(color, harmony),
    overflow: [],
  };
}

// ---- Dragging stop handles (D-010, D-027) ------------------------------------------

export const DRAG_STEP = 0.01;
export const PAGE_STEP = 0.1;

// Handles work only while every typed position is a number in 0..1 and none
// decreases; otherwise the number fields are the way to fix the list.
export function positionsUsable(stops) {
  if (!Array.isArray(stops) || stops.length < MIN_STOPS) return false;
  let previous = 0;
  for (const stop of stops) {
    const position = stop?.position;
    if (typeof position !== 'number' || !Number.isFinite(position) || position < previous || position > 1) return false;
    previous = position;
  }
  return true;
}

// An interior handle moves between its neighbors' positions; the ends never move.
export const isDraggable = (stops, index) => Number.isInteger(index) && index > 0 && index < stops.length - 1;

export const handleBounds = (stops, index) => ({min: stops[index - 1].position, max: stops[index + 1].position});

// The position for interior stop `index` at track fraction `fraction`: rounded to
// 0.01, then clamped to the neighbors, so the order is valid at every move.
export function dragPosition(stops, index, fraction) {
  const {min, max} = handleBounds(stops, index);
  return clamp(round2(Number.isFinite(fraction) ? fraction : stops[index].position), min, max);
}

// The position a key gives interior stop `index`, or null for other keys. A step
// lands on the 0.01 grid in its direction, so from 0.125 → gives 0.13 and ← 0.12.
export function keyPosition(stops, index, key) {
  const {min, max} = handleBounds(stops, index);
  const position = stops[index].position;
  const steps = {
    ArrowLeft: -DRAG_STEP, ArrowDown: -DRAG_STEP, ArrowRight: DRAG_STEP, ArrowUp: DRAG_STEP,
    PageDown: -PAGE_STEP, PageUp: PAGE_STEP,
  };
  if (key === 'Home') return min;
  if (key === 'End') return max;
  if (!Object.hasOwn(steps, key)) return null;
  const step = steps[key];
  const cents = position * 100;
  // The grid point at or behind the position, against the step's direction (the
  // small tolerance treats 0.29 * 100 = 28.999... as on the grid).
  const base = step > 0 ? Math.floor(cents + 1e-6) : Math.ceil(cents - 1e-6);
  return clamp(round2(base / 100 + step), min, max);
}

// The interior handles a press at track fraction `fraction` grabs: those nearest
// it within `reach` (a fraction of the track). More than one when they are equally
// near, as stacked handles are; pickHandle then settles it by the first movement.
export function grabCandidates(stops, fraction, reach) {
  let best = Infinity;
  let found = [];
  for (let index = 1; index < stops.length - 1; index += 1) {
    const distance = Math.abs(stops[index].position - fraction);
    if (distance > reach) continue;
    if (distance < best) {
      best = distance;
      found = [index];
    } else if (distance === best) {
      found.push(index);
    }
  }
  return found;
}

// What a press near a handle has become after moving (dx, dy) CSS pixels: 'wait'
// inside the dead zone, 'scroll' once it is mostly vertical (the page scrolls and
// nothing moves), 'drag' once it is mostly horizontal (review finding 2).
export const DRAG_DEAD_ZONE = 6;
export function dragIntent(dx, dy, deadZone = DRAG_DEAD_ZONE) {
  const across = Math.abs(dx);
  const down = Math.abs(dy);
  if (down >= deadZone && down >= across) return 'scroll';
  if (across >= deadZone && across > down) return 'drag';
  return 'wait';
}

// D-027: moving left takes the lowest-numbered stacked handle, right the highest,
// so a stack can always be pulled apart.
export const pickHandle = (candidates, movement) => (movement < 0 ? candidates[0] : candidates.at(-1));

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

// A display name's problem, or null (D-018; the parser's rule).
export function displayNameError(value) {
  const name = trimmed(value);
  // Python counts code points, not UTF-16 units.
  if (!name || [...name].length > MAX_DISPLAY_NAME) return `Use 1 to ${MAX_DISPLAY_NAME} characters.`;
  if (name !== value) return 'Remove whitespace at the start or end.';
  if (CONTROL.test(name)) return "Control characters can't be used.";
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
    // The page makes IDs and never edits them, so a bad one came from somewhere else.
    if (!isCustomName(theme.name)) errors[`${index}.name`] = "This theme's ID isn't valid. Copy it and delete this one.";
    else if (seen.has(theme.name)) errors[`${index}.name`] = `Another theme has the ID ${theme.name}. Copy this one and delete it.`;
    else {
      const problem = displayNameError(theme.display_name ?? theme.name);
      if (problem) errors[`${index}.name`] = problem;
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
    const size = compactSize(savedDocument(document));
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
