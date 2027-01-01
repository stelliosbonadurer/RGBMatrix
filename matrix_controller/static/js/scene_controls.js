// The scene box at the top of the Layers page, and what a layer is from: the states and the three
// buttons (docs/plans/library-refactor/design.md). fft_editor.js has the draft; this keeps which
// saved items it is from. What another phone saves or sends shows here within seconds.

import {createLibraryClient} from './library_client.js';
import * as fft from './programs/fft.js';
import {copyName, reconcileNote} from './programs/fft_presets.js';
import * as rules from './programs/library.js';
import * as scenes from './programs/scenes.js';
import {createSavedItem} from './saved_item.js';
import {h, plural} from './ui.js';

const LIBRARY_PAGE = '/fft-library';
let counter = 0;

// `host` is the editor:
//   info(), catalog(), busy()   as it draws them
//   draft()                     {backend, layers, colors, errors} on the page
//   running()                   {runId, layers}: the sent layers, with the page's handles; runId null before a launch
//   colors(draft)               its colors as someone last picked them, where they are steered
//   readColors()                asks where that is
//   unlocked(uid)               the settings of a layer that the output replaced
//   keep()                      a function that puts this draft back
//   replaceDraft(result)        a scene in its place; returns the new handles
//   replaceLayer(uid, layer, replaced), addLayer(layer, replaced) -> handle
//   unsent()                    how many changes wait for the button
//   themeLabel(id), refresh()
export function createSceneControls(host) {
  const number = ++counter;
  let links = {scene: null, mood: null, layers: new Map()}; // of the draft, layers by handle
  let sent = links; // and of what runs
  let now = null; // the draft as a scene: {output_backend, layers, mood}, its links worked out
  let same = null;
  let sameKey = [];
  let layerUids = [];
  const client = createLibraryClient(() => {
    followPanel();
    host.refresh();
  });
  const copyLinks = one => ({...one, layers: new Map(one.layers)});

  // ---- What the panel's scene is from -----------------------------------------------------

  const ofPanel = () => {
    const {runId, layers} = host.running();
    const {scene, mood, layers: byName} = client.links(runId);
    return {scene, mood, layers: new Map(layers.filter(layer => byName[layer.layer_id]).map(layer => [layer.uid, byName[layer.layer_id]]))};
  };
  const ofDraft = () => ({scene: links.scene, mood: links.mood, layers: Object.fromEntries(
    host.draft().layers.filter(({uid}) => links.layers.has(uid)).map(layer => [String(layer.layer_id).trim(), links.layers.get(layer.uid)]))});

  // Another page may have set some. The ones that were changed here stay.
  function followPanel() {
    const next = ofPanel();
    for (const key of ['scene', 'mood']) if (links[key] === sent[key]) links[key] = next[key];
    for (const {uid} of host.running().layers) {
      if (links.layers.get(uid) !== sent.layers.get(uid)) continue;
      if (next.layers.has(uid)) links.layers.set(uid, next.layers.get(uid));
      else links.layers.delete(uid);
    }
    sent = next;
  }

  async function linkPanel(next) {
    const {runId, layers} = host.running();
    if (runId === null) return; // a launch sends them
    sent = next;
    await client.saveLinks(runId, {scene: next.scene, mood: next.mood, layers: Object.fromEntries(
      layers.filter(({uid}) => next.layers.has(uid)).map(layer => [layer.layer_id, next.layers.get(layer.uid)]))});
  }
  // After a save, what runs is from the new one too, as far as it runs.
  async function follow(change) {
    const next = copyLinks(sent);
    change(links);
    change(next);
    host.refresh();
    await linkPanel(next);
  }

  // ---- The draft, next to what is saved ------------------------------------------------------

  function compare(draft) {
    const {library} = client;
    const info = host.info();
    if (!library || !info || !draft.backend) {
      now = null;
      return;
    }
    const key = [library, info, draft.backend];
    if (key.some((part, index) => part !== sameKey[index])) {
      sameKey = key;
      same = scenes.comparer(library, info, draft.backend);
    }
    layerUids = draft.layers.map(({uid}) => uid);
    now = {
      output_backend: draft.backend,
      layers: draft.layers.map(layer => {
        const from = links.layers.get(layer.uid) ?? null;
        const content = scenes.layerContent(layer, info, draft.backend,
          {unlocked: host.unlocked(layer.uid), saved: from && rules.find(library, 'layers', from)});
        return {name: String(layer.layer_id).trim(), visible: layer.visible, ...rules.linkTo(library, 'layers', from, content, same)};
      }),
      mood: draft.colors ? rules.linkTo(library, 'moods', links.mood, scenes.moodContent(library, host.colors(draft), info), same) : null,
    };
  }

  const linkOf = uid => now?.layers[layerUids.indexOf(uid)] ?? null;
  const savedScene = () => (links.scene ? rules.find(client.library, 'scenes', links.scene) : null);
  function isDefault() {
    const {structure} = host.catalog();
    return rules.sameScene(client.library, {
      output_backend: structure.output_backend,
      layers: structure.layers.map(layer => ({name: layer.layer_id, visible: layer.visible, from: null,
        own: scenes.layerContent(layer, host.info(), structure.output_backend)})),
      mood: structure.colors ? {from: null, own: scenes.moodContent(client.library, structure.colors, host.info())} : null,
    }, now, same);
  }

  function keep() {
    const back = host.keep();
    const was = copyLinks(links);
    const ran = sent;
    return async () => {
      links = copyLinks(was);
      back();
      if (sent !== ran) await linkPanel(ran);
    };
  }

  // ---- The scene box --------------------------------------------------------------------------

  const title = `scene-${number}`;
  const badge = h('span', {className: 'badge saved-state'});
  const sceneName = h('p', {className: 'scene-name'});
  const about = h('p', {className: 'scene-about meta'});
  const trouble = h('p', {className: 'field-error', role: 'alert', hidden: true});
  const note = h('p', {className: 'note', hidden: true});
  const say = (text, tone = 'note') => {
    const [shown, other] = tone === 'error' ? [trouble, note] : [note, trouble];
    shown.textContent = text;
    shown.hidden = !text;
    other.hidden = true;
  };
  const sceneItem = createSavedItem({
    kind: 'scenes',
    client,
    link: () => ({from: savedScene()?.id ?? null, own: savedScene() && rules.sameScene(client.library, savedScene(), now, same) ? null : now}),
    sceneId: () => links.scene,
    name: () => 'New scene',
    async content() {
      await host.readColors();
      compare(host.draft());
      return now;
    },
    follow: id => follow(one => { one.scene = id; }),
    updated() {},
    revert(scene) {
      load(scene);
    },
    keep,
    say,
    more: () => true,
  });
  const element = h('section', {className: 'panel scene-box', 'aria-labelledby': title},
    h('div', {className: 'section-head'}, h('h2', {className: 'section-title', id: title}, 'Scene'), badge),
    sceneName, about, sceneItem.element, trouble, note);
  sceneItem.element.querySelector('.saved-item-buttons').append(h('a', {className: 'scene-other', href: LIBRARY_PAGE}, 'Load another'));

  // A saved scene in place of the draft. It waits for the button, as all on this page does.
  function load(scene) {
    const draft = scenes.sceneDraft(client.library, scene, host.info());
    const uids = host.replaceDraft(draft.colors && scene.mood ? draft : {...draft, colors: host.draft().colors});
    links = {scene: scene.id, mood: scene.mood?.from ?? null, layers: new Map(uids.flatMap((uid, index) => (draft.from[index] ? [[uid, draft.from[index]]] : [])))};
    say(reconcileNote(scene.name, draft.changes, {backend: draft.backend, themeLabel: host.themeLabel}));
    host.refresh();
  }

  function drawScene(busy, why) {
    if (!now) {
      badge.hidden = true;
      sceneName.textContent = '';
      about.textContent = client.trouble;
      sceneItem.draw({busy: true, why: ''});
      return;
    }
    const saved = savedScene();
    const edited = saved && !rules.sameScene(client.library, saved, now, same);
    const builtIn = !saved && isDefault();
    sceneName.textContent = saved?.name ?? (builtIn ? 'Default' : 'New scene');
    badge.hidden = false;
    badge.textContent = saved ? (edited ? 'Edited' : 'Saved') : builtIn ? 'Built-in' : 'Not saved';
    badge.dataset.state = saved ? (edited ? rules.EDITED : rules.LINKED) : rules.OWN;
    about.replaceChildren(`${plural(now.layers.length, 'layer')}`, ...(now.mood ? [' · ', h('a', {href: '/color-driver'}, 'Mood'),
      `: ${rules.stateText(client.library, 'moods', now.mood).replace('Linked · ', '').replace(/^Edited · (.*)$/su, '$1 · Edited').replace('Only', 'only')}`] : []));
    if (client.trouble) say(client.trouble, 'error');
    sceneItem.draw({busy, why});
  }

  // ---- A layer's part ----------------------------------------------------------------------------

  function layerControls(uid) {
    const line = h('span', {className: 'layer-summary-line saved-state', hidden: true});
    const layerNow = () => host.draft().layers.find(layer => layer.uid === uid);
    const item = createSavedItem({
      kind: 'layers',
      client,
      link: () => linkOf(uid) ?? {from: null, own: null},
      sceneId: () => links.scene,
      name: () => String(layerNow().layer_id).trim(),
      content: () => scenes.layerContent(layerNow(), host.info(), host.draft().backend,
        {unlocked: host.unlocked(uid), saved: rules.find(client.library, 'layers', links.layers.get(uid))}),
      follow: id => follow(one => one.layers.set(uid, id)),
      // Another layer of this scene that followed it too takes the new values.
      updated(id) {
        for (const twin of twins.filter(other => other !== uid)) put(twin, rules.find(client.library, 'layers', id));
        twins = [];
      },
      revert(saved) {
        put(uid, saved);
      },
      keep() {
        const id = links.layers.get(uid);
        twins = layerUids.filter(other => links.layers.get(other) === id && rules.stateOf(linkOf(other)) === rules.LINKED);
        return keep();
      },
      say: (text, tone) => say(text, tone),
    });
    return {
      line,
      element: item.element,
      refresh({busy, valid}) {
        const link = linkOf(uid);
        line.hidden = !link;
        if (link) {
          line.textContent = rules.stateText(client.library, 'layers', link);
          line.dataset.state = rules.stateOf(link);
        }
        item.draw({busy, why: valid ? '' : 'Fix the marked fields before saving.'});
      },
    };
  }
  let twins = [];

  // A saved layer's values in a row, which keeps its name and whether it shows.
  function put(uid, saved) {
    const {layer_id, visible} = host.draft().layers.find(layer => layer.uid === uid);
    const {layer, replaced} = scenes.layerDraft(saved, host.info(), host.draft().backend, {layer_id, visible});
    if (layer) host.replaceLayer(uid, layer, replaced);
  }

  // ---- What the editor calls ------------------------------------------------------------------------

  return {
    element,
    layerControls,
    read: client.read,
    follow: client.follow,
    ofDraft,
    // The run's layers are new rows. `links` are what this page just sent, for the Pi to know.
    async adopt(sending = null) {
      const {runId} = host.running();
      const saving = sending && runId !== null ? client.saveLinks(runId, sending) : null;
      sent = ofPanel();
      await saving?.catch(error => say(`What this scene is from couldn't be saved: ${error.message}`, 'error'));
    },
    discard() {
      links = copyLinks(sent);
      say('');
    },
    drop(uid) {
      links.layers.delete(uid);
    },
    // The saved layers to add, by folder.
    saved: () => (client.library ? rules.byFolder(client.library.layers) : []),
    add(id) {
      const saved = rules.find(client.library, 'layers', id);
      const draft = host.draft();
      const {layer, replaced, ...changes} = scenes.layerDraft(saved, host.info(), draft.backend,
        {layer_id: copyName([...saved.name].slice(0, fft.NAME_MAX).join(''), draft.layers.map(one => one.layer_id))});
      if (!layer) {
        say(`${saved.name} is a layer of a type that isn't there any more.`, 'error');
        return;
      }
      const uid = host.addLayer(layer, replaced);
      links.layers.set(uid, id);
      say(reconcileNote(saved.name, {...changes, droppedTypes: [], backend: null}, {backend: draft.backend, themeLabel: host.themeLabel}));
      host.refresh();
    },
    compare,
    draw: ({busy, valid}) => drawScene(busy, valid ? '' : 'Fix the marked fields before saving.'),
  };
}
