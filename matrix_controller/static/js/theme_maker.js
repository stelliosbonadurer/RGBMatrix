// The Theme Maker, a part of the Color Driver page: make a custom theme by locking the colors
// to keep and generating the rest. It changes one theme at a time and saves it into the
// program's themes file; Evolvi Music need not run. The rules are in programs/theme_maker.js.
// The page's one wheel is lent to it (color_wheel.js) while it shows.

import {api} from './api.js';
import {CENTER, DISC, RING_IN, dial, isDark, isNear, mark, onDisc, onRing, svg} from './color_wheel.js';
import {badgeTile, categoryDisclosures, categoryMemory} from './fft_theme_picker.js';
import * as map from './programs/color_map.js';
import * as themes from './programs/fft_themes.js';
import {themeUsers} from './programs/scenes.js';
import * as maker from './programs/theme_maker.js';
import {announceThemes, onShownAgain, onThemesSaved} from './theme_changes.js';
import {ask, foldTip, guardLeaving, h, showBanner, showMessage} from './ui.js';

const $ = id => document.getElementById(`theme-${id}`);
const part = document.getElementById('theme'); // hidden while the wheel steers the display
const PROGRAM = 'fft';
const TRACK = 122; // the ring's one row of dots
const REACH = 18; // a finger this near a dot takes it
const BAND_HEIGHT = 44;
const HISTORY = 200;
const copy = value => JSON.parse(JSON.stringify(value));

let file = null; // the saved themes: GET /api/v1/programs/fft/files/themes
let builtins = []; // the catalog's themes, for copies and category names
let meta = null; // the open theme's name (its ID), display_name, description, category
let origin = null; // the open theme as it was saved, or null for a new one
let baseline = ''; // the open theme as it was opened, to know what isn't saved
let draft = maker.newDraft(); // its colors
let past = [];
let future = [];
let at = 0; // the list shown: 0 the main colors, then the overflow's
let chosen = 0;
let busy = false;
// What the page's other part does for this one: use(theme) makes a saved theme Color 1,
// useState(theme) says what the button for that reads and why it rests, and filed() hears
// that the saved themes are others.
let host = null;

const say = (text, tone) => showMessage($('message'), text, tone);
const list = () => draft.lists[at];
const color = () => list().colors[chosen];
const saved = () => file?.document?.themes || [];
const upBars = () => draft.axis === 'height';
const themeNow = () => maker.themeOf(draft, meta);
const isDirty = () => JSON.stringify(themeNow()) !== baseline;

// ---- The draft, and Undo -------------------------------------------------------------------

function remember(old) {
  past = [...past.slice(1 - HISTORY), old];
  future = [];
}
function setDraft(next) {
  draft = next;
  at = Math.min(at, draft.lists.length - 1);
  chosen = Math.min(chosen, list().colors.length - 1);
  refresh();
}
function act(next) {
  if (next === draft) return;
  remember(draft);
  setDraft(next);
}
const changeList = next => act(maker.withList(draft, at, next));
function step(from, to) {
  if (!from.length) return;
  to.push(draft);
  setDraft(from.pop());
}

// A drag or a slider changes the draft many times and is one step of Undo.
let before = null;
const begin = () => { before ??= draft; };
const during = next => setDraft(maker.withList(draft, at, next));
function finish() {
  if (before && before !== draft) {
    remember(before);
    refresh();
  }
  before = null;
}

// ---- Opening a theme ------------------------------------------------------------------------

function open(theme, savedOne) {
  const {name, display_name, description, category} = theme;
  meta = {name, display_name, description, category};
  origin = savedOne ? JSON.stringify(theme) : null;
  draft = theme.stops ? maker.draftOf(theme) : maker.newDraft();
  baseline = JSON.stringify(themeNow());
  past = [];
  future = [];
  at = chosen = 0;
  before = null;
  $('name').value = display_name;
  $('description').value = description;
  $('code-error').hidden = true;
  say('');
  refresh();
}
const openNew = () => open({...themes.newTheme(saved()), display_name: '', stops: null}, false);
const openSaved = theme => open(themes.editable({themes: [theme]}).themes[0], true);
function openCopy(source) {
  if (!maySwitch()) return;
  open(themes.copyTheme(source, saved()), false);
  drawTiles();
  $('start').open = false;
  window.scrollTo(0, 0);
}

const maySwitch = () => !isDirty() || window.confirm(`Discard the changes to ${meta.display_name || 'the new theme'}?`);

// ---- Drawing the page --------------------------------------------------------------------------

