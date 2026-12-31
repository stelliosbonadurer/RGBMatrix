// The FFT Library page (fft-authoring-workflow M7 part b: D-012–D-015, D-031,
// D-036–D-039): the built-in Default, every saved scene and layer, and every
// built-in and custom theme as categorized cards. Saved records and custom themes
// can be recategorized or deleted at their current revision; built-ins are
// read-only. A 404 or 409 is reported and re-read, never claimed as success.
// The rules are in programs/fft_library.js.

import {api} from './api.js';
import {announceSaved, onSaved, onShownAgain} from './fft_saved_assets.js';
import {badgeTile, categoryDisclosures, categoryMemory} from './fft_theme_picker.js';
import * as fft from './programs/fft.js';
import * as library from './programs/fft_library.js';
import * as presets from './programs/fft_presets.js';
import * as themes from './programs/fft_themes.js';
import {foldLongHelp, foldTip, h, showMessage, stamp, wireTips} from './ui.js';

const PROGRAM_ID = 'fft';
foldLongHelp();
wireTips();

const $ = id => document.getElementById(id);
const el = {
  message: $('message'),
  status: $('library-status'),
  refresh: $('library-refresh'),
  presets: $('library-presets'),
  layers: $('library-layers'),
  themes: $('library-themes'),
  updated: $('last-updated'),
};

let storage = null;
try {
  storage = window.localStorage;
} catch (_error) {
  // The loaded-preset identity and category memory are optional.
}
const memory = categoryMemory({memoryKey: library.MEMORY_KEY, keyMax: library.MEMORY_KEY_MAX});

let catalog = null; // the static catalog, fetched until it loads once
let view = null; // library.libraryView of the last read
const themeLabels = new Map(); // theme ID -> display name; a deleted theme keeps its last one
let working = false; // a change is in flight
const openCards = new Set(); // the keys of open cards and layers on this visit
const notes = new Map(); // card key -> {text, tone}: a change's result, shown in its card
let form = null; // the open category form: {key, text}
let disclosures = [];
let controls = []; // the action buttons and form controls, disabled while working

const presetKey = entry => `preset:${entry.preset_id}`;
const themeKey = item => `theme:${item.name}`;

// ---- Loading ------------------------------------------------------------------------

let loading = null;
let again = false;

// One read at a time; a request during a read runs once more after it.
async function load() {
  if (loading) {
    again = true;
    return loading;
  }
  loading = (async () => {
    do {
      again = false;
      await readOnce();
    } while (again);
  })();
  try {
    await loading;
  } finally {
    loading = null;
  }
}

async function readOnce() {
  el.refresh.disabled = true;
  if (!catalog) {
    try {
      catalog = await api.fftCatalog();
    } catch (_error) {
      catalog = null; // presets still show, with settings raw and no built-ins
    }
  }
  let reply;
  try {
    reply = await api.fftLibrary();
  } catch (error) {
    showMessage(el.message, `Could not read the library: ${error.message || 'the request failed.'}`, 'error');
    if (error.status === 401) view = null; // never show state without the paired session
    el.status.textContent = view ? 'Showing the last read.' : 'Library unavailable.';
    render();
    el.refresh.disabled = false;
    return;
  }
  view = library.libraryView(reply, catalog);
  library.keepThemeLabels(themeLabels, view);
  el.status.textContent = library.statusLine(view);
  showMessage(el.message, '');
  if (!catalog) showMessage(el.message, "Could not read the FFT catalog, so built-in themes and the Default scene aren't shown and settings are listed raw.", 'error');
  render();
  stamp(el.updated);
  el.refresh.disabled = false;
}

// ---- Drawing ------------------------------------------------------------------------

function render() {
  // A redraw keeps the form's text and, when it had focus, its focus.
  const focused = document.activeElement?.dataset?.formKey || null;
  for (const entry of disclosures) entry.dispose();
  disclosures = [];
  controls = [];
  const keys = new Set();
  if (!view) {
    for (const target of [el.presets, el.layers, el.themes]) {
      target.replaceChildren(h('p', {className: 'meta'}, 'Unavailable.'));
      target.setAttribute('aria-busy', 'false');
    }
    return;
  }
  revealActiveCategories();
  el.presets.replaceChildren(...presetSection(keys));
  el.layers.replaceChildren(...layerSection(keys));
  el.themes.replaceChildren(...themeSection(keys));
  for (const target of [el.presets, el.layers, el.themes]) target.setAttribute('aria-busy', 'false');
  if (form && !keys.has(form.key)) form = null;
  // A result whose card is gone (a delete) is said at the top.
  for (const [key, note] of notes) {
    if (!keys.has(key)) {
      showMessage(el.message, note.text, note.tone);
      notes.delete(key);
    }
  }
  if (focused) document.querySelector(`[data-form-key="${CSS.escape(focused)}"]`)?.focus();
  syncBusy();
}

