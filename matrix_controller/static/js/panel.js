// Evolvi Music as it runs, for a page that puts saved items on the panel (docs/plans/library-refactor/
// design.md). What is shown goes there at once, and each of the three ways to show something gives
// back a function that undoes it. fft_editor.js and color_driver.js have drafts and wheels of their own.

import {api} from './api.js';
import {createLibraryClient} from './library_client.js';
import {withPicked} from './programs/fft_colors.js';
import * as fft from './programs/fft.js';
import {binContext} from './programs/fft_layout.js';
import {alike} from './programs/fft_moods.js';
import {copyName, reconcileNote} from './programs/fft_reconcile.js';
import {roomFloor} from './programs/fft_room.js';
import {QUESTION, needsSong} from './programs/fft_song.js';
import * as themes from './programs/fft_themes.js';
import * as rules from './programs/library.js';
import * as scenes from './programs/scenes.js';
import * as maker from './programs/theme_maker.js';
import {announceThemes} from './theme_changes.js';
import {ask, h, poll} from './ui.js';

const FFT = fft.id;
const START_MS = 20000;
const CHANGED_ELSEWHERE = 'Evolvi Music was changed elsewhere meanwhile. This page has it now; try again.';
const wait = milliseconds => new Promise(done => { setTimeout(done, milliseconds); });

