// The Colors page's mood: its name and state over the wheel, the three buttons, and the saved ones to
// start from (docs/plans/library-refactor/design.md). color_driver.js moves the running FFT; what a
// mood keeps and when two are the same is in programs/scenes.js.

import {createLibraryClient} from './library_client.js';
import * as list from './programs/fft_moods.js';
import * as rules from './programs/library.js';
import * as scenes from './programs/scenes.js';
import {createSavedItem} from './saved_item.js';
import {h, showBanner, toast} from './ui.js';

const $ = id => document.getElementById(id);

// `host`: structure() and run() of the running FFT, or null; colors() as they were last picked on the
// page, and moved() whether the music took them on from there; hold() makes where they are the picked
// ones; load(colors) goes to others and says what it couldn't take, or null when it failed;
// change(colors, wait) the structure's; stopsOf and nameOf(theme); say(text, tone); busy(); drawn() for the page to draw.
export function createMoods(host) {
  const client = createLibraryClient(() => host.drawn());
  let same = null;
  let sameKey = [];
  let sending = false;
  let drawn = '';
  let marked = '';

  const info = () => host.structure();
  const ready = () => Boolean(client.library && info());
  const from = () => {
    const {mood} = client.links(host.run());
    return mood && rules.find(client.library, 'moods', mood) ? mood : null;
  };
  const content = () => scenes.moodContent(client.library, host.colors(), info());
  function link() {
    const key = [client.library, info()];
    if (key.some((part, index) => part !== sameKey[index])) {
      sameKey = key;
      same = scenes.comparer(client.library, info(), info().output_backend);
    }
    return rules.linkTo(client.library, 'moods', from(), content(), same);
  }
  const follow = id => client.changeLinks(host.run(), {mood: id});

  // Goes to a mood, and back again with Undo.
  async function start({colors, unavailable = []}, id) {
    const said = await host.load(colors, unavailable);
    if (said === null) return null;
    await follow(id);
    return said;
  }
  function keep() {
    const colors = {...host.colors()};
    const id = from();
    return async () => {
      if (await start({colors}, id) === null) throw new Error('the colors could not be sent.');
    };
  }

  const item = createSavedItem({
    kind: 'moods',
    client,
    link,
    sceneId: () => client.links(host.run()).scene,
    name: () => 'New mood',
    async content() {
      await host.hold();
      return content();
    },
    follow,
    // Big moments go on to it as it is now.
    updated(id) {
      const {music_moods: entries} = host.colors();
      const next = entries.map(entry => (scenes.moodOfEntry(client.library, entry, info())?.id === id ? scenes.entriesOf(client.library, [id], info())[0] ?? entry : entry));
      if (!list.alike(next, entries)) host.change({music_moods: next});
    },
    revert: async saved => await start(scenes.moodColors(client.library, saved, info()), saved.id) !== null,
    // After an Update or a save the panel is as it was, so an Undo only has the link to set back.
    keep() {
      const id = from();
      const was = content();
      const back = keep();
      return () => (same('moods', was, content()) ? id === from() || follow(id) : back());
    },
    say: host.say,
    more: host.moved,
  });
  $('mood-buttons').append(item.element);

  // ---- The moods that big moments go to: a tap puts one in or takes it out ----------------------

  const wheelMoods = () => inOrder().filter(({colors}) => colors.source === 'map');
  const inOrder = () => rules.byFolder(client.library.moods).flatMap(({items}) => items);
  const most = () => info().capabilities.colors.max_music_moods;

  function drawMarks() {
    const {music_moods: entries} = host.colors();
    const off = host.busy() || sending || !$('music-moments').checked;
    const key = JSON.stringify([client.library.revision, entries, off]);
    if (key === marked) return;
    marked = key;
    const held = document.activeElement?.dataset?.goes;
    const ids = entries.map(entry => scenes.moodOfEntry(client.library, entry, info())?.id ?? null);
    const lost = entries.filter((_entry, index) => ids[index] === null); // only in this mood
    const full = entries.length >= most();
    const tile = (id, name, colors, on, next) => {
      const swatch = h('i', {'aria-hidden': 'true'});
      swatch.style.background = list.stripes({...colors, source: 'map'});
      return h('button', {type: 'button', className: 'maker-tile', 'data-goes': id, 'aria-pressed': String(on),
        disabled: off || (full && !on), onClick: () => host.change({music_moods: next()})}, swatch, h('span', {}, name));
    };
    const moods = wheelMoods();
    $('music-mood-tiles').replaceChildren(
      ...moods.map(({id, name, colors}) => tile(id, name, colors, ids.includes(id),
        () => (ids.includes(id) ? entries.filter((_entry, index) => ids[index] !== id) : [...entries, ...scenes.entriesOf(client.library, [id], info())]))),
      ...lost.map(entry => tile(entry.name, entry.name, entry, true, () => entries.filter(one => one !== entry))));
    if (held) $('music-mood-tiles').querySelector(`[data-goes="${CSS.escape(held)}"]`)?.focus({preventScroll: true});
    $('music-moods-note').textContent = [
      !moods.length && !lost.length ? 'There is no mood from the wheel yet. Save one first; until then the colors turn.'
        : !entries.length ? 'Mark at least one; until then the colors turn.' : '',
      entries.length === 1 ? 'With only one and Stay, they go there and back to the start colors.' : '',
      full ? `At most ${most()}.` : '',
      client.library.moods.length > moods.length ? "Moods from a theme aren't here: they have no place on the wheel." : '',
      lost.length ? `Not in the Library: ${lost.map(({name}) => name).join(', ')}.` : '',
    ].filter(Boolean).join(' ');
  }

  // ---- The saved ones to start from -----------------------------------------------------------------

  function drawTiles(id) {
    const off = sending || host.busy();
    const key = JSON.stringify([client.library.revision, id, off]);
    if (key === drawn) return;
    drawn = key;
    const held = document.activeElement?.dataset?.mood;
    $('mood-tiles').replaceChildren(...inOrder().map(mood => {
      const swatch = h('i', {'aria-hidden': 'true'});
      const {colors} = scenes.moodColors(client.library, mood, info());
      swatch.style.background = list.stripes(colors, host.stopsOf(colors.theme));
      return h('button', {type: 'button', className: 'maker-tile', 'data-mood': mood.id, disabled: off, 'aria-pressed': String(mood.id === id),
        title: list.describe(colors, host.nameOf(colors.theme)), onClick: () => use(mood)}, swatch, h('span', {}, mood.name));
    }));
    if (held) $('mood-tiles').querySelector(`[data-mood="${CSS.escape(held)}"]`)?.focus({preventScroll: true});
  }

  async function use(mood) {
    if (sending || host.busy()) return;
    sending = true;
    host.drawn();
    try {
      const back = keep();
      const said = await start(scenes.moodColors(client.library, mood, info()), mood.id);
      if (said !== null) toast([`Started from ${mood.name}.`, said].filter(Boolean).join(' '), back);
    } catch (error) {
      host.say(error.message, 'error');
    } finally {
      sending = false;
      host.drawn();
    }
  }

  function draw() {
    showBanner($('mood-trouble'), client.trouble);
    $('mood-line').hidden = !ready();
    if (!ready()) return;
    const now = link();
    const state = rules.stateOf(now);
    $('mood-now').textContent = now.from ? rules.find(client.library, 'moods', now.from).name : 'New mood';
    $('mood-state').textContent = {[rules.LINKED]: 'Linked', [rules.EDITED]: 'Edited', [rules.OWN]: 'Only in this scene'}[state];
    $('mood-state').dataset.state = state;
    item.draw({busy: sending || host.busy(), why: ''});
    drawMarks();
    drawTiles(now.from);
    $('mood-none').hidden = client.library.moods.length > 0;
  }

  return {
    draw,
    read: client.read,
    follow: client.follow,
    // Those that big moments go to when that is first turned on.
    forMusic: () => (ready() ? scenes.entriesOf(client.library, wheelMoods().map(({id}) => id), info()) : []),
    // A restart is another run, with the same scene.
    carry: (run, next) => client.changeLinks(next, {}, run),
  };
}