function syncBusy() {
  for (const control of controls) control.disabled = working;
}

function sectionError(text, repair) {
  return h('p', {className: 'field-error'}, `${text} ${repair}`);
}

function grouped(groups, card, label, itemsOf) {
  const drawn = categoryDisclosures(groups, card, {memory, label, itemsOf});
  disclosures.push(drawn);
  return drawn.element;
}

function presetSection(keys) {
  const parts = [];
  if (view.defaultEntry) parts.push(presetCard(view.defaultEntry, keys));
  if (view.presets.error) {
    parts.push(sectionError(`Saved scenes are unavailable: ${view.presets.error}`,
      'Nothing here can be changed until the scene and layer store is repaired.'));
    return parts;
  }
  const groups = library.presetGroups(view.presets.entries, 'preset');
  if (groups.length) parts.push(grouped(groups, entry => presetCard(entry, keys), 'Saved scenes', group => group.presets));
  else parts.push(h('p', {className: 'meta'}, 'No saved scenes yet. Save the page as a scene on Evolvi Music.'));
  return parts;
}

function layerSection(keys) {
  if (view.presets.error) return [sectionError(`Saved layers are unavailable: ${view.presets.error}`,
    'Nothing here can be changed until the scene and layer store is repaired.')];
  const groups = library.presetGroups(view.presets.entries, presets.LAYER_KIND);
  if (!groups.length) return [h('p', {className: 'meta'}, 'No saved layers yet. Use Save layer… in a layer on Evolvi Music.')];
  return [grouped(groups, entry => presetCard(entry, keys), 'Saved layers', group => group.presets)];
}

function themeSection(keys) {
  const parts = [];
  if (view.themes.error) parts.push(sectionError(`Custom themes are unavailable: ${view.themes.error}`,
    'Nothing here can be changed until that file is removed on the Color Driver page.'));
  const groups = library.themeGroups(view);
  if (groups.length) parts.push(grouped(groups, item => themeCard(item, keys), 'Themes', group => group.themes));
  else if (!view.themes.error) parts.push(h('p', {className: 'meta'}, 'No themes to show.'));
  return parts;
}

// A <details> whose open state lasts across redraws on this visit. `fill(body)`
// draws the body when it first opens, so closed cards cost little. `show` opens
// it now (a change's result is in it).
function remembered(key, summary, fill, className, show = false) {
  const body = h('div', {className: 'library-card-body'});
  const details = h('details', {className}, summary, body);
  let filled = false;
  const ensure = () => {
    if (filled) return;
    filled = true;
    fill(body);
  };
  if (show || openCards.has(key) || form?.key === key) {
    details.open = true;
    ensure();
  }
  details.addEventListener('toggle', () => {
    if (details.open) {
      openCards.add(key);
      ensure();
    } else {
      openCards.delete(key);
    }
  });
  return details;
}

function cardSummary(title, line, badge = null, description = '') {
  return h('summary', {},
    badge,
    h('span', {className: 'library-card-text'},
      h('span', {className: 'library-card-name'}, title),
      description ? h('span', {className: 'library-card-description'}, description) : null,
      ...(Array.isArray(line) ? line : [line]).map(text => h('span', {className: 'library-card-line'}, text))));
}

function facts(list) {
  return h('dl', {className: 'value-table'}, ...list.flatMap(([label, value]) => [h('dt', {}, label), h('dd', {}, value)]));
}

function noteOf(key) {
  const note = notes.get(key);
  if (!note) return null;
  notes.delete(key);
  return h('p', {className: note.tone === 'error' ? 'field-error' : 'meta', role: note.tone === 'error' ? 'alert' : 'status'}, note.text);
}

const themeByName = name => view.themes.items.find(item => item.name === name) || null;
const themeLabel = id => library.themeLabel(themeLabels, id);