const ICONS = {
  lock: 'M8 11V8a4 4 0 0 1 8 0v3', open: 'M8 11V7a4 4 0 0 1 7.5-2', grip: 'M5 9h14M5 15h14',
};
const icon = name => svg('svg', {viewBox: '0 0 24 24', 'aria-hidden': 'true'},
  ...(name === 'grip' ? [] : [svg('rect', {x: 5, y: 11, width: 14, height: 9, rx: 2})]), svg('path', {d: ICONS[name]}));

const placeText = item => String(Number((item.at * 100).toFixed(1)));

// The strip beside the bars, with a dot to drag where each color has its place.
function drawStrip(stops) {
  const [strip] = $('strip').children;
  strip.style.background = themes.gradientCss(stops, 'height');
  const {colors} = list();
  const movable = colors.map((_item, index) => index).filter(index => maker.hasPlace(list(), index));
  if ($('strip').children.length !== movable.length + 1) $('strip').replaceChildren(strip, ...movable.map(() => h('b')));
  movable.forEach((index, order) => {
    const dot = $('strip').children[order + 1];
    dot.dataset.index = index;
    dot.style.bottom = `${colors[index].at * 100}%`;
    dot.style.setProperty('--dot', map.css(maker.rgbOf(colors[index])));
  });
}

function drawBands() {
  const {colors} = list();
  // Kept while their number is the same, so a finger on one keeps it.
  if ($('bands').children.length !== colors.length) {
    $('bands').replaceChildren(...colors.map((_color, index) => h('li', {className: 'maker-band', 'data-index': index},
      h('input', {type: 'number', min: '0', max: '100', step: '1', inputMode: 'decimal', 'aria-label': `Place of color ${index + 1}, 0 to 100`}),
      h('button', {type: 'button', className: 'pick'}, h('b'), h('small')),
      h('button', {type: 'button', className: 'lock'}),
      h('button', {type: 'button', className: 'grip'}, icon('grip')))));
  }
  [...$('bands').children].forEach((band, index) => {
    const item = colors[index];
    const rgb = maker.rgbOf(item);
    const [place, pick, lock, grip] = band.children;
    place.value = placeText(item);
    place.readOnly = !maker.hasPlace(list(), index);
    place.tabIndex = place.readOnly ? -1 : 0;
    band.style.background = map.css(rgb);
    band.classList.toggle('on-dark', isDark(rgb));
    band.classList.toggle('chosen', index === chosen);
    pick.setAttribute('aria-pressed', String(index === chosen));
    pick.children[0].textContent = map.nameOf(item);
    pick.children[1].textContent = themes.colorToHex(rgb);
    lock.replaceChildren(icon(item.locked ? 'lock' : 'open'));
    lock.setAttribute('aria-pressed', String(item.locked));
    lock.setAttribute('aria-label', `Lock color ${index + 1}`);
    grip.setAttribute('aria-label', `Move color ${index + 1}: drag, or use the arrow keys`);
  });
  $('stage').style.height = `${Math.max(320, colors.length * BAND_HEIGHT)}px`;
}

let wheel = null; // the page's, once this part has been shown

function drawWheel() {
  if (part.hidden || !wheel) return;
  const {colors} = list();
  const others = colors.map((_item, index) => index).filter(index => index !== chosen);
  wheel.draw([...[...others, chosen].filter(index => colors[index].strength >= 0.08).map(index => // white has no hue
    mark(onRing(colors[index].hue, TRACK), index === chosen ? 'mark-now' : 'mark-part', index === chosen ? 14 : 10,
      maker.rgbOf(colors[index]), String(index + 1))),
  mark(onDisc(color(), maker.DARKEST), 'mark-now', 11, maker.rgbOf(color()))]);
  wheel.paint(Math.round(color().hue) % 360, maker.DARKEST);
  const dot = index => ({rgb: maker.rgbOf(colors[index]), label: String(index + 1)});
  wheel.explain([
    [[dot(0), dot(colors.length - 1)], `The colors of the list, from the ${upBars() ? 'bottom' : 'left'}`],
    [[{rgb: maker.rgbOf(color())}], `Shade of color ${chosen + 1}`],
    ...(colors.some(item => item.strength < 0.08) ? [[[], 'White and gray are only on the disc']] : []),
  ]);
}

const percent = value => `${Math.round(value * 100)} %`;
const SLIDERS = {
  hue: {label: 'Hue', max: 359, read: () => color().hue, text: () => `${Math.round(color().hue) % 360}°`,
    write: hue => maker.recolored(list(), chosen, {hue})},
  strength: {label: 'Strength', max: 100, read: () => color().strength * 100, text: () => percent(color().strength),
    write: value => maker.recolored(list(), chosen, {strength: value / 100})},
  light: {label: 'Light', min: maker.DARKEST * 100, max: 100, read: () => color().light * 100, text: () => percent(color().light),
    write: value => maker.recolored(list(), chosen, {light: value / 100})},
};

