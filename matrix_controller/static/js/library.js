// The Library page: every saved scene, layer, and mood, and every theme, in folders, with what each one
// is used in (docs/plans/library-refactor/design.md). panel.js shows them on the panel; what is saved is
// in library_client.js, and the rules are in programs/library.js and programs/scenes.js.

import {createPanel} from './panel.js';
import * as fft from './programs/fft.js';
import {plainMetadata} from './programs/fft_colors.js';
import {describe, stripes} from './programs/fft_moods.js';
import {MAX_CATEGORY, MAX_DISPLAY_NAME, categoryKey, categoryLabel, displayName, folderOptions, gradientCss, groupThemes, isCustomName} from './programs/fft_themes.js';
import * as rules from './programs/library.js';
import {SIZE, pictureOf} from './programs/scene_picture.js';
import * as scenes from './programs/scenes.js';
import {onShownAgain, onThemesSaved} from './theme_changes.js';
import {ask, dismissToast, foldLongHelp, h, plural, showBanner, showMessage, toast, wireTips} from './ui.js';

foldLongHelp();
wireTips();

const $ = id => document.getElementById(id);
const TABS = [['scenes', 'Scenes'], ['layers', 'Layers'], ['moods', 'Moods'], ['themes', 'Themes']];
const KEPT = 'rgbmatrix.library.v1'; // the tab and the folders that are closed, on this phone
const FOLDER_MAX = 40; // as in library.py
const ABOUT_MAX = 200;
const THEMES_PAGE = '/color-driver';
const GENERATED = ['shared', 'album', 'notes']; // folders of built-in themes that the mood, the cover, and the notes make as they go

const kept = {tab: 'scenes', closed: []};
try {
  const before = JSON.parse(localStorage.getItem(KEPT));
  if (TABS.some(([tab]) => tab === before?.tab)) kept.tab = before.tab;
  if (Array.isArray(before?.closed)) kept.closed = before.closed.map(String);
} catch { /* Then it begins with the scenes. */ }
function keep() {
  try {
    localStorage.setItem(KEPT, JSON.stringify(kept));
  } catch { /* Without storage it lasts as long as the page. */ }
}

let open = ''; // the open card, one at a time
let drawn = '';
const panel = createPanel(draw);
const {client} = panel;
const named = items => items.map(({name}) => name).join(', ');
const nameList = items => h('ul', {className: 'ask-list'}, ...items.map(({name}) => h('li', {}, name)));
const line = (...texts) => texts.filter(Boolean).join(' · ');

// ---- What there is ----------------------------------------------------------------------------

const themeItems = () => plainMetadata(panel.info).map(theme => ({...theme, id: theme.name, name: displayName(theme), builtin: !isCustomName(theme.name)}))
  .filter(({builtin, category, gone}) => (builtin ? !GENERATED.includes(category) : !gone));
const customThemes = () => themeItems().filter(({builtin}) => !builtin);

// The tab's folders, [{folder, key, items}], without what the search leaves out.
function folders(tab) {
  const text = $('find').value;
  if (tab === 'themes') {
    const groups = groupThemes(rules.search(themeItems().map(theme => ({...theme, folder: categoryLabel(theme.category)})), text));
    const own = ({themes}) => themes.some(({builtin}) => !builtin);
    return [...groups.filter(own), ...groups.filter(group => !own(group))].map(({key, label, themes}) => ({folder: label, key, items: themes}));
  }
  const saved = tab === 'scenes' ? [panel.defaultScene(), ...client.library.scenes] : client.library[tab];
  const found = rules.search(saved, text);
  const builtIn = found.filter(({id}) => id === null);
  return [...rules.byFolder(found.filter(({id}) => id !== null)), ...(builtIn.length ? [{folder: 'Built-in', key: 'built-in', items: builtIn}] : [])]
    .map(({folder, key = folder, items}) => ({folder: folder || 'No folder', key, items}));
}

// ---- How one looks ---------------------------------------------------------------------------------

let stops = new Map(); // theme -> its stops
const stopsOf = theme => stops.get(theme) ?? [];
// A layer alone is in the colors that the panel has now.
const coloring = colors => scenes.stopsWith(colors, panel.info, stopsOf);