function presetCard(entry, keys) {
  const key = presetKey(entry);
  keys.add(key);
  const note = noteOf(key);
  return remembered(key, cardSummary(entry.name, library.presetLine(entry), null, entry.description || ''), body => {
    if (entry.description) body.append(h('p', {className: 'library-description'}, entry.description));
    body.append(facts(library.presetFacts(entry, themeLabel)));
    const rows = library.layerRows(entry);
    body.append(h('p', {className: 'library-subtitle'}, rows.length > 1 ? 'Layers, top first' : 'Layer'),
      h('div', {className: 'library-layers'}, ...rows.map((layer, row) => layerItem(layer, `${key}:layer:${row}`))));
    if (!entry.builtin) body.append(presetActions(entry, key));
    if (note) body.append(note);
  }, 'library-card', Boolean(note));
}

function layerItem(layer, key) {
  const themeName = layer?.settings?.theme;
  const theme = typeof themeName === 'string' ? themeByName(themeName) : null;
  const summary = cardSummary(library.layerName(layer), fft.layerSummary(layer, themeLabel), badgeTile(theme?.badge || []));
  return remembered(key, summary, body => {
    if (typeof themeName === 'string' && !theme && view.structure) {
      body.append(h('p', {className: 'note'}, `Theme ${themeLabel(themeName)} isn't on the Pi. Loading this layer switches it to the default theme.`));
    }
    const detail = library.layerDetail(layer, view.structure, themeLabel);
    for (const section of detail.sections) {
      body.append(h('p', {className: 'library-subtitle'}, section.label),
        h('dl', {className: 'value-table library-settings'}, ...section.rows.flatMap(row => [
          h('dt', {}, row.label, row.changed ? h('span', {className: 'badge library-changed'}, 'changed') : null),
          h('dd', {}, Array.isArray(row.text)
            ? h('span', {className: 'library-points'}, ...row.text.map(line => h('span', {}, line)))
            : row.text, row.missing ? ' (default)' : null),
        ])));
    }
    const unknownNote = library.unknownLayerText(detail, layer?.layer_type);
    if (unknownNote) {
      body.append(h('p', {className: 'note'}, unknownNote));
      if (detail.unknown.length) body.append(facts(detail.unknown.map(item => [item.name, item.text])));
    }
  }, 'library-layer');
}

function themeCard(item, keys) {
  const key = themeKey(item);
  keys.add(key);
  const note = noteOf(key);
  return remembered(key, cardSummary(item.display_name, library.themeLine(item), badgeTile(item.badge)), body => {
    if (item.description) body.append(h('p', {className: 'library-description'}, item.description));
    const list = [['Kind', library.themeKindLabel(item)], ['Category', themes.categoryLabel(item.category)]];
    if (!item.builtin) list.push(['ID', item.name]);
    if (item.stops) list.push(['Axis', library.axisLabel(item.axis)]);
    body.append(facts(list));
    if (item.stops) {
      body.append(h('p', {className: 'library-subtitle'}, 'Colors'), stopList(item.stops));
      item.overflow.forEach((stops, index) => {
        body.append(h('p', {className: 'library-subtitle'}, `Overflow ${index + 1}`), stopList(stops));
      });
      if (!item.overflow.length) body.append(h('p', {className: 'meta'}, 'No overflow colors: loud bars wrap in the main colors.'));
    } else {
      body.append(h('p', {className: 'meta'}, 'Drawn by code, so it has no color list. The badge shows its colors.'));
    }
    if (item.stops && !view.themes.error) {
      body.append(h('a', {className: 'driver-link', href: `${themes.MAKER_PAGE}#${item.name}`},
        item.builtin ? 'Make a theme from it ›' : 'Change its colors ›'));
    }
    if (!item.builtin && !view.themes.error) body.append(themeActions(item, key));
    if (note) body.append(note);
  }, 'library-card', Boolean(note));
}

function stopList(stops) {
  return h('ul', {className: 'library-stops'}, ...stops.map(stop => {
    const swatch = h('span', {className: 'library-stop-swatch', 'aria-hidden': 'true'});
    if (Array.isArray(stop?.color)) swatch.style.background = themes.colorToHex(stop.color);
    return h('li', {}, swatch, library.stopText(stop));
  }));
}

// ---- Actions ------------------------------------------------------------------------

function actionButton(label, onClick, className = 'button secondary small', ariaLabel = null) {
  const button = h('button', {type: 'button', className, onClick, 'aria-label': ariaLabel});
  button.textContent = label;
  controls.push(button);
  return button;
}