function buildSliders() {
  for (const [name, {label, min = 0, max, write}] of Object.entries(SLIDERS)) {
    const input = h('input', {id: `theme-${name}`, type: 'range', min: String(min), max: String(max), step: '1',
      onInput: () => {
        begin();
        during(write(Number(input.value)));
      },
      onChange: finish});
    input.addEventListener('pointercancel', () => { // the page scrolls instead
      if (before) setDraft(before);
      before = null;
    });
    $('sliders').append(h('div', {className: 'field driver-slider', id: `theme-${name}-field`},
      h('div', {className: 'field-head'}, h('label', {className: 'field-label', for: `theme-${name}`}, label),
        h('span', {id: `theme-${name}-value`, className: 'meta'})), input));
  }
}

// Your themes in a folder for each category. This list remembers the closed ones, so a new
// folder is open.
const closed = categoryMemory({memoryKey: 'rgbmatrix.music-fft.closed-theme-folders.v1'});
const folderMemory = {isOpen: key => !closed.isOpen(key), setOpen: (key, open) => closed.setOpen(key, !open), subscribe: closed.subscribe};
let folders = null;

function drawTiles() {
  const pressed = name => (name ? origin !== null && meta?.name === name : origin === null);
  const tile = (name, text, tile_) => h('button', {type: 'button', className: 'maker-tile', 'data-theme-name': name,
    'aria-pressed': String(pressed(name))}, tile_, h('span', {}, text));
  folders?.dispose();
  const groups = themes.groupThemes(saved());
  folders = categoryDisclosures(groups, theme => {
    const badge = h('i', {'aria-hidden': 'true'});
    badge.style.background = themes.gradientCss(theme.stops, theme.axis);
    return tile(theme.name, themes.displayName(theme), badge);
  }, {memory: folderMemory, label: 'Your themes'});
  const holder = origin !== null ? themes.groupOf(groups, meta.name) : null;
  for (const {group, mark: badge} of folders.groups) badge.hidden = group !== holder;
  $('tiles').replaceChildren(tile('', 'New', h('i', {'aria-hidden': 'true'}, '+')), folders.element);
  drawUse();
}

// The button that makes the open theme Color 1.
export function drawUse() {
  const theme = maker.savedTheme(file?.document, meta?.name);
  if (!theme) return;
  const rest = isOpenDirty() ? 'Save the changes to set it as Color 1.' : '';
  const state = host.useState(theme);
  $('use').textContent = state.text;
  $('use').disabled = Boolean(rest) || state.disabled;
  $('use-why').textContent = rest || state.why;
}
const isOpenDirty = () => origin !== null && isDirty();

const listName = index => (index ? `Overflow ${index}` : 'Main');
function drawLists() {
  $('lists').hidden = draft.lists.length < 2;
  $('lists').replaceChildren(...draft.lists.map((_list, index) => {
    const input = h('input', {type: 'radio', name: 'theme-list', value: index, checked: index === at,
      onChange: () => {
        at = index;
        chosen = 0;
        refresh();
        $('lists').querySelectorAll('input')[index].focus();
      }});
    return h('label', {}, input, listName(index));
  }));
}