function swatch(background, className = 'library-swatch') {
  const element = h('i', {className, 'aria-hidden': 'true'});
  element.style.background = background;
  return element;
}
const layerBackground = (layer, find) => {
  const bands = scenes.themeOf(layer, panel.info).map(theme => gradientCss(find(theme))).filter(css => css !== 'none');
  return bands.map((css, index) => `${css} 0 ${bands.length > 1 ? index * 100 / (bands.length - 1) : 0}% / 100% ${100 / bands.length}% no-repeat`).join(', ');
};
const moodBackground = mood => {
  const {colors} = scenes.moodColors(client.library, mood, panel.info);
  return stripes(colors, stopsOf(colors.theme));
};

function picture(scene) {
  const {layers, mood} = rules.followed(client.library, scene);
  const find = coloring(mood && scenes.moodColors(client.library, mood, panel.info).colors);
  const canvas = h('canvas', {className: 'scene-picture', width: SIZE, height: SIZE, 'aria-hidden': 'true'});
  canvas.getContext('2d').putImageData(new ImageData(pictureOf(layers, layer => scenes.themeOf(layer, panel.info).map(find)), SIZE, SIZE), 0, 0);
  return canvas;
}

const colorsNow = () => panel.now()?.content.mood && rules.followed(client.library, panel.now().content).mood.colors;
const looks = {
  scenes: picture,
  layers: one => swatch(layerBackground(one, coloring(colorsNow()))),
  moods: one => swatch(moodBackground(one)),
  themes: one => swatch(gradientCss(one.badge ?? [])),
};
const abouts = {
  scenes: ({id, layers, mood}) => line(plural(layers.length, 'layer'), id !== null && mood && (mood.from ? rules.find(client.library, 'moods', mood.from).name : 'a mood of its own')),
  layers: one => line(fft.typeLabel(panel.info, one.layer_type), ...fft.layerSummary({...one, visible: true}, panel.label)),
  moods: one => describe(one.colors, panel.label(one.colors.theme)),
  themes: ({builtin, description}) => line(builtin && 'Built-in', description),
};
function onNow(tab, {id}) {
  const now = panel.now();
  if (!now || id === null) return false;
  const {mood, layers} = now.content;
  return {scenes: now.item?.id === id, layers: layers.some(({from}) => from === id), moods: mood?.from === id}[tab] ?? false;
}

// ---- An open card --------------------------------------------------------------------------------------

const button = (text, onClick, {look = 'secondary', ...props} = {}) =>
  h('button', {type: 'button', className: `button ${look} small`, onClick: () => act(onClick), ...props}, text);

function inScene(scene) {
  const {library} = client;
  const {layers, mood} = rules.followed(library, scene);
  const find = coloring(mood && scenes.moodColors(library, mood, panel.info).colors);
  const state = (kind, link) => (scene.id === null ? null
    : h('span', {className: 'badge saved-state', 'data-state': rules.stateOf(link)}, rules.stateText(library, kind, link)));
  return h('ul', {className: 'library-parts'}, // the top layer first, as on the Layers page
    ...layers.map((layer, index) => h('li', {}, swatch(layerBackground(layer, find), 'library-dot'),
      h('span', {className: 'library-part'}, layer.name, h('span', {className: 'meta'}, ` ${line(fft.typeLabel(panel.info, layer.layer_type), !layer.visible && 'hidden')}`)),
      state('layers', scene.layers[index]))).reverse(),
    mood && h('li', {}, swatch(moodBackground(mood), 'library-dot'), h('span', {className: 'library-part'}, 'Mood'), state('moods', scene.mood)));
}

function usedIn(tab, id) {
  const {following, edited, moods} = rules.usedIn(client.library, tab, id);
  const has = (items, one, many) => (items.length === 1 ? one : many);
  return [
    following.length ? `Followed by ${named(following)}.` : '',
    edited.length ? `${named(edited)} ${has(edited, 'has its', 'have their')} own version.` : '',
    moods.length ? `${named(moods)} ${has(moods, 'goes', 'go')} to it at big moments.` : '',
  ].filter(Boolean).join(' ') || 'No scene uses it.';
}
function themeUsedIn({id}) {
  const users = scenes.themeUsers(client.library, id, panel.info);
  return users.length ? `Used by ${users.join(', ')}.` : 'Nothing saved uses it.';
}