function presetActions(entry, key) {
  const area = h('div', {className: 'library-actions'});
  if (form?.key === key) {
    area.append(categoryForm({
      key,
      title: `Category of ${entry.name}`,
      initial: presets.categoryInput(entry),
      suggestions: presets.categorySuggestions(view.presets.entries),
      help: `At most ${view.presets.limits.max_category_length || presets.CATEGORY_MAX} characters. Empty is ${presets.UNCATEGORIZED_LABEL}.`,
      errorOf: text => presets.categoryError(text, {max: view.presets.limits.max_category_length || presets.CATEGORY_MAX}),
      onSubmit: text => recategorizePreset(entry, key, text),
    }));
    return area;
  }
  const kind = library.kindNoun(entry);
  area.append(
    actionButton('Change category…', () => openForm(key), 'button secondary small', `Change category of ${kind} ${entry.name}`),
    actionButton('Delete…', () => deletePreset(entry, key), 'button secondary small danger-text', `Delete ${kind} ${entry.name}`));
  return area;
}

function themeActions(item, key) {
  const area = h('div', {className: 'library-actions'});
  if (form?.key === key) {
    area.append(categoryForm({
      key,
      title: `Category of ${themes.nameWithId(item)}`,
      initial: library.themeCategoryInput(item),
      suggestions: themes.categorySuggestions(view.themes.items.filter(theme => !theme.builtin)),
      help: `At most ${themes.MAX_CATEGORY} characters. Empty is Custom.`,
      errorOf: library.themeCategoryError,
      onSubmit: text => recategorizeTheme(item, key, text),
    }));
    return area;
  }
  area.append(
    actionButton('Change category…', () => openForm(key), 'button secondary small', `Change category of theme ${themes.nameWithId(item)}`),
    actionButton('Delete…', () => deleteTheme(item, key), 'button secondary small danger-text', `Delete theme ${themes.nameWithId(item)}`));
  return area;
}

function openForm(key) {
  form = {key, text: null};
  render();
  document.querySelector(`[data-form-key="${CSS.escape(key)}"]`)?.focus();
}

function closeForm() {
  form = null;
  render();
}

let formCounter = 0;

// `onSubmit(text)` resolves true when the change succeeded.
function categoryForm({key, title, initial, suggestions, help, errorOf, onSubmit}) {
  const id = `library-form-${++formCounter}`;
  const input = h('input', {type: 'text', id: `${id}-category`, autocomplete: 'off', spellcheck: 'false', list: `${id}-list`,
    'aria-describedby': `${id}-help ${id}-error`});
  input.dataset.formKey = key;
  input.value = form.text ?? initial;
  const list = h('datalist', {id: `${id}-list`}, ...suggestions.map(value => h('option', {value})));
  const error = h('p', {className: 'field-error', id: `${id}-error`, role: 'alert', hidden: true});
  const submit = h('button', {type: 'submit', className: 'button primary small'}, 'Save category');
  const cancel = h('button', {type: 'button', className: 'link-button', onClick: closeForm}, 'Cancel');
  controls.push(input, submit, cancel);
  const check = () => {
    const message = errorOf(input.value);
    error.textContent = message || '';
    error.hidden = !message;
    input.setAttribute('aria-invalid', String(Boolean(message)));
    return !message;
  };
  input.addEventListener('input', () => {
    form.text = input.value;
    check();
  });
  input.addEventListener('keydown', event => {
    if (event.key === 'Escape') closeForm();
  });
  const categoryHelp = h('p', {className: 'field-help', id: `${id}-help`}, `Pick one or type a new one. ${help}`);
  const element = h('form', {className: 'preset-form', novalidate: true, 'aria-labelledby': `${id}-title`},
    h('p', {className: 'preset-form-title', id: `${id}-title`}, title),
    h('div', {className: 'field'},
      h('div', {className: 'field-head'}, h('label', {className: 'field-label', for: input.id}, 'Category'), foldTip('Category', categoryHelp)),
      input, list, categoryHelp, error),
    h('div', {className: 'form-actions'}, cancel, submit));
  element.addEventListener('submit', async event => {
    event.preventDefault();
    if (working || !check()) return;
    if (await onSubmit(input.value)) closeForm();
  });
  check();
  return element;
}