function refresh() {
  if (!meta) return;
  const shown = list();
  const {colors} = shown;
  const last = colors.length - 1;
  const kept = colors.filter(item => item.locked).length;
  const stops = maker.stopsOf(shown);
  barColors = maker.tableOf(stops, upBars() ? ROWS : COLUMNS).map(map.css);
  if (still) drawBars(1);
  drawStrip(stops);
  drawBands();
  drawWheel();
  drawLists();
  $('count').textContent = `${colors.length} colors${kept ? ` · ${kept} locked` : ''}`;
  const top = upBars() ? 'top' : 'right';
  $('stage-help').textContent = [
    `The numbers say where a color ${shown.steps ? 'starts' : 'is'}, from 0 (${upBars() ? 'bottom' : 'left'}) to 100 (${top}): type one, or drag its dot.`,
    kept === colors.length ? 'All colors are locked, so Generate has nothing to do.' : 'Generate keeps the locked colors.',
    shown.top === 'any' || colors[last].locked ? ''
      : shown.top === 'white' ? `The ${top} color stays white.` : `The ${top} color follows the first.`,
    'The bars are simulated.'].filter(Boolean).join(' ');
  const gray = colors.length < maker.maxColors(shown) ? maker.grayAt(shown) : 0;
  $('gray').hidden = !gray;
  if (gray) $('gray-text').textContent = `Colors ${gray} and ${gray + 1} turn gray where they blend.`;
  $('one-title').textContent = `Color ${chosen + 1} of ${colors.length}: ${map.nameOf(color())}`;
  $('one-place').textContent = chosen === 0 ? (upBars() ? 'bottom of the bars' : 'left side')
    : chosen === last ? (upBars() ? 'top of the bars' : 'right side') : `at ${placeText(color())}`;
  if (document.activeElement !== $('code')) $('code').value = themes.colorToHex(maker.rgbOf(color()));
  for (const [name, {read, text}] of Object.entries(SLIDERS)) {
    $(name).value = String(Math.round(read()));
    $(`${name}-value`).textContent = text();
  }
  const choices = {scheme: shown.scheme, top: shown.top, shades: shown.shades, axis: draft.axis, steps: shown.steps ? 'steps' : 'blend'};
  for (const [name, value] of Object.entries(choices)) {
    part.querySelectorAll(`input[name="theme-${name}"]`).forEach(input => { input.checked = input.value === value; });
  }
  part.querySelector('input[value="steps"]').disabled = !shown.steps && colors.length > themes.MAX_STOPS / 2;
  $('overflow').value = draft.overflow;
  $('overflow-tools').hidden = draft.overflow !== 'own';
  $('overflow-add').disabled = draft.lists.length > themes.MAX_OVERFLOW;
  $('overflow-remove').textContent = `Remove ${listName(at || draft.lists.length - 1)}`;
  $('add').disabled = colors.length >= maker.maxColors(shown);
  $('remove').disabled = colors.length <= themes.MIN_STOPS;
  $('generate').disabled = kept === colors.length;
  $('undo').disabled = !past.length;
  $('redo').disabled = !future.length;
  drawSaving();
}

function drawSaving() {
  if (!part.hidden) document.getElementById('now').textContent = `${meta.display_name || 'New theme'}${origin && isDirty() ? ', with changes to save' : ''}`;
  const usable = Boolean(file) && !file.error;
  $('folder').textContent = themes.categoryLabel(meta.category);
  $('folder').disabled = busy || !usable;
  $('name').placeholder = maker.suggestedName(draft, saved());
  $('save').disabled = busy || !usable || (origin !== null && !isDirty());
  $('saved-tools').hidden = origin === null;
  $('delete').disabled = $('copy').disabled = busy || !usable;
  drawUse();
  $('id').textContent = origin === null ? '' : `ID, which never changes: ${meta.name}`;
}

// ---- The simulated bars ---------------------------------------------------------------------------

const [COLUMNS, ROWS, CELL] = [32, 52, 8];
const FRAME_MS = 45;
const still = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
let barColors = [];
let drawnAt = 0;

function drawBars(seconds) {
  const {width, height} = $('bars');
  const context = $('bars').getContext('2d');
  context.fillStyle = '#04050a';
  context.fillRect(0, 0, width, height);
  maker.simulatedBars(COLUMNS, seconds).forEach((tall, column) => {
    for (let row = 0; row < ROWS; row += 1) {
      context.fillStyle = row < tall * ROWS ? barColors[upBars() ? row : column] : '#10131d';
      context.fillRect(column * CELL + 1, height - (row + 1) * CELL + 1, CELL - 2, CELL - 2);
    }
  });
}
function animate(now) {
  requestAnimationFrame(animate);
  if (part.hidden || now - drawnAt < FRAME_MS || !barColors.length) return;
  drawnAt = now;
  drawBars(now / 1000);
}

// ---- The wheel and the list under a finger ----------------------------------------------------------

let held = null; // 'hue' or 'shade' on the wheel, or a color's index in the list

