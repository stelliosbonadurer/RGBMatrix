// The Evolvi Music page's scenes and saved layers (web-control-refactor M5 slice 3):
// the Scenes panel (D-063, D-071), "Add a saved layer…" in the Layers header, and
// "Save layer…" in an open layer (D-070), which saves a new layer or updates a saved
// one (quick-items D-004). Their actions reach the Pi at once and
// aren't part of the draft; Load and Add only change the draft. The rules are in
// programs/fft_presets.js; fft_editor.js owns the draft and places these.
//
// Scenes and saved layers are separate kinds of one stored preset record
// (fft-authoring-workflow D-013, D-028; the words are quick-items D-002). The Scene
// line picks a scene from categorized groups (D-032); the Add panel offers saved
// layers only, never a layer inside a scene (quick-items D-003); each saved layer
// has its own Edit and Delete (D-034).

import {api} from './api.js';
import {announceSaved, onSaved, onShownAgain} from './fft_saved_assets.js';
import {categoryDisclosures, categoryMemory} from './fft_theme_picker.js';
import * as fft from './programs/fft.js';
import {reconcileColors} from './programs/fft_colors.js';
import * as rules from './programs/fft_presets.js';
import {foldTip, h, plural} from './ui.js';

let controlsCounter = 0;

// `host` is the editor:
//   info(), catalog()      the structure the page draws from, and the catalog
//   replacedCount()        the unsent changes a Load replaces: output and
//                          layers, not the analyzer settings (fft-analysis-window D-014)
//   busy()                 a submit in flight
//   submits()              counts the editor's submits, so a reply that
//                          outlived a launch or an update is dropped
//   replaceDraft(result)   Load: rules.reconcile's {backend, layers, replaced, colors}
//   addLayer(layer, replaced)  Add: puts the layer on top, opens it, and returns its uid
//   refresh()              redraws the editor, which calls refresh(draft) here
export function createPresetControls(host) {
  const number = ++controlsCounter;
  let localStorage = null;
  try {
    localStorage = window.localStorage;
  } catch (_error) {
    // Browser-local identity is optional when storage is blocked.
  }
  // The open categories, scene and saved-layer groups keyed apart (D-032).
  const memory = categoryMemory({memoryKey: rules.CATEGORY_MEMORY_KEY, keyMax: rules.CATEGORY_MEMORY_KEY_MAX});
  let entries = []; // the list: {preset_id, name, description, kind, category, revision}
  let limits = {
    max_presets: rules.PRESET_LIMIT,
    max_name_length: rules.NAME_MAX,
    max_description_length: rules.DESCRIPTION_MAX,
    max_category_length: rules.CATEGORY_MAX,
  };
  let storeError = null;
  let selectedId = rules.DEFAULT_ID; // always Default or a scene
  let loaded = null; // {preset_id, name, description, category, revision, builtin, content}
  let working = false; // a preset request is in flight
  let edited = false;
  let lastDraft = null;
  let lastBusy = true; // the busy state the last refresh drew
  let form = null; // the Scene line's open form: {kind, ...}
  // layer uid -> {presetId, revision}: the saved layer it came from (quick-items D-005).
  let sources = new Map();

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
  // Default or a saved scene: what the Scene line can pick.
  const fullOf = id => {
    const entry = entryOf(id);
    return entry && !rules.isLayerPreset(entry) ? entry : null;
  };
  const layerOf = id => entries.find(entry => entry.preset_id === id && rules.isLayerPreset(entry)) || null;
  const busyNow = () => working || host.busy();
  const draftErrors = draft => [...(draft?.errors?.values() || [])];
  const draftValid = () => draftErrors(lastDraft).every(errors => Object.keys(errors).length === 0);
  const contentOf = draft => ({backend: draft.backend, layers: draft.layers, ...(draft.colors ? {colors: host.withSteered(draft.colors)} : {})});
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

  // ---- The Scene line --------------------------------------------------------

  const pickerId = `fft-preset-picker-${number}`;
  const pickerName = h('span', {className: 'theme-picker-name', id: `${pickerId}-name`});
  const pickerCategory = h('span', {className: 'theme-picker-category', id: `${pickerId}-category`});
  // Named by "Scene", the selected scene, and its category.
  const pickerButton = h('button', {type: 'button', id: pickerId, className: 'theme-picker-button preset-picker-button',
    'aria-expanded': 'false', 'aria-controls': `${pickerId}-panel`,
    'aria-labelledby': `${pickerId}-label ${pickerName.id} ${pickerCategory.id}`},
  h('span', {id: `${pickerId}-label`, hidden: true}, 'Scene'),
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
  const menu = menuOf('More actions for this scene', editItem, deleteItem);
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
      h('h2', {className: 'section-title', id: `fft-presets-${number}`}, 'Scenes'),
      h('span', {className: 'section-hint'}, 'saved on the Pi · Load fills the page, nothing is sent')),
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
        ? categoryDisclosures(groups, presetChoice, {memory, label: 'Saved scenes', itemsOf: group => group.presets})
        : null;
      pickerPanel.replaceChildren(builtin, pickerDisclosures?.element ??
        h('p', {className: 'meta'}, storeError ? rules.STORE_UNAVAILABLE : 'No saved scenes yet.'));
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
        ? 'The scene remembered by this browser is no longer on the Pi, so its local identity was cleared. The page draft was not changed.'
        : "This browser's remembered scene identity could not be read, so it was cleared. The page draft was not changed.";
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
        say({noteText: `${entry?.name || 'The scene'} remembered by this browser was deleted, so its local identity was cleared. The page draft was not changed.`});
      } else {
        say({errorText: `Could not restore this browser's ${entry?.name || 'scene'} identity: ${failure.message || 'the request failed.'} The page draft was not changed.`});
      }
      return;
    }
    // A saved layer is never a loaded identity (D-035).
    if (!rules.rememberedPresetUsable(preset, next.presetId)) {
      rules.forgetLoadedPreset(localStorage);
      say({noteText: `${entry?.name || 'The scene'} remembered by this browser is unusable, so its local identity was cleared. The page draft was not changed.`});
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
      if (failure.code === 'name_conflict' && target) target.setNameError(rules.NAME_TAKEN);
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
  // (empty for Uncategorized). `target`, when given, is {element, refresh(sending)}
  // shown above the fields; refresh returns the submit label while the form updates a
  // saved layer, which hides the fields and doesn't check them, else null.
  function createForm({title, submitLabel, name = '', text = '', category = '', excludeId = null, target = null,
    blocked, onSubmit, onClose}) {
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
    const reason = h('p', {className: 'meta', role: target ? 'status' : null, hidden: true});
    const formError = h('p', {className: 'field-error', role: 'alert', hidden: true});
    const submit = h('button', {type: 'submit', className: 'button primary small'}, submitLabel);
    const cancel = h('button', {type: 'button', className: 'link-button'}, 'Cancel');
    const categoryHelp = h('p', {className: 'field-help', id: `${id}-category-help`},
      `Pick one or type a new one, at most ${limits.max_category_length} characters. Empty is ${rules.UNCATEGORIZED_LABEL}.`);
    const fields = h('div', {className: 'preset-form-fields'},
      h('div', {className: 'field'},
        h('label', {className: 'field-label', for: nameInput.id}, 'Name'), nameInput, nameError),
      h('div', {className: 'field'},
        h('label', {className: 'field-label', for: textInput.id}, 'Description'), textInput,
        h('p', {className: 'field-help'}, `Optional, at most ${limits.max_description_length} characters.`), textError),
      h('div', {className: 'field'},
        h('div', {className: 'field-head'}, h('label', {className: 'field-label', for: categoryInput.id}, 'Category'), foldTip('Category', categoryHelp)),
        categoryInput, categoryList, categoryHelp, categoryError));
    const element = h('form', {className: 'preset-form', novalidate: true},
      h('p', {className: 'preset-form-title'}, title),
      target?.element,
      fields,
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
        const updateText = target?.refresh(sending) ?? null;
        const updating = updateText !== null;
        fields.hidden = updating;
        submit.textContent = updating ? updateText : submitLabel;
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
        if (reason.textContent !== (why || '')) reason.textContent = why || '';
        reason.hidden = !why;
        nameInput.disabled = sending;
        textInput.disabled = sending;
        categoryInput.disabled = sending;
        submit.disabled = sending || busyNow() || Boolean(why) ||
          (!updating && Boolean(nameMessage || textMessage || categoryMessage));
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
        title: 'Save the page as a new scene',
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
        blocked: () => (storeError ? rules.STORE_UNAVAILABLE : null),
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
    sources = new Map(); // a scene's layers come from no saved layer (quick-items D-005)
    loaded = loadedFrom(preset);
    const remembered = preset.builtin ? rules.forgetLoadedPreset(localStorage) :
      rules.rememberLoadedPreset(localStorage, preset.preset_id);
    host.replaceDraft(result);
    let noteText = rules.reconcileNote(preset.name, result.changes,
      {saveTo: preset.builtin ? null : preset.name, backend: result.backend, themeLabel: host.themeLabel});
    if (!preset.builtin && !remembered) {
      noteText = [noteText, 'This browser could not remember the loaded scene for a later reload.'].filter(Boolean).join(' ');
    }
    say({text: `Loaded ${preset.name}. Nothing changes on the panel until you send it with the button below.`, noteText});
    host.refresh();
  }

  async function saveNew(values, target) {
    await host.readSteered();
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
    await host.readSteered();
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
      target.setError('It is no longer on the Pi.');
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
    // Not a change made elsewhere, so it doesn't make a layer's source stale (quick-items D-006).
    for (const [uid, source] of sources) {
      if (source.presetId === reply.preset_id && source.revision === entry.revision) {
        sources.set(uid, {...source, revision: reply.revision});
      }
    }
    for (const open of openTargets.values()) open.moved(reply.preset_id, entry.revision, reply.revision);
    await reloadList();
    report({text: `Saved the name, description, and category of ${reply.name}.`});
    return true;
  }

  async function deleteSelected() {
    menu.open = false;
    const entry = fullOf(selectedId);
    if (!entry || entry.builtin || busyNow()) return;
    if (!window.confirm(`Delete scene ${entry.name}? This can't be undone.`)) return;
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

  // ---- Add a saved layer (D-033, D-034, quick-items D-003) --------------------------

  const copyButton = h('button', {type: 'button', className: 'button secondary small', 'aria-expanded': 'false'},
    'Add a saved layer…');
  // Saved layers: categorized rows with Add and their own ⋯ menu.
  const layerFormSlot = h('div', {className: 'preset-form-slot'});
  const layerListSlot = h('div', {className: 'layer-preset-list'});
  const layerStatus = h('p', {className: 'meta', role: 'status', 'aria-live': 'polite', hidden: true});
  const layerError = h('p', {className: 'field-error', role: 'alert', hidden: true});
  let layerShape = null;
  let layerDisclosures = null;
  let layerForm = null; // {presetId, ...form}
  const layerItems = []; // {presetId, add, edit, del, menu} for the drawn rows
  const copyStatus = h('p', {className: 'meta', hidden: true});
  const copyCancel = h('button', {type: 'button', className: 'link-button'}, 'Cancel');
  const copyPanel = h('section', {className: 'copy-panel', 'aria-labelledby': `fft-saved-layers-${number}`, hidden: true},
    h('h3', {className: 'preset-form-title', id: `fft-saved-layers-${number}`}, 'Add a saved layer'),
    layerFormSlot,
    layerListSlot,
    layerStatus,
    layerError,
    copyStatus,
    h('div', {className: 'form-actions'}, copyCancel));
  const copyNote = h('p', {className: 'note', hidden: true});
  const copyArea = h('div', {className: 'copy-area'}, copyPanel, copyNote);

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

  // Redraws only when the saved layers' groups changed, so open menus and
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
      layerListSlot.replaceChildren(h('p', {className: 'meta'}, storeError ? rules.STORE_UNAVAILABLE
        : 'No saved layers yet. Save layer… in an open layer saves one.'));
    } else {
      layerDisclosures = categoryDisclosures(groups, layerRow,
        {memory, label: 'Saved layers', itemsOf: group => group.presets});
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
      title: `Edit saved layer ${entry.name}`,
      submitLabel: 'Save',
      name: entry.name,
      text: entry.description || '',
      category: rules.categoryInput(entry),
      excludeId: presetId,
      blocked: () => (storeError ? rules.STORE_UNAVAILABLE : null),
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
      sayLayer({errorText: `${entry.name} doesn't hold one saved layer, so nothing was added.`});
      return;
    }
    if (!descriptorOf(layers[0].layer_type)) {
      sayLayer({errorText: `${entry.name} holds a ${layers[0].layer_type} layer, a type this page doesn't know.`});
      return;
    }
    copyLayer(layers[0], fetched);
  }

  async function deleteLayerPreset(presetId) {
    const entry = layerOf(presetId);
    if (!entry || busyNow()) return;
    if (!window.confirm(`Delete saved layer ${entry.name}? This can't be undone. Layers already added to the page stay.`)) return;
    const reply = await request(() => api.deletePreset(entry.preset_id, entry.revision), entry.name, 'delete',
      {report: sayLayer, changes: true});
    if (!reply) return;
    forgetIfRemembered(entry.preset_id);
    if (layerForm?.presetId === entry.preset_id) closeLayerForm();
    await reloadList();
    sayLayer({text: `Deleted the saved layer ${entry.name}.`});
    host.refresh();
  }

  function openCopy() {
    setCopyNote('');
    sayLayer();
    copyPanel.hidden = false;
    copyButton.setAttribute('aria-expanded', 'true');
    layerDisclosures?.sync();
    refreshCopy();
  }

  function closeCopy() {
    copyPanel.hidden = true;
    copyButton.setAttribute('aria-expanded', 'false');
    if (layerForm) closeLayerForm();
  }

  function refreshCopy() {
    const busy = busyNow();
    const count = lastDraft?.layers.length ?? 0;
    const limit = fft.maxLayers(host.info());
    const full = count >= limit;
    const text = full ? `${count} of ${limit} layers. Remove one to add another.` : '';
    copyStatus.textContent = text;
    copyStatus.hidden = !text;
    for (const item of layerItems) {
      item.add.disabled = busy || full || Boolean(storeError);
      item.edit.disabled = busy || Boolean(storeError);
      item.del.disabled = busy || Boolean(storeError);
      if (busy) item.menu.open = false;
    }
    layerForm?.refresh();
  }

  // Adds `stored`, the layer in the saved layer `from`, on top under a free name.
  function copyLayer(stored, from) {
    if (!lastDraft || busyNow() || lastDraft.layers.length >= fft.maxLayers(host.info())) return;
    const result = rules.reconcileLayer(stored, host.info(), lastDraft.backend);
    if (!result.layer) return;
    const original = String(stored.layer_id ?? '').trim();
    const name = rules.copyName(result.layer.layer_id, lastDraft.layers.map(layer => layer.layer_id));
    const uid = host.addLayer({...result.layer, layer_id: name}, result.replaced);
    sources.set(uid, {presetId: from.preset_id, revision: from.revision});
    closeCopy();
    const changes = {...result, droppedTypes: [], backend: null};
    const said = rules.reconcileNote(original || name, changes,
      {backend: lastDraft.backend, themeLabel: host.themeLabel});
    setCopyNote(`Added ${original || name} from ${from.name}${name !== original ? ` as ${name}` : ''}. ` +
      `It is an unsent change, so Discard removes it.${said ? ` ${said}` : ''}`);
  }

  copyButton.addEventListener('click', () => (copyPanel.hidden ? openCopy() : closeCopy()));
  copyCancel.addEventListener('click', closeCopy);

  // ---- Save one layer (D-070, D-013) or update a saved one (quick-items D-004) ------

  // The save form's target: New saved layer, the layer's source, then the other
  // saved layers. `get()` is {presetId, revision, name} for an update, null for a new
  // layer, and {presetId: null, gone} once a chosen target was deleted (`gone` is its
  // name) or refused: nothing else is chosen for the user.
  const openTargets = new Map(); // layer uid -> its open form's target

  function layerTarget(uid) {
    const id = `fft-layer-target-${number}-${++formCounter}`;
    const select = h('select', {id});
    const help = h('p', {className: 'note', role: 'status', hidden: true});
    const element = h('div', {className: 'field'},
      h('label', {className: 'field-label', for: id}, 'Save to'), select, help);
    let chosen = null;
    let shape = null;

    const choice = (value, text) => h('option', {value}, text);
    function write() {
      const {source, groups} = rules.updateTargets(entries, sources.get(uid)?.presetId);
      // A list that failed to load doesn't show that the target is gone.
      if (chosen?.presetId && !storeError && !layerOf(chosen.presetId)) chosen = {presetId: null, gone: chosen.name};
      const unchosen = chosen !== null && !chosen.presetId;
      const next = JSON.stringify([unchosen, source && [source.preset_id, source.name],
        groups.map(group => [group.label, group.presets.map(entry => [entry.preset_id, entry.name])])]);
      if (next !== shape) {
        shape = next;
        select.replaceChildren(...[
          unchosen ? choice('', 'Choose where to save…') : null,
          choice('new', 'New saved layer'),
          source ? choice(source.preset_id, rules.updateLabel(source, {source: true})) : null,
          ...groups.map(group => h('optgroup', {label: group.label},
            ...group.presets.map(entry => choice(entry.preset_id, rules.updateLabel(entry))))),
        ].filter(Boolean));
      }
      select.value = chosen === null ? 'new' : chosen.presetId ?? '';
    }

    return {
      element,
      select,
      get: () => chosen,
      clear() {
        chosen = {presetId: null};
      },
      // This page edited the record's name, description, or category (quick-items D-006).
      moved(presetId, from, to) {
        if (chosen?.presetId === presetId && chosen.revision === from) chosen = {...chosen, revision: to};
      },
      choose() {
        const entry = layerOf(select.value);
        if (select.value === 'new') chosen = null;
        else if (entry) chosen = {presetId: entry.preset_id, name: entry.name, revision: rules.pinnedRevision(sources.get(uid), entry)};
        else chosen = {presetId: null};
      },
      refresh(sending) {
        write();
        select.disabled = sending;
        const entry = chosen?.presetId ? layerOf(chosen.presetId) : null;
        const text = entry ? `Replaces the values saved in ${entry.name}. Its name, description, and category stay.` : '';
        if (help.textContent !== text) help.textContent = text;
        help.hidden = !entry;
        if (chosen === null) return null;
        return entry ? `Update ${entry.name}` : 'Update';
      },
    };
  }

  function layerSaver(uid) {
    const button = h('button', {type: 'button', className: 'button secondary small'}, 'Save layer…');
    const slot = h('div', {className: 'preset-form-slot'});
    const saved = h('p', {className: 'meta', role: 'status', 'aria-live': 'polite', hidden: true});
    const problem = h('p', {className: 'field-error', role: 'alert', hidden: true});
    const element = h('div', {className: 'layer-saver'}, button, slot, saved, problem);
    let saverForm = null;
    let layerValid = true;

    const layerOfDraft = () => lastDraft?.layers.find(other => other.uid === uid);
    const sayHere = ({text = '', errorText = ''} = {}) => {
      if (!element.isConnected) { // Discard or a send redrew the row meanwhile
        say({text, errorText});
        return;
      }
      saved.textContent = text;
      saved.hidden = !text;
      problem.textContent = errorText;
      problem.hidden = !errorText;
    };
    const close = () => {
      saverForm = null;
      openTargets.delete(uid);
      slot.replaceChildren();
      button.hidden = false;
    };

    async function saveNewLayer(values, handle) {
      const layerNow = layerOfDraft();
      if (!layerNow) return false;
      // A saved layer: exactly this layer, with the page's output.
      const body = rules.presetBody({...values, kind: rules.LAYER_KIND, backend: lastDraft.backend, layers: [layerNow]});
      const created = await request(() => api.createPreset(body), body.name, 'save',
        {form: handle, changes: true});
      if (!created) return false;
      sources.set(uid, {presetId: created.preset_id, revision: created.revision});
      await reloadList();
      sayHere({text: `Saved the layer ${created.name} on the Pi. Add a saved layer… adds it to any page.`});
      host.refresh();
      return true;
    }

    // Reads the saved layer, checks it is the version the user last had, and replaces
    // its values at that revision (quick-items D-006, D-007).
    async function updateLayer(target, handle) {
      const {presetId, revision} = target.get();
      const entry = layerOf(presetId);
      const layerNow = layerOfDraft();
      if (!entry || !layerNow) return false;
      const layer = JSON.parse(JSON.stringify(layerNow)); // the values now, whatever is edited meanwhile
      const backend = lastDraft.backend;
      let failed = null;
      const reply = await request(async () => {
        try {
          const current = await api.preset(presetId);
          if (current.revision !== revision) throw Object.assign(new Error('it changed.'), {code: 'revision_conflict'});
          const body = rules.updateBody(current, layer, backend);
          if (!body) throw new Error("it doesn't hold one saved layer.");
          return await api.replacePreset(presetId, revision, body);
        } catch (failure) {
          failed = failure;
          throw failure;
        }
      }, entry.name, 'update', {form: handle, report: sayHere, changes: true});
      if (!reply) {
        const shown = handle.element.isConnected;
        // The form was closed meanwhile, so its message isn't on the page.
        if (failed && !shown) sayHere({errorText: rules.failureText(failed, entry.name, 'update')});
        if (failed?.code === 'revision_conflict') {
          target.clear();
          await reloadList({preserveOnFailure: true});
          // The form said it changed, so choosing it again takes that version and no
          // later one (quick-items D-006). A closed form leaves the source as it was.
          const listed = layerOf(presetId);
          if (shown && listed && sources.get(uid)?.presetId === presetId) {
            sources.set(uid, {presetId, revision: listed.revision});
          }
          host.refresh();
        }
        return false;
      }
      sources.set(uid, {presetId, revision: reply.revision});
      await reloadList();
      sayHere({text: `Updated the saved layer ${reply.name} on the Pi.`});
      host.refresh();
      return true;
    }

    function blocked(target) {
      const chosen = target.get();
      const why = rules.saveBlocked({storeError, draftValid: layerValid, creating: chosen === null,
        count: entries.length, limit: limits.max_presets});
      if (why || chosen === null) return why;
      if (!chosen.presetId) {
        return (chosen.gone ? `${chosen.gone} was deleted, so it can't be updated. ` : '') +
          'Choose a saved layer to update, or New saved layer.';
      }
      return rules.updateBlocked(descriptorOf(layerOfDraft()?.layer_type), lastDraft?.backend);
    }

    button.addEventListener('click', () => {
      sayHere();
      const target = layerTarget(uid);
      openTargets.set(uid, target);
      saverForm = createForm({
        title: 'Save this layer',
        submitLabel: 'Save',
        name: String(layerOfDraft()?.layer_id ?? '').trim(),
        target,
        blocked: () => blocked(target),
        onSubmit: (values, handle) => (target.get() === null ? saveNewLayer(values, handle) : updateLayer(target, handle)),
        onClose: close,
      });
      target.select.addEventListener('change', () => {
        target.choose();
        sayHere();
        saverForm.setError('');
        saverForm.refresh();
      });
      button.hidden = true;
      slot.replaceChildren(saverForm.element);
      saverForm.refresh();
      saverForm.focus();
    });

    return {
      element,
      // `valid`: the layer has no field error (criterion 8). `draft` is this refresh's;
      // the editor calls this before the refresh below.
      refresh({valid, draft}) {
        lastDraft = draft;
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

    // Removing a layer ends its source, even if Discard brings it back (quick-items D-005).
    dropSource(uid) {
      sources.delete(uid);
    },

    // New rows replace the page's layers: `sent` are the layers this page sent, or
    // null when the rows come from anywhere else (quick-items D-005).
    carrySources(sent, layers) {
      sources = rules.carriedSources(sources, sent, layers);
    },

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
        rules.contentKey(contentOf(draft), descriptorOf) !==
          rules.contentKey(loaded.content, descriptorOf, reconcileColors(null, host.info()).colors));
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
      storeLine.textContent = storeError ? `Saved scenes and layers are unavailable: ${storeError} Default still works.` : '';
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
