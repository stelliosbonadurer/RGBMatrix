// The Evolvi Music page's draft (web-control-refactor M5 slices 1–4): the scene
// box (scene_controls.js), the analyzer row with the Bluetooth phones
// (fft_bluetooth_controls.js, D-065), the output selector, and the layer list
// with each layer's settings and graph (D-058–D-060). program.js keeps the
// shell (status line, Launch/Terminate, the bottom bar) and asks this editor for
// its unsent count, validity, and submit (D-062). The rules live in programs/fft.js,
// programs/fft_layout.js, programs/fft_presets.js, and programs/fft_bluetooth.js;
// this file only draws them.
// The number fields are the draft: the graph writes into them.

import {api} from './api.js';
import {createBluetoothControls} from './fft_bluetooth_controls.js';
import {createLayerGraph} from './fft_graph.js';
import {createNoiseFloor} from './fft_noise_floor.js';
import {createNotePicker} from './fft_note_picker.js';
import {createRangePicker} from './fft_range_picker.js';
import {createQuickChange} from './fft_quick_change.js';
import {createSongControls} from './fft_song_controls.js';
import {badgeTile, createThemeList, createThemePicker} from './fft_theme_picker.js';
import {filesChangedSinceLaunch, parseValue} from './model.js';
import * as colorMap from './programs/color_map.js';
import * as fft from './programs/fft.js';
import * as bluetoothRules from './programs/fft_bluetooth.js';
import * as colorRules from './programs/fft_colors.js';
import * as fftLayout from './programs/fft_layout.js';
import * as noteRules from './programs/fft_notes.js';
import * as presetRules from './programs/fft_presets.js';
import * as roomRules from './programs/fft_room.js';
import * as songRules from './programs/fft_song.js';
import * as fftThemes from './programs/fft_themes.js';
import {createSceneControls} from './scene_controls.js';
import {createField, dismissToast, foldLongHelp, foldTip, h, withTip} from './ui.js';

export const id = fft.id;

// The custom themes file: the layers' Theme choices need the saved themes, which the Colors
// page shows and changes. Here is only a note when they can't be used. program.js keeps the
// snapshot and puts this in place of its generic editor.
export const fileEditors = {[fftThemes.FILE_NAME]: createThemesNote};

function createThemesNote() {
  const element = h('p', {className: 'note', hidden: true}, "The saved custom themes can't be used, so launches have none. The ",
    h('a', {href: `${fftThemes.MAKER_PAGE}#themes`}, 'Colors page'), ' says why and can remove the file.');
  let saved = null;
  const setSaved = document => { saved = document; };
  return {
    element,
    banner: h('div', {hidden: true}),
    selfSaving: true,
    read: () => ({document: saved, errors: {}}),
    write: setSaved,
    setSaved,
    changeCount: () => 0,
    setState() {},
    setDisabled() {},
    setUnusable(error) {
      element.hidden = !error;
    },
  };
}

const SNAPSHOT_WAIT_MS = 15000;
const SNAPSHOT_POLL_MS = 300;
const sleep = milliseconds => new Promise(resolve => setTimeout(resolve, milliseconds));
const sameJson = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const hasOwn = (object, key) => Object.prototype.hasOwnProperty.call(object, key);

const SAVED_LAYER = 'saved:'; // and its ID, among the types that can be added

let editorCounter = 0;