function drag({x, y}) {
  const change = held === 'shade' ? map.shadeAt(x / DISC, y / DISC, maker.DARKEST)
    // White has no hue to turn, so on the ring it gets some strength.
    : {hue: map.hueAt(x, y), strength: Math.max(0.3, color().strength)};
  during(maker.recolored(list(), chosen, change));
}
const onShades = place => Math.hypot(place.x, place.y) < (DISC + RING_IN) / 2;
// The color whose dot on the ring is at a place, or -1.
function dotAt(place) {
  const [near] = list().colors.map((item, index) => {
    const dot = onRing(item.hue, TRACK);
    const far = Math.hypot(dot.x - CENTER - place.x, dot.y - CENTER - place.y);
    return [item.strength < 0.08 ? Infinity : far - (index === chosen ? 6 : 0), index];
  }).sort((one, other) => one[0] - other[0]);
  return near[0] <= REACH ? near[1] : -1;
}
const picking = {
  grabs: place => (onShades(place) ? isNear(onDisc(color(), maker.DARKEST), place) : dotAt(place) >= 0),
  down(place) {
    begin();
    held = onShades(place) ? 'shade' : 'hue';
    const dot = held === 'hue' ? dotAt(place) : -1;
    if (dot >= 0) { // it only moves when dragged
      chosen = dot;
      refresh();
      return;
    }
    drag(place);
  },
  move(place) {
    if (held) drag(place);
  },
  up: letGo,
};
function letGo() {
  held = null;
  finish();
}

$('bands').addEventListener('click', event => {
  const index = Number(event.target.closest('.maker-band')?.dataset.index ?? -1);
  if (index < 0) return;
  if (event.target.closest('.lock')) changeList(maker.locked(list(), index));
  else {
    chosen = index;
    refresh();
  }
});
// A place typed as a number. It stays between its neighbors.
$('bands').addEventListener('change', event => {
  const {value} = event.target;
  const index = Number(event.target.closest('.maker-band').dataset.index);
  if (value.trim() && Number.isFinite(Number(value))) changeList(maker.placed(list(), index, Number(value) / 100));
  event.target.value = placeText(list().colors[index]);
});
// Or dragged on the strip. Of dots at one place, the way the finger goes says which.
$('strip').addEventListener('pointerdown', event => {
  if (!event.target.dataset.index) return;
  const {at: place} = list().colors[event.target.dataset.index];
  held = {from: event.clientY, place, dots: list().colors.map((_item, index) => index)
    .filter(index => maker.hasPlace(list(), index) && list().colors[index].at === place)};
  if (held.dots.length === 1) [chosen] = held.dots;
  $('strip').setPointerCapture(event.pointerId);
  begin();
  refresh();
});
$('strip').addEventListener('pointermove', event => {
  if (!held?.dots) return;
  const up = held.from - event.clientY;
  if (held.dots.length > 1) {
    if (Math.abs(up) < 3) return;
    held.dots = [up > 0 ? held.dots.at(-1) : held.dots[0]];
  }
  [chosen] = held.dots;
  during(maker.placed(list(), chosen, held.place + up / $('strip').clientHeight));
});
for (const end of ['pointerup', 'pointercancel']) $('strip').addEventListener(end, letGo);
$('bands').addEventListener('pointerdown', event => {
  const grip = event.target.closest('.grip');
  if (!grip) return;
  held = chosen = Number(grip.closest('.maker-band').dataset.index);
  $('bands').setPointerCapture(event.pointerId);
  begin();
  refresh();
});
$('bands').addEventListener('pointermove', event => {
  if (typeof held !== 'number') return;
  const box = $('bands').getBoundingClientRect();
  const count = list().colors.length;
  const to = Math.min(count - 1, Math.max(0, Math.floor((box.bottom - event.clientY) / box.height * count)));
  if (to === held) return;
  const from = held;
  held = chosen = to;
  during(maker.moved(list(), from, to));
});
for (const end of ['pointerup', 'pointercancel']) $('bands').addEventListener(end, letGo);
$('bands').addEventListener('keydown', event => {
  const by = {ArrowUp: 1, ArrowDown: -1}[event.key];
  const band = event.target.closest('.grip')?.closest('.maker-band');
  if (!by || !band) return;
  event.preventDefault();
  const from = Number(band.dataset.index);
  const to = Math.min(list().colors.length - 1, Math.max(0, from + by));
  chosen = to;
  changeList(maker.moved(list(), from, to));
  $('bands').children[to].querySelector('.grip').focus();
});

// ---- Controls ------------------------------------------------------------------------------------------

const DIALS = {any: [70, 150, 235], family: [], neighbors: [-42, 42], opposite: [180], triad: [138, 222], tetrad: [42, 180, 222]};
const TOP_DIALS = {any: DIALS.any, same: [], white: [], neighbors: [42], triad: [138], opposite: [180]};