function card(tab, one) {
  const off = panel.busy;
  if (tab === 'themes') {
    return [h('p', {className: 'meta'}, themeUsedIn(one)),
      (!one.builtin || one.copy_source) && h('div', {className: 'library-buttons'}, h('a', {className: `button ${one.builtin ? 'secondary' : 'primary'} small`,
        href: `${THEMES_PAGE}#${encodeURIComponent(one.id)}`}, one.builtin ? 'Make one from it' : 'Edit colors')),
      one.builtin ? h('p', {className: 'meta'}, "Built-in themes can't be changed.")
        : h('div', {className: 'library-buttons library-tools'}, button('Rename', () => renameTheme(one), {disabled: off}), button('Folder', () => moveTheme(one), {disabled: off}),
          button('Duplicate', () => duplicateTheme(one), {disabled: off}), button('Delete', () => removeTheme(one), {look: 'danger', disabled: off}))];
  }
  const builtIn = one.id === null;
  const stopped = !panel.running;
  const main = {
    scenes: () => button(stopped ? 'Start with it' : onNow(tab, one) ? 'Load again' : 'Load', () => load(one), {look: 'primary', disabled: off}),
    layers: () => button('Add to this scene', () => add(one), {look: 'primary', disabled: off || stopped || panel.full()}),
    moods: () => button('Use now', () => use(one), {look: 'primary', disabled: off || stopped}),
  }[tab]();
  const note = tab === 'scenes' ? '' : stopped ? "Evolvi Music isn't running. Load a scene first." : tab === 'layers' && panel.full() ? 'This scene has as many layers as there can be.' : '';
  const held = tab === 'scenes' && onNow(tab, one);
  const tools = !builtIn && h('div', {className: 'library-buttons library-tools'}, button('Rename', () => rename(tab, one), {disabled: off}), button('Folder', () => move(tab, one), {disabled: off}),
    tab === 'scenes' && button('Description', () => about(one), {disabled: off}), button('Duplicate', () => duplicate(tab, one), {disabled: off}),
    button('Delete', () => remove(tab, one), {look: 'danger', disabled: off || held}));
  return [
    tab === 'scenes' && one.description && h('p', {className: 'library-text'}, one.description),
    tab === 'scenes' ? inScene(one) : h('p', {className: 'meta'}, usedIn(tab, one.id)),
    h('div', {className: 'library-buttons'}, main), note && h('p', {className: 'meta'}, note), tools,
    !builtIn && held && h('p', {className: 'meta'}, 'It is on the panel now. Load another scene before you delete it.')];
}

// ---- What the buttons do ---------------------------------------------------------------------------------

async function act(task) {
  dismissToast();
  showMessage($('message'), '');
  try {
    await task();
  } catch (error) {
    showMessage($('message'), error.message, 'error');
    $('message').scrollIntoView({block: 'center'});
  }
}
const done = (text, {said, undo}) => toast([text, said].filter(Boolean).join(' '), undo);

async function load(scene) {
  const now = panel.now();
  if (now && !now.kept) {
    const name = now.item?.name;
    if (!await ask({title: name ? `Leave ${name}?` : 'Leave this scene?', body: [h('p', {}, name
      ? `${name} has changes that aren't saved. You can bring them back with Undo.` : "The scene on the panel isn't saved. You can bring it back with Undo.")],
    yes: `Load ${scene.name}`})) return;
  }
  const put = await panel.load(scene);
  if (put) done(`${scene.name} is on the panel.`, put);
}
async function add(layer) {
  const put = await panel.add(layer);
  if (put) done(`Added ${put.name} on top.`, put);
}
async function use(mood) {
  const put = await panel.use(mood);
  if (put) done(`The mood is ${mood.name}.`, put);
}

async function rename(tab, one) {
  const name = await ask({title: `Rename ${one.name}`, name: one.name, yes: 'Rename',
    trouble: text => (text.trim().toLowerCase() === one.name.toLowerCase() ? '' : rules.nameTrouble(client.library, tab, text))});
  if (!name || name === one.name) return;
  toast(tab === 'scenes' ? `It is ${name} now.` : `It is ${name} now. Whatever uses it still does.`, await client.change(tab, one.id, {name}));
}
const tooLong = most => text => ([...text.trim()].length > most ? `Use at most ${most} characters.` : '');
// An item goes to a folder with one tap, or to a new one that is typed.
const askFolder = (name, options, chosen, most) => ask({title: `Folder for ${name}`, options, chosen, name: '', label: 'New folder', yes: 'Move',
  trouble: text => (text.trim() ? tooLong(most)(text) : 'Type a name for the new folder, or tap one above.')});