// One change: `call()` reaches the Pi; then the library is re-read and the other
// tabs are told (D-037). Returns true on success.
// `gone()` runs when the record is gone: deleted now, or already (a 404).
async function change(call, {key, subject, conflictSubject = subject, action, kind, success, gone = () => {}}) {
  if (working) return false;
  working = true;
  syncBusy();
  showMessage(el.message, '');
  let ok = false;
  try {
    await call();
    ok = true;
    if (action === 'delete') gone();
    notes.set(key, {text: success, tone: 'info'});
  } catch (error) {
    if (error.status === 404) gone();
    notes.set(key, {text: library.failureText(error, subject, action, {conflictSubject}), tone: 'error'});
  } finally {
    working = false;
  }
  if (ok) announceSaved(kind);
  await load();
  return ok;
}

// The library's delete clears this browser's loaded-preset identity for it (D-015).
function forgetIfRemembered(presetId) {
  if (presets.readLoadedPresetMemory(storage).presetId === presetId) presets.forgetLoadedPreset(storage);
}

// A recategorized record's new group opens, so the card stays in view.
function openGroupOf(section, category) {
  const groupKey = section === 'theme' ? themes.categoryKey(category) : presets.categoryKey(category);
  memory.setOpen(library.memoryKey(section, groupKey), true);
}

// A redraw may move a record after another tab recategorizes it. Open the
// record's current category before drawing whenever its result note or category
// form must be visible; otherwise a 409 can look like a successful disappearance.
function revealActiveCategories() {
  const active = new Set(notes.keys());
  if (form) active.add(form.key);
  for (const key of active) {
    const entry = view.presets.entries.find(item => presetKey(item) === key);
    if (entry) {
      openGroupOf(presets.isLayerPreset(entry) ? 'layer' : 'preset', presets.categoryOf(entry));
      continue;
    }
    const item = view.themes.items.find(theme => themeKey(theme) === key);
    if (item) openGroupOf('theme', item.category);
  }
}

async function recategorizePreset(entry, key, text) {
  const category = presets.bodyCategory(text);
  const ok = await change(() => api.patchPreset(entry.preset_id, entry.revision, category), {
    key,
    subject: entry.name,
    action: 'category',
    kind: 'presets',
    success: `${entry.name} is now in ${presets.categoryLabel(category)}.`,
    // A 404 proves that the remembered target was deleted elsewhere, even
    // though this action was a category change rather than a delete.
    gone: () => forgetIfRemembered(entry.preset_id),
  });
  if (ok) openGroupOf(presets.isLayerPreset(entry) ? 'layer' : 'preset', category);
  return ok;
}

async function deletePreset(entry, key) {
  if (working || !window.confirm(library.deletePresetText(entry))) return;
  await change(() => api.deletePreset(entry.preset_id, entry.revision), {
    key,
    subject: entry.name,
    action: 'delete',
    kind: 'presets',
    success: `Deleted ${entry.name}.`,
    gone: () => forgetIfRemembered(entry.preset_id),
  });
}

function saveThemes(document) {
  return api.saveProgramFile(PROGRAM_ID, themes.FILE_NAME, view.themes.revision, document);
}

async function recategorizeTheme(item, key, text) {
  const category = library.themeBodyCategory(text);
  const ok = await change(() => saveThemes(library.withThemeCategory(view.themes.document, item.name, category)), {
    key,
    subject: item.display_name,
    conflictSubject: 'The custom themes file',
    action: 'category',
    kind: 'themes',
    success: `${item.display_name} is now in ${themes.categoryLabel(category)}.`,
  });
  if (ok) openGroupOf('theme', category);
  return ok;
}

async function deleteTheme(item, key) {
  if (working) return;
  const fallback = library.sharedFallbackTheme(view.structure);
  const text = library.deleteThemeText(themes.nameWithId(item), library.themeReferences(view.presets.entries, item.name), {
    presetsUsable: !view.presets.error,
    fallback: fallback ? `the default theme (${fallback})` : 'the default theme',
  });
  if (!window.confirm(text)) return;
  await change(() => saveThemes(library.withoutTheme(view.themes.document, item.name)), {
    key,
    subject: item.display_name,
    conflictSubject: 'The custom themes file',
    action: 'delete',
    kind: 'themes',
    success: `Deleted theme ${item.display_name}.`,
  });
}

// ---- Start ---------------------------------------------------------------------------

el.refresh.addEventListener('click', () => load());
onSaved(() => load());
onShownAgain(() => load());
load();