function buildChoices() {
  const build = (box, name, choices, change, picture = null) => $(box).replaceChildren(...choices.map(([value, label]) =>
    h('label', {className: picture ? 'dial' : ''},
      h('input', {type: 'radio', name: `theme-${name}`, value, onChange: () => act(change(value))}),
      picture ? dial(picture[value], value === 'white') : null, h('span', {}, label))));
  const rule = change => maker.withList(draft, at, change);
  // A scheme and the shades show at once, in the colors that aren't locked.
  build('schemes', 'scheme', maker.SCHEMES, scheme => rule(scheme === 'any' ? {...list(), scheme}
    : maker.generated({...list(), scheme}, {fresh: false})), DIALS);
  build('tops', 'top', maker.TOPS, top => rule(maker.topped({...list(), top})), TOP_DIALS);
  build('shades', 'shades', maker.SHADES, shades => rule(maker.generated({...list(), shades}, {fresh: false})));
  build('axes', 'axis', [['height', 'Up the bars'], ['column', 'Across the panel']], axis => ({...draft, axis}));
  build('steps', 'steps', [['blend', 'Blend'], ['steps', 'Hard steps']], value => rule(maker.withSteps(list(), value === 'steps')));
  $('overflow').replaceChildren(...maker.OVERFLOWS.map(([value, label]) => h('option', {value}, label)));
}

const generate = () => changeList(maker.generated(list()));
$('generate').addEventListener('click', generate);
$('undo').addEventListener('click', () => step(past, future));
$('redo').addEventListener('click', () => step(future, past));
// The space bar generates too, unless it belongs to a control.
document.addEventListener('keydown', event => {
  if (event.key !== ' ' || part.hidden || event.target.closest('input, button, select, summary, a')) return;
  event.preventDefault();
  if (!$('generate').disabled) generate();
});

function insert(index) {
  const next = maker.inserted(list(), index);
  if (next !== list()) chosen = index;
  changeList(next);
}
$('between').addEventListener('click', () => insert(maker.grayAt(list())));
$('add').addEventListener('click', () => insert(Math.min(chosen + 1, list().colors.length - 1)));
$('remove').addEventListener('click', () => {
  const next = maker.removed(list(), chosen);
  chosen = Math.max(0, chosen - 1);
  changeList(next);
});
$('code').addEventListener('change', () => {
  const rgb = themes.parseColorText($('code').value);
  $('code-error').hidden = Boolean(rgb);
  $('code-error').textContent = rgb ? '' : `Not a color. ${themes.COLOR_TEXT_HELP}`;
  if (!rgb) return;
  changeList(maker.recolored(list(), chosen, {rgb}));
  $('code').value = themes.colorToHex(rgb);
});
$('overflow').addEventListener('change', () => act(maker.withOverflow(draft, $('overflow').value)));
$('overflow-add').addEventListener('click', () => {
  at = draft.lists.length;
  chosen = 0;
  act(maker.addedOverflow(draft));
});
$('overflow-remove').addEventListener('click', () => {
  const index = at || draft.lists.length - 1;
  at = 0;
  act(maker.removedOverflow(draft, index));
});
for (const [id, field] of [['name', 'display_name'], ['description', 'description']]) {
  $(id).addEventListener('input', () => {
    meta[field] = themes.nameValue($(id).value);
    drawSaving();
  });
}

$('tiles').addEventListener('click', event => {
  const name = event.target.closest('.maker-tile')?.dataset.themeName;
  if (name === undefined || busy) return;
  if (!maySwitch()) return;
  const theme = maker.savedTheme(file?.document, name);
  if (theme) openSaved(theme);
  else openNew();
  drawTiles();
  window.scrollTo(0, 0); // to the wheel
});
document.getElementById('theme-others').addEventListener('click', () => $('yours').scrollIntoView({block: 'start'}));

// ---- Copies of a theme made of stops ----------------------------------------------------------------------

let sourcesDrawn = null;
function drawSources() {
  sourcesDrawn?.dispose();
  const {sources, excluded} = themes.themeSources(builtins, themes.editable(file?.document).themes);
  sourcesDrawn = categoryDisclosures(themes.groupThemes(sources), source => h('button', {type: 'button', className: 'theme-choice',
    'aria-label': `Copy ${themes.nameWithId(source)}`, onClick: () => openCopy(source)}, badgeTile(source.badge),
  h('span', {className: 'theme-choice-text'}, h('span', {className: 'theme-choice-name'}, source.display_name),
    source.description ? h('span', {className: 'theme-choice-help'}, source.description) : null)), {label: 'Themes to copy'});
  const note = h('p', {className: 'field-help'}, themes.excludedNote(excluded));
  const tip = foldTip('the themes that are missing here', note);
  $('sources').replaceChildren(sourcesDrawn.element,
    ...(tip ? [h('div', {className: 'field-help tip-head'}, h('span', {}, "Some themes can't be copied"), tip)] : []), note);
}
$('use').addEventListener('click', () => {
  say('');
  host.use(maker.savedTheme(file.document, meta.name));
});
$('start').addEventListener('toggle', () => {
  if ($('start').open) drawSources();
});