// `parameters` are the program's launch options: its analyzer settings,
// audio_source (D-050) and those in fft.ANALYZER_OPTIONS (fft-analysis-window D-001).
// `onChange` fires after every edit so program.js can redraw the bottom bar;
// `onMessage(text, tone)` reports a launch that finished after its wait.
export function createEditor({program, parameters, onChange, onMessage = () => {}}) {
  foldLongHelp();
  const number = ++editorCounter;
  const sourceSpec = parameters.find(parameter => parameter.name === 'audio_source') ||
    {name: 'audio_source', choices: [], default: null};
  const specs = fft.analyzerSpecs(parameters);
  const defaults = fft.analyzerDefaults(sourceSpec, specs);
  let uidCounter = 0;
  const nextUid = () => `layer-${++uidCounter}`;
  let localStorage = null;
  try {
    localStorage = window.localStorage;
  } catch (_error) {
    // Disclosure memory is optional when browser storage is blocked.
  }
  let sectionStates = fft.readLayerSectionStates(localStorage);

  let catalog = null; // {structure, assumed_until_launch}
  let info = null; // the structure whose capabilities the page draws from, saved themes added
  let rawInfo = null; // that structure as the catalog or the run sent it
  let savedThemes = []; // saved custom theme metadata (D-013); none while unusable
  // Theme ID -> display name, as last saved (quick-items D-016). A theme deleted
  // while this page is open keeps its name in messages and in a running FFT's choices.
  const themeLabels = new Map();
  const themeLabel = id => themeLabels.get(id) ?? colorRules.partName(info, id) ?? String(id);
  let themesRevision = 0; // the saved themes file's revision, for D-018
  let infoLive = false; // rawInfo is a run's structure and that run still runs
  let liveStructure = null; // the snapshot's structure for `snapshot`'s run
  let snapshot = null; // {run_id, revision} of the run this page may update
  let expectedRun = null; // the run whose snapshot this page may load (D-062)
  let fetching = false;
  let lateLaunch = null; // {runId, document, sent} when a launch outlived its wait
  let baseline = {...defaults, backend: null, layers: [], colors: null};
  let analyzer = {...defaults}; // the draft's fft.analyzerPart
  let backend = null;
  let order = []; // layer uids in document (draw) order
  const rows = new Map(); // uid -> row
  let stash = {}; // uid -> values the backend lock replaced (D-061)
  let openUid = null;
  let busy = false;
  let serverError = null; // {target, uid, key, message}
  let lockNote = '';
  let lastStatus = null;
  let loaded = false; // nothing can be launched before the catalog loads
  let revealPending = false; // a server error to scroll to once inputs are enabled
  let matrixValues = null; // the stored matrix settings, for the bar count before launch
  let contextKey = ''; // the bin context the page last drew
  let refreshFrame = 0;
  let songMayAsk = false; // the next redraw follows an edit, not a load

  // ---- Analyzer row (D-065) -------------------------------------------------

  const analyzerSummary = h('span', {className: 'summary-hint'});
  const sourceMarker = h('span', {className: 'changed-marker', title: 'Unsent change', hidden: true}, '●');
  const sourceInputs = [];
  const sourceChoices = h('div', {className: 'choice-row', role: 'radiogroup', 'aria-labelledby': `fft-source-${number}`});
  for (const choice of sourceSpec.choices || []) {
    const input = h('input', {type: 'radio', name: `fft-source-${number}`, value: choice});
    input.addEventListener('change', () => {
      analyzer.source = input.value;
      edited();
    });
    sourceInputs.push(input);
    sourceChoices.append(h('label', {className: 'choice'}, input, h('span', {}, fft.sourceLabel(choice))));
  }
  // What the source can use now (D-029): the bridge, and which phone streams.
  const sourceNote = h('p', {className: 'field-help', hidden: true});
  const runningLine = h('p', {className: 'meta', hidden: true});
  const sourceHelp = h('p', {className: 'field-help'}, `${sourceSpec.description || 'Audio input.'} Changing it relaunches ${program.name}.`);
  const sourceField = h('div', {className: 'field'},
    h('div', {className: 'field-head'},
      h('span', {className: 'field-label', id: `fft-source-${number}`}, 'Source'), foldTip('Source', sourceHelp), sourceMarker),
    sourceChoices,
    runningLine,
    sourceNote,
    sourceHelp);

  // The analysis window (fft-analysis-window D-007): its choices read
  // "<samples> · <ms>" at the rate the page uses, so their labels are redrawn.
  function analyzerOptionField({key, label}, choiceLabel, help, line = null) {
    const id = `fft-${key}-${number}`;
    const marker = h('span', {className: 'changed-marker', title: 'Unsent change', hidden: true}, '●');
    const inputs = [];
    const choices = h('div', {className: 'choice-row', role: 'radiogroup', 'aria-labelledby': id});
    for (const choice of specs[key]?.choices || []) {
      const input = h('input', {type: 'radio', name: id, value: String(choice)});
      input.addEventListener('change', () => {
        analyzer[key] = choice;
        edited();
      });
      const text = h('span', {}, choiceLabel(choice, null));
      inputs.push({input, choice, text});
      choices.append(h('label', {className: 'choice'}, input, text));
    }
    const choiceName = choice => choiceLabel(choice, null);
    const title = label[0].toUpperCase() + label.slice(1);
    const helpList = h('ul', {className: 'field-help help-list'},
      ...fft.helpBullets(help, specs[key]?.choices || [], choiceName).map(([name, text]) =>
        h('li', {}, name ? h('strong', {}, `${name}: `) : null, text)));
    const element = h('div', {className: 'field'},
      h('div', {className: 'field-head'},
        h('span', {className: 'field-label', id}, title), foldTip(title, helpList), marker),
      choices, line, helpList);
    const refreshField = sampleRate => {
      for (const {input, choice, text} of inputs) {
        input.checked = choice === analyzer[key];
        input.disabled = busy;
        const wanted = choiceLabel(choice, sampleRate);
        if (text.textContent !== wanted) text.textContent = wanted;
      }
      marker.hidden = analyzer[key] === baseline[key];
      element.hidden = !specs[key] || !fft.analyzerOptionApplies(key, analyzer.method);
    };
    return {element, refresh: refreshField};
  }
  const windowLineText = h('p', {className: 'meta'});
  const cyclesLineText = h('p', {className: 'meta'});
  const optionOf = key => fft.ANALYZER_OPTIONS.find(option => option.key === key);
  const optionFields = [
    analyzerOptionField(optionOf('method'), fft.methodLabel, fft.methodHelp(program.name)),
    analyzerOptionField(optionOf('window'), fft.windowChoiceLabel, fft.windowHelp(program.name), windowLineText),
    analyzerOptionField(optionOf('cycles'), fft.cyclesLabel, fft.cyclesHelp(program.name), cyclesLineText),
    analyzerOptionField(optionOf('step'), fft.windowChoiceLabel, fft.stepHelp(program.name)),
  ];

  // Restore defaults (D-005): the draft only; Send relaunches for it (D-003).
  const restoreTitle = `Put back the ${fft.sourceLabel(defaults.source)} source` +
    (specs.window ? ` and the ${defaults.window}-sample window` : '') +
    (specs.step ? `, a ${defaults.step}-sample step` : '') +
    (specs.method ? `, and ${fft.methodLabel(defaults.method).toLowerCase()}` : '');
  const restoreAnalyzer = h('button', {type: 'button', className: 'button secondary small', title: restoreTitle},
    'Restore defaults');
  restoreAnalyzer.addEventListener('click', () => {
    if (busy) return;
    analyzer = {...defaults};
    edited();
  });
  const factsTable = h('dl', {className: 'value-table'});
  // Collapsed by default; while open its Bluetooth status is polled (D-065).
  const bluetooth = createBluetoothControls({
    rowOpen: () => analyzerRow.open,
    changed: () => {
      if (loaded) refreshAnalyzer();
    },
  });
  const song = createSongControls({
    rowOpen: () => analyzerRow.open,
    changed: () => {
      if (loaded) refreshAnalyzer();
    },
  });
  const analyzerRow = h('details', {className: 'panel analyzer-row'},
    h('summary', {}, h('span', {className: 'summary-title'}, 'Analyzer'), analyzerSummary),
    h('div', {className: 'fields'}, sourceField, ...optionFields.map(field => field.element), h('div', {className: 'field'}, restoreAnalyzer), song.element),
    h('h3', {className: 'subsection-title'}, 'Analysis · read-only'),
    factsTable,
    bluetooth.element);
  analyzerRow.addEventListener('toggle', () => {
    bluetooth.setRowOpen(analyzerRow.open);
    song.setRowOpen(analyzerRow.open);
  });

  // ---- Output backend (D-061) -------------------------------------------------

  const outputId = `fft-output-${number}`;
  const outputSelect = h('select', {id: outputId});
  const outputMarker = h('span', {className: 'changed-marker', title: 'Unsent change', hidden: true}, '●');
  const outputError = h('p', {className: 'field-error', role: 'alert', hidden: true});
  const outputNote = h('p', {className: 'note', hidden: true});
  outputSelect.addEventListener('change', () => switchOutput(outputSelect.value));
  const outputPanel = h('section', {className: 'panel'},
    h('div', {className: 'field output-field'},
      h('div', {className: 'field-head'},
        h('label', {className: 'field-label', for: outputId}, 'Output'), outputMarker),
      outputSelect,
      h('p', {className: 'field-help'}, 'How frames reach the panel. Changing it is a live update.'),
      outputError),
    outputNote);

  // ---- The room's noise (ADR-0030) --------------------------------------------

  const noise = createNoiseFloor({
    run: () => (runLive() && liveStructure ? {runId: snapshot.run_id, source: baseline.source} : null),
    apply: applyRoom,
    changed: () => refresh(),
  });

  // ---- Quick Change, and the Mood Colors (ADR-0015) ------------------------------

  // The same box as on the Colors page. It's collapsed, and hidden when the controller has no Mood Colors.
  const colorsMarker = h('span', {className: 'changed-marker', title: 'Unsent change', hidden: true}, '●');
  const colorsNote = h('p', {className: 'note', hidden: true}, colorRules.UNUSED);
  const colorsError = h('p', {className: 'field-error', role: 'alert', hidden: true});
  const noThemes = h('p', {className: 'meta', hidden: true}, 'No layer with a theme is showing.');
  // It writes the layers' own Theme fields.
  const quick = createQuickChange({
    choices: layerType => fftThemes.themeChoices(info, layerType),
    metadata: layerType => labelled(fftThemes.themeMetadata(info, layerType)),
    pick(item, theme) {
      rows.get(item.uid).fields.get(item.field).write(theme);
      edited();
    },
  });
  const quickHelp = h('p', {className: 'field-help'}, 'The theme of each layer that shows, top layer first. Layers with a theme from Mood Colors match; set those under ',
    h('a', {href: '/color-driver'}, 'Colors'), '. A change here is a change in the layer, and waits for the button at the bottom.');
  const colorsRow = h('details', {className: 'panel analyzer-row colors-row', hidden: true,
    onToggle: () => refreshQuick(readDraft())},
    h('summary', {}, h('span', {className: 'summary-title'}, 'Quick Change'), colorsMarker),
    foldTip('Quick Change', quickHelp), quickHelp,
    colorsNote, colorsError, noThemes, quick.element);
  // The draft's shared colors, which the Colors page sets: here they only come from the running
  // FFT or a scene, and go with what is sent and saved. Null when the controller has none.
  let sharedColors = null;

  function setColors(colors) {
    sharedColors = colors ?? null;
    colorsRow.hidden = !sharedColors;
  }

  // A relaunch goes on with the colors as they were steered, as an update does.
  async function takeSteeredColors({colors}) {
    if (!snapshot || colors?.source !== 'map') return;
    const report = await api.runtimeColors().catch(() => null);
    if (String(report?.run_id) !== String(snapshot?.run_id)) return;
    setColors(colorRules.withPicked(colors, baseline.colors, report));
  }

  function refreshColors(draft) {
    if (!draft.colors) return;
    const message = serverError?.target === 'colors' ? serverError.message : '';
    colorsError.textContent = message;
    colorsError.hidden = !message;
    colorsNote.hidden = draft.layers.some(layer => colorRules.takesPart(layer, info));
    colorsMarker.hidden = Object.keys(draft.colors).every(name => sameJson(baseline.colors?.[name], draft.colors[name]));
  }

  // The swatches of Colors 1 to 4 show what the display has: the colors on this page, or where
  // the Color Driver steered them in this run. The catalog's own are only samples.
  let steered = null; // the running FFT's color report
  let partBadges = new Map(); // theme name -> stops
  let partBadgesKey = '';

  async function readSteered() {
    if (!snapshot || baseline.colors?.source !== 'map') return;
    steered = await api.runtimeColors().catch(() => null) || steered;
  }
  async function loadSteered() {
    await readSteered();
    refresh();
  }
  const reportNow = () => (String(steered?.run_id) === String(snapshot?.run_id) ? steered : null);
  const withSteered = colors => colorRules.withSteered(colors, baseline.colors, reportNow());

  function badgeOf(name) {
    const type = fft.layerTypes(info).find(item => fftThemes.themeMetadata(info, item.layer_type));
    return partBadges.get(name) ||
      (type && fftThemes.themeMetadata(info, type.layer_type).find(theme => theme.name === name)?.badge) || [];
  }

  function refreshPartBadges(draft) {
    if (!draft.colors) return;
    const colors = withSteered(draft.colors);
    const stops = badgeOf(colors.theme);
    const key = JSON.stringify([colors, stops]);
    if (key === partBadgesKey) return;
    partBadgesKey = key;
    const shown = colorMap.partStops(colors, stops);
    partBadges = new Map(colorRules.partThemes(info).map((name, index) => [name, shown[index]]));
    const pickers = [...rows.values()].flatMap(row => fftThemes.THEME_FIELDS.map(name => row.fields.get(name)));
    for (const picker of pickers) picker?.redraw();
    quick.redraw();
  }

  // Drawn only while the section is open: each picker holds every theme.
  function refreshQuick(draft) {
    if (!colorsRow.open) return;
    const items = colorRules.layerThemes(draft.layers, info).map(item => {
      const base = baseline.layers.find(layer => layer.uid === item.uid);
      return {
        ...item,
        changed: Boolean(base) && !sameJson(base.settings?.[item.field], item.theme),
        disabled: busy || fft.lockedNames(rows.get(item.uid).descriptor, backend).has(item.field),
      };
    });
    quick.draw(items);
    noThemes.hidden = items.length > 0;
  }

  // ---- The scene, and what its layers are from -------------------------------------------------

  const scene = createSceneControls({
    info: () => info,
    catalog: () => catalog,
    themeLabel,
    draft: readDraft,
    running: () => ({runId: liveStructure && snapshot ? snapshot.run_id : null, layers: baseline.layers}),
    // A scene has the colors that someone picked, where that was on the wheel; not where the music took them.
    readColors: readSteered,
    colors: draft => colorRules.withPicked(draft.colors, baseline.colors, reportNow()),
    unlocked: uid => stash[uid],
    keep: keepDraft,
    replaceDraft,
    replaceLayer,
    addLayer: insertLayer,
    refresh: () => { if (loaded) refresh(); },
  });

  // ---- Layer list (D-052, D-054–D-057) ------------------------------------------

  const typeSelect = h('select', {'aria-label': 'Layer type, or a saved layer'});
  const addButton = h('button', {type: 'button', className: 'button secondary small', onClick: addLayer}, '+ Add layer');
  const layerCount = h('span', {className: 'meta'});
  const listError = h('p', {className: 'field-error', role: 'alert', hidden: true});
  const emptyNote = h('p', {className: 'meta empty-layers', hidden: true},
    'No layers. The panel stays dark until you add one.');
  const list = h('ol', {className: 'layer-list'});
  const layersPanel = h('section', {className: 'panel layers-panel', 'aria-labelledby': `fft-layers-${number}`},
    h('div', {className: 'section-head'},
      h('h2', {className: 'section-title', id: `fft-layers-${number}`}, 'Layers'),
      h('span', {className: 'section-hint'}, 'the top layer draws over the ones below')),
    h('div', {className: 'layer-add'}, typeSelect, addButton,
      h('span', {className: 'spacer'}), layerCount),
    listError,
    list,
    emptyNote);

  const element = h('div', {className: 'fft-editor'}, scene.element, analyzerRow, noise.element, outputPanel, colorsRow, layersPanel);

  // ---- Reading the draft --------------------------------------------------------

  const descriptorOf = layerType => fft.descriptorFor(info, layerType);

  function readLayer(row, context) {
    const settings = {...row.extraSettings};
    const errors = {};
    const warnings = {};
    for (const field of row.descriptor?.fields || []) {
      if (field.type === 'points') {
        const result = row.pointLists.get(field.name).read();
        settings[field.name] = result.value;
        Object.assign(errors, result.errors);
      } else {
        const {value, error} = row.fields.get(field.name).read();
        settings[field.name] = value;
        if (error) errors[field.name] = error;
      }
    }
    const labels = new Map((row.descriptor?.fields || []).map(field => [field.name, field.label || field.name]));
    for (const [name, message] of Object.entries(fft.crossFieldErrors(settings, name => labels.get(name) || name))) {
      errors[name] ||= message;
    }
    const maxName = fftLayout.GRAPH_FIELDS.max;
    if (labels.has(maxName)) {
      const issue = fft.nyquistIssue(settings[maxName], context, labels.get(maxName));
      if (issue?.level === 'error') errors[maxName] ||= issue.message;
      else if (issue) warnings[maxName] = issue.message;
    }
    return {
      layer: {
        uid: row.uid,
        layer_id: row.nameField.read().value,
        layer_type: row.layer_type,
        analyzer_id: row.analyzer_id,
        visible: row.visibleInput.checked,
        settings,
      },
      errors,
      warnings,
    };
  }

  function readDraft() {
    const layers = [];
    const errors = new Map();
    const warnings = new Map();
    const context = binContextNow();
    for (const uid of order) {
      const {layer, errors: layerErrors, warnings: layerWarnings} = readLayer(rows.get(uid), context);
      layers.push(layer);
      errors.set(uid, layerErrors);
      warnings.set(uid, layerWarnings);
    }
    layers.forEach((layer, index) => {
      const others = layers.filter((_other, otherIndex) => otherIndex !== index).map(other => other.layer_id);
      const error = fft.nameError(layer.layer_id, others);
      if (error) errors.get(layer.uid).layer_id = error;
    });
    return {...analyzer, backend, layers, colors: sharedColors, errors, warnings, context};
  }

  // What the graph and the Nyquist check use (D-049, D-069): the current run's
  // bin_layout, or the catalog's with the rate and bar count assumed.
  function binContextNow() {
    const {structure} = analyzerStructure();
    const live = Boolean(liveStructure) && structure === liveStructure;
    return binContextOf(live ? liveStructure.bin_layout : null, live && analyzer.source !== baseline.source);
  }

  const binContextOf = (snapshotLayout, sourceChanged) => fftLayout.binContext({
    snapshotLayout,
    catalogLayout: catalog?.structure?.bin_layout,
    assumedUntilLaunch: catalog?.assumed_until_launch,
    matrixValues,
    sourceChanged,
  });

  const contextText = context => JSON.stringify([context.sampleRate, context.fftSize, context.numBars, [...context.assumed]]);

  // ---- Rows ---------------------------------------------------------------------

  // A number field shown in display units (layer brightness in %, D-036): the
  // shared field draws and parses the displayed number; read and write convert.
  function createDisplayField(field, value, options) {
    const control = createField(fft.displayParameter(field), fft.toDisplay(field, value), options);
    return {
      ...control,
      read: () => fft.readDisplay(field, control.input.value),
      write: next => control.write(fft.toDisplay(field, next)),
    };
  }

  const labelled = metadata => (metadata || []).map(theme =>
    ({...theme, display_name: themeLabel(theme.name), badge: partBadges.get(theme.name) || theme.badge}));

  // One setting's field, but for points. A theme gets the categorized picker (D-020) and
  // a list of themes its own field; both keep the shared field's interface. `choices` are
  // what a list offers, and `metadata()` describes the themes.
  function createSetting(field, value, {onInput, choices, metadata}) {
    if (field.display) return createDisplayField(field, value, {onInput});
    const parameter = fft.settingParameter(field);
    if (field.type === 'notes') return createNotePicker(parameter, value, {onInput, notes: field.notes});
    if (field.type === 'ranges') return createRangePicker(parameter, value, {onInput, edges: field.edges});
    if (field.type === 'themes') {
      return createThemeList({...parameter, maxItems: field.max_items, choices}, value, {onInput, metadata});
    }
    return fftThemes.THEME_FIELDS.includes(field.name) && field.type === 'choice'
      ? createThemePicker(parameter, value, {onInput, metadata}) : createField(parameter, value, {onInput});
  }

  // A points list (D-021, D-060): the weighting points, or the floor points with
  // an offset in place of the weight (fft-frequency-projection D-031). Each entry
  // keeps an `id` for its life, so the graph's handles and the selection follow it
  // through re-sorts. Points are {position, [valueName]}.
  function createPointsEditor(field, uid) {
    const items = Object.fromEntries((field.item_fields || []).map(item => [item.name, item]));
    const valueName = fftLayout.POINT_FIELDS[field.name] ||
      (field.item_fields || []).find(item => item.name !== 'position')?.name || 'weight';
    const positionSpec = fft.settingParameter(items.position || {name: 'position', type: 'number'});
    const valueSpec = fft.settingParameter(items[valueName] || {name: valueName, type: 'number'});
    const minItems = field.min_items ?? 1;
    const maxItems = field.max_items ?? Infinity;
    const marker = h('span', {className: 'changed-marker', title: 'Unsent change', hidden: true}, '●');
    const table = h('div', {className: 'points-list'});
    const head = h('div', {className: 'point-row point-head', 'aria-hidden': 'true'},
      h('span', {}, positionSpec.label || 'Position'), h('span', {}, '≈'),
      h('span', {}, valueSpec.label || valueName), h('span', {}));
    const error = h('p', {className: 'field-error', role: 'alert', hidden: true});
    const add = h('button', {type: 'button', className: 'button secondary small'}, '+ Add point');
    const removeSelected = h('button', {type: 'button', className: 'button secondary small'}, 'Remove point');
    const restore = h('button', {type: 'button', className: 'button secondary small',
      title: `Put back the ${field.label || field.name} a new layer gets`}, 'Restore default');
    const changedByHand = field.name === fftLayout.GRAPH_FIELDS.floorPoints ? () => floorByHand(uid) : edited;
    let entries = [];
    let range = null;
    let scale = 'log';
    let locked = false;
    let disabledNow = false;
    let serial = 0;
    let selectedId = null;

    function entry(point) {
      const position = h('input', {type: 'text', inputMode: 'decimal', autocomplete: 'off', spellcheck: 'false'});
      const value = h('input', {type: 'text', inputMode: 'decimal', autocomplete: 'off', spellcheck: 'false'});
      position.value = String(point.position);
      value.value = String(point[valueName]);
      const hint = h('span', {className: 'point-hint'});
      const remove = h('button', {type: 'button', className: 'icon-button'}, '✕');
      const message = h('p', {className: 'field-error point-error', role: 'alert', hidden: true});
      const item = {id: ++serial, position, value, hint, remove, message,
        element: h('div', {className: 'point-row'}, position, hint, value, remove, message)};
      position.addEventListener('input', changedByHand);
      value.addEventListener('input', changedByHand);
      remove.addEventListener('click', () => removeEntry(item.id));
      item.element.addEventListener('focusin', () => select(item.id));
      return item;
    }

    function relabel() {
      entries.forEach((item, index) => {
        item.position.setAttribute('aria-label', `Point ${index + 1} ${positionSpec.label || 'position'}`);
        item.value.setAttribute('aria-label', `Point ${index + 1} ${valueSpec.label || valueName}`);
        item.remove.setAttribute('aria-label', `Remove point ${index + 1}`);
      });
    }

    function place() {
      table.replaceChildren(head, ...entries.map(item => item.element));
      relabel();
    }

    function write(points) {
      entries = fft.sortedPoints(points || []).map(entry);
      selectedId = null;
      place();
    }

    function parsed(item) {
      return {position: parseValue(positionSpec, item.position.value), value: parseValue(valueSpec, item.value.value)};
    }

    function read() {
      const value = [];
      const errors = {};
      entries.forEach((item, index) => {
        const {position, value: number} = parsed(item);
        value.push({position: position.value, [valueName]: number.value});
        if (position.error) errors[`${field.name}[${index}].position`] = position.error;
        if (number.error) errors[`${field.name}[${index}].${valueName}`] = number.error;
      });
      for (const index of fft.duplicatePositions(value.map(point => point.position))) {
        errors[`${field.name}[${index}].position`] ||= 'Two points can\'t share a position.';
      }
      if (entries.length < minItems || entries.length > maxItems) {
        errors[field.name] = `Use ${minItems} to ${maxItems} points.`;
      }
      return {value, errors};
    }

    // Selection is the page's own (graph and row highlighted); not a draft edit.
    function select(id) {
      const next = entries.some(item => item.id === id) ? id : null;
      if (next === selectedId) return;
      selectedId = next;
      scheduleRefresh();
    }

    function removeEntry(id) {
      if (entries.length <= minItems || disabledNow || locked) return;
      const index = entries.findIndex(item => item.id === id);
      if (index < 0) return;
      entries[index].element.remove();
      entries.splice(index, 1);
      if (selectedId === id) selectedId = null;
      relabel();
      changedByHand();
    }

    // By position, once typing ends (R3), so a row never moves under the cursor.
    // Returns whether the order changed; never sorts while a position is invalid.
    function sortEntries() {
      const positions = new Map(entries.map(item => [item.id, parsed(item).position]));
      if ([...positions.values()].some(position => position.error)) return false;
      const sorted = [...entries].sort((a, b) => positions.get(a.id).value - positions.get(b.id).value);
      if (sorted.every((item, index) => item === entries[index])) return false;
      entries = sorted;
      place();
      return true;
    }

    table.addEventListener('focusout', () => {
      setTimeout(() => {
        if (busy || table.contains(document.activeElement)) return; // a submit reads this order
        // A rejected point names its index in the sent order; keep that order.
        if (serverError?.target === 'layer' && serverError.uid === uid &&
            String(serverError.key || '').startsWith(`${field.name}[`)) return;
        if (sortEntries()) scheduleRefresh();
      }, 0);
    });

    // In the widest gap, on the curve, and selected rather than focused (R2), so
    // a phone keyboard doesn't open.
    add.addEventListener('click', () => {
      const {value, errors} = read();
      if (Object.keys(errors).length || entries.length >= maxItems) return;
      const {points, index} = fft.addPoint(value, positionSpec.minimum ?? 0, positionSpec.maximum ?? 1, valueName);
      const item = entry(points[index]);
      entries.push(item);
      if (!sortEntries()) place();
      selectedId = item.id;
      changedByHand();
    });
    removeSelected.addEventListener('click', () => {
      if (selectedId !== null) removeEntry(selectedId);
    });
    restore.addEventListener('click', () => {
      if (!disabledNow && !locked) writePoints(uid, field.name, restoreTarget(rows.get(uid), field));
    });

    const help = h('p', {className: 'field-help'}, field.help || '');
    const element = h('div', {className: 'field field-points', 'data-name': field.name},
      h('div', {className: 'field-head'}, h('span', {className: 'field-label'}, field.label || field.name),
        foldTip(field.label || field.name, help), marker),
      table,
      // The weighting's shape buttons have the default.
      h('div', {className: 'point-actions'}, removeSelected, add, field.name === fftLayout.GRAPH_FIELDS.points ? null : restore),
      help,
      error);

    return {
      element,
      valueName,
      read,
      write,
      select,
      remove: removeEntry,
      selected: () => selectedId,
      positionRange: [positionSpec.minimum ?? 0, positionSpec.maximum ?? 1],
      // Each entry's typed values for the graph, and whether both parse in bounds.
      graphPoints() {
        return entries.map(item => {
          const {position, value} = parsed(item);
          return {id: item.id, position: position.value, [valueName]: value.value, valid: !position.error && !value.error};
        });
      },
      setPoint(id, values) {
        const item = entries.find(other => other.id === id);
        if (!item) return;
        if (values.position !== undefined) item.position.value = String(values.position);
        if (values[valueName] !== undefined) item.value.value = String(values[valueName]);
      },
      setRange(minHz, maxHz, nextScale = 'log') { // notes places points as log does
        range = Number.isFinite(minHz) && Number.isFinite(maxHz) && minHz > 0 && maxHz > minHz ? [minHz, maxHz] : null;
        scale = fftLayout.FREQUENCY_SCALES.includes(nextScale) ? nextScale : 'log';
      },
      // A scale switch (D-014): each typed position that parses in bounds keeps its
      // Hz; the others stay as typed.
      convert(minHz, maxHz, from, to) {
        const usable = entries.map(item => ({id: item.id, position: parsed(item).position}))
          .filter(point => !point.position.error)
          .map(point => ({id: point.id, position: point.position.value}));
        for (const point of fftLayout.convertPoints(usable, minHz, maxHz, from, to)) {
          const item = entries.find(other => other.id === point.id);
          if (item) item.position.value = String(point.position);
        }
      },
      // `errors` holds this field's keys: the list, and `name[i].position`.
      setState({changed, errors, disabled}) {
        disabledNow = disabled;
        marker.hidden = !changed;
        element.classList.toggle('changed', changed);
        error.textContent = errors[field.name] || '';
        error.hidden = !errors[field.name];
        const {value} = read();
        entries.forEach((item, index) => {
          const positionError = errors[`${field.name}[${index}].position`];
          const valueError = errors[`${field.name}[${index}].${valueName}`];
          const text = [positionError, valueError].filter(Boolean).join(' ');
          item.message.textContent = text;
          item.message.hidden = !text;
          item.position.setAttribute('aria-invalid', String(Boolean(positionError)));
          item.value.setAttribute('aria-invalid', String(Boolean(valueError)));
          item.element.classList.toggle('selected', item.id === selectedId);
          const position = value[index].position;
          item.hint.textContent = range && Number.isFinite(position) && position >= 0 && position <= 1
            ? fft.formatHz(fft.positionHz(range[0], range[1], position, scale))
            : '';
          for (const control of [item.position, item.value, item.remove]) control.disabled = disabled || locked;
          item.remove.disabled = item.remove.disabled || entries.length <= minItems;
        });
        add.disabled = disabled || locked || entries.length >= maxItems ||
          Object.keys(errors).some(key => key.startsWith(`${field.name}[`));
        removeSelected.disabled = disabled || locked || selectedId === null || entries.length <= minItems;
      },
      setLocked(next) {
        locked = next;
      },
      // After setState and setLocked in a refresh (D-035).
      setRestorable(enabled) {
        restore.disabled = !enabled || disabledNow || locked;
      },
      focus(key) {
        const match = /\[(\d+)\](?:\.(\w+))?$/.exec(key || '');
        const item = match ? entries[Number(match[1])] : entries[0];
        (match?.[2] === valueName ? item?.value : item?.position)?.focus();
      },
    };
  }

  function createRow(layer) {
    const uid = layer.uid;
    const descriptor = descriptorOf(layer.layer_type);
    const known = new Set((descriptor?.fields || []).map(field => field.name));
    const extraSettings = Object.fromEntries(Object.entries(layer.settings || {}).filter(([name]) => !known.has(name)));
    const bodyId = `fft-layer-${number}-${uid}`;

    const handle = h('button', {type: 'button', className: 'drag-handle', 'aria-label': 'Drag to reorder'}, '≡');
    const title = h('button', {type: 'button', className: 'layer-title', 'aria-expanded': 'false', 'aria-controls': bodyId});
    const unsent = h('span', {className: 'badge layer-unsent', hidden: true});
    const visibleInput = h('input', {type: 'checkbox', className: 'switch', 'aria-label': 'Show this layer'});
    visibleInput.checked = Boolean(layer.visible);
    const chevron = h('button', {type: 'button', className: 'icon-button layer-chevron', 'aria-expanded': 'false',
      'aria-controls': bodyId, 'aria-label': 'Open layer'}, '▸');
    const swatch = badgeTile([]);
    const summary = h('span', {className: 'layer-summary'});
    const up = h('button', {type: 'button', className: 'icon-button', 'aria-label': 'Move up'}, '▲');
    const down = h('button', {type: 'button', className: 'icon-button', 'aria-label': 'Move down'}, '▼');
    const remove = h('button', {type: 'button', className: 'icon-button danger-text', 'aria-label': 'Remove layer'}, '✕');
    const layerError = h('p', {className: 'field-error', role: 'alert', hidden: true});

    const nameField = createField(
      // No input maxLength: browsers count UTF-16 units; nameError counts characters.
      {name: 'layer_id', label: 'Name', type: 'string',
        description: `Unique among the layers, at most ${fft.NAME_MAX} characters.`},
      layer.layer_id,
      {onInput: () => {
        rememberLayerSections();
        edited();
      }},
    );
    const fields = new Map();
    const pointLists = new Map(); // points field name -> its list editor
    const partElements = new Map(); // the Range section's labelled parts
    const sections = [];
    const shapes = new Map(); // a weighting shape's id -> its button
    const shifts = new Map(); // 1 up and left, -1 down and right -> its button
    let calibrator = null;
    let roomNote = null; // which room the floor is from
    const body = h('div', {className: 'layer-body', id: bodyId, hidden: true},
      h('div', {className: 'fields'}, nameField.element), layerError);
    const sectionList = fft.layerSections(descriptor);
    const rememberedSections = fft.layerSectionState(sectionStates, layer.layer_id, sectionList);
    for (const section of sectionList) {
      const container = h('div', {className: 'fields'});
      const disclosure = h('details', {className: 'layer-section'},
        h('summary', {}, h('span', {className: 'summary-title'}, section.label)), container);
      // The bars Range section is drawn in labelled parts (Range, Noise floor,
      // Weighting); any other section is one list of fields.
      const parts = new Map();
      if (section.id === 'range' && section.fields.some(field => field.name === fftLayout.GRAPH_FIELDS.floor)) {
        for (const part of fft.BARS_RANGE_PARTS) {
          const fieldsBox = h('div', {className: 'fields'});
          const help = [h('p', {className: 'field-help'}, part.help)];
          if (part.id === 'weighting') {
            help.push(h('ul', {className: 'field-help help-list'}, ...fftLayout.WEIGHT_SHAPES.map(shape =>
              h('li', {}, h('strong', {}, `${shape.label}: `), shape.help)),
            h('li', {}, h('strong', {}, '▲ and ▼: '), 'move the curve up and to the left, so a lift starts at lower notes, or down and to the right. ' +
              'With auto level on, the height alone makes little difference.')));
          }
          const element = h('div', {className: 'layer-part', 'data-part': part.id},
            withTip(h('h4', {className: 'subsection-title'}, part.label), foldTip(part.label, ...help)),
            ...help,
            fieldsBox);
          parts.set(part.id, {element, fieldsBox});
          partElements.set(part.id, element);
          container.append(element);
        }
      }
      if (section.help) {
        const help = h('p', {className: 'field-help section-intro'}, section.help);
        const tip = foldTip(section.label, help);
        if (tip) disclosure.firstChild.after(tip); // on the section's own line, and only while it is open
        container.append(help);
      }
      const boxFor = field => (parts.size ? parts.get(fft.rangePartOf(field.name)).fieldsBox : container);
      disclosure.open = rememberedSections[section.id];
      disclosure.addEventListener('toggle', () => {
        if (rows.has(uid)) rememberLayerSections();
        if (loaded && section.id === 'range') updateMeter();
      });
      for (const field of section.fields) {
        if (field.type === 'points') {
          const points = createPointsEditor(field, uid);
          points.write(layer.settings?.[field.name]);
          boxFor(field).append(points.element);
          pointLists.set(field.name, points);
        } else {
          const shared = descriptor.fields.filter(other => other.count_field === field.name).map(other => other.name);
          const onInput = field.name === fftLayout.GRAPH_FIELDS.scale ? () => scaleEdited(uid)
            : field.name === fftLayout.GRAPH_FIELDS.floor ? () => floorByHand(uid)
            : shared.length ? () => factionsEdited(uid, field.name, shared) : edited;
          const control = createSetting(field, layer.settings?.[field.name], {
            onInput, choices: colorRules.plainChoices(info),
            metadata: () => labelled(fftThemes.themeMetadata(info, layer.layer_type)),
          });
          fields.set(field.name, control);
          boxFor(field).append(control.element);
        }
      }
      const from = section.fields.find(field => field.name === fftLayout.GRAPH_FIELDS.floorFrom);
      if (from) {
        roomNote = h('p', {className: 'field-help'});
        fields.get(from.name).element.append(roomNote);
      }
      // A calibration sets the floor's curve too, which only the bars have.
      if (section.fields.some(field => field.name === fftLayout.GRAPH_FIELDS.floorPoints)) {
        const button = h('button', {type: 'button', className: 'button secondary small',
          'aria-label': 'Calibrate this layer\'s noise floor'}, 'Calibrate layer');
        const note = h('p', {className: 'field-help', role: 'status'},
          'Keep the room quiet: it listens for 10 seconds.');
        button.addEventListener('click', () => calibrateNoiseFloor(uid));
        // Over the numbers: calibrate, then fine-tune below.
        const element = h('div', {className: 'noise-floor-calibration'},
          h('div', {className: 'calibration-buttons'}, button), note);
        fields.get(fftLayout.GRAPH_FIELDS.floor).element.before(element);
        calibrator = {element, button, note};
      }
      const weighting = section.fields.find(field => field.name === fftLayout.GRAPH_FIELDS.points);
      if (weighting) {
        for (const {id, label} of fftLayout.WEIGHT_SHAPES) {
          const button = h('button', {type: 'button', className: 'button secondary small', 'aria-pressed': 'false'}, label);
          button.addEventListener('click', () => writePoints(uid, weighting.name, shapeTarget(rows.get(uid), weighting, id)));
          shapes.set(id, button);
        }
        for (const [step, arrow, label] of [[1, '▲', 'Move the curve up and left'], [-1, '▼', 'Move the curve down and right']]) {
          const button = h('button', {type: 'button', className: 'button secondary small', 'aria-label': label}, arrow);
          button.addEventListener('click', () => shiftCurve(rows.get(uid), weighting.name, step));
          shifts.set(step, button);
        }
        boxFor(weighting).prepend(
          h('div', {className: 'weight-shapes', role: 'group', 'aria-label': 'Weighting shape'}, ...shapes.values()),
          h('div', {className: 'weight-shifts'}, h('span', {className: 'field-label'}, 'Move the curve'), ...shifts.values()));
      }
      sections.push({id: section.id, element: disclosure, fields: section.fields.map(field => field.name)});
      body.append(disclosure);
    }
    const graph = attachGraph(fields, pointLists, uid);
    const saved = scene.layerControls(uid);
    body.append(saved.element);

    const element = h('li', {className: 'layer-row', 'data-uid': uid},
      h('div', {className: 'layer-line'}, handle, title, unsent, visibleInput, chevron),
      h('div', {className: 'layer-line layer-line-secondary'}, swatch, summary, up, down, remove),
      body);

    const row = {
      uid, layer_type: layer.layer_type, analyzer_id: layer.analyzer_id, descriptor, extraSettings,
      element, handle, title, unsent, visibleInput, chevron, swatch, summary, up, down, remove, body, layerError,
      nameField, fields, pointLists, partElements, sections, graph, saved, calibrator, roomNote, roomFit: null, shapes, shifts, shifted: null, graphGood: null,
      memoryName: String(layer.layer_id ?? '').trim(),
      // The scale at the last refresh: what a scale switch converts from (D-014).
      scaleShown: layer.settings?.[fftLayout.GRAPH_FIELDS.scale],
    };
    title.addEventListener('click', () => setOpen(openUid === uid ? null : uid));
    chevron.addEventListener('click', () => setOpen(openUid === uid ? null : uid));
    visibleInput.addEventListener('change', edited);
    up.addEventListener('click', () => move(uid, 1, up));
    down.addEventListener('click', () => move(uid, -1, down));
    remove.addEventListener('click', () => removeLayer(uid));
    handle.addEventListener('pointerdown', event => startDrag(event, row));
    rows.set(uid, row);
    return row;
  }

  // The layer graph (D-058–D-060), when the descriptor has the fields the bars are
  // computed from. It sits among those fields: the strip above Min and Max Hz
  // (side by side), the detail graph below them, and the floor graph in Noise
  // floor, which the floor points list follows (fft-frequency-projection D-031).
  // Point callbacks name their list: 'weight' or 'floor'.
  function attachGraph(fields, pointLists, uid) {
    const names = fftLayout.GRAPH_FIELDS;
    const min = fields.get(names.min);
    const max = fields.get(names.max);
    const scale = fields.get(names.scale);
    const floor = fields.get(names.floor);
    const points = pointLists.get(names.points);
    const floorPoints = pointLists.get(names.floorPoints) || null;
    if (!min || !max || !floor || !points) return null;
    const listOf = kind => (kind === 'floor' ? floorPoints : points);
    const changed = () => {
      serverError = null;
      scheduleRefresh();
    };
    const graph = createLayerGraph({
      onRange(changes) {
        if (changes[names.min] !== undefined) min.write(changes[names.min]);
        if (changes[names.max] !== undefined) max.write(changes[names.max]);
        changed();
      },
      onFloor(value) {
        floor.write(value);
        keepFloor(uid);
        changed();
      },
      onPoint(kind, id, values) {
        listOf(kind)?.setPoint(id, values);
        if (kind === 'floor') keepFloor(uid);
        changed();
      },
      onSelect: (kind, id) => listOf(kind)?.select(id),
      onRemove: (kind, id) => listOf(kind)?.remove(id),
    });
    const pair = h('div', {className: 'field-pair'});
    min.element.before(graph.strip);
    graph.strip.after(pair);
    pair.append(min.element, max.element);
    // Min and Max Hz explain themselves; without help text the two boxes match.
    for (const field of [min, max]) {
      for (const part of field.element.querySelectorAll('.field-help, .tip-button')) part.remove();
    }
    if (scale) pair.after(scale.element);
    // The detail view draws each bar at its weight, so it heads the Weighting part.
    points.element.before(graph.detail);
    floor.input.after(graph.floor);
    return graph;
  }

  // What the graph draws: the typed values, or the last valid ones while a typed
  // value is invalid (R4), so its handles keep working.
  function graphModel(row, layer, locked, context) {
    const names = fftLayout.GRAPH_FIELDS;
    const specs = new Map(row.descriptor.fields.map(field => [field.name, field]));
    const inBounds = (name, value) => {
      const spec = specs.get(name);
      return Number.isFinite(value) && !(spec?.min > value) && !(spec?.max < value);
    };
    const settings = layer.settings;
    row.graphGood ||= {
      minFreq: specs.get(names.min)?.default,
      maxFreq: specs.get(names.max)?.default,
      frequencyScale: specs.get(names.scale)?.default ?? 'log',
      floor: specs.get(names.floor)?.default ?? fftLayout.FLOOR_AXIS[0],
      lists: new Map([...row.pointLists.keys()].map(name => [name, new Map()])), // name -> id -> point
    };
    const good = row.graphGood;
    // Each end follows its field while the other one is invalid, as long as the
    // pair stays increasing; an increasing pair of valid values replaces both.
    const [minFreq, maxFreq] = [settings[names.min], settings[names.max]];
    const minOk = inBounds(names.min, minFreq);
    const maxOk = inBounds(names.max, maxFreq);
    if (minOk && maxOk) {
      if (minFreq < maxFreq) [good.minFreq, good.maxFreq] = [minFreq, maxFreq];
    } else if (minOk && minFreq < good.maxFreq) {
      good.minFreq = minFreq;
    } else if (maxOk && maxFreq > good.minFreq) {
      good.maxFreq = maxFreq;
    }
    if (inBounds(names.floor, settings[names.floor])) good.floor = settings[names.floor];
    // Never null or unknown, so the layout always has a scale (M2 parked item).
    const axis = fftLayout.axisScale(settings[names.scale]);
    if (fftLayout.FREQUENCY_SCALES.includes(axis)) good.frequencyScale = axis;
    // Each list's typed points, or a point's last valid values while it is invalid.
    const shownPoints = name => {
      const list = row.pointLists.get(name);
      const cache = good.lists.get(name);
      if (!list || !cache) return [];
      const shown = [];
      for (const point of list.graphPoints()) {
        if (point.valid) cache.set(point.id, {position: point.position, [list.valueName]: point[list.valueName]});
        const value = cache.get(point.id);
        if (value) shown.push({id: point.id, ...value});
      }
      return shown;
    };
    const weightList = row.pointLists.get(names.points);
    const floorList = row.pointLists.get(names.floorPoints);
    return {
      minFreq: good.minFreq,
      maxFreq: good.maxFreq,
      frequencyScale: good.frequencyScale,
      floor: good.floor,
      points: shownPoints(names.points),
      floorPoints: shownPoints(names.floorPoints),
      averaged: (settings.average_window ?? 'off') !== 'off' && settings.average_strength > 0,
      selectedId: weightList.selected(),
      floorSelectedId: floorList?.selected() ?? null,
      maxHz: specs.get(names.max)?.max ?? Infinity,
      context,
      disabled: {
        range: busy || locked.has(names.min) || locked.has(names.max),
        floor: busy || locked.has(names.floor),
        points: busy || locked.has(names.points),
        floorPoints: busy || !floorList || locked.has(names.floorPoints),
      },
      positionRange: weightList.positionRange,
    };
  }

  // Drags and selection redraw once per frame, not once per pointer event.
  function scheduleRefresh() {
    if (refreshFrame) return;
    refreshFrame = requestAnimationFrame(() => {
      refreshFrame = 0;
      refresh();
    });
  }

  function placeRows() {
    list.append(...fft.displayRows(order).map(uid => rows.get(uid).element));
  }

  function buildRows(layers) {
    quick.clear();
    list.replaceChildren();
    for (const row of rows.values()) row.graph?.destroy();
    rows.clear();
    for (const layer of layers) createRow(layer);
    order = layers.map(layer => layer.uid);
    placeRows();
    rememberLayerSections();
  }

  function rememberLayerSections() {
    const memories = [];
    for (const row of rows.values()) {
      const name = String(row.nameField.input.value ?? '').trim();
      const others = [...rows.values()]
        .filter(other => other !== row)
        .map(other => String(other.nameField.input.value ?? '').trim());
      const validName = fft.nameError(name, others) === null;
      const memoryName = validName ? name : row.memoryName;
      if (!memoryName) continue;
      memories.push({
        name: memoryName,
        previousName: row.memoryName,
        state: Object.fromEntries(row.sections.map(section => [section.id, section.element.open])),
      });
      if (validName) row.memoryName = name;
    }
    sectionStates = fft.reconcileLayerSectionStates(sectionStates, memories);
    fft.writeLayerSectionStates(localStorage, sectionStates);
  }

  // One row open at a time (D-052); closing keeps its edits.
  function setOpen(uid) {
    openUid = uid;
    for (const row of rows.values()) {
      const open = row.uid === uid;
      row.body.hidden = !open;
      row.element.classList.toggle('open', open);
      row.title.setAttribute('aria-expanded', String(open));
      row.chevron.setAttribute('aria-expanded', String(open));
      row.chevron.setAttribute('aria-label', open ? 'Close layer' : 'Open layer');
      row.chevron.textContent = open ? '▾' : '▸';
    }
    if (loaded) updateMeter();
  }

  // ---- Level meter (fft-frequency-projection D-016, D-032) ------------------------
  //
  // One request at a time, METER_POLL_MS after the last answer, and only while the
  // open row's floor graph is shown, the run is live, and the page is visible.
  // `meterTarget` keeps its identity while nothing about the target changes, so a
  // late answer for an old target is dropped.

  let meterTarget = null; // {uid, graph, runId, layerId} being polled
  let meterGraph = null; // the graph showing marks or a note
  let meterTimer = 0;
  let meterInFlight = false;
  let calibration = null; // {uid, state, remaining, message}, of one layer; only one at a time

  // What the meter should show now: null (nothing), or the open row with its
  // D-032 state and, when live, what to poll.
  function meterWanted(draft) {
    if (calibration?.state === 'running' || noise.listening() || !openUid ||
        document.visibilityState !== 'visible' || !runLive()) return null;
    const row = rows.get(openUid);
    const floorField = row?.fields.get(fftLayout.GRAPH_FIELDS.floor);
    const rangeSection = row?.sections.find(section => section.id === 'range');
    // Notes have no floor graph to mark.
    const notes = row?.fields.get(fftLayout.GRAPH_FIELDS.scale)?.read().value === fftLayout.NOTES;
    if (!row?.graph || notes || !floorField || floorField.element.hidden ||
        !rangeSection || rangeSection.element.hidden || !rangeSection.element.open) return null;
    const layer = draft.layers.find(item => item.uid === openUid);
    const applied = baseline.layers.find(item => item.uid === openUid) || null;
    if (!layer) return null;
    return {
      uid: openUid,
      graph: row.graph,
      state: fftLayout.meterState(applied?.settings || null, layer.settings),
      runId: snapshot.run_id,
      layerId: applied?.layer_id,
    };
  }

  function stopMeter() {
    meterTarget = null;
    clearTimeout(meterTimer);
    meterTimer = 0;
  }

  function updateMeter(draft = readDraft()) {
    const want = meterWanted(draft);
    if (meterGraph && meterGraph !== want?.graph) meterGraph.setMeter(null, '');
    meterGraph = want?.graph || null;
    if (!want || want.state !== 'live') {
      stopMeter();
      want?.graph.setMeter(null, fftLayout.METER_NOTES[want.state]);
      return;
    }
    const same = meterTarget && meterTarget.uid === want.uid && meterTarget.graph === want.graph &&
      String(meterTarget.runId) === String(want.runId) && meterTarget.layerId === want.layerId;
    if (!same) {
      stopMeter();
      meterTarget = {uid: want.uid, graph: want.graph, runId: want.runId, layerId: want.layerId};
      want.graph.setMeter(null, fftLayout.METER_NOTES.live);
    }
    if (!meterTimer && !meterInFlight) meterTimer = setTimeout(pollMeter, 0);
  }

  async function pollMeter() {
    meterTimer = 0;
    const target = meterTarget;
    if (!target) return;
    meterInFlight = true;
    try {
      const reply = await api.runtimeLevels(target.runId, target.layerId);
      // The first reading after a pause arms the meter and has no frames yet.
      if (meterTarget === target && reply?.frames > 0) target.graph.setMeter(reply.bars, fftLayout.METER_NOTES.live);
    } catch (error) {
      if (meterTarget === target) {
        target.graph.setMeter(null, `Live levels are unavailable: ${error?.message || 'no answer'}.`);
      }
    } finally {
      meterInFlight = false;
    }
    if (meterTarget && !meterTimer) meterTimer = setTimeout(pollMeter, fftLayout.METER_POLL_MS);
  }

  // The running layer whose raw pre-floor levels a calibration may read. Range,
  // scale, and aggregation must still match the Pi; floor-only edits are safe
  // because the meter is upstream of them (auto-noise-floor D-001).
  function calibrationTarget(draft, uid) {
    if (!runLive()) return {error: 'Launch Evolvi Music before calibrating.'};
    if (fft.analyzerChanges(analyzer, baseline).length) {
      return {error: 'Send the analyzer changes before calibrating.'};
    }
    const row = rows.get(uid);
    const layer = draft.layers.find(item => item.uid === uid);
    const applied = baseline.layers.find(item => item.uid === uid);
    if (!row || !layer || !applied) return {error: 'Send this layer before calibrating.'};
    if (layer.settings[fftLayout.GRAPH_FIELDS.scale] === fftLayout.NOTES) {
      return {error: 'Calibration is for frequency bars; set the base floor by hand for notes.'};
    }
    const state = fftLayout.meterState(applied.settings, layer.settings);
    if (state !== 'live') return {error: 'Send the range changes before calibrating.'};
    return {runId: snapshot.run_id, layerId: applied.layer_id, row, layer};
  }

  // Unsent edits to the floor or its points, which a calibration would replace.
  function floorEdited(target) {
    const names = fftLayout.GRAPH_FIELDS;
    const applied = baseline.layers.find(item => item.uid === target.layer.uid)?.settings || {};
    const draft = target.layer.settings;
    return applied[names.floor] !== draft[names.floor] ||
      !fft.samePoints(applied[names.floorPoints], draft[names.floorPoints], 'offset_db');
  }

  function stopCalibration(message, state = 'cancelled') {
    if (calibration?.state !== 'running') return;
    calibration = {uid: calibration.uid, state, message};
  }

  // One layer, into the draft. The Noise floor box does all of them, on the Pi.
  async function calibrateNoiseFloor(uid) {
    if (calibration?.state === 'running' || noise.listening()) return;
    const target = calibrationTarget(readDraft(), uid);
    if (target.error) {
      calibration = {uid, state: 'error', message: target.error};
      refresh();
      return;
    }
    // Calibration replaces the whole floor curve (auto-noise-floor D-006).
    if (floorEdited(target) &&
        !window.confirm('Replace the unsent noise floor and floor points with a new calibration?')) return;
    const task = {uid, state: 'running', remaining: fftLayout.NOISE_CALIBRATION_SECONDS, message: ''};
    calibration = task;
    stopMeter();
    refresh();
    const windows = [];
    try {
      // A meter request already in flight owns the current short window. Let it
      // finish, then make one read that arms a clean calibration window.
      while (meterInFlight && calibration === task) await sleep(25);
      if (calibration !== task) return;
      await api.runtimeLevels(target.runId, target.layerId);
      const deadline = Date.now() + fftLayout.NOISE_CALIBRATION_SECONDS * 1000;
      while (calibration === task && Date.now() < deadline) {
        await sleep(Math.min(fftLayout.METER_POLL_MS, Math.max(0, deadline - Date.now())));
        if (calibration !== task) return;
        const reply = await api.runtimeLevels(target.runId, target.layerId);
        if (reply?.frames > 0 && Array.isArray(reply.bars)) windows.push(reply.bars);
        const remaining = Math.max(0, Math.ceil((deadline - Date.now()) / 1000));
        if (remaining !== task.remaining) {
          task.remaining = remaining;
          refresh();
        }
      }
      if (calibration !== task) return;
      const current = calibrationTarget(readDraft(), uid);
      if (current.error || String(current.runId) !== String(target.runId) || current.layerId !== target.layerId) {
        throw new Error(current.error || 'the running layer changed during calibration.');
      }
      const {settings} = current.layer;
      const context = binContextNow();
      const layout = fftLayout.projectionLayout(
        settings.min_freq, settings.max_freq, settings.weight_points,
        context.sampleRate, context.fftSize, context.numBars, settings.frequency_scale);
      const fit = layout ? fftLayout.calibratedFloorCurve(windows, layout.positions) : null;
      if (!fit) throw new Error(layout ? 'no audio level readings were received.' : 'the layer\'s bars could not be laid out.');
      writeFloor(uid, {[fftLayout.GRAPH_FIELDS.floor]: fit.base, [fftLayout.GRAPH_FIELDS.floorPoints]: fit.points});
      const notes = [
        `Calibrated an editable floor curve from ${fit.samples} samples. ` +
          `Added ${fftLayout.NOISE_CALIBRATION_MARGIN_DB} dB headroom. Review the curve, then Send to apply.`,
      ];
      if (fit.clamped) notes.push('Some floor points were set higher than measured to stay inside the offset limits.');
      if (fit.unstable) notes.push('Background changed significantly during calibration. Try again while the room is quiet.');
      calibration = {uid, state: fit.unstable ? 'warning' : 'complete', message: notes.join(' ')};
      edited();
    } catch (error) {
      if (calibration !== task) return;
      stopCalibration(`Calibration failed: ${error?.message || 'no answer'}`, 'error');
      refresh();
    }
  }

  // ---- Every floor from one reading of the room (ADR-0030) ------------------------

  function writeFloor(uid, floor) {
    const row = rows.get(uid);
    row.fields.get(fftLayout.GRAPH_FIELDS.floor)?.write(floor[fftLayout.GRAPH_FIELDS.floor]);
    const points = floor[fftLayout.GRAPH_FIELDS.floorPoints];
    if (points) row.pointLists.get(fftLayout.GRAPH_FIELDS.floorPoints)?.write(points);
  }

  // What the Pi runs, with other floors, and nothing of the draft. The rows stay as they are.
  async function sendFloors(floors) {
    const byId = new Map(baseline.layers.filter(layer => floors.has(layer.uid))
      .map(layer => [layer.layer_id, floors.get(layer.uid)]));
    const document = fft.structureDocument(liveStructure.output_backend, liveStructure.layers.map(layer =>
      ({...layer, settings: {...layer.settings, ...byId.get(layer.layer_id)}})), liveStructure.colors);
    let reply;
    try {
      reply = await api.runtimeAction(snapshot.run_id, snapshot.revision, 'structure.set', document);
    } catch (error) {
      throw error.status === 409 ? new Error(fft.STALE_MESSAGE) : error;
    }
    snapshot = {run_id: reply.run_id, revision: reply.revision};
    liveStructure = reply.structure;
    setInfo(reply.structure, true);
    baseline = {...baseline, layers: baseline.layers.map(layer =>
      ({...layer, settings: {...layer.settings, ...floors.get(layer.uid)}}))};
  }

  // Each layer with its floor from the room gets it again after every edit: as the one that runs
  // and hears the same, or made from the room (ADR-0031). So it follows the range, window, and source.
  function fitRoomFloors() {
    if (busy || !info) return;
    const draft = readDraft();
    const room = noise.room(analyzer.source);
    for (const layer of draft.layers) {
      const row = rows.get(layer.uid);
      if (Object.keys(draft.errors.get(layer.uid)).some(name => name !== 'layer_id')) continue;
      const key = JSON.stringify([roomRules.ownFloor(layer.settings), roomRules.hearing(layer.settings, analyzer), contextText(draft.context)]);
      if (row.roomFit?.key !== key || row.roomFit.room !== room || row.roomFit.layers !== baseline.layers) {
        row.roomFit = {key, room, layers: baseline.layers, floor: roomRules.roomFloor(layer, row.descriptor, {
          running: {layers: baseline.layers, analyzer: baseline.heardWith}, bands: room?.bands, context: draft.context, analyzer})};
      }
      const {floor} = row.roomFit;
      if (!floor || Object.keys(floor).every(name => sameJson(floor[name], layer.settings[name]))) continue;
      writeFloor(layer.uid, floor);
    }
  }

  // The Noise floor box: the running layers' floors from what each heard. The draft's layers
  // follow in the next redraw.
  async function applyRoom(readings) {
    const running = binContextOf(liveStructure.bin_layout, false);
    const floors = new Map();
    const missed = [];
    let own = 0;
    let unstable = false;
    for (const layer of baseline.layers) {
      const descriptor = descriptorOf(layer.layer_type);
      if (roomRules.ownFloor(layer.settings)) {
        own += 1;
        continue;
      }
      const fit = roomRules.measuredFloor(readings, layer, descriptor, running);
      if (fit) {
        floors.set(layer.uid, fit.floor);
        unstable ||= fit.unstable;
      } else if (roomRules.floorKind(descriptor, layer.settings)) missed.push(layer.layer_id);
    }
    const before = new Map(baseline.layers.filter(layer => floors.has(layer.uid))
      .map(layer => [layer.uid, roomRules.floorOf(layer.settings)]));
    const drawn = new Map(readDraft().layers.map(layer => [layer.uid, roomRules.floorOf(layer.settings)]));
    if (floors.size) await sendFloors(floors);
    return {
      changed: floors.size,
      own,
      missed,
      unstable,
      async undo() {
        if (before.size) await sendFloors(before);
        for (const {uid, settings} of readDraft().layers) {
          if (drawn.has(uid) && !roomRules.ownFloor(settings)) writeFloor(uid, drawn.get(uid));
        }
      },
    };
  }

  document.addEventListener('visibilitychange', () => {
    if (loaded) updateMeter();
    if (loaded && !document.hidden) loadSteered(); // back from the Color Driver
  });

  function move(uid, delta, button) {
    order = fft.moveLayer(order, order.indexOf(uid), delta);
    placeRows();
    edited();
    if (!button.disabled) button.focus();
  }

  function removeLayer(uid) {
    const name = String(rows.get(uid).nameField.read().value).trim() || 'this layer';
    if (!window.confirm(`Remove layer ${name}?`)) return;
    order = order.filter(other => other !== uid);
    rows.get(uid).element.remove();
    rows.get(uid).graph?.destroy();
    rows.delete(uid);
    delete stash[uid];
    scene.drop(uid);
    if (openUid === uid) openUid = null;
    rememberLayerSections();
    edited();
  }

  // A new layer on top of the list, opened (D-054, D-057). `replaced` holds the
  // values the backend lock set, for a later switch to restore (D-061). Returns its uid.
  function insertLayer(layer, replaced = {}) {
    const uid = nextUid();
    if (Object.keys(replaced).length) stash[uid] = replaced;
    createRow({...layer, uid});
    order.push(uid); // appended to the document: the top row (D-054)
    placeRows();
    rememberLayerSections();
    setOpen(uid);
    edited();
    rows.get(uid).element.scrollIntoView({block: 'nearest'});
    return uid;
  }

  // Another layer in a row's place: a saved one's values, with the row's handle.
  function replaceLayer(uid, layer, replaced = {}) {
    if (Object.keys(replaced).length) stash[uid] = replaced;
    else delete stash[uid];
    rows.get(uid).graph?.destroy();
    rows.get(uid).element.remove();
    createRow({...layer, uid});
    placeRows();
    setOpen(openUid);
    edited();
  }

  function addLayer() {
    const layerType = typeSelect.value;
    if (layerType.startsWith(SAVED_LAYER)) {
      scene.add(layerType.slice(SAVED_LAYER.length));
      typeSelect.value = fft.layerTypes(info)[0].layer_type;
      return;
    }
    const descriptor = descriptorOf(layerType);
    if (!descriptor || order.length >= fft.maxLayers(info)) return;
    const names = readDraft().layers.map(layer => layer.layer_id);
    const settingsOfType = fft.defaultSettings(descriptor);
    const {settings, replaced} = fft.lockLayer(settingsOfType, descriptor, backend);
    insertLayer({
      layer_id: fft.freeName(layerType, names),
      layer_type: layerType,
      analyzer_id: fft.analyzerIdsFor(info, layerType)[0] ??
        info?.available_analyzer_ids?.[0] ?? info?.analyzers?.[0]?.analyzer_id,
      visible: true,
      settings,
    }, replaced);
  }

  // Drag from the handle only (D-056), with pointer events for mouse and touch.
  // Only the neighbors move in the DOM, so the dragged row keeps pointer capture.
  function startDrag(event, row) {
    if (busy || (event.pointerType === 'mouse' && event.button !== 0)) return;
    event.preventDefault();
    if (openUid === row.uid) setOpen(null);
    const handle = row.handle;
    handle.setPointerCapture(event.pointerId);
    row.element.classList.add('dragging');
    const middle = node => {
      const box = node.getBoundingClientRect();
      return box.top + box.height / 2;
    };
    const onMove = moveEvent => {
      for (let guard = 0; guard < rows.size; guard += 1) {
        const next = row.element.nextElementSibling;
        const previous = row.element.previousElementSibling;
        if (next && moveEvent.clientY > middle(next)) row.element.before(next);
        else if (previous && moveEvent.clientY < middle(previous)) row.element.after(previous);
        else break;
      }
      if (moveEvent.clientY < 48) window.scrollBy(0, -12);
      else if (moveEvent.clientY > window.innerHeight - 110) window.scrollBy(0, 12);
    };
    const onEnd = () => {
      handle.removeEventListener('pointermove', onMove);
      handle.removeEventListener('pointerup', onEnd);
      handle.removeEventListener('pointercancel', onEnd);
      handle.removeEventListener('lostpointercapture', onEnd);
      row.element.classList.remove('dragging');
      const shown = [...list.children].map(child => child.dataset.uid);
      order = shown.reverse();
      edited();
    };
    handle.addEventListener('pointermove', onMove);
    handle.addEventListener('pointerup', onEnd);
    handle.addEventListener('pointercancel', onEnd);
    handle.addEventListener('lostpointercapture', onEnd);
  }

  // ---- Backend lock (D-061) --------------------------------------------------------

  function lockedLabels(descriptor, name) {
    const labels = new Map((descriptor?.fields || []).map(field => [field.name, field.label || field.name]));
    return [...fft.lockedNames(descriptor, name)].map(field => labels.get(field) || field);
  }

  function switchOutput(to) {
    const draft = readDraft();
    const hadStash = Object.keys(stash).length > 0;
    const result = fft.switchBackend(draft.layers, descriptorOf, stash, to);
    stash = result.stash;
    for (const change of result.changes) rows.get(change.uid)?.fields.get(change.name)?.write(change.to);
    backend = to;
    const fixed = [...new Set(draft.layers.flatMap(layer => lockedLabels(descriptorOf(layer.layer_type), to)))];
    if (fixed.length) {
      lockNote = `${to} fixes ${fixed.join(', ')} on every layer, so they are set and locked.` +
        (result.changes.length ? ' Switch back before sending to get your earlier values back.' : '');
    } else if (hadStash) {
      lockNote = 'Restored the values the previous output had fixed.';
    } else {
      lockNote = '';
    }
    edited();
  }

  // ---- Loading -----------------------------------------------------------------------

  function writeChoices() {
    writeTypes();
    const backends = fft.outputBackends(info);
    outputSelect.replaceChildren(...backends.map(name => h('option', {value: name}, name)));
    outputPanel.hidden = backends.length < 2;
  }

  // What + Add layer makes: a new one of a type, or one of the saved ones.
  let typesShown = '';
  function writeTypes() {
    const types = fft.layerTypes(info).map(item => item.layer_type);
    const folders = scene.saved();
    const key = JSON.stringify([types, folders.map(({folder, items}) => [folder, items.map(({id: saved, name}) => [saved, name])])]);
    if (key === typesShown) return;
    typesShown = key;
    const {value} = typeSelect;
    typeSelect.replaceChildren(...types.map(type => h('option', {value: type}, type)),
      ...folders.map(({folder, items}) => h('optgroup', {label: folder ? `Saved · ${folder}` : 'Saved layers'},
        ...items.map(({id: saved, name}) => h('option', {value: `${SAVED_LAYER}${saved}`}, name)))));
    if (value && [...typeSelect.options].some(option => option.value === value)) typeSelect.value = value;
  }

  // Replaces the draft with the baseline (a load, a reply, or Discard). The open
  // row stays open by its place in the list, since a reply's layers are new rows.
  function loadDraft() {
    const openIndex = order.indexOf(openUid);
    analyzer = fft.analyzerPart(baseline);
    backend = baseline.backend;
    stash = {};
    lockNote = '';
    serverError = null;
    writeChoices();
    setColors(baseline.colors);
    scene.discard();
    buildRows(baseline.layers.map(layer => ({...layer, settings: JSON.parse(JSON.stringify(layer.settings))})));
    setOpen(openIndex >= 0 && openIndex < order.length ? order[openIndex] : null);
    refresh();
  }

  // Puts the draft back to how it is now, for an Undo.
  function keepDraft() {
    const {layers, backend: wasBackend, colors} = readDraft();
    const wasStash = structuredClone(stash);
    const wasOpen = openUid;
    return () => {
      backend = wasBackend;
      stash = wasStash;
      lockNote = '';
      serverError = null;
      setColors(colors);
      buildRows(layers);
      setOpen(rows.has(wasOpen) ? wasOpen : null);
      refresh();
    };
  }

  // A scene's (D-063) output and layers replace the draft; the analyzer
  // settings stay as they are (fft-analysis-window D-004). The baseline stays what
  // runs (or the catalog), so what differs counts as unsent changes. Returns the layers' handles.
  function replaceDraft(result) {
    backend = result.backend;
    stash = {};
    lockNote = '';
    serverError = null;
    const taken = new Set();
    const layers = result.layers.map((layer, index) => {
      const ran = baseline.layers.find(one => one.layer_id === layer.layer_id && one.layer_type === layer.layer_type && !taken.has(one.uid));
      const uid = ran?.uid ?? nextUid();
      taken.add(uid);
      if (Object.keys(result.replaced?.[index] || {}).length) stash[uid] = result.replaced[index];
      return {...layer, uid};
    });
    setColors(result.colors);
    buildRows(layers);
    setOpen(null);
    songMayAsk = true;
    refresh();
    return layers.map(({uid}) => uid);
  }

  // The snapshot and the catalog go through the same reconcile as a preset
  // (D-064), so the page never assumes a stored shape matches its descriptor.
  // The Theme choices are the structure's built-ins, a running FFT's loaded
  // custom themes while that run lasts, and the saved custom themes
  // (fft-themes D-013, D-014).
  function setInfo(structure, live = infoLive) {
    rawInfo = structure;
    infoLive = live;
    info = fftThemes.themeInfo(structure, savedThemes, live);
  }

  // `live`: the structure is a running FFT's (a snapshot), not the catalog.
  function setBaselineFrom(structure, live) {
    noise.forget();
    setInfo(structure, live);
    const reconciled = presetRules.reconcile(
      {backend: structure.output_backend, layers: structure.layers, colors: structure.colors}, structure);
    const heardWith = fft.analyzerPart(baseline);
    baseline = {
      ...heardWith,
      heardWith, // stays when a relaunch changes the others, until its layers come
      backend: reconciled.backend,
      layers: reconciled.layers.map(layer => ({...layer, uid: nextUid(), settings: live ? layer.settings : {
        ...layer.settings,
        ...roomRules.roomFloor(layer, descriptorOf(layer.layer_type),
          {bands: noise.room(heardWith.source)?.bands, context: binContextNow(), analyzer: heardWith}),
      }})),
      colors: reconciled.colors ?? null,
    };
  }

  // `links`: what the scene that this page just sent is from, when `reply` answers it.
  function adopt(reply, {reloadDraft, links = null}) {
    snapshot = {run_id: reply.run_id, revision: reply.revision};
    liveStructure = reply.structure;
    setBaselineFrom(reply.structure, true);
    scene.adopt(links);
    if (reloadDraft) {
      loadDraft();
    } else {
      refresh();
    }
    loadSteered();
  }

  async function fetchSnapshot() {
    try {
      const reply = await api.runtime();
      if (reply && reply.structure && reply.connected !== false) return reply;
    } catch (_error) {
      // Not connected yet, or FFT stopped; the caller decides what that means.
    }
    return null;
  }

  // /status's runtime_control.connected turns true only after the supervisor has
  // served a first runtime request (it accepts the child's connection lazily), so
  // the page asks for the snapshot instead of waiting for that flag.
  const mayHaveSnapshot = status => status?.visualization_id === fft.id && status.state === 'running' &&
    status.runtime_control?.available !== false;

  // The snapshot of the run this page expects, once its control channel answers.
  async function maybeLoadSnapshot(status) {
    if (fetching || !expectedRun || snapshot) return;
    if (String(status?.run_id) !== expectedRun || !mayHaveSnapshot(status)) return;
    fetching = true;
    try {
      const reply = await fetchSnapshot();
      if (!reply || String(reply.run_id) !== expectedRun || snapshot) return;
      const draft = readDraft();
      if (lateLaunch?.runId === expectedRun &&
          JSON.stringify(fft.structureDocument(draft.backend, draft.layers, draft.colors)) === lateLaunch.document &&
          JSON.stringify(fft.analyzerValues(draft, specs)) === lateLaunch.analyzer) {
        // Nothing was edited since the launch, the analyzer settings included
        // (fft-analysis-window review finding 1): finish it as submit would have.
        const {text, tone} = finishLaunch(reply, lateLaunch.sent, 'launch', lateLaunch.links);
        onMessage(text, tone);
      } else if (lateLaunch?.runId === expectedRun && reply.structure?.launch_error) {
        // Edited since the launch: keep the edits, but still say the Pi refused it.
        const launchError = reply.structure.launch_error;
        adopt(reply, {reloadDraft: false});
        placeError(launchError.path, launchError.message, lateLaunch.sent);
        refresh();
        requestReveal();
        onMessage(`Launched with the default layer: ${launchError.message}`, 'error');
      } else {
        adopt(reply, {reloadDraft: fft.draftChanges(baseline, draft).total === 0});
        if (lateLaunch?.runId === expectedRun) {
          const fallback = fftThemes.fallbackNote(reply.structure?.theme_fallbacks, themeFallback(), themeLabel);
          if (fallback) onMessage(fallback, 'error');
        }
      }
      lateLaunch = null;
    } finally {
      fetching = false;
    }
  }

  // After a launch's snapshot arrives: reload the draft, or keep it and mark the
  // field when the Pi refused the structure and runs the default layer (D-062).
  function finishLaunch(reply, sent, kind, links) {
    const launchError = reply.structure?.launch_error;
    if (launchError) {
      adopt(reply, {reloadDraft: false});
      const placed = placeError(launchError.path, launchError.message, sent);
      refresh();
      requestReveal();
      return {text: `Launched with the default layer: ${launchError.message}`, tone: 'error', placed};
    }
    adopt(reply, {reloadDraft: true, links});
    const started = kind === 'update'
      ? `Sent. ${program.name} restarted with your changes.`
      : `${program.name} is running on the matrix.`;
    // D-013: the run swapped a missing custom theme for the default.
    const fallback = fftThemes.fallbackNote(reply.structure?.theme_fallbacks, themeFallback(), themeLabel);
    return fallback ? {text: `${started} ${fallback}`, tone: 'error'} : {text: started};
  }

  function themeFallback() {
    return fftThemes.themeDefault(info, fft.layerTypes(info)[0]?.layer_type) ?? 'ocean';
  }

  async function waitForSnapshot(runId) {
    const deadline = Date.now() + SNAPSHOT_WAIT_MS;
    while (Date.now() < deadline) {
      let status = null;
      try {
        status = await api.status();
      } catch (_error) {
        status = null;
      }
      if (status) {
        if (status.state === 'failed') return {failed: status.last_error || 'it stopped'};
        if (status.visualization_id !== fft.id || String(status.run_id) !== String(runId)) return {gone: true};
        if (mayHaveSnapshot(status)) {
          const reply = await fetchSnapshot();
          if (reply && String(reply.run_id) === String(runId)) return {reply};
        }
      }
      await sleep(SNAPSHOT_POLL_MS);
    }
    return {timeout: true};
  }

  // ---- Server errors (D-052, D-062) ----------------------------------------------

  function placeError(path, message, sent) {
    const where = fft.locateError(path);
    if (where.target === 'backend' || where.target === 'list') {
      serverError = {target: where.target, message};
      return true;
    }
    if (where.target === 'colors') {
      serverError = {target: 'colors', key: where.field, message};
      colorsRow.open = true;
      return true;
    }
    if (where.target !== 'layer') return false;
    const uid = sent[where.index]?.uid;
    if (!rows.has(uid)) return false;
    let key = where.field;
    if (key && where.point !== null && where.point !== undefined) {
      key = `${key}[${where.point}]${where.pointField ? `.${where.pointField}` : ''}`;
    }
    serverError = {target: 'layer', uid, key, message};
    setOpen(uid);
    openSectionForField(rows.get(uid), where.field);
    return true;
  }

  function openSectionForField(row, fieldName) {
    const section = row?.sections.find(item => item.fields.includes(fieldName));
    if (section) section.element.open = true;
  }

  // Inputs are disabled while a submit is in flight, so focus waits for setBusy(false).
  function requestReveal() {
    if (busy) revealPending = true;
    else revealServerError();
  }

  function revealServerError() {
    if (serverError?.target === 'colors') {
      colorsRow.scrollIntoView({block: 'center'});
      return;
    }
    if (serverError?.target !== 'layer') return;
    const row = rows.get(serverError.uid);
    const fieldName = String(serverError.key || '').replace(/\[.*$/, '');
    openSectionForField(row, fieldName);
    const control = fieldName === 'layer_id' ? row?.nameField : row?.fields.get(fieldName);
    if (control) {
      control.element.scrollIntoView({block: 'center'});
      if (control.focus) control.focus({preventScroll: true});
      else control.input.focus({preventScroll: true});
    } else if (row?.pointLists.has(fieldName)) {
      const list = row.pointLists.get(fieldName);
      list.element.scrollIntoView({block: 'center'});
      list.focus(serverError.key);
    } else {
      row?.element.scrollIntoView({block: 'center'});
    }
  }

  // ---- Drawing ----------------------------------------------------------------------

  function edited() {
    if (calibration?.state === 'running') {
      stopCalibration('Calibration cancelled because the draft changed.');
    }
    serverError = null;
    songMayAsk = true;
    dismissToast(); // an Undo would take this back too
    refresh();
  }

  // The range a scale switch converts points over: the one the graph draws (the
  // last valid), else the typed one when it is valid. Null when there is none.
  function conversionRange(row) {
    if (row.graphGood) return [row.graphGood.minFreq, row.graphGood.maxFreq];
    const names = fftLayout.GRAPH_FIELDS;
    const minHz = row.fields.get(names.min)?.read().value;
    const maxHz = row.fields.get(names.max)?.read().value;
    return Number.isFinite(minHz) && Number.isFinite(maxHz) && minHz > 0 && maxHz > minHz ? [minHz, maxHz] : null;
  }

  // Rewrites a row's weight and floor points from scale `from` to `to`, keeping
  // their Hz (D-014, D-028), and the graph's last valid copies of them.
  function convertRowPoints(row, was, now) {
    const [from, to] = [fftLayout.axisScale(was), fftLayout.axisScale(now)];
    const scales = fftLayout.FREQUENCY_SCALES;
    if (!row?.pointLists.size || from === to || !scales.includes(from) || !scales.includes(to)) return;
    const range = conversionRange(row);
    if (!range) return;
    for (const [name, list] of row.pointLists) {
      list.convert(range[0], range[1], from, to);
      const good = row.graphGood?.lists?.get(name);
      if (!good) continue;
      const cached = [...good].map(([id, point]) => ({id, ...point}));
      for (const {id, ...point} of fftLayout.convertPoints(cached, range[0], range[1], from, to)) {
        good.set(id, point);
      }
    }
  }

  // The points a curve's "Restore default" gives this row (D-008, D-018): the new
  // layer default in the row's scale, over the range a scale switch converts over.
  function restoreTarget(row, field) {
    const scale = fftLayout.axisScale(row.fields.get(fftLayout.GRAPH_FIELDS.scale)?.read().value ?? 'log');
    return fft.restoredPoints(field, scale, conversionRange(row));
  }

  // The points a weighting shape's button gives this row now, or null while the range isn't usable.
  function shapeTarget(row, field, id) {
    if (id === 'default') return restoreTarget(row, field);
    const names = fftLayout.GRAPH_FIELDS;
    return fftLayout.weightShape(id, fftLayout.axisScale(row.fields.get(names.scale)?.read().value ?? 'log'),
      conversionRange(row), row.fields.get('aggregation')?.read().value);
  }

  // The curve `step` further than it is. It always goes from where the arrows began, so the
  // way back is exact; any other edit begins again from there.
  function shiftTarget(row, points, step) {
    const last = row.shifted;
    const from = last && fft.samePoints(points, last.points) ? last : {base: points, steps: 0};
    const steps = from.steps + step;
    return {base: from.base, steps, points: steps ? fftLayout.shiftWeights(from.base, steps) : from.base};
  }

  function shiftCurve(row, name, step) {
    const {value, errors} = row.pointLists.get(name).read();
    if (Object.keys(errors).length) return;
    row.shifted = shiftTarget(row, value, step);
    writePoints(row.uid, name, row.shifted.points);
  }

  // A draft edit of that one curve only; Discard undoes it.
  function writePoints(uid, name, points) {
    const list = rows.get(uid)?.pointLists.get(name);
    if (!points || !list) return;
    list.write(points);
    if (name === fftLayout.GRAPH_FIELDS.floorPoints) keepFloor(uid);
    edited();
  }

  // A floor set by hand is the layer's own from then on (ADR-0031).
  const keepFloor = uid => rows.get(uid)?.fields.get(fftLayout.GRAPH_FIELDS.floorFrom)?.write('own');

  function floorByHand(uid) {
    keepFloor(uid);
    edited();
  }

  // The layer's Frequency scale dropdown changed.
  function scaleEdited(uid) {
    const row = rows.get(uid);
    const next = row?.fields.get(fftLayout.GRAPH_FIELDS.scale)?.read().value;
    if (row) convertRowPoints(row, row.scaleShown, next);
    edited();
  }

  // Another number of factions: notes and ranges that were shared out evenly still are.
  function factionsEdited(uid, countName, sharedNames) {
    const fields = rows.get(uid)?.fields;
    for (const name of sharedNames) fields?.get(name)?.followCount(fields.get(countName).read().value);
    edited();
  }

  // The colors a layer's factions have on this page, for its swatch and its notes.
  const factionColors = settings => Array.from({length: noteRules.MAX_FACTIONS}, (_, index) =>
    noteRules.factionColor(badgeOf(settings[noteRules.factionThemeField(index + 1)])));

  // The run whose snapshot this page holds is the one the last status shows running.
  function runLive() {
    return Boolean(snapshot) && lastStatus?.visualization_id === fft.id &&
      String(lastStatus.run_id) === String(snapshot.run_id) &&
      (lastStatus.state === 'running' || lastStatus.state === 'starting');
  }

  // Writes the current Theme choices into every row. An unsent layer (or a
  // value the backend lock set aside, D-061) whose theme is no longer a choice
  // switches to the default (D-017). Returns the page message for that, or ''.
  function applyThemeChoices() {
    const switched = [];
    quick.clear();
    for (const uid of order) {
      const row = rows.get(uid);
      const choices = fftThemes.themeChoices(info, row.layer_type);
      if (!choices) continue;
      const layerId = row.nameField.read().value;
      for (const name of fftThemes.THEME_FIELDS) {
        const control = row.fields.get(name);
        if (!control) continue;
        const before = control.input.value;
        const fallback = fftThemes.themeDefault(info, row.layer_type, name);
        control.setChoices(choices);
        if (!choices.includes(before)) {
          control.write(fallback);
          switched.push({layer_id: layerId, theme: before});
        }
        if (stash[uid] && hasOwn(stash[uid], name) && !choices.includes(stash[uid][name])) {
          switched.push({layer_id: layerId, theme: stash[uid][name]});
          stash[uid] = {...stash[uid], [name]: fallback};
        }
      }
      const list = row.fields.get(fftThemes.THEME_LIST_FIELD);
      if (list) {
        const before = list.read().value;
        const plain = colorRules.plainChoices(info); // a part can't be listed
        list.setChoices(plain);
        const kept = before.filter(name => plain.includes(name));
        if (kept.length < before.length) list.write(kept);
        switched.push(...before.filter(name => !plain.includes(name))
          .map(theme => ({layer_id: layerId, theme, path: fftThemes.THEME_LIST_FIELD})));
      }
    }
    if (sharedColors) {
      const plain = colorRules.plainChoices(info);
      const {theme, rotation_themes: listed} = sharedColors;
      const gone = listed.filter(name => !plain.includes(name));
      if (!plain.includes(theme)) switched.push({theme, path: 'structure.colors.theme'});
      switched.push(...gone.map(name => ({theme: name, path: `structure.colors.${fftThemes.THEME_LIST_FIELD}`})));
      setColors({...sharedColors, theme: plain.includes(theme) ? theme : themeFallback(),
        rotation_themes: listed.filter(name => plain.includes(name))});
    }
    if (loaded) refresh();
    return fftThemes.fallbackNote(switched.filter(item => item.theme), themeFallback(), themeLabel);
  }

  function analyzerStructure() {
    const live = runLive();
    return live && liveStructure
      ? {structure: liveStructure, assumed: []}
      : {structure: catalog?.structure, assumed: catalog?.assumed_until_launch || []};
  }

  function refreshAnalyzer() {
    const btStatus = bluetooth.status();
    const note = bluetoothRules.sourceNote({source: analyzer.source, bridgePresent: bluetooth.bridgePresent(), status: btStatus});
    for (const input of sourceInputs) {
      input.checked = input.value === analyzer.source;
      input.disabled = busy || (input.value === 'bluetooth' && note.bluetoothDisabled);
    }
    sourceNote.textContent = note.text;
    sourceNote.hidden = !note.text;
    sourceNote.className = note.tone === 'warning' ? 'field-warning' : 'field-help';
    const running = bluetoothRules.runningText(lastStatus, fft.id);
    runningLine.textContent = running;
    runningLine.hidden = !running;
    sourceMarker.hidden = analyzer.source === baseline.source;
    const {structure, assumed} = analyzerStructure();
    const facts = fft.analyzerFacts(structure, assumed);
    const live = runLive() && structure === liveStructure;
    // The rate the graph and the Nyquist check use (assumed after a source change).
    const context = binContextNow();
    const rateAssumed = context.assumed.has('sample_rate');
    const rate = context.sampleRate ? fft.formatHz(context.sampleRate) : 'unknown';
    const rateText = rateAssumed ? `${rate} (assumed until launch)` : rate;
    const bars = context.numBars
      ? `${context.numBars}${context.assumed.has('num_bars') ? ' (assumed until launch)' : ''}` : '—';
    // The window (fft-analysis-window D-007): labels and line at the page's rate.
    for (const field of optionFields) field.refresh(context.sampleRate);
    windowLineText.textContent = fft.windowLine(analyzer.window, context.sampleRate, {
      rateAssumed, method: analyzer.method ?? undefined, step: analyzer.step ?? undefined,
    });
    cyclesLineText.textContent = fft.cyclesLine(analyzer.cycles, context.sampleRate, {
      rateAssumed, step: analyzer.step ?? undefined,
    });
    const perFrequency = (live ? baseline : analyzer).method === fft.PER_FREQUENCY;
    // D-013: the running window while a run is live, else the draft's until launch.
    const windowFact = perFrequency
      ? `512–8192 samples, ${(live ? baseline : analyzer).cycles} cycles${live ? '' : ' (until launch)'}`
      : !specs.window ? fft.windowFact(facts.blockSize, facts.sampleRate)
      : live ? fft.windowFact(facts.blockSize, facts.sampleRate)
        : fft.windowFact(analyzer.window, context.sampleRate, {untilLaunch: true});
    restoreAnalyzer.disabled = busy || !fft.analyzerChanges(analyzer, defaults).length;
    factsTable.replaceChildren(
      h('dt', {}, 'Sample rate'), h('dd', {}, rateText),
      h('dt', {}, 'FFT size'), h('dd', {}, facts.fftSize ?? '—'),
      h('dt', {}, 'Analysis window'), h('dd', {}, windowFact),
      ...(specs.step ? [h('dt', {}, 'Analysis step'),
        h('dd', {}, live ? `${baseline.step} samples` : `${analyzer.step} samples (until launch)`)] : []),
      ...(specs.method ? [h('dt', {}, 'Analysis method'),
        h('dd', {}, live ? fft.methodLabel(baseline.method) : `${fft.methodLabel(analyzer.method)} (until launch)`)] : []),
      h('dt', {}, 'Bars'), h('dd', {}, bars));
    analyzerSummary.textContent = [
      fft.sourceLabel(analyzer.source),
      rateAssumed ? `${rate} assumed` : rate,
      facts.fftSize ? `FFT ${facts.fftSize}` : null,
      analyzer.method === fft.PER_FREQUENCY ? `${analyzer.cycles} cycles` :
      specs.window && Number.isFinite(analyzer.window) ? `${analyzer.window}-sample window` : null,
      specs.step && analyzer.step !== defaults.step ? `${analyzer.step}-sample step` : null,
      specs.method && analyzer.method !== defaults.method ? fft.methodLabel(analyzer.method).toLowerCase() : null,
      ...song.summaryParts(),
      ...bluetoothRules.summaryParts(btStatus),
    ].filter(Boolean).join(' · ');
  }

  function refresh() {
    fitRoomFloors();
    const draft = readDraft();
    contextKey = contextText(draft.context);
    const changes = fft.draftChanges(baseline, draft);
    const baseByUid = new Map(baseline.layers.map(layer => [layer.uid, layer]));
    const count = draft.layers.length;
    const limit = fft.maxLayers(info);

    song.noticeLayers(draft.layers.filter(layer => songRules.needsSong(layer, info, draft.colors)).map(layer => layer.uid),
      {edited: songMayAsk});
    songMayAsk = false;
    scene.compare(draft);
    writeTypes();
    refreshAnalyzer();
    noise.refresh();
    refreshPartBadges(draft);
    refreshColors(draft);
    refreshQuick(draft);

    outputSelect.value = backend ?? '';
    outputSelect.disabled = busy;
    outputMarker.hidden = backend === baseline.backend;
    const backendError = serverError?.target === 'backend' ? serverError.message : '';
    outputError.textContent = backendError;
    outputError.hidden = !backendError;
    outputNote.textContent = lockNote;
    outputNote.hidden = !lockNote;

    const listMessage = serverError?.target === 'list' ? serverError.message : '';
    listError.textContent = listMessage;
    listError.hidden = !listMessage;
    emptyNote.hidden = count > 0;
    layerCount.textContent = Number.isFinite(limit) ? `${count} of ${limit}` : `${count}`;
    addButton.disabled = busy || count >= limit || !typeSelect.value;
    typeSelect.disabled = busy;

    draft.layers.forEach((layer, index) => {
      const row = rows.get(layer.uid);
      const base = baseByUid.get(layer.uid) || null;
      const errors = {...draft.errors.get(layer.uid)};
      if (serverError?.target === 'layer' && serverError.uid === layer.uid) {
        if (serverError.key) errors[serverError.key] = serverError.message;
      }
      const rowMessage = serverError?.target === 'layer' && serverError.uid === layer.uid && !serverError.key
        ? serverError.message : '';
      const locked = fft.lockedNames(row.descriptor, backend);

      const name = String(layer.layer_id).trim();
      row.title.textContent = name || '(no name)';
      row.chevron.setAttribute('aria-label', `${openUid === layer.uid ? 'Close' : 'Open'} ${name || 'layer'}`);
      row.handle.setAttribute('aria-label', `Drag ${name || 'layer'} to reorder`);
      row.visibleInput.setAttribute('aria-label', `Show ${name || 'this layer'}`);
      row.up.setAttribute('aria-label', `Move ${name || 'layer'} up`);
      row.down.setAttribute('aria-label', `Move ${name || 'layer'} down`);
      row.remove.setAttribute('aria-label', `Remove ${name || 'layer'}`);
      const {theme} = layer.settings;
      const factions = Number.isInteger(layer.settings.factions) ? factionColors(layer.settings) : null;
      row.swatch.hidden = !theme && !factions;
      if (theme) row.swatch.style.background = fftThemes.gradientCss(badgeOf(theme));
      else if (factions) row.swatch.style.background = noteRules.factionsCss(factions.slice(0, Math.max(1, layer.settings.factions)));
      row.summary.replaceChildren(...fft.layerSummary(layer, themeLabel)
        .map(line => h('span', {className: 'layer-summary-line'}, line)), row.saved.line);
      const rowChanges = changes.rows[layer.uid];
      row.unsent.hidden = !rowChanges;
      row.unsent.textContent = rowChanges === 'new' ? 'new' : `${rowChanges}`;
      row.unsent.title = rowChanges === 'new' ? 'Not sent yet' : `${rowChanges} unsent changes`;
      row.element.classList.toggle('has-error', Object.keys(errors).length > 0 || Boolean(rowMessage));
      row.element.classList.toggle('hidden-layer', !layer.visible);
      row.visibleInput.disabled = busy;
      row.handle.disabled = busy;
      row.up.disabled = busy || index === count - 1;
      row.down.disabled = busy || index === 0;
      row.remove.disabled = busy;
      row.layerError.textContent = rowMessage;
      row.layerError.hidden = !rowMessage;

      row.nameField.setChanged(Boolean(base) && name !== base.layer_id);
      row.nameField.setError(errors.layer_id || null);
      row.nameField.setDisabled(busy);

      const byHand = !row.roomNote || roomRules.ownFloor(layer.settings);
      const shownByName = {};
      for (const field of row.descriptor?.fields || []) {
        const fieldErrors = Object.fromEntries(Object.entries(errors).filter(([key]) =>
          key === field.name || key.startsWith(`${field.name}[`)));
        // A field with an error shows even when its condition hides it.
        // The floor's points are for changing it by hand.
        const shown = Object.keys(fieldErrors).length > 0 || (fft.isShown(field, layer.settings, row.descriptor.fields) &&
          (field.name !== fftLayout.GRAPH_FIELDS.floorPoints || byHand));
        shownByName[field.name] = shown;
        const changed = Boolean(base) && !sameJson(base.settings?.[field.name], layer.settings[field.name]);
        if (field.type === 'points') {
          const list = row.pointLists.get(field.name);
          list.setRange(layer.settings.min_freq, layer.settings.max_freq, layer.settings.frequency_scale);
          list.setLocked(locked.has(field.name));
          list.setState({changed, errors: fieldErrors, disabled: busy});
          list.element.hidden = !shown;
          continue;
        }
        const control = row.fields.get(field.name);
        control.setChanged(changed);
        control.setError(fieldErrors[field.name] || null);
        control.setWarning(fieldErrors[field.name] ? null : draft.warnings.get(layer.uid)?.[field.name] || null);
        control.setHidden(!shown);
        if (field.count_field) control.setFactions(layer.settings[field.count_field], factions);
        if (locked.has(field.name)) {
          control.setDisabled(true);
          control.setHelp(`Fixed by ${backend}.`);
        } else {
          control.setDisabled(busy);
          control.setHelp(null);
        }
      }
      for (const section of row.sections) {
        section.element.hidden = !section.fields.some(fieldName => shownByName[fieldName]);
      }
      row.scaleShown = layer.settings[fftLayout.GRAPH_FIELDS.scale];
      // Notes have no curves along the range: no weighting, floor graph, or calibration.
      const asNotes = row.scaleShown === fftLayout.NOTES;
      if (row.partElements.has('weighting')) row.partElements.get('weighting').hidden = asNotes;
      if (row.graph) row.graph.floor.hidden = asNotes;
      if (row.calibrator) row.calibrator.element.hidden = asNotes || !byHand;
      if (row.roomNote) {
        const room = noise.room(analyzer.source);
        row.roomNote.hidden = byHand;
        row.roomNote.textContent = room ? `The room as measured ${roomRules.measuredAt(room.measured_at)}.`
          : 'No room is measured yet, so this floor stays as it is.';
      }
      if (row.graph) row.graph.render(graphModel(row, layer, locked, draft.context));
      // After the graph, so the range it converts over is this refresh's (D-035):
      // enabled unless the curve is already the default; a list with errors isn't.
      for (const [fieldName, list] of row.pointLists) {
        const field = row.descriptor.fields.find(item => item.name === fieldName);
        const target = restoreTarget(row, field);
        const hasErrors = Object.keys(errors).some(key => key === fieldName || key.startsWith(`${fieldName}[`));
        list.setRestorable(Boolean(target) &&
          (hasErrors || !fft.samePoints(layer.settings[fieldName], target, list.valueName)));
        if (fieldName !== fftLayout.GRAPH_FIELDS.points) continue;
        for (const [id, button] of row.shapes) {
          const shape = shapeTarget(row, field, id);
          button.disabled = busy || locked.has(fieldName) || !shape;
          button.setAttribute('aria-pressed', String(Boolean(shape) && !hasErrors && fft.samePoints(layer.settings[fieldName], shape)));
        }
        for (const [step, button] of row.shifts) {
          button.disabled = busy || locked.has(fieldName) || hasErrors ||
            layer.settings[fieldName].every(({weight}) => weight === 0 || weight === fftLayout.WEIGHT_AXIS[step > 0 ? 1 : 0]);
        }
      }
      if (row.calibrator) {
        // The current or last calibration, if it was this row's.
        const mine = calibration?.uid === layer.uid ? calibration : null;
        const running = mine?.state === 'running';
        const target = calibrationTarget(draft, layer.uid);
        row.calibrator.button.textContent = running ? `${mine.remaining} s left` : 'Calibrate layer';
        row.calibrator.button.disabled = busy || calibration?.state === 'running' || noise.listening() || Boolean(target.error);
        row.calibrator.note.textContent = (!running && mine?.message) || target.error ||
          'Keep the room quiet: it listens for 10 seconds.';
        row.calibrator.note.classList.toggle('field-error', mine?.state === 'error');
        row.calibrator.note.classList.toggle('field-warning', mine?.state === 'warning');
      }
      row.saved.refresh({busy, valid: Object.keys(errors).length === 0 && !rowMessage});
    });
    updateMeter(draft);
    scene.draw({busy, valid: [...draft.errors.values()].every(errors => !Object.keys(errors).length)});
    onChange();
  }

  // ---- What program.js calls -----------------------------------------------------------

  return {
    element,

    async load(status) {
      lastStatus = status;
      const library = scene.read(); // never throws
      song.load();
      const room = noise.load();
      bluetooth.load(); // once on page open (D-065); redraws the analyzer row when it answers
      [catalog] = await Promise.all([api.fftCatalog(), room]); // the default layer's floor is from the room
      setInfo(catalog.structure, false);
      const running = status?.visualization_id === fft.id && (status.state === 'running' || status.state === 'starting');
      const launched = running ? status.parameters || {} : {};
      baseline = {
        ...fft.analyzerLaunched(launched, specs, defaults),
        backend: null,
        layers: [],
      };
      setBaselineFrom(catalog.structure, false);
      await library;
      if (running) {
        expectedRun = String(status.run_id);
        if (mayHaveSnapshot(status)) {
          const reply = await fetchSnapshot();
          if (reply && String(reply.run_id) === expectedRun) {
            snapshot = {run_id: reply.run_id, revision: reply.revision};
            liveStructure = reply.structure;
            setBaselineFrom(reply.structure, true);
          }
        }
      }
      scene.adopt();
      loadDraft();
      loaded = true;
      loadSteered();
      scene.follow();
      onChange();
    },

    // Each /status poll. Loads the snapshot of the run this page expects once it
    // connects; other runs' layers are never followed (D-062).
    noticeStatus(status) {
      lastStatus = status;
      // Once the run whose structure the page draws from stops, its loaded
      // custom themes are no longer choices (review finding 1). Not while a
      // submit is in flight: its reply sets the structure.
      if (loaded && !busy && infoLive && !runLive()) {
        setInfo(rawInfo, false);
        const note = applyThemeChoices();
        if (note) onMessage(note, 'error');
      }
      // A run starting or stopping changes what the graph assumes (D-069).
      if (loaded && contextText(binContextNow()) !== contextKey) refresh();
      else {
        refreshAnalyzer();
        noise.refresh();
      }
      maybeLoadSnapshot(status);
      // A run that stopped or changed ends the meter (D-016).
      if (loaded) updateMeter();
    },

    // The stored matrix settings (program.js reads them each poll): the bar
    // count before launch is their width (plan criterion 2).
    noticeMatrix(values) {
      const next = values ?? null;
      if (sameJson(next, matrixValues)) return;
      matrixValues = next;
      if (loaded) refresh();
    },

    unsentCount() {
      return fft.draftChanges(baseline, readDraft()).total;
    },

    valid() {
      return loaded && [...readDraft().errors.values()].every(errors => Object.keys(errors).length === 0);
    },

    values() {
      return fft.analyzerValues(analyzer, specs);
    },

    relaunchReasons(status, matrixChanged) {
      if (status?.visualization_id !== fft.id || status.state !== 'running') return [];
      const {layers, colors} = readDraft();
      const themesChanged = filesChangedSinceLaunch(status, fft.id, {[fftThemes.FILE_NAME]: themesRevision});
      const themes = fftThemes.themesNeedRelaunch(themesChanged, layers,
        layers.some(layer => colorRules.takesPart(layer, info)) ? colors : null);
      return fft.relaunchReasons({status, draft: analyzer, specs, matrixChanged, themes});
    },

    // program.js passes each new snapshot of a program file. The saved themes
    // join the Theme choices; an unsent layer whose theme is gone switches to
    // the default (D-017). Returns the page message for that, or ''.
    noticeFile(name, fileSnapshot) {
      if (name !== fftThemes.FILE_NAME) return '';
      savedThemes = fftThemes.savedThemeMetadata(fileSnapshot);
      for (const theme of savedThemes) themeLabels.set(theme.name, theme.display_name);
      themesRevision = fileSnapshot.revision;
      if (!rawInfo) return '';
      setInfo(rawInfo);
      return applyThemeChoices();
    },

    setBusy(next) {
      if (busy === next) return;
      if (next && calibration?.state === 'running') {
        stopCalibration('Calibration cancelled.');
      }
      busy = next;
      noise.setBusy(next);
      refresh();
      if (!busy && revealPending) {
        revealPending = false;
        revealServerError();
      }
    },

    discard() {
      if (calibration?.state === 'running') {
        stopCalibration('Calibration cancelled.');
      }
      dismissToast();
      loadDraft();
    },

    // Returns {text, tone, placed} for the page message; `placed` means the error
    // is also shown on its field. Throws only when /run itself fails, which
    // program.js reports as a failed launch.
    async submit(kind, status, {relaunch = false} = {}) {
      dismissToast();
      if (relaunch) await takeSteeredColors(readDraft());
      const draft = readDraft();
      const sent = draft.layers;
      const links = scene.ofDraft();
      const document = fft.structureDocument(draft.backend, draft.layers, draft.colors);
      serverError = null;
      if (kind === 'update' && !relaunch) {
        if (!snapshot || String(snapshot.run_id) !== String(status?.run_id)) {
          refresh();
          return {text: fft.STALE_MESSAGE, tone: 'error'};
        }
        let reply;
        try {
          reply = await api.runtimeAction(snapshot.run_id, snapshot.revision, 'structure.set', document);
        } catch (error) {
          if (error.status === 409) return {text: fft.STALE_MESSAGE, tone: 'error'};
          const placed = placeError(error.body?.path, error.message, sent);
          refresh();
          requestReveal();
          return {text: `Nothing was sent: ${error.message}`, tone: 'error', placed};
        }
        adopt(reply, {reloadDraft: true, links});
        return {text: 'Sent. The panel shows your layers.'};
      }

      // Launch, or relaunch for an analyzer or matrix change: layers ride along (D-016).
      const launchValues = fft.analyzerValues(draft, specs);
      const result = await api.run(program.id, launchValues, document);
      baseline = {
        ...baseline,
        ...fft.analyzerLaunched(result.parameters, specs, draft),
      };
      expectedRun = String(result.run_id);
      snapshot = null;
      liveStructure = null;
      lateLaunch = null;
      const waited = await waitForSnapshot(result.run_id);
      if (waited.failed) {
        refresh();
        return {text: `${program.name} stopped: ${waited.failed}`, tone: 'error'};
      }
      if (waited.gone) {
        refresh();
        return {text: `${program.name} was stopped or replaced before its layer control connected.`, tone: 'error'};
      }
      if (!waited.reply) {
        // The next status poll that sees it connected finishes the launch.
        lateLaunch = {runId: expectedRun, document: JSON.stringify(document), analyzer: JSON.stringify(launchValues), sent, links};
        refresh();
        return {
          text: `${program.name} is starting, but its layer control hasn't connected yet. The layers load when it does.`,
          tone: 'error',
        };
      }
      return finishLaunch(waited.reply, sent, kind, links);
    },
  };
}