async function move(tab, one) {
  const folder = await askFolder(one.name, [['', 'No folder'], ...rules.byFolder(client.library[tab]).filter(group => group.folder).map(group => [group.folder, group.folder])],
    one.folder, FOLDER_MAX);
  if (folder === null || folder === one.folder) return;
  toast(folder ? `Moved ${one.name} to ${folder}.` : `${one.name} is in no folder now.`, await client.change(tab, one.id, {folder}));
}
async function about(scene) {
  const description = await ask({title: `What ${scene.name} is for`, name: scene.description, label: 'Description', yes: 'Save', trouble: tooLong(ABOUT_MAX)});
  if (description === null || description === scene.description) return;
  toast(`Saved the description of ${scene.name}.`, await client.change('scenes', scene.id, {description}));
}
async function duplicate(tab, {id: _id, ...one}) {
  const name = rules.freeName(client.library, tab, `${[...one.name].slice(0, rules.NAME_MAX - 5).join('')} copy`);
  const {id, undo} = await client.create(tab, {...one, name});
  open = `${tab}/${id}`;
  draw();
  toast(`Made ${name}.`, undo);
}
async function remove(tab, one) {
  const body = [];
  if (tab === 'scenes') body.push(h('p', {}, 'Its saved layers and mood stay in the Library.'));
  else {
    const {following, moods} = rules.usedIn(client.library, tab, one.id);
    if (following.length) body.push(h('p', {}, 'These scenes keep a version of their own and look the same:'), nameList(following));
    if (moods.length) body.push(h('p', {}, "These moods don't go to it at big moments any more:"), nameList(moods));
    if (!body.length) body.push(h('p', {}, 'Nothing else changes.'));
  }
  if (!await ask({title: `Delete ${one.name}?`, body, yes: 'Delete'})) return;
  toast(`Deleted ${one.name}.`, await client.remove(tab, one.id));
}

// A theme's file is the Theme creator's too, so panel.js writes one change at a time into it.
async function renameTheme({id, name: was}) {
  const name = await ask({title: `Rename ${was}`, name: was, yes: 'Rename', trouble: text => (text.trim() ? tooLong(MAX_DISPLAY_NAME)(text) : 'Type a name.')});
  if (!name || name === was) return;
  toast(`It is ${name} now. Whatever uses it still does.`, await panel.changeTheme(id, {display_name: name}));
}
async function moveTheme({id, name, category}) {
  const options = folderOptions(customThemes());
  const chosen = options.find(([value]) => categoryKey(value) === categoryKey(category))[0];
  const folder = await askFolder(name, options, chosen, MAX_CATEGORY);
  if (folder === null || folder === chosen) return;
  toast(`Moved ${name} to ${categoryLabel(folder)}.`, await panel.changeTheme(id, {category: folder}));
}
async function duplicateTheme({id}) {
  const made = await panel.copyOfTheme(id);
  open = `themes/${made.id}`;
  draw();
  toast(`Made ${made.name}.`, made.undo);
}
async function removeTheme({id, name}) {
  const users = scenes.themeUsers(client.library, id, panel.info);
  const body = [
    ...(users.length ? [h('p', {}, 'These use it and get the default theme:'), h('ul', {className: 'ask-list'}, ...users.map(one => h('li', {}, one)))] : [h('p', {}, 'Nothing saved uses it.')]),
    panel.hasTheme(id) && h('p', {}, 'The scene on the panel uses it, and keeps it until Evolvi Music starts again.')].filter(Boolean);
  if (!await ask({title: `Delete theme ${name}?`, body, yes: 'Delete'})) return;
  toast(`Deleted ${name}.`, await panel.changeTheme(id, null));
}

// ---- Drawing --------------------------------------------------------------------------------------------------

const NONE = {
  scenes: 'None saved yet. Build one on the Layers page, and save it there.',
  layers: 'None saved yet. Open a layer on the Layers page and press Save to Library.',
  moods: 'None saved yet. Make one on the Colors page, and save it there.',
};