// ---- The saved file ---------------------------------------------------------------------------------------

// What the page needs again when the file is another one than before.
function took(next) {
  file = next;
  const {error} = file;
  showBanner($('trouble'), error ? `The saved themes can't be used: ${error}. Launches have no custom themes, and nothing can be saved here, until that file is removed.` : '',
    error ? [{label: 'Remove the saved file', onClick: removeFile}] : []);
  drawTiles();
  if ($('start').open) drawSources();
  host.filed();
}

async function working(task, failed) {
  if (busy) return;
  busy = true;
  drawSaving();
  try {
    await task();
  } catch (error) {
    say(`${failed} ${error.message}`, 'error');
  } finally {
    busy = false;
    refresh();
  }
}

async function put(document) {
  took(await api.saveProgramFile(PROGRAM, themes.FILE_NAME, file.revision, document));
  announceThemes();
}

// Saves `documentFrom(the saved document)`. When another page saved first, it goes on top of
// that, unless the open theme is what changed there: then someone has to decide.
async function change(documentFrom) {
  try {
    await put(documentFrom(file.document));
  } catch (error) {
    if (error.status !== 409) throw error;
    took(await api.programFile(PROGRAM, themes.FILE_NAME));
    if (file.error) throw error;
    const now = maker.savedTheme(file.document, meta.name);
    const theirs = now && JSON.stringify(themes.editable({themes: [now]}).themes[0]);
    if (theirs !== origin) {
      origin = theirs;
      throw new Error('This theme was changed on another device meanwhile. Do it again to replace that with yours.', {cause: error});
    }
    await put(documentFrom(file.document));
  }
}

const save = () => working(async () => {
  if (!meta.display_name) {
    meta.display_name = maker.suggestedName(draft, saved());
    $('name').value = meta.display_name;
  }
  const theme = themeNow();
  const problem = maker.problemOf(maker.withTheme(file.document, theme), theme);
  if (problem) {
    say(problem, 'error');
    return;
  }
  await change(document => maker.withTheme(document, theme));
  origin = JSON.stringify(theme);
  baseline = JSON.stringify(theme);
  drawTiles();
  say(`Saved ${theme.display_name}. Layers can pick it now; Evolvi Music shows it from its next launch.`);
}, 'Could not save the theme.');

// Another folder. A theme that was saved goes there at once, without its other changes; a new one
// when it is saved.
async function move() {
  const options = themes.folderOptions([...saved(), meta]);
  const chosen = options.find(([value]) => themes.categoryKey(value) === themes.categoryKey(meta.category))[0];
  const folder = await ask({title: `Folder for ${meta.display_name || 'the new theme'}`, options, chosen, name: '', label: 'New folder', yes: 'Move',
    trouble: text => (!text.trim() ? 'Type a name for the new folder, or tap one above.' : [...text.trim()].length > themes.MAX_CATEGORY ? `Use at most ${themes.MAX_CATEGORY} characters.` : '')});
  if (folder === null || folder === chosen) return;
  const moved = theme => JSON.stringify({...JSON.parse(theme), category: folder});
  if (origin === null) {
    meta.category = folder;
    refresh();
    return;
  }
  working(async () => {
    await change(document => {
      const now = maker.savedTheme(document, meta.name);
      if (!now) throw new Error('It was deleted meanwhile.');
      const theme = {...now, category: folder};
      const next = maker.withTheme(document, theme);
      const problem = maker.problemOf(next, theme);
      if (problem) throw new Error(problem);
      return next;
    });
    meta.category = folder;
    [origin, baseline] = [moved(origin), moved(baseline)];
    drawTiles();
    say(`Moved to ${themes.categoryLabel(folder)}.`);
  }, 'Could not move the theme.');
}
$('folder').addEventListener('click', move);

// What gets the default theme when this one is deleted.
async function usesOf(theme) {
  const [library, catalog] = await Promise.all([api.library(), api.fftCatalog()]).catch(() => []);
  if (!library) return [h('p', {}, 'Layers and scenes that use it get the default theme.')];
  const names = themeUsers(library, theme, catalog.structure);
  return names.length ? [h('p', {}, 'These use it and get the default theme:'), h('ul', {className: 'ask-list'}, ...names.map(one => h('li', {}, one)))]
    : [h('p', {}, 'Nothing saved uses it.')];
}