// `changed()` runs after anything that the page draws did.
export function createPanel(changed) {
  const client = createLibraryClient(changed);
  let catalog = null;
  let saved = null; // the custom themes, null until they are read
  let labels = new Map();
  let parameters = null; // the launch settings that Evolvi Music has
  let status = null;
  let snapshot = null; // null while it doesn't run
  let report = null; // of its colors
  let info = null;
  let busy = false;
  let trouble = '';

  const structure = () => snapshot?.structure ?? catalog?.structure ?? null;
  const label = theme => labels.get(theme) ?? theme;
  function inform() {
    info = structure() && themes.themeInfo(structure(), saved, Boolean(snapshot));
    labels = new Map(info ? themes.themeMetadata(info, fft.layerTypes(info)[0]?.layer_type)?.map(theme => [theme.name, themes.displayName(theme)]) : []);
  }

  // ---- What runs ---------------------------------------------------------------------------

  async function read() {
    status = await api.status();
    if (status.visualization_id !== FFT || status.state !== 'running') {
      [snapshot, report] = [null, null];
      return;
    }
    const colors = await api.runtimeColors().catch(() => null);
    if (!snapshot || String(snapshot.run_id) !== String(status.run_id) || colors?.revision !== snapshot.revision) {
      const next = await api.runtime().catch(() => null);
      snapshot = next?.structure ? next : null; // it isn't connected yet
    }
    report = snapshot && String(colors?.run_id) === String(snapshot.run_id) ? colors : null;
  }

  async function look() {
    if (busy) return;
    const before = JSON.stringify([snapshot?.run_id, snapshot?.revision, report?.picked, trouble]);
    try {
      await read();
      trouble = '';
    } catch (error) {
      if (error.status) trouble = error.message;
    }
    if (busy || before === JSON.stringify([snapshot?.run_id, snapshot?.revision, report?.picked, trouble])) return;
    inform();
    changed();
  }

  // Its colors as they were last picked, without where the music took them from there.
  const colorsNow = () => withPicked(snapshot.structure.colors, snapshot.structure.colors, report);
  const links = () => client.links(snapshot?.run_id);

  let made = null; // the scene on the panel, worked out once for each state
  let madeFrom = [];
  function now() {
    if (!snapshot || !client.library) return null;
    const from = [snapshot, JSON.stringify(report?.picked), client.library, info, JSON.stringify(links())];
    if (from.every((one, index) => one === madeFrom[index])) return made;
    madeFrom = from;
    const {output_backend: backend, layers} = snapshot.structure;
    const same = scenes.comparer(client.library, info, backend);
    const {mood, layers: ids, scene} = links();
    const content = scenes.sceneOf(client.library, info, {backend, layers, colors: colorsNow()}, {mood, layer: ({layer_id: name}) => ids[name]}, same);
    const item = scene && rules.find(client.library, 'scenes', scene);
    made = {
      item,
      content,
      // Whether leaving it loses something.
      kept: item ? rules.sameScene(client.library, item, content, same)
        : rules.sameScene(client.library, scenes.defaultScene(client.library, catalog.structure, info), content, same),
    };
    return made;
  }

  // ---- Putting something on the panel ------------------------------------------------------------

  async function withRoom(layers) {
    const [rooms, matrix] = await Promise.all([api.roomNoise().catch(() => null), api.matrixSettings().catch(() => null)]);
    const {specs, defaults} = parameters;
    const analyzer = snapshot ? fft.analyzerLaunched(status.parameters, specs, defaults) : defaults;
    const context = binContext({snapshotLayout: snapshot?.structure.bin_layout, catalogLayout: catalog.structure.bin_layout,
      assumedUntilLaunch: catalog.assumed_until_launch, matrixValues: matrix?.values ?? null});
    return layers.map(layer => ({...layer, settings: {...layer.settings, ...roomFloor(layer, fft.descriptorFor(info, layer.layer_type),
      {running: snapshot && {layers: snapshot.structure.layers, analyzer}, bands: rooms?.rooms?.[analyzer.source]?.bands, context, analyzer})}}));
  }

  // A run only has the custom themes of its launch.
  function needsLaunch(document) {
    if (!snapshot) return true;
    const known = new Set(themes.themeChoices(snapshot.structure, fft.layerTypes(snapshot.structure)[0]?.layer_type));
    return [...document.layers.map(({settings}) => settings), document.colors].some(settings =>
      themes.namedThemes(settings).some(theme => themes.isCustomName(theme) && !known.has(theme)));
  }

  async function launch(document) {
    const {specs, defaults} = parameters;
    const {run_id: run} = await api.run(FFT, snapshot ? status.parameters : fft.analyzerValues(defaults, specs), document);
    for (const end = Date.now() + START_MS; Date.now() < end; await wait(300)) {
      const next = await api.status().catch(() => null);
      if (next?.state === 'failed') throw new Error(`Evolvi Music stopped: ${next.last_error || 'it gave no reason'}`);
      if (next && String(next.run_id) !== String(run)) throw new Error('Evolvi Music was stopped or replaced meanwhile.');
      const reply = await api.runtime().catch(() => null);
      if (String(reply?.run_id) !== String(run)) continue;
      [status, snapshot] = [next ?? status, reply];
      if (reply.structure.launch_error) throw new Error(`Evolvi Music shows its default layer: ${reply.structure.launch_error.message}`);
      return;
    }
    throw new Error("Evolvi Music is starting, but it hasn't answered yet.");
  }

  // `document` in place of what runs, from these saved items.
  async function show(document, from) {
    if (needsLaunch(document)) await launch(document);
    else {
      try {
        snapshot = await api.runtimeAction(snapshot.run_id, snapshot.revision, 'structure.set', document);
      } catch (error) {
        if (error.status === 409) throw new Error(CHANGED_ELSEWHERE, {cause: error});
        throw error;
      }
    }
    report = await api.runtimeColors().catch(() => null);
    // The colors may still be where they were steered before, or held there.
    const {colors} = snapshot.structure;
    if (colors?.source === 'map' && report) {
      const look_ = Object.fromEntries(Object.keys(report.look).map(key => [key, colors[key]]));
      if (report.frozen) report = await api.steerColors(snapshot.run_id, {do: 'freeze', on: false});
      if (!alike(report.look, look_)) report = await api.steerColors(snapshot.run_id, {do: 'go', look: look_, seconds: 0, way: 'cut'});
    }
    await client.saveLinks(snapshot.run_id, from);
    return themes.fallbackNote(snapshot.structure.theme_fallbacks, undefined, label);
  }

  const wantsSong = ({layers, colors}) => layers.some(layer => needsSong(layer, info, colors));
  async function askForSong(wanted) {
    if (wanted || !wantsSong(snapshot.structure)) return;
    const {enabled} = await api.songRecognition().catch(() => ({enabled: true}));
    if (!enabled && await ask({title: 'Turn on song recognition?', body: [h('p', {}, QUESTION)], yes: 'Turn on'})) await api.setSongRecognition(true);
  }

  // `make()` is {document, links, said, name}. The reply is what there is to say, and an undo when
  // something ran before.
  async function put(make) {
    if (busy) return null;
    busy = true;
    changed();
    try {
      await read();
      inform();
      const ran = snapshot && {document: fft.structureDocument(snapshot.structure.output_backend, snapshot.structure.layers, colorsNow()),
        links: links(), song: wantsSong(snapshot.structure)};
      const {document, links: from, said, name} = await make();
      const note = await show(document, from);
      await askForSong(ran?.song);
      return {name, said: [said, note].filter(Boolean).join(' '), undo: ran && (() => back(ran))};
    } finally {
      await settle();
    }
  }
  async function back({document, links: from}) {
    busy = true;
    changed();
    try {
      await read();
      if (!snapshot) throw new Error("Evolvi Music isn't running.");
      await show(document, from);
    } finally {
      await settle();
    }
  }
  async function settle() {
    await read().catch(() => {});
    inform();
    busy = false;
    changed();
  }

  // ---- The custom themes ---------------------------------------------------------------------

  // `make(document)` is {document, theme}: the next file, and the theme to check in it, if any.
  async function writeThemes(make) {
    for (let again = false; ; again = true) {
      const file = await api.programFile(FFT, themes.FILE_NAME);
      if (file.error) throw new Error(`The saved themes can't be used: ${file.error}`);
      const {document, theme} = make(file.document);
      const problem = theme ? maker.problemOf(document, theme) : '';
      if (problem) throw new Error(problem);
      try {
        tookThemes(await api.saveProgramFile(FFT, themes.FILE_NAME, file.revision, document));
        announceThemes();
        return;
      } catch (error) {
        if (error.status !== 409 || again) throw error; // another page saved meanwhile: once more
      }
    }
  }
  function tookThemes(file) {
    saved = themes.savedThemeMetadata(file);
    inform();
    changed();
  }
  // Changes some of its fields, or with null deletes it. The reply undoes that.
  async function changeTheme(id, change) {
    let old;
    let at;
    await writeThemes(document => {
      old = maker.savedTheme(document, id);
      if (!old) throw new Error('That theme was deleted meanwhile.');
      at = document.themes.indexOf(old);
      if (!change) return {document: maker.withoutTheme(document, id)};
      const theme = {...old, ...change};
      return {document: maker.withTheme(document, theme), theme};
    });
    const fields = change && Object.fromEntries(Object.keys(change).map(name => [name, old[name] ?? (name === 'display_name' ? id : themes.CUSTOM)]));
    return () => (change ? changeTheme(id, fields) : writeThemes(document => ({document: maker.withTheme(document, old, at), theme: old})));
  }
  async function copyOfTheme(id) {
    let theme;
    await writeThemes(document => {
      const source = maker.savedTheme(document, id);
      if (!source) throw new Error('That theme was deleted meanwhile.');
      theme = themes.copyTheme(source, document.themes);
      return {document: maker.withTheme(document, theme), theme};
    });
    return {id: theme.name, name: theme.display_name, undo: () => changeTheme(theme.name, null)};
  }

  const named = (layers, ids) => Object.fromEntries(layers.flatMap((layer, index) => (ids[index] ? [[layer.layer_id, ids[index]]] : [])));
  const running = () => {
    if (!snapshot) throw new Error("Evolvi Music isn't running. Load a scene first.");
    return snapshot.structure;
  };

  return {
    client,
    get info() { return info; },
    get running() { return Boolean(snapshot); },
    get busy() { return busy; },
    get trouble() { return trouble || client.trouble; },
    label,
    // {item: the saved scene or null, content, kept}, or null while nothing runs.
    now,
    links,
    // The one that is built in, as an item of the library.
    defaultScene: () => ({id: null, name: 'Default', folder: '', description: 'What Evolvi Music shows when nothing else is chosen.',
      ...scenes.defaultScene(client.library, catalog.structure, info)}),
    full: () => Boolean(snapshot) && snapshot.structure.layers.length >= fft.maxLayers(info),

    async start() {
      const [list] = await Promise.all([api.visualizations(), api.fftCatalog().then(reply => { catalog = reply; }),
        api.programFile(FFT, themes.FILE_NAME).then(tookThemes).catch(() => {}), client.read(), read()]);
      const specs = fft.analyzerSpecs(list.visualizations.find(({id}) => id === FFT).parameters);
      parameters = {specs, defaults: fft.analyzerDefaults(list.visualizations.find(({id}) => id === FFT).parameters.find(({name}) => name === 'audio_source'), specs)};
      inform();
      changed();
      client.follow();
      poll(2000, look);
    },
    async themesChanged() {
      tookThemes(await api.programFile(FFT, themes.FILE_NAME));
    },
    changeTheme,
    copyOfTheme,
    // Whether what runs names it.
    hasTheme: id => Boolean(snapshot) && [...snapshot.structure.layers.map(({settings}) => settings), snapshot.structure.colors]
      .some(settings => themes.namedThemes(settings).includes(id)),

    load: scene => put(async () => {
      const draft = scenes.sceneDraft(client.library, scene, info);
      return {
        document: fft.structureDocument(draft.backend, await withRoom(draft.layers), scene.mood || !snapshot ? draft.colors : colorsNow()),
        links: {scene: scene.id, mood: scene.mood?.from ?? null, layers: named(draft.layers, draft.from)},
        said: reconcileNote(scene.name, draft.changes, {backend: draft.backend, themeLabel: label}),
      };
    }),
    add: item => put(async () => {
      const {output_backend: backend, layers} = running();
      const {layer, replaced: _replaced, ...changes} = scenes.layerDraft(item, info, backend,
        {layer_id: copyName([...item.name].slice(0, fft.NAME_MAX).join(''), layers.map(one => one.layer_id))});
      if (!layer) throw new Error(`${item.name} is a layer of a type that isn't there any more.`);
      const from = links();
      return {
        document: fft.structureDocument(backend, [...layers, ...await withRoom([layer])], colorsNow()),
        links: {...from, layers: {...from.layers, [layer.layer_id]: item.id}},
        name: layer.layer_id,
        said: reconcileNote(item.name, {...changes, droppedTypes: [], backend: null}, {backend, themeLabel: label}),
      };
    }),
    use: mood => put(async () => {
      const {output_backend: backend, layers} = running();
      const {colors, unavailable} = scenes.moodColors(client.library, mood, info);
      return {
        document: fft.structureDocument(backend, layers, colors),
        links: {...links(), mood: mood.id},
        said: unavailable.map(({label: field, from}) => `${field}: ${label(String(from))} isn't there now.`).join(' '),
      };
    }),
  };
}
