// The state and the three buttons of a scene, a layer, or a mood: the same wherever one is edited
// (docs/plans/library-refactor/design.md, "The rule"). The page that has the values gives them.

import * as rules from './programs/library.js';
import {ask, h, toast} from './ui.js';

const names = items => h('ul', {className: 'ask-list'}, ...items.map(({name}) => h('li', {}, name)));

// What an Update of a saved layer or mood changes besides this scene.
function reach(library, kind, id, sceneId) {
  const {following, edited, moods} = rules.usedIn(library, kind, id);
  const others = items => items.filter(scene => scene.id !== sceneId);
  const changed = others(following);
  const own = others(edited);
  return [
    ...(changed.length ? [h('p', {}, 'These scenes follow it and change too:'), names(changed)] : [h('p', {}, 'No other scene follows it.')]),
    ...(moods.length ? [h('p', {}, 'These moods go to it at big moments, with its new colors from the next time they are loaded:'), names(moods)] : []),
    own.length ? h('p', {className: 'meta'}, `Not changed, with a version of their own: ${own.map(({name}) => name).join(', ')}.`) : null,
  ];
}

// `host`:
//   kind, client        scenes, layers, or moods, and the page's library_client.js
//   link()              {from, own} as the page has it now; for a scene `own` is null or what differs
//   sceneId()           the scene on the page, which the question leaves out
//   name()              what to call one that is from nothing
//   content()           what to save, or a promise of it
//   follow(id)          this one is from that saved item from now on
//   updated(id)         the saved item just took what is here
//   revert(item)        back to the saved one; false when that failed
//   keep()              a function that brings the page back to how it is now, for Undo
//   say(text, tone)     a problem
//   more()              Save as new also when nothing was edited
export function createSavedItem(host) {
  const {kind, client} = host;
  const one = rules.ONE[kind];
  let working = false;
  let drawn = {busy: true, why: ''};
  const button = (onClick, more = '') => h('button', {type: 'button', className: `button secondary small${more}`, onClick});
  const updateName = h('span', {className: 'button-label'});
  const update = button(() => act(doUpdate));
  update.append(updateName);
  const saveNew = button(() => act(doSaveNew));
  const revert = button(() => act(doRevert));
  revert.textContent = 'Revert';
  const why = h('p', {className: 'field-help', hidden: true});
  const element = h('div', {className: 'saved-item'}, h('div', {className: 'saved-item-buttons', role: 'group', 'aria-label': `Save this ${one}`}, update, saveNew, revert), why);

  const saved = () => rules.find(client.library, kind, host.link().from);

  async function act(task) {
    if (working) return;
    working = true;
    draw(drawn);
    try {
      await task();
    } catch (error) {
      host.say(error.message, 'error');
    } finally {
      working = false;
      draw(drawn);
    }
  }

  async function doUpdate() {
    const item = saved();
    if (kind !== 'scenes' && !await ask({title: `Update ${item.name}?`, body: reach(client.library, kind, item.id, host.sceneId()), yes: 'Update'})) return;
    const back = host.keep();
    const undo = await client.change(kind, item.id, await host.content());
    await host.updated(item.id);
    toast(kind === 'scenes' ? `Updated ${item.name}. Its edited parts are its own; the saved layers and mood are as they were.` : `Updated ${item.name}.`,
      async () => { await undo(); await back(); });
  }

  async function doSaveNew() {
    const item = saved();
    const name = await ask({title: item ? `Save as a new ${one}` : `Save this ${one} to the Library`,
      name: rules.freeName(client.library, kind, item?.name ?? host.name()),
      trouble: text => rules.nameTrouble(client.library, kind, text), yes: 'Save'});
    if (!name) return;
    const back = host.keep();
    const {id, undo} = await client.create(kind, {name, folder: item?.folder ?? '', ...await host.content()});
    await host.follow(id);
    toast(kind === 'scenes' ? `Saved ${name}.` : `Saved ${name}. This scene follows it now.`, async () => { await back(); await undo(); });
  }

  async function doRevert() {
    const item = saved();
    const back = host.keep();
    if (await host.revert(item) !== false) toast(`Back to ${item.name}.`, back);
  }

  // `why` is a reason that nothing can be saved now, or ''.
  function draw(next) {
    drawn = next;
    const {library} = client;
    const link = library && host.link();
    element.hidden = !link;
    if (!link) return;
    const state = rules.stateOf(link);
    const item = saved();
    update.hidden = revert.hidden = state !== rules.EDITED;
    updateName.textContent = item ? `Update ${item.name}` : '';
    saveNew.hidden = state === rules.LINKED && !host.more?.();
    saveNew.textContent = state === rules.OWN ? 'Save to Library' : 'Save as new';
    element.hidden = update.hidden && saveNew.hidden;
    const off = working || next.busy;
    update.disabled = saveNew.disabled = off || Boolean(next.why);
    revert.disabled = off;
    why.textContent = next.why;
    why.hidden = !next.why;
  }

  return {element, draw};
}