const remove = async () => {
  const name = meta.display_name || meta.name;
  if (!await ask({title: `Delete theme ${name}?`, body: await usesOf(meta.name), yes: 'Delete'})) return;
  working(async () => {
    await change(document => maker.withoutTheme(document, meta.name));
    openNew();
    drawTiles();
    say(`Deleted ${name}.`);
  }, 'Could not delete the theme.');
};

const removeFile = () => working(async () => {
  took(await api.removeProgramFile(PROGRAM, themes.FILE_NAME));
  announceThemes();
}, 'Could not remove the saved file.');

$('save-form').addEventListener('submit', event => {
  event.preventDefault();
  if (!$('save').disabled) save();
});
$('delete').addEventListener('click', remove);
$('copy').addEventListener('click', () => {
  open(themes.copyTheme(themeNow(), saved()), false); // with the changes that aren't saved
  drawTiles();
});

// Another page changed the themes. An open theme without edits follows.
async function reload() {
  if (busy || !file) return;
  let next;
  try {
    next = await api.programFile(PROGRAM, themes.FILE_NAME);
  } catch (_error) {
    return;
  }
  if (busy || next.revision === file.revision) return;
  took(next);
  if (origin === null || isDirty()) return;
  const theme = maker.savedTheme(file.document, meta.name);
  if (theme) openSaved(theme);
  else openNew();
  drawTiles();
}

// `name`: a saved theme, or a built-in to copy. Any other opens a new one.
function openLinked(name) {
  const theme = maker.savedTheme(file?.document, name);
  const source = builtins.find(item => item.name === name && item.copy_source);
  if (theme) openSaved(theme);
  else if (source) open(themes.copyTheme({...source, ...source.copy_source, display_name: source.name}, saved()), false);
  else openNew();
}

// Loads the saved themes and opens one.
async function start(linked) {
  try {
    const [catalog, snapshot] = await Promise.all([api.fftCatalog().catch(() => null), api.programFile(PROGRAM, themes.FILE_NAME)]);
    const {structure} = catalog || {};
    builtins = (structure?.layers?.length && themes.themeMetadata(structure, structure.layers[0].layer_type)) || [];
    took(snapshot);
  } catch (error) {
    showBanner($('trouble'), `Could not load the saved themes: ${error.message}`,
      [{label: 'Try again', onClick: () => start(linked)}]);
  }
  if (!meta || (origin === null && !isDirty())) openLinked(linked);
  drawTiles();
}

let started = null; // the first load

// The page's other part shows. It still needs the saved themes, for their names.
export function rest() {
  started ||= start('');
  drawTiles();
}
export function setHost(next) {
  host = next;
}
// What a custom theme is called. The running FFT only knows its ID.
export const isGone = id => Boolean(file) && themes.isCustomName(id) && !maker.savedTheme(file.document, id);
export const nameOf = id => {
  const theme = maker.savedTheme(file?.document, id);
  return theme ? themes.displayName(theme) : id;
};

// The part is shown: it takes the wheel, and the first time opens the theme named `linked`.
export function show(pageWheel, linked = '') {
  started ||= start(linked);
  wheel = pageWheel;
  wheel.take(picking);
  document.getElementById('now').textContent = '';
  if (file) drawTiles();
  refresh();
}

// Saves colors the display shows as a new theme, and gives that. What is open here stays.
export async function saveColors(stops) {
  await (started ||= start(''));
  for (let again = false; ; again = true) {
    if (!file || again) took(await api.programFile(PROGRAM, themes.FILE_NAME));
    if (file.error) throw new Error(`The saved themes can't be used: ${file.error}`);
    const theme = maker.themeOfColors(stops, saved());
    const next = maker.withTheme(file.document, theme);
    const problem = maker.problemOf(next, theme);
    if (problem) throw new Error(problem);
    try {
      await put(next);
      return theme;
    } catch (error) {
      if (error.status !== 409 || again) throw error; // another page saved meanwhile: once more
    }
  }
}

// Opens a saved theme, or with no name a new one. False: the changes to the open one were
// kept instead.
export function openTheme(name) {
  if (name && origin !== null && meta.name === name) return true; // with its changes
  if (!maySwitch()) return false;
  openLinked(name);
  drawTiles();
  return true;
}

buildSliders();
buildChoices();
$('name').maxLength = themes.MAX_DISPLAY_NAME;
$('description').maxLength = themes.MAX_DESCRIPTION;
guardLeaving(() => (meta && isDirty() ? 1 : 0));
onThemesSaved(reload);
onShownAgain(reload);
if (!still) requestAnimationFrame(animate);
