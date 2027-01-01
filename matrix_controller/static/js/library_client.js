// The library as a page knows it (docs/plans/library-refactor/design.md): what is saved, and which
// saved items the panel's scene is from. It asks the Pi every two seconds whether another phone or
// page changed either, and reads the library only when it did.

import {api} from './api.js';
import {find} from './programs/library.js';
import {poll} from './ui.js';

const ASK_MS = 2000;
const CHANGED_ELSEWHERE = 'The Library was changed elsewhere meanwhile. This page has it now; try again.';
const NO_LINKS = {scene: null, layers: {}, mood: null};
const sameJson = (one, other) => JSON.stringify(one) === JSON.stringify(other);

// `changed()` runs after any of it did, for the page to draw.
export function createLibraryClient(changed) {
  let library = null; // null until it is read
  let panel = null;
  let trouble = '';
  let writes = 0; // an answer that was asked for before a write is out of date

  async function ask() {
    const asked = writes;
    let next = panel;
    let saved = library;
    let problem = '';
    try {
      next = await api.panelLinks();
      if (!saved || next.library_revision !== saved.revision) saved = await api.library();
    } catch (error) {
      if (!error.status) return; // no network: what is here stays
      problem = `The Library can't be used: ${error.message}.`;
    }
    if (asked !== writes) return;
    const isNew = saved !== library || problem !== trouble || !sameJson(next, panel);
    [library, panel, trouble] = [saved, next, problem];
    if (isNew) changed();
  }

  async function write(call) {
    writes += 1;
    try {
      return await call();
    } catch (error) {
      if (error.code === 'revision_conflict') throw new Error(CHANGED_ELSEWHERE, {cause: error});
      throw error;
    } finally {
      writes += 1;
      await ask();
    }
  }

  async function change(kind, id, changes) {
    const item = find(library, kind, id);
    const before = structuredClone(Object.fromEntries(Object.keys(changes).map(name => [name, item[name]])));
    await write(() => api.changeItem(kind, id, library.revision, changes));
    return () => change(kind, id, before);
  }

  async function save(links) {
    panel = {...links, library_revision: panel?.library_revision};
    await write(() => api.savePanelLinks(links));
  }

  const linksOf = runId => (panel && String(panel.run_id) === String(runId)
    ? {scene: panel.scene, layers: panel.layers, mood: panel.mood} : NO_LINKS);

  return {
    get library() { return library; },
    get trouble() { return trouble; },
    read: ask,
    follow: () => poll(ASK_MS, ask),
    // A new item; the reply is {id, undo}.
    async create(kind, item) {
      const {item: {id}} = await write(() => api.createItem(kind, library.revision, item));
      return {id, undo: () => write(() => api.deleteItem(kind, id, library.revision))};
    },
    change, // the reply undoes it
    async remove(kind, id) { // and so does this one
      await write(() => api.deleteItem(kind, id, library.revision));
      return () => write(() => api.restoreLibrary(library.revision));
    },
    // Which saved items this run's scene, layers, and mood are from: {scene, layers: {name: id}, mood}.
    links: linksOf,
    saveLinks: (runId, links) => save({...NO_LINKS, ...links, run_id: runId}),
    // Only some of them, next to what another page may have set just now.
    async changeLinks(runId, change_, from = runId) {
      await ask();
      await save({...linksOf(from), ...change_, run_id: runId});
    },
  };
}
