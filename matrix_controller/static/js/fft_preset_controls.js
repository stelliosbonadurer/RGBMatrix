// The Music FFT page's presets (web-control-refactor M5 slice 3): the Preset line
// (D-063, D-071), "Add from a preset…" in the Layers header (D-072), and "Save
// as layer preset…" in an open layer (D-070). Preset actions reach the Pi at once
// and aren't part of the draft; Load and Add only change the draft. The rules
// are in programs/fft_presets.js; fft_editor.js owns the draft and places these.
//
// Full presets and layer presets are separate kinds (fft-authoring-workflow
// D-013, D-028): the Preset line picks a full preset from categorized groups
// (D-032); the Add panel adds a layer preset's layer or copies one layer of a
// full preset (D-033); each layer preset has its own Edit and Delete (D-034).

import {api} from './api.js';
import {announceSaved, onSaved, onShownAgain} from './fft_saved_assets.js';
import {categoryDisclosures, categoryMemory} from './fft_theme_picker.js';
import * as fft from './programs/fft.js';
import * as rules from './programs/fft_presets.js';
import {h, plural} from './ui.js';

let controlsCounter = 0;

// `host` is the editor:
//   info(), catalog()      the structure the page draws from, and the catalog
//   replacedCount()        the unsent changes a Load replaces: output and
//                          layers, not the analyzer settings (fft-analysis-window D-014)
//   busy()                 a submit in flight
//   submits()              counts the editor's submits, so a reply that
//                          outlived a launch or an update is dropped
//   replaceDraft(result)   Load: rules.reconcile's {backend, layers, replaced}
//   addLayer(layer, replaced)  Copy/Add: adds the layer on top and opens it
//   refresh()              redraws the editor, which calls refresh(draft) here
export function createPresetControls(host) {
  const number = ++controlsCounter;
  let localStorage = null;
  try {
    localStorage = window.localStorage;
  } catch (_error) {
    // Browser-local identity is optional when storage is blocked.
  }
  // The open preset categories, full and layer groups keyed apart (D-032).
  const memory = categoryMemory({memoryKey: rules.CATEGORY_MEMORY_KEY, keyMax: rules.CATEGORY_MEMORY_KEY_MAX});
  let entries = []; // the list: {preset_id, name, description, kind, category, revision}
  let limits = {
    max_presets: rules.PRESET_LIMIT,
    max_name_length: rules.NAME_MAX,
    max_description_length: rules.DESCRIPTION_MAX,
    max_category_length: rules.CATEGORY_MAX,
  };
  let storeError = null;
  let selectedId = rules.DEFAULT_ID; // always Default or a full preset
  let loaded = null; // {preset_id, name, description, category, revision, builtin, content}
  let working = false; // a preset request is in flight
  let edited = false;
  let lastDraft = null;
  let lastBusy = true; // the busy state the last refresh drew
  let form = null; // the Preset line's open form: {kind, ...}

  const descriptorOf = layerType => fft.descriptorFor(host.info(), layerType);
  // Built once per catalog: refresh runs on every drag frame.
  let defaultCache = {catalog: undefined, entry: null};
  const defaultEntry = () => {
    const catalog = host.catalog();
    if (defaultCache.catalog !== catalog) {
      defaultCache = {catalog, entry: rules.defaultPreset(catalog)};
    }
    return defaultCache.entry;
  };
  const entryOf = id => (id === rules.DEFAULT_ID ? defaultEntry() : entries.find(entry => entry.preset_id === id) || null);
  // Default or a saved full preset: what the Preset line and Copy can pick.
  const fullOf = id => {
    const entry = entryOf(id);
    return entry && !rules.isLayerPreset(entry) ? entry : null;
  };
  const layerOf = id => entries.find(entry => entry.preset_id === id && rules.isLayerPreset(entry)) || null;
  const busyNow = () => working || host.busy();
  const draftErrors = draft => [...(draft?.errors?.values() || [])];
  const draftValid = () => draftErrors(lastDraft).every(errors => Object.keys(errors).length === 0);
  const contentOf = draft => ({backend: draft.backend, layers: draft.layers});
  const loadedFrom = preset => ({
    preset_id: preset.preset_id,
    name: preset.name,
    description: preset.description || '',
    category: rules.categoryOf(preset),
    revision: preset.revision,
    builtin: Boolean(preset.builtin),
    content: rules.storedContent(preset),
  });
  const forgetIfRemembered = presetId => {
    if (rules.readLoadedPresetMemory(localStorage).presetId === presetId) {
      rules.forgetLoadedPreset(localStorage);
    }
  };

  // A ⋯ menu closes on Escape (focus back on its button) and on a click elsewhere.
  const menus = new Set();
  function menuOf(label, ...items) {
    const element = h('details', {className: 'preset-menu'},
      h('summary', {className: 'icon-button', 'aria-label': label}, '⋯'),
      h('div', {className: 'menu-popup', role: 'menu'}, ...items));
    element.addEventListener('keydown', event => {
      if (event.key === 'Escape' && element.open) {
        element.open = false;
        element.querySelector('summary').focus();
      }
    });
    menus.add(element);
    return element;
  }
  document.addEventListener('click', event => {
    for (const element of menus) {
      if (element.open && !element.contains(event.target)) element.open = false;
    }
  });

  // ---- The Preset line --------------------------------------------------------

  const pickerId = `fft-preset-picker-${number}`;
  const pickerName = h('span', {className: 'theme-picker-name', id: `${pickerId}-name`});
  const pickerCategory = h('span', {className: 'theme-picker-category', id: `${pickerId}-category`});
  // Named by "Preset", the selected preset, and its category.
  const pickerButton = h('button', {type: 'button', id: pickerId, className: 'theme-picker-button preset-picker-button',
    'aria-expanded': 'false', 'aria-controls': `${pickerId}-panel`,
    'aria-labelledby': `${pickerId}-label ${pickerName.id} ${pickerCategory.id}`},
  h('span', {id: `${pickerId}-label`, hidden: true}, 'Preset'),
  h('span', {className: 'theme-picker-text'}, pickerName, pickerCategory),
  h('span', {className: 'theme-picker-chevron', 'aria-hidden': 'true'}, '▾'));
  const pickerPanel = h('div', {className: 'theme-picker-panel preset-picker-panel', id: `${pickerId}-panel`, hidden: true});
  const pickerRadioName = `fft-preset-choice-${number}`;
  let pickerShape = null;
  let pickerDisclosures = null;
  const pickerRadios = []; // {radio, nameText, presetId}

  const loadButton = h('button', {type: 'button', className: 'button secondary small'}, 'Load');
  const editItem = h('button', {type: 'button', className: 'menu-item', role: 'menuitem'}, 'Edit name, description, and category');
  const deleteItem = h('button', {type: 'button', className: 'menu-item danger-text', role: 'menuitem'}, 'Delete…');
  const menu = menuOf('More actions for this preset', editItem, deleteItem);
  const description = h('p', {className: 'field-help preset-description', hidden: true});
  const saveNewButton = h('button', {type: 'button', className: 'button secondary small'}, 'Save as new…');
  const saveToLabel = h('span', {className: 'button-label'});
  const saveToButton = h('button', {type: 'button', className: 'button secondary small', hidden: true}, saveToLabel);
  const saveHint = h('p', {className: 'meta', hidden: true});
  const formSlot = h('div', {className: 'preset-form-slot'});
  const storeLine = h('p', {className: 'field-error', hidden: true});
  const status = h('p', {className: 'meta preset-status', role: 'status', 'aria-live': 'polite', hidden: true});
  const note = h('p', {className: 'note', hidden: true});
  const error = h('p', {className: 'field-error', role: 'alert', hidden: true});
  const line = h('section', {className: 'panel preset-panel', 'aria-labelledby': `fft-presets-${number}`},
    h('div', {className: 'section-head'},
      h('h2', {className: 'section-title', id: `fft-presets-${number}`}, 'Presets'),
      h('span', {className: 'section-hint'}, 'saved on the Pi · Load fills the page, nothing is sent'),
      // D-036: same tab; the leave guard (D-038) asks before unsent edits go.
      h('a', {className: 'library-link', href: '/fft-library'}, 'FFT Library ›')),
    h('div', {className: 'preset-row'}, pickerButton, loadButton, menu),
    pickerPanel,
    description,
    storeLine,
    h('div', {className: 'preset-actions'}, saveNewButton, saveToButton),
    saveHint,
    formSlot,
    status,
    note,
    error);

  function say({text = '', noteText = '', errorText = ''} = {}) {
    status.textContent = text;
    status.hidden = !text;
    note.textContent = noteText;
    note.hidden = !noteText;
    error.textContent = errorText;
    error.hidden = !errorText;
  }

  function setPickerOpen(open) {
    pickerPanel.hidden = !open;
    pickerButton.setAttribute('aria-expanded', String(open));
    if (open) pickerDisclosures?.sync();
  }

  function presetChoice(entry) {
    const radio = h('input', {type: 'radio', name: pickerRadioName, value: entry.preset_id});
    const nameText = h('span', {className: 'theme-choice-name'}, entry.name);
    radio.addEventListener('change', () => {
      if (radio.checked) choosePreset(entry.preset_id);
    });
    pickerRadios.push({radio, nameText, presetId: entry.preset_id});
    return h('label', {className: 'theme-choice preset-choice'}, radio,
      h('span', {className: 'theme-choice-text'}, nameText,
        entry.description ? h('span', {className: 'theme-choice-help'}, entry.description) : null));
  }

  function choosePreset(presetId) {
    if (selectedId === presetId || !fullOf(presetId)) return;
    selectedId = presetId;
    if (form?.kind === 'edit') closeForm();
    host.refresh();
  }

  // Redraws the choices only when the list's groups changed, so an open panel
  // keeps its focus and disclosures (D-032).
  function writeOptions() {
    const groups = rules.groupPresets(rules.fullPresets(entries))
      .map(group => ({...group, key: rules.categoryMemoryKey('preset', group.key)}));
    const shape = JSON.stringify([Boolean(storeError), groups.map(group =>
      [group.key, group.label, group.presets.map(entry => [entry.preset_id, entry.name, entry.description || ''])])]);
    if (shape !== pickerShape) {
      pickerShape = shape;
      pickerRadios.length = 0;
      pickerDisclosures?.dispose();
      const builtin = h('div', {className: 'theme-choices preset-builtin', role: 'group', 'aria-label': rules.BUILTIN_LABEL},
        presetChoice(defaultEntry()));
      pickerDisclosures = groups.length
        ? categoryDisclosures(groups, presetChoice, {memory, label: 'Saved presets', itemsOf: group => group.presets})
        : null;
      pickerPanel.replaceChildren(builtin, pickerDisclosures?.element ??
        h('p', {className: 'meta'}, storeError ? 'Saved presets are unavailable.' : 'No saved presets yet.'));
    }
    syncPicker();
  }

  function syncPicker() {
    const busy = lastBusy;
    for (const item of pickerRadios) {
      item.radio.checked = item.presetId === selectedId;
      item.radio.disabled = busy;
      const entry = fullOf(item.presetId);
      if (entry) item.nameText.textContent = rules.optionLabel(entry, {loadedId: loaded?.preset_id, edited});
    }
    for (const drawn of pickerDisclosures?.groups || []) {
      drawn.mark.hidden = !drawn.group.presets.some(entry => entry.preset_id === selectedId);
    }
    const entry = fullOf(selectedId);
    pickerName.textContent = entry ? rules.optionLabel(entry, {loadedId: loaded?.preset_id, edited}) : '';
    pickerCategory.textContent = !entry ? '' : entry.builtin ? rules.BUILTIN_LABEL : rules.categoryLabel(rules.categoryOf(entry));
    pickerButton.disabled = busy;
    // A disabled button can't close its panel, so a request closes it.
    if (busy && !pickerPanel.hidden) setPickerOpen(false);
  }

  async function reloadList({preserveOnFailure = false} = {}) {
    let listed = false;
    try {
      const reply = await api.presets();
      entries = Array.isArray(reply.presets) ? reply.presets : [];
      limits = {...limits, ...(reply.limits || {})};
      storeError = null;
      listed = true;
    } catch (failure) {
      // A background read is only a freshness hint. If it fails (for example,
      // while a waking phone is still rejoining Wi-Fi), keep the last useful
      // list, selection, forms, and store state and try again next time.
      if (preserveOnFailure) return false;
      entries = [];
      storeError = failure.message || 'the request failed.';
    }
    if (!fullOf(selectedId)) selectedId = rules.DEFAULT_ID;
    // Only a list that loaded says a preset is gone; a failed reload keeps them.
    if (listed && loaded && !loaded.builtin && !entries.some(entry => entry.preset_id === loaded.preset_id)) {
      forgetIfRemembered(loaded.preset_id);
      loaded = null;
    }
    if (listed && form?.kind === 'edit' && !fullOf(form.presetId)) closeForm();
    if (listed && layerForm && !layerOf(layerForm.presetId)) closeLayerForm();
    writeOptions();
    renderLayerList();
    return listed;
  }

  // Refetch the remembered ID for comparison and Save-to identity only. The
  // current draft is deliberately never reconciled or replaced here (D-001).
  async function recoverLoadedIdentity(listed) {
    const memoryNow = rules.readLoadedPresetMemory(localStorage);
    const next = rules.rememberedPresetListAction(memoryNow, entries, listed);
    if (next.action === 'none' || next.action === 'wait') return;
    if (next.action === 'clear') {
      rules.forgetLoadedPreset(localStorage);
      const noteText = next.reason === 'missing'
        ? 'The preset remembered by this browser is no longer on the Pi, so its local identity was cleared. The page draft was not changed.'
        : "This browser's remembered preset identity could not be read, so it was cleared. The page draft was not changed.";
      say({noteText});
      return;
    }
    const entry = entries.find(item => item.preset_id === next.presetId);
    let preset;
    try {
      preset = await api.preset(next.presetId);
    } catch (failure) {
      if (failure.status === 404) {
        rules.forgetLoadedPreset(localStorage);
        say({noteText: `${entry?.name || 'The preset'} remembered by this browser was deleted, so its local identity was cleared. The page draft was not changed.`});
      } else {
        say({errorText: `Could not restore this browser's ${entry?.name || 'preset'} identity: ${failure.message || 'the request failed.'} The page draft was not changed.`});
      }
      return;
    }
    // A layer preset is never a loaded identity (D-035).
    if (!rules.rememberedPresetUsable(preset, next.presetId)) {
      rules.forgetLoadedPreset(localStorage);
      say({noteText: `${entry?.name || 'The preset'} remembered by this browser is unusable, so its local identity was cleared. The page draft was not changed.`});
      return;
    }
    loaded = loadedFrom(preset);
    selectedId = preset.preset_id;
    writeOptions();
    say({text: `Remembered ${preset.name} in this browser. The page draft was not replaced.`});
  }

  // One preset request. A failure is reported on `form` or by `report` (the
  // line's say, or the Add panel's); a 404 refreshes the list. Returns the
  // reply, or null when it failed.
  // `changes` marks a request that changes the Pi, announced to other tabs (D-037).
  async function request(call, name, kind, {form: target = null, report = say, changes = false} = {}) {
    working = true;
    report(); // only the place this action reports to; the other keeps its messages
    target?.setError('');
    host.refresh();
    try {
      // A user action that starts during a background read runs immediately
      // after that read, avoiding two list generations landing out of order.
      if (backgroundPromise) await backgroundPromise;
      const reply = await call();
      if (changes) announceSaved('presets');
      return reply;
    } catch (failure) {
      const text = rules.failureText(failure, name, kind);
      if (failure.code === 'name_conflict' && target) target.setNameError('Another preset has this name.');
      // A 404 refreshes the list, which can close the form, so it is said outside it.
      else if (target && failure.status !== 404) target.setError(text);
      else report({errorText: text});
      if (failure.status === 404) await reloadList();
      return null;
    } finally {
      working = false;
      host.refresh();
      settle();
    }
  }

  // ---- Inline forms (name, description, category: D-071, D-035) ----------------------

  let formCounter = 0;

  // `blocked()` says why saving is refused now, or null; `onSubmit(values, form)`
  // returns true when the form should close. `category` is the starting text
  // (empty for Uncategorized).
  function createForm({title, submitLabel, name = '', text = '', category = '', excludeId = null, blocked, onSubmit, onClose}) {
    const id = `fft-preset-form-${number}-${++formCounter}`;
    const nameInput = h('input', {type: 'text', id: `${id}-name`, autocomplete: 'off', spellcheck: 'false'});
    nameInput.value = name;
    const textInput = h('textarea', {id: `${id}-text`, rows: '2'});
    textInput.value = text;
    const categoryList = h('datalist', {id: `${id}-categories`},
      ...rules.categorySuggestions(entries).map(label => h('option', {value: label})));
    const categoryInput = h('input', {type: 'text', id: `${id}-category`, autocomplete: 'off', spellcheck: 'false',
      list: categoryList.id, 'aria-describedby': `${id}-category-help`});
    categoryInput.value = category;
    const nameError = h('p', {className: 'field-error', role: 'alert', hidden: true});
    const textError = h('p', {className: 'field-error', role: 'alert', hidden: true});
    const categoryError = h('p', {className: 'field-error', role: 'alert', hidden: true});
    const reason = h('p', {className: 'meta', hidden: true});
    const formError = h('p', {className: 'field-error', role: 'alert', hidden: true});
    const submit = h('button', {type: 'submit', className: 'button primary small'}, submitLabel);
    const cancel = h('button', {type: 'button', className: 'link-button'}, 'Cancel');
    const element = h('form', {className: 'preset-form', novalidate: true},
      h('p', {className: 'preset-form-title'}, title),
      h('div', {className: 'field'},
        h('label', {className: 'field-label', for: nameInput.id}, 'Name'), nameInput, nameError),
      h('div', {className: 'field'},
        h('label', {className: 'field-label', for: textInput.id}, 'Description'), textInput,
        h('p', {className: 'field-help'}, `Optional, at most ${limits.max_description_length} characters.`), textError),
      h('div', {className: 'field'},
        h('label', {className: 'field-label', for: categoryInput.id}, 'Category'), categoryInput, categoryList,
        h('p', {className: 'field-help', id: `${id}-category-help`},
          `Pick one or type a new one, at most ${limits.max_category_length} characters. Empty is ${rules.UNCATEGORIZED_LABEL}.`),
        categoryError),
      reason,
      formError,
      h('div', {className: 'form-actions'}, cancel, submit));
    let serverNameError = null;
    let sending = false;
    let touched = Boolean(name); // an empty new name isn't an error until typed or tried

    const handle = {
      element,
      refresh() {
        const nameMessage = serverNameError ||
          rules.nameError(nameInput.value, entries, {excludeId, max: limits.max_name_length});
        const shownName = touched ? nameMessage : null;
        const textMessage = rules.descriptionError(textInput.value, {max: limits.max_description_length});
        const categoryMessage = rules.categoryError(categoryInput.value, {max: limits.max_category_length});
        const why = blocked();
        nameError.textContent = shownName || '';
        nameError.hidden = !shownName;
        nameInput.setAttribute('aria-invalid', String(Boolean(shownName)));
        textError.textContent = textMessage || '';
        textError.hidden = !textMessage;
        textInput.setAttribute('aria-invalid', String(Boolean(textMessage)));
        categoryError.textContent = categoryMessage || '';
        categoryError.hidden = !categoryMessage;
        categoryInput.setAttribute('aria-invalid', String(Boolean(categoryMessage)));
        reason.textContent = why || '';
        reason.hidden = !why;
        nameInput.disabled = sending;
        textInput.disabled = sending;
        categoryInput.disabled = sending;
        submit.disabled = sending || busyNow() || Boolean(nameMessage || textMessage || categoryMessage || why);
      },
      setNameError(message) {
        serverNameError = message || null;
        handle.refresh();
      },
      setError(message) {
        formError.textContent = message || '';
        formError.hidden = !message;
      },
      focus: () => nameInput.focus(),
    };
    nameInput.addEventListener('input', () => {
      touched = true;
      serverNameError = null;
      handle.setError('');
      handle.refresh();
    });
    textInput.addEventListener('input', () => handle.refresh());
    categoryInput.addEventListener('input', () => handle.refresh());
    cancel.addEventListener('click', () => onClose());
    element.addEventListener('submit', async event => {
      event.preventDefault();
      touched = true;
      handle.refresh();
      if (submit.disabled) return;
      sending = true;
      handle.refresh();
      let done = false;
      try {
        done = await onSubmit({name: nameInput.value, description: textInput.value, category: categoryInput.value}, handle);
      } finally {
        sending = false;
        if (done) onClose();
        else handle.refresh();
      }
    });
    return handle;
  }

  function closeForm() {
    form = null;
    formSlot.replaceChildren();
    host.refresh();
  }

  function openForm(kind) {
    say();
    if (kind === 'new') {
      form = {kind, ...createForm({
        title: 'Save the page as a new preset',
        submitLabel: 'Save',
        blocked: () => rules.saveBlocked({storeError, draftValid: draftValid(), creating: true,
          count: entries.length, limit: limits.max_presets}),
        onSubmit: saveNew,
        onClose: closeForm,
      })};
    } else {
      const entry = fullOf(selectedId);
      if (!entry || entry.builtin) return;
      form = {kind, presetId: entry.preset_id, ...createForm({
        title: `Edit ${entry.name}`,
        submitLabel: 'Save',
        name: entry.name,
        text: entry.description || '',
        category: rules.categoryInput(entry),
        excludeId: entry.preset_id,
        blocked: () => (storeError ? 'Saved presets are unavailable.' : null),
        onSubmit: (values, target) => editEntry(entry.preset_id, values, target),
        onClose: closeForm,
      })};
    }
    formSlot.replaceChildren(form.element);
    host.refresh();
    form.focus();
  }

  // ---- Preset actions (D-063) -------------------------------------------------------

  async function loadSelected() {
    const entry = fullOf(selectedId);
    if (!entry || busyNow()) return;
    const count = host.replacedCount();
    if (count > 0 && !window.confirm(`Replace ${plural(count, 'unsent change')} with ${entry.name}?`)) return;
    let preset = entry;
    if (!entry.builtin) {
      const started = host.submits();
      preset = await request(() => api.preset(entry.preset_id), entry.name, 'load');
      if (!preset) return;
      if (started !== host.submits() || host.busy()) {
        say({errorText: `${entry.name} wasn't loaded: the page sent a launch or an update meanwhile. Load it again.`});
        return;
      }
      const now = host.replacedCount(); // the fields stay editable during the fetch
      if (now > 0 && now !== count && !window.confirm(`Replace ${plural(now, 'unsent change')} with ${entry.name}?`)) return;
    }
    const result = rules.reconcile(rules.storedContent(preset), host.info());
    loaded = loadedFrom(preset);
    const remembered = preset.builtin ? rules.forgetLoadedPreset(localStorage) :
      rules.rememberLoadedPreset(localStorage, preset.preset_id);
    host.replaceDraft(result);
    let noteText = rules.reconcileNote(preset.name, result.changes,
      {saveTo: preset.builtin ? null : preset.name, backend: result.backend});
    if (!preset.builtin && !remembered) {
      noteText = [noteText, 'This browser could not remember the loaded preset for a later reload.'].filter(Boolean).join(' ');
    }
    say({text: `Loaded ${preset.name}. Nothing changes on the panel until you send it with the button below.`, noteText});
    host.refresh();
  }

  async function saveNew(values, target) {
    const body = rules.presetBody({...values, ...contentOf(lastDraft)});
    const created = await request(() => api.createPreset(body), body.name, 'save', {form: target, changes: true});
    if (!created) return false;
    loaded = loadedFrom(created);
    selectedId = created.preset_id;
    await reloadList();
    say({text: `Saved ${created.name} on the Pi.`});
    return true;
  }

  // The loaded record's category goes back with it (a replace resets an omitted
  // one, D-029); a category changed elsewhere moved the revision on, so this is
  // a 409 rather than a silent reset.
  async function saveTo() {
    if (!loaded || loaded.builtin || busyNow()) return;
    const target = loaded;
    const body = rules.presetBody({name: target.name, description: target.description, category: target.category,
      ...contentOf(lastDraft)});
    const reply = await request(() => api.replacePreset(target.preset_id, target.revision, body), target.name, 'save', {changes: true});
    if (!reply) return;
    loaded = loadedFrom(reply);
    await reloadList();
    say({text: `Saved the page to ${reply.name}.`});
    host.refresh();
  }

  // Changes only the name, description, and category, for either kind: the
  // stored content goes back as is, at the revision the list showed, so a change
  // made elsewhere is a 409.
  async function editEntry(presetId, values, target, {report = say} = {}) {
    // The list's entry now, not when the form opened: Save to may have moved it on.
    const entry = entryOf(presetId);
    if (!entry || entry.builtin) {
      target.setError('This preset is no longer on the Pi.');
      return false;
    }
    const current = await request(() => api.preset(entry.preset_id), entry.name, 'edit', {form: target, report});
    if (!current) return false;
    const body = {
      name: String(values.name).trim(),
      description: String(values.description).trim(),
      category: rules.bodyCategory(values.category),
      structure: current.structure,
    };
    const reply = await request(() => api.replacePreset(entry.preset_id, entry.revision, body), entry.name, 'edit',
      {form: target, report, changes: true});
    if (!reply) return false;
    if (loaded?.preset_id === reply.preset_id) loaded = loadedFrom(reply);
    await reloadList();
    report({text: `Saved the name, description, and category of ${reply.name}.`});
    return true;
  }

  async function deleteSelected() {
    menu.open = false;
    const entry = fullOf(selectedId);
    if (!entry || entry.builtin || busyNow()) return;
    if (!window.confirm(`Delete preset ${entry.name}? This can't be undone.`)) return;
    const reply = await request(() => api.deletePreset(entry.preset_id, entry.revision), entry.name, 'delete', {changes: true});
    if (!reply) return;
    forgetIfRemembered(entry.preset_id);
    if (loaded?.preset_id === entry.preset_id) {
      loaded = null;
    }
    if (form?.presetId === entry.preset_id) closeForm();
    selectedId = rules.DEFAULT_ID;
    await reloadList();
    say({text: `Deleted ${entry.name}. The page keeps its layers.`});
    host.refresh();
  }

  pickerButton.addEventListener('click', () => setPickerOpen(pickerPanel.hidden));
  pickerPanel.addEventListener('keydown', event => {
    if (event.key !== 'Escape') return;
    event.preventDefault();
    setPickerOpen(false);
    pickerButton.focus();
  });
  loadButton.addEventListener('click', loadSelected);
  saveNewButton.addEventListener('click', () => openForm('new'));
  saveToButton.addEventListener('click', saveTo);
  editItem.addEventListener('click', () => {
    menu.open = false;
    openForm('edit');
  });
  deleteItem.addEventListener('click', deleteSelected);

  // ---- Add from a preset (D-033, D-034; copying from a full preset is D-070, D-072) ----

  const copyButton = h('button', {type: 'button', className: 'button secondary small', 'aria-expanded': 'false'},
    'Add from a preset…');
  // Layer presets: categorized rows with Add and their own ⋯ menu.
  const layerFormSlot = h('div', {className: 'preset-form-slot'});
  const layerListSlot = h('div', {className: 'layer-preset-list'});
  const layerStatus = h('p', {className: 'meta', role: 'status', 'aria-live': 'polite', hidden: true});
  const layerError = h('p', {className: 'field-error', role: 'alert', hidden: true});
  let layerShape = null;
  let layerDisclosures = null;
  let layerForm = null; // {presetId, ...form}
  const layerItems = []; // {presetId, add, edit, del, menu} for the drawn rows
  // One layer of a full preset (D-072).
  const copySelect = h('select', {'aria-label': 'Full preset with the layer to copy'});
  const copyDescription = h('p', {className: 'field-help preset-description', hidden: true});
  const copyStatus = h('p', {className: 'meta', hidden: true});
  const copyList = h('ul', {className: 'copy-list'});
  const copyCancel = h('button', {type: 'button', className: 'link-button'}, 'Cancel');
  const copyPanel = h('div', {className: 'copy-panel', hidden: true},
    h('p', {className: 'preset-form-title'}, 'Add a layer from a preset'),
    h('section', {className: 'copy-section', 'aria-labelledby': `fft-layer-presets-${number}`},
      h('h3', {className: 'subsection-title', id: `fft-layer-presets-${number}`}, 'Layer presets'),
      layerFormSlot,
      layerListSlot,
      layerStatus,
      layerError),
    h('section', {className: 'copy-section', 'aria-labelledby': `fft-copy-full-${number}`},
      h('h3', {className: 'subsection-title', id: `fft-copy-full-${number}`}, 'Layer from a full preset'),
      h('div', {className: 'copy-head'}, copySelect),
      copyDescription,
      copyStatus,
      copyList),
    h('div', {className: 'form-actions'}, copyCancel));
  const copyNote = h('p', {className: 'note', hidden: true});
  const copyArea = h('div', {className: 'copy-area'}, copyPanel, copyNote);
  let copyId = rules.DEFAULT_ID;
  let copyPreset = null; // the picked full preset, fetched
  let copyMessage = '';
  let copyToken = 0;
  const copyItems = []; // {button, layer} for the drawn list

  function setCopyNote(text) {
    copyNote.textContent = text;
    copyNote.hidden = !text;
  }

  function sayLayer({text = '', errorText = ''} = {}) {
    layerStatus.textContent = text;
    layerStatus.hidden = !text;
    layerError.textContent = errorText;
    layerError.hidden = !errorText;
  }

  function layerRow(entry) {
    const add = h('button', {type: 'button', className: 'button secondary small'}, 'Add');
    add.setAttribute('aria-label', `Add ${entry.name}`);
    const edit = h('button', {type: 'button', className: 'menu-item', role: 'menuitem'}, 'Edit name, description, and category');
    const del = h('button', {type: 'button', className: 'menu-item danger-text', role: 'menuitem'}, 'Delete…');
    const rowMenu = menuOf(`More actions for ${entry.name}`, edit, del);
    add.addEventListener('click', () => addLayerPreset(entry.preset_id));
    edit.addEventListener('click', () => {
      rowMenu.open = false;
      openLayerEdit(entry.preset_id);
    });
    del.addEventListener('click', () => {
      rowMenu.open = false;
      deleteLayerPreset(entry.preset_id);
    });
    layerItems.push({presetId: entry.preset_id, add, edit, del, menu: rowMenu});
    return h('div', {className: 'copy-item layer-preset-item'},
      h('span', {className: 'copy-name'},
        h('strong', {}, entry.name),
        entry.description ? h('span', {}, entry.description) : null),
      add,
      rowMenu);
  }

  // Redraws only when the layer presets' groups changed, so open menus and
  // disclosures survive a refresh.
  function renderLayerList() {
    const list = rules.layerPresets(entries);
    const groups = rules.groupPresets(list).map(group => ({...group, key: rules.categoryMemoryKey('layer', group.key)}));
    const shape = JSON.stringify([Boolean(storeError), groups.map(group =>
      [group.key, group.label, group.presets.map(entry => [entry.preset_id, entry.name, entry.description || ''])])]);
    if (shape === layerShape) return;
    // A successful background read can change another row. Keep any still-valid
    // open row menu visible, including when its record moved to another category.
    const openMenuIds = new Set(layerItems.filter(item => item.menu.open).map(item => item.presetId));
    for (const group of groups) {
      if (group.presets.some(entry => openMenuIds.has(entry.preset_id))) memory.setOpen(group.key, true);
    }
    layerShape = shape;
    for (const item of layerItems) menus.delete(item.menu); // their rows are replaced
    layerItems.length = 0;
    layerDisclosures?.dispose();
    layerDisclosures = null;
    if (!list.length) {
      layerListSlot.replaceChildren(h('p', {className: 'meta'}, storeError ? 'Saved presets are unavailable.'
        : 'No layer presets yet. Save as layer preset… in an open layer saves one.'));
    } else {
      layerDisclosures = categoryDisclosures(groups, layerRow,
        {memory, label: 'Layer presets', itemsOf: group => group.presets});
      layerListSlot.replaceChildren(layerDisclosures.element);
      for (const item of layerItems) item.menu.open = openMenuIds.has(item.presetId);
    }
    if (lastDraft) refreshCopy();
  }

  function closeLayerForm() {
    layerForm = null;
    layerFormSlot.replaceChildren();
    if (lastDraft) refreshCopy();
  }

  function openLayerEdit(presetId) {
    const entry = layerOf(presetId);
    if (!entry) return;
    sayLayer();
    layerForm = {presetId, ...createForm({
      title: `Edit layer preset ${entry.name}`,
      submitLabel: 'Save',
      name: entry.name,
      text: entry.description || '',
      category: rules.categoryInput(entry),
      excludeId: presetId,
      blocked: () => (storeError ? 'Saved presets are unavailable.' : null),
      onSubmit: (values, target) => editEntry(presetId, values, target, {report: sayLayer}),
      onClose: closeLayerForm,
    })};
    layerFormSlot.replaceChildren(layerForm.element);
    layerForm.refresh();
    layerForm.focus();
  }

  async function addLayerPreset(presetId) {
    const entry = layerOf(presetId);
    if (!entry || !lastDraft || busyNow() || lastDraft.layers.length >= fft.maxLayers(host.info())) return;
    const fetched = await request(() => api.preset(presetId), entry.name, 'load', {report: sayLayer});
    if (!fetched) return;
    const layers = Array.isArray(fetched.structure?.layers) ? fetched.structure.layers : [];
    if (!rules.isLayerPreset(fetched) || layers.length !== 1) {
      sayLayer({errorText: `${entry.name} isn't a layer preset with one layer, so nothing was added.`});
      return;
    }
    if (!descriptorOf(layers[0].layer_type)) {
      sayLayer({errorText: `${entry.name} holds a ${layers[0].layer_type} layer, a type this page doesn't know.`});
      return;
    }
    copyLayer(layers[0], fetched.name, 'Added');
  }

  async function deleteLayerPreset(presetId) {
    const entry = layerOf(presetId);
    if (!entry || busyNow()) return;
    if (!window.confirm(`Delete layer preset ${entry.name}? This can't be undone. Layers already added to the page stay.`)) return;
    const reply = await request(() => api.deletePreset(entry.preset_id, entry.revision), entry.name, 'delete',
      {report: sayLayer, changes: true});
    if (!reply) return;
    forgetIfRemembered(entry.preset_id);
    if (layerForm?.presetId === entry.preset_id) closeLayerForm();
    await reloadList();
    sayLayer({text: `Deleted the layer preset ${entry.name}.`});
    host.refresh();
  }

  function openCopy() {
    setCopyNote('');
    sayLayer();
    copyPanel.hidden = false;
    copyButton.setAttribute('aria-expanded', 'true');
    copyId = fullOf(selectedId) ? selectedId : rules.DEFAULT_ID;
    layerDisclosures?.sync();
    writeCopyOptions();
    showCopyLayers();
  }

  function writeCopyOptions() {
    if (!fullOf(copyId)) copyId = rules.DEFAULT_ID;
    copySelect.replaceChildren(...[defaultEntry(), ...rules.fullPresets(entries)]
      .map(entry => h('option', {value: entry.preset_id}, entry.name)));
    copySelect.value = copyId;
  }

  function closeCopy() {
    copyToken += 1;
    copyPanel.hidden = true;
    copyButton.setAttribute('aria-expanded', 'false');
    copyPreset = null;
    copyList.replaceChildren();
    copyItems.length = 0;
    if (layerForm) closeLayerForm();
  }

  async function showCopyLayers() {
    const token = ++copyToken;
    const entry = fullOf(copyId);
    copyDescription.textContent = entry?.description || '';
    copyDescription.hidden = !entry?.description;
    copyPreset = null;
    copyList.replaceChildren();
    copyItems.length = 0;
    if (!entry) return;
    if (entry.builtin) {
      copyPreset = entry;
    } else {
      copyMessage = 'Loading its layers…';
      refreshCopy();
      let fetched;
      try {
        fetched = await api.preset(entry.preset_id);
      } catch (failure) {
        if (token !== copyToken) return;
        const text = rules.failureText(failure, entry.name, 'load');
        if (failure.status === 404) {
          await reloadList();
          host.refresh();
          if (token !== copyToken) return;
          // The picked preset is gone: show Default's layers, and say why.
          writeCopyOptions();
          await showCopyLayers();
          copyMessage = text;
        } else {
          copyMessage = text;
        }
        refreshCopy();
        return;
      }
      if (token !== copyToken) return;
      copyPreset = fetched;
    }
    copyMessage = '';
    const layers = Array.isArray(copyPreset.structure?.layers) ? copyPreset.structure.layers : [];
    if (!layers.length) copyMessage = `${copyPreset.name} has no layers.`;
    // Top layer first, as the layer list shows them (D-054).
    for (const layer of fft.displayRows(layers)) {
      const known = Boolean(descriptorOf(layer.layer_type));
      const button = h('button', {type: 'button', className: 'button secondary small'}, 'Copy');
      button.addEventListener('click', () => copyLayer(layer, copyPreset.name));
      copyItems.push({button, known});
      copyList.append(h('li', {className: 'copy-item'},
        h('span', {className: 'copy-name'},
          h('strong', {}, String(layer.layer_id ?? '')),
          h('span', {}, known ? fft.layerSummary({visible: layer.visible, settings: layer.settings || {}})
            : `${layer.layer_type}: a type this page doesn't know`)),
        button));
    }
    refreshCopy();
  }

  function refreshCopy() {
    const busy = busyNow();
    const count = lastDraft?.layers.length ?? 0;
    const limit = fft.maxLayers(host.info());
    const full = count >= limit;
    let text = copyMessage;
    if (!text && full) text = `${count} of ${limit} layers. Remove one to copy another.`;
    copyStatus.textContent = text;
    copyStatus.hidden = !text;
    copySelect.disabled = busy;
    for (const item of copyItems) item.button.disabled = busy || full || !item.known;
    for (const item of layerItems) {
      item.add.disabled = busy || full || Boolean(storeError);
      item.edit.disabled = busy || Boolean(storeError);
      item.del.disabled = busy || Boolean(storeError);
      if (busy) item.menu.open = false;
    }
    layerForm?.refresh();
  }

  // Adds `stored` (a layer of `from`) on top under a free name; `verb` says how.
  function copyLayer(stored, from, verb = 'Copied') {
    if (!lastDraft || busyNow() || lastDraft.layers.length >= fft.maxLayers(host.info())) return;
    const result = rules.reconcileLayer(stored, host.info(), lastDraft.backend);
    if (!result.layer) return;
    const original = String(stored.layer_id ?? '').trim();
    const name = rules.copyName(result.layer.layer_id, lastDraft.layers.map(layer => layer.layer_id));
    host.addLayer({...result.layer, layer_id: name}, result.replaced);
    closeCopy();
    const changes = {...result, droppedTypes: [], backend: null};
    const said = rules.reconcileNote(original || name, changes, {backend: lastDraft.backend});
    setCopyNote(`${verb} ${original || name} from ${from}${name !== original ? ` as ${name}` : ''}. ` +
      `It is an unsent change, so Discard removes it.${said ? ` ${said}` : ''}`);
  }

  copyButton.addEventListener('click', () => (copyPanel.hidden ? openCopy() : closeCopy()));
  copySelect.addEventListener('change', () => {
    copyId = copySelect.value;
    showCopyLayers();
  });
  copyCancel.addEventListener('click', closeCopy);

  // ---- Save one layer as a layer preset (D-070, D-013) ----------------------------------

  function layerSaver(uid) {
    const button = h('button', {type: 'button', className: 'button secondary small'}, 'Save as layer preset…');
    const slot = h('div', {className: 'preset-form-slot'});
    const saved = h('p', {className: 'meta', role: 'status', 'aria-live': 'polite', hidden: true});
    const element = h('div', {className: 'layer-saver'}, button, slot, saved);
    let saverForm = null;
    let layerValid = true;

    const close = () => {
      saverForm = null;
      slot.replaceChildren();
      button.hidden = false;
    };
    button.addEventListener('click', () => {
      const layer = lastDraft?.layers.find(other => other.uid === uid);
      saved.hidden = true;
      saverForm = createForm({
        title: 'Save this layer as a layer preset',
        submitLabel: 'Save',
        name: String(layer?.layer_id ?? '').trim(),
        blocked: () => rules.saveBlocked({storeError, draftValid: layerValid, creating: true,
          count: entries.length, limit: limits.max_presets}),
        onSubmit: async (values, target) => {
          const layerNow = lastDraft?.layers.find(other => other.uid === uid);
          if (!layerNow) return false;
          // A layer preset: exactly this layer, with the page's output.
          const body = rules.presetBody({...values, kind: rules.LAYER_KIND, backend: lastDraft.backend, layers: [layerNow]});
          const created = await request(() => api.createPreset(body), body.name, 'save', {form: target, changes: true});
          if (!created) return false;
          await reloadList();
          saved.textContent = `Saved the layer preset ${created.name}. Add from a preset… adds it to any page.`;
          saved.hidden = false;
          host.refresh();
          return true;
        },
        onClose: close,
      });
      button.hidden = true;
      slot.replaceChildren(saverForm.element);
      saverForm.refresh();
      saverForm.focus();
    });

    return {
      element,
      // `valid`: the layer has no field error (criterion 8).
      refresh({valid}) {
        layerValid = valid;
        button.disabled = busyNow() || Boolean(storeError);
        saverForm?.refresh();
      },
    };
  }

  // ---- What the editor calls ------------------------------------------------------------

  // ---- Other tabs (D-036, D-037) ------------------------------------------------

  // The list is re-read when the page is shown again or another tab announces a
  // preset change; a request in flight finishes first. It never touches the
  // draft (D-001); a loaded preset that is gone loses its identity, with a note.
  let listLoaded = false; // the first load finished
  let reloadQueued = false;
  let backgroundRefreshing = false; // deliberately not part of busyNow()
  let backgroundPromise = null;
  async function backgroundReload() {
    if (!listLoaded || working || backgroundRefreshing) {
      reloadQueued = true;
      return;
    }
    backgroundRefreshing = true;
    const before = loaded;
    let listed = false;
    backgroundPromise = reloadList({preserveOnFailure: true});
    try {
      listed = await backgroundPromise;
    } finally {
      backgroundPromise = null;
      backgroundRefreshing = false;
    }
    if (listed && before && !before.builtin && !loaded) {
      say({noteText: `${before.name} is no longer on the Pi, so this browser's identity for it was cleared. The page draft was not changed.`});
    }
    if (listed) host.refresh();
    settle();
  }
  function settle() {
    if (!reloadQueued || working || backgroundRefreshing) return;
    reloadQueued = false;
    setTimeout(backgroundReload, 0);
  }
  onSaved(kind => {
    if (kind === 'presets') backgroundReload();
  });
  onShownAgain(backgroundReload);

  // Nothing works before the editor's first draw (the catalog loads first).
  writeOptions();
  renderLayerList();
  for (const control of [pickerButton, loadButton, saveNewButton, copyButton]) control.disabled = true;

  return {
    line,
    copyButton,
    copyArea,
    layerSaver,

    // The list when the page opens (D-062: not polled); later re-reads come
    // from other tabs and from the page being shown again (D-036, D-037).
    async load() {
      working = true;
      try {
        const listed = await reloadList();
        await recoverLoadedIdentity(listed);
      } finally {
        working = false;
        listLoaded = true;
        settle();
      }
    },

    // After every draft change: "· edited", Save to, and the busy state.
    refresh(draft) {
      lastDraft = draft;
      const busy = busyNow();
      lastBusy = busy;
      const valid = draftValid();
      edited = Boolean(loaded && !loaded.builtin &&
        rules.contentKey(contentOf(draft), descriptorOf) !== rules.contentKey(loaded.content, descriptorOf));
      syncPicker();
      const entry = fullOf(selectedId);
      loadButton.disabled = busy || !entry;
      description.textContent = entry?.description || '';
      description.hidden = !entry?.description;
      const own = Boolean(entry && !entry.builtin);
      menu.hidden = !own;
      if (!own || busy) menu.open = false;
      editItem.disabled = busy || Boolean(storeError);
      deleteItem.disabled = busy || Boolean(storeError);
      storeLine.textContent = storeError ? `Saved presets are unavailable: ${storeError} Default still works.` : '';
      storeLine.hidden = !storeError;
      saveNewButton.disabled = busy || Boolean(storeError) || form?.kind === 'new';
      const saveable = Boolean(loaded && !loaded.builtin);
      saveToButton.hidden = !saveable;
      if (saveable) {
        saveToLabel.textContent = `Save to ${loaded.name}`;
        saveToButton.title = `Save the page to ${loaded.name}`;
      }
      saveToButton.disabled = busy || !edited || !valid || Boolean(storeError);
      const hint = saveable && edited && !valid ? 'Fix the marked fields before saving.' : '';
      saveHint.textContent = hint;
      saveHint.hidden = !hint;
      form?.refresh();
      copyButton.disabled = busy;
      refreshCopy();
    },
  };
}