function draw() {
  showBanner($('trouble'), panel.trouble);
  if (!client.library || !panel.info) return;
  const {tab} = kept;
  // Only what it shows, so that a page that stays open keeps its place.
  const now = panel.now();
  const key = JSON.stringify([tab, $('find').value, client.library.revision, open, panel.busy, panel.running, panel.full(),
    now && [now.item?.id, now.content.layers.map(({from}) => from), now.content.mood?.from, tab === 'layers' && colorsNow()], plainMetadata(panel.info)]);
  if (key === drawn) return;
  drawn = key;
  stops = new Map(plainMetadata(panel.info).map(({name, badge}) => [name, badge ?? []]));

  const counts = {...Object.fromEntries(rules.KINDS.map(kind => [kind, client.library[kind].length])), themes: themeItems().length};
  $('tabs').replaceChildren(...TABS.map(([id, label]) => h('button', {type: 'button', 'aria-pressed': String(id === tab), onClick: () => show(id)}, label, h('small', {}, String(counts[id])))));
  const word = TABS.find(([id]) => id === tab)[1];
  $('find').placeholder = `Search the ${word.toLowerCase()}`;
  $('find').setAttribute('aria-label', $('find').placeholder);

  const held = document.activeElement?.closest?.('[data-card]') && document.activeElement;
  const [heldCard, heldText] = [held?.closest('[data-card]').dataset.card, held?.textContent];
  const searching = Boolean($('find').value.trim());
  const groups = folders(tab);
  $('items').setAttribute('aria-label', word);
  $('items').removeAttribute('aria-busy');
  $('items').replaceChildren(
    ...(tab === 'themes' ? [h('a', {className: 'library-make', href: `${THEMES_PAGE}#themes`}, 'Make a theme ›')] : []),
    ...groups.map(({folder, key: name, items}) => {
      const id = `${tab}/${name}`;
      return h('details', {className: 'library-folder', open: searching || !kept.closed.includes(id)}, h('summary', {onClick: event => {
        if (searching) return; // it opens them all
        const closing = event.currentTarget.parentElement.open;
        kept.closed = [...kept.closed.filter(one => one !== id), ...(closing ? [id] : [])];
        keep();
      }}, h('span', {className: 'summary-title'}, folder), h('span', {className: 'meta'}, String(items.length))),
      h('div', {className: 'library-cards'}, ...items.map(one => drawCard(tab, one))));
    }),
    ...(searching && !groups.length ? [h('p', {className: 'meta'}, 'Nothing found.')] : []),
    ...(!searching && NONE[tab] && !client.library[tab].length ? [h('p', {className: 'meta'}, NONE[tab])] : []));
  if (heldCard) {
    const again = $('items').querySelector(`[data-card="${CSS.escape(heldCard)}"]`);
    ([...again?.querySelectorAll('button, a, summary') ?? []].find(one => one.textContent === heldText) ?? again?.querySelector('button'))?.focus({preventScroll: true});
  }
}

function drawCard(tab, one) {
  const id = `${tab}/${one.id ?? 'default'}`;
  const isOpen = open === id;
  return h('article', {className: 'library-card', 'data-card': id},
    h('button', {type: 'button', className: 'library-card-head', 'aria-expanded': String(isOpen), onClick: () => {
      open = isOpen ? '' : id;
      draw();
    }}, looks[tab](one), h('span', {className: 'library-card-text'}, h('span', {className: 'library-card-name'}, one.name), h('span', {className: 'library-card-line'}, abouts[tab](one))),
    onNow(tab, one) && h('span', {className: 'badge on-now'}, 'On now')),
    isOpen && h('div', {className: 'library-card-body'}, ...card(tab, one).filter(Boolean)));
}

function show(tab) {
  kept.tab = tab;
  keep();
  [open, $('find').value] = ['', ''];
  draw();
}
$('find').addEventListener('input', draw);

async function start() {
  try {
    await panel.start();
  } catch (error) {
    showBanner($('trouble'), `Could not open the Library: ${error.message}`, [{label: 'Try again', onClick: () => window.location.reload()}]);
  }
}
onThemesSaved(() => panel.themesChanged().catch(() => {}));
onShownAgain(() => panel.themesChanged().catch(() => {}));
start();
