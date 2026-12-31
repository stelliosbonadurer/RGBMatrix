// The Color Driver page: steer the color map of a running Music FFT (ADR-0016), or make a
// theme with the same wheel (theme_maker.js).
// What is picked on the wheel is a draft of the whole look, which one small command sends;
// with Live on it goes while the finger moves. What belongs to the structure (the map on
// or off, a layer's part) goes as a whole document, like everything else.

import {api} from './api.js';
import {announceSaved} from './fft_saved_assets.js';
import {CENTER, DISC, RING_IN, createWheel, dial, mark, onDisc, onRing, svg} from './color_wheel.js';
import * as map from './programs/color_map.js';
import {partThemes} from './programs/fft_colors.js';
import {presetBody} from './programs/fft_presets.js';
import {gradientCss} from './programs/fft_themes.js';
import * as maker from './theme_maker.js';
import {h, poll, showBanner, showMessage, stamp} from './ui.js';

const $ = id => document.getElementById(id);
const all = selector => document.querySelectorAll(selector);
const PART_LABELS = {display_color_1: 'Color 1', display_color_2: 'Color 2', display_color_3: 'Color 3', display_color_4: 'Color 4'};
const numberOf = part => part.slice(-1); // color2: 2
const STOPPED = "Music FFT isn't running. Start it, and the color map shows here.";
// Live: one command at most this often, each a short move, so the panel follows evenly.
const LIVE_MS = 100;
const LIVE_SECONDS = 0.12;
const PREVIEW_MS = 150;

let snapshot = null; // the running FFT's, with a color map in its colors
let report = null; // GET or POST /api/v1/runtime/colors
let receivedAt = 0;
let draft = null; // the look picked here and not sent yet
let draftPreview = null; // its parts' colors, from the FFT
let chosen = 0; // the point that taps and shades act on: 0 bottom, 1 top
let busy = false;
let drawing = 0;
const ownThemes = new Map(); // layer name -> the theme it had before it took a part here

const say = (text, tone) => showMessage($('message'), text, tone);
const look = () => draft || report.look;
const free = () => look().top === 'free';
const live = () => $('live').checked;
const way = () => $('way').value;
const timing = () => ({seconds: way() === 'cut' ? 0 : Number($('time').value), way: way()});

// ---- The wheel -----------------------------------------------------------------------

const [POINT_TRACK, PART_TRACK] = [136, 108]; // the bars' two colors outside, the parts inside
// A finger this near a dot takes it. Less for the parts, so the ring outside them stays free.
const [POINT_REACH, PART_REACH] = [20, 16];

const wheel = createWheel($('wheel'), $('marks'), $('legend'));
const steers = () => !$('display').hidden; // or the wheel makes a theme

const elapsedOf = move => move.elapsed + (performance.now() - receivedAt) / 1000;
const moving = move => move.seconds > 0 && elapsedOf(move) < move.seconds;
const moves = () => [report.bottom, report.top, report.turns, report.dim, report.blend];

// The dots that can be dragged: [handle, hue, track].
function handles() {
  const shown = look();
  const top = map.wrap(map.topAngle(shown)) === 0 && !free() ? [] : [['top', map.topPoint(shown).hue, POINT_TRACK]];
  return [...map.partHues(shown).map(([name, hue]) => [name, hue, PART_TRACK]), ...top,
    ['bottom', shown.points[0].hue, POINT_TRACK]];
}

// Whether the bars' top has a dot of its own. White's is only on the disc.
const hasTop = list => look().top === 'white' || list.some(([name]) => name === 'top');

// Where the panel's colors are now, while they aren't where the dots are.
function runningMarks() {
  const [bottom, top, turns] = moves().map(move => map.moveAt(move, elapsedOf(move)).at);
  const dot = (hue, track) => mark(onRing(hue, track), 'mark-running', 5, map.colorAt(hue, 1));
  return [...turns.filter(turn => map.wrap(turn) !== 0).map(turn => dot(bottom.hue + turn, PART_TRACK)),
    dot(top.hue, POINT_TRACK), dot(bottom.hue, POINT_TRACK),
    ...[top, bottom].map(point => mark(onDisc(point), 'mark-running', 4, map.colorOf(point)))];
}

function drawMarks() {
  cancelAnimationFrame(drawing);
  if (report?.source !== 'map' || !steers()) return;
  const shown = look();
  const some = moves().some(moving);
  const list = handles();
  const two = hasTop(list);
  const marks = list.map(([, hue]) => {
    const [from, to] = [onRing(hue, DISC + 3), onRing(hue, RING_IN)];
    return svg('line', {x1: from.x, y1: from.y, x2: to.x, y2: to.y});
  });
  for (const [name, hue, track] of list) {
    const point = name === 'top' ? map.topPoint(shown) : shown.points[0];
    const label = track === PART_TRACK ? numberOf(name) : name === 'top' ? 'T' : '1';
    marks.push(track === PART_TRACK
      ? mark(onRing(hue, track), 'mark-part', 10, map.colorOf({...shown.points[0], hue}), label)
      : mark(onRing(hue, track), 'mark-now', 12, map.colorOf(point), label));
  }
  shown.points.forEach((point, index) => marks.push(
    mark(onDisc(point), 'mark-now', 11, map.colorOf(point), free() ? '1T'[index] : '')));
  // White has no place on the ring: its dot is only on the disc, and stays there.
  if (shown.top === 'white') marks.push(mark(onDisc(map.topPoint(shown)), 'mark-part', 9, [255, 255, 255], 'T'));
  if (some || draft) marks.push(...runningMarks());
  wheel.draw(marks);
  wheel.paint(Math.round(shown.points[free() ? chosen : 0].hue) % 360);
  drawNow();
  if (some && !document.hidden) drawing = requestAnimationFrame(drawMarks);
}

// What the dots are. The letters are the ones drawMarks gives them.
function explain() {
  const shown = look();
  const [bottom] = shown.points;
  const list = handles();
  const two = hasTop(list);
  wheel.explain([
    [[{rgb: map.colorOf(bottom), label: '1'}], two ? 'Color 1, bottom of the bars' : 'Color 1'],
    ...(two ? [[[{rgb: map.colorOf(map.topPoint(shown)), label: 'T'}], 'Color 1, top of the bars']] : []),
    ...list.filter(([, , track]) => track === PART_TRACK).map(([name, hue]) =>
      [[{rgb: map.colorOf({...bottom, hue}), label: numberOf(name)}], `Color ${numberOf(name)}`]),
    ...(free() ? [] : [[[{rgb: map.colorOf(bottom)}], 'Shade of all of them']]),
    ...(draft || moves().some(moving) ? [[[{rgb: map.colorOf(report.bottom.to), small: true}], 'On the panel now']] : []),
  ]);
}

function drawNow() {
  const left = Math.max(...moves().map(move => (moving(move) ? move.seconds - elapsedOf(move) : 0)));
  const text = left > 0 ? `Going to ${map.describe(report.look)}, ${Math.ceil(left)} s left` : map.describe(report.look);
  if ($('now').textContent !== text) $('now').textContent = text;
}

// ---- Picking ---------------------------------------------------------------------------

let held = null; // what the finger moves: a handle, 'tap' for the ring, or 'shade'

function take({x, y}) {
  if (Math.hypot(x, y) < (DISC + RING_IN) / 2) return 'shade';
  const near = handles().map(([name, hue, track]) => {
    const place = onRing(hue, track);
    return [Math.hypot(place.x - CENTER - x, place.y - CENTER - y), name, track === PART_TRACK ? PART_REACH : POINT_REACH];
  }).filter(([far, , reach]) => far <= reach).sort((one, other) => one[0] - other[0]);
  if (!near.length) return 'tap';
  const name = near[0][1];
  if (free() && (name === 'top' || name === 'bottom')) chosen = name === 'top' ? 1 : 0;
  return name;
}

function drag({x, y}) {
  if (held === 'shade') {
    pick(map.withShade(look(), chosen, map.shadeAt(x / DISC, y / DISC)));
    return;
  }
  const handle = held === 'tap' ? ['bottom', 'top'][chosen] : held;
  pick(map.dragged(look(), handle, map.hueAt(x, y)));
}

const same = (one, other) => JSON.stringify(one) === JSON.stringify(other);

function pick(next) {
  draft = same(next, report.look) ? null : next;
  keep();
  if (live()) stream();
  else preview();
  refresh();
}

function forget() {
  draft = draftPreview = null;
  keep();
}

// What is picked and not sent yet stays when the page is left, as long as that run lasts.
const DRAFT_KEY = 'rgbmatrix.color-driver.draft.v1';
function keep() {
  try {
    if (draft && snapshot) localStorage.setItem(DRAFT_KEY, JSON.stringify({run: snapshot.run_id, look: draft}));
    else localStorage.removeItem(DRAFT_KEY);
  } catch { /* Without storage it lasts as long as the page. */ }
}
function takeUp() {
  try {
    const kept = JSON.parse(localStorage.getItem(DRAFT_KEY));
    const fits = kept && String(kept.run) === String(snapshot.run_id) && report.source === 'map' &&
      String(Object.keys(kept.look).sort()) === String(Object.keys(report.look).sort());
    if (fits && !same(kept.look, report.look)) draft = kept.look;
  } catch { /* As if there were none. */ }
}

// The newest look at most every LIVE_MS, while there is one that wasn't sent.
let streaming = false;
async function stream() {
  if (streaming || busy) return;
  streaming = true;
  again = true;
  try {
    while (draft && snapshot) {
      const sent = draft;
      took(await api.steerColors(snapshot.run_id, {do: 'go', look: sent, seconds: LIVE_SECONDS, way: 'around'}));
      if (draft === sent) forget();
      refresh();
      if (draft) await new Promise(done => { setTimeout(done, LIVE_MS); });
    }
  } catch (error) {
    forget();
    say(error.message, 'error');
  } finally {
    streaming = false;
    if (snapshot) refresh();
  }
}

// The draft's own colors in the strips, asked for as it changes.
let previewing = false;
async function preview() {
  if (previewing) return;
  previewing = true;
  try {
    while (draft && draftPreview?.of !== draft && snapshot && !live()) {
      const asked = draft;
      const {preview: colors} = await api.steerColors(snapshot.run_id, {do: 'preview', look: asked});
      if (draft) draftPreview = {of: asked, colors};
      if (snapshot) refresh();
      await new Promise(done => { setTimeout(done, PREVIEW_MS); });
    }
  } catch {
    // The strips stay as they were. Sending the draft says what is wrong.
  } finally {
    previewing = false;
  }
}

// ---- Fine tune -------------------------------------------------------------------------

const point = () => look().points[free() ? chosen : 0];
const signed = (value, old) => (old < 0 ? -value : value);
const SLIDERS = {
  hue: {label: 'Hue', max: 359, read: () => Math.round(point().hue) % 360, text: value => `${value}° ${map.nameOf({hue: value})}`,
    write: value => map.dragged(look(), free() && chosen ? 'top' : 'bottom', value)},
  strength: {label: 'Strength', max: 100, read: () => Math.round(point().strength * 100), text: value => `${value} %`,
    write: value => map.withShade(look(), chosen, {strength: value / 100})},
  light: {label: 'Light', min: map.LIGHT_MIN * 100, max: 100, read: () => Math.round(point().light * 100), text: value => `${value} %`,
    write: value => map.withShade(look(), chosen, {light: value / 100})},
  dim: {label: 'Darker at the bottom', max: 60, host: 'dim-host', read: () => Math.round(look().bottom_dim * 100),
    text: value => (value ? `${value} %` : 'off'), write: value => ({...look(), bottom_dim: value / 100})},
  distance: {label: 'Distance of the colors', min: map.DISTANCE[0], max: map.DISTANCE[1], shown: () => map.hasDistance(look()),
    read: () => Math.round(Math.abs(look().distance)), text: value => `${value}°`,
    write: value => ({...look(), distance: signed(value, look().distance)})},
  top: {label: 'Distance of the top', min: map.DISTANCE[0], max: map.DISTANCE[1], shown: () => map.topHasDistance(look()),
    read: () => Math.round(Math.abs(look().top_distance)), text: value => `${value}°`,
    write: value => ({...look(), top_distance: signed(value, look().top_distance)})},
};

function buildSliders() {
  for (const [name, {label, min = 0, max, write, host = 'sliders'}] of Object.entries(SLIDERS)) {
    const input = h('input', {id: name, type: 'range', min: String(min), max: String(max), step: '1',
      onInput: () => pick(write(Number(input.value)))});
    $(host).append(h('div', {className: 'field driver-slider', id: `${name}-row`},
      h('div', {className: 'field-head'}, h('label', {className: 'field-label', for: name}, label),
        h('span', {id: `${name}-value`, className: 'meta'})), input));
  }
}

// ---- The dials -------------------------------------------------------------------------

const DIAL_LOOK = {distance: 42, complement: false, angles: [-75, 30, 150], top_distance: 42,
  points: [{hue: 0}, {hue: 75}]};

function buildDials() {
  const build = (box, name, list, hands, change) => box.replaceChildren(...list.map(([value, label]) =>
    h('label', {className: 'dial'},
      h('input', {type: 'radio', name, value, onChange: () => pick(change(look(), value))}), dial(hands(value), value === 'white'), h('span', {}, label))));
  build($('schemes'), 'scheme', map.SCHEMES, scheme => map.turnsOf({...DIAL_LOOK, scheme}), map.withScheme);
  build($('tops'), 'top', map.TOPS, top => [map.topAngle({...DIAL_LOOK, top})], map.withTop);
}

// ---- The colors as lines -----------------------------------------------------------------

// What the lines show: the draft's colors once the FFT has sent them, or else the panel's.
const lineColors = () => (draft && draftPreview?.colors) || report.preview;
const percent = place => String(Number((place * 100).toFixed(1)));

function buildLines() {
  $('previews').replaceChildren(...['color1', ...map.PARTS].map(part => h('div', {id: `${part}-row`},
    h('div', {className: 'line-head'}, h('span', {}, `Color ${numberOf(part)}`),
      h('button', {type: 'button', className: 'link-button save-color', 'data-color': part, 'aria-label': `Save Color ${numberOf(part)} as a theme`}, 'Save as theme')),
    h('div', {className: 'line'}, h('i', {id: `preview-${part}`}), ...map.EVEN.map((_place, index) => h('b', {className: index === 1 ? 'half' : ''}))))));
}

function drawLines() {
  const shown = look();
  const own = map.partHues(shown).map(([name]) => name); // the others repeat one of these
  const turns = map.turnsOf(shown);
  for (const [part, stops] of Object.entries(lineColors())) {
    const [strip, ...handles] = $(`preview-${part}`).parentElement.children;
    strip.style.background = gradientCss(stops);
    $(`${part}-row`).hidden = part !== 'color1' && !own.includes(part);
    const turned = part === 'color1' ? 0 : turns[map.PARTS.indexOf(part)];
    map.placeColors(shown).forEach((color, index) => {
      handles[index].style.left = `${shown.blend[index] * 100}%`;
      handles[index].style.setProperty('--dot', map.css(map.colorOf({...color, hue: color.hue + turned})));
    });
  }
  shown.blend.forEach((place, index) => {
    if (document.activeElement !== $(`place-${index}`)) $(`place-${index}`).value = percent(place);
  });
  $('place-even').hidden = map.isEven(shown);
}

// The handle nearest the finger moves. Of some at one place, the way the finger goes says which.
const SAME_PLACE = 2;
let sliding = null;
$('previews').addEventListener('pointerdown', event => {
  if (!event.target.matches('.line b')) return;
  const box = event.target.parentElement.getBoundingClientRect();
  const {blend} = look();
  const far = blend.map(place => Math.abs(box.left + place * box.width - event.clientX));
  const nearest = blend[far.indexOf(Math.min(...far))];
  sliding = {x: event.clientX, wide: box.width, from: look(),
    some: [0, 1, 2].filter(index => Math.abs(blend[index] - nearest) * box.width < SAME_PLACE)};
  $('previews').setPointerCapture(event.pointerId);
});
$('previews').addEventListener('pointermove', event => {
  if (!sliding) return;
  const by = event.clientX - sliding.x;
  if (sliding.some.length > 1) {
    if (Math.abs(by) < 3) return;
    sliding.some = [by > 0 ? sliding.some.at(-1) : sliding.some[0]];
  }
  const [index] = sliding.some;
  // From where the finger began, so that the crossover comes back when an end does.
  const {blend} = map.withPlace(sliding.from, index, sliding.from.blend[index] + by / sliding.wide);
  pick({...look(), blend});
});
for (const end of ['pointerup', 'pointercancel']) $('previews').addEventListener(end, () => { sliding = null; });
map.EVEN.forEach((_place, index) => $(`place-${index}`).addEventListener('change', event => {
  const {value} = event.target;
  if (value.trim() && Number.isFinite(Number(value))) pick(map.withPlace(look(), index, Number(value) / 100));
  event.target.value = percent(look().blend[index]);
}));
$('place-even').addEventListener('click', () => pick({...look(), blend: [...map.EVEN]}));

// A color as its line shows it now, saved at once under a name that says what it looks like.
let savedColor = '';
$('previews').addEventListener('click', async event => {
  const {color} = event.target.dataset;
  if (!color) return;
  const buttons = all('.save-color');
  const stops = lineColors()[color];
  buttons.forEach(button => { button.disabled = true; });
  $('saved-color').hidden = true;
  try {
    const theme = await maker.saveColors(stops);
    savedColor = theme.name;
    $('saved-color-text').textContent = `Saved Color ${numberOf(color)} as ${theme.display_name}. Music FFT shows it from its next launch.`;
    $('saved-color').hidden = false;
    say('');
  } catch (error) {
    say(`Could not save the theme. ${error.message}`, 'error');
  } finally {
    buttons.forEach(button => { button.disabled = false; });
  }
});
$('saved-color-open').addEventListener('click', () => {
  if (maker.openTheme(savedColor)) setMode('theme');
});

// ---- Drawing the page ------------------------------------------------------------------

function refresh() {
  const on = report?.source === 'map';
  $('driver').hidden = !on;
  $('off').hidden = on || !snapshot;
  $('match').hidden = !snapshot;
  if (steers()) {
    $('turn-off').hidden = $('live-row').hidden = !on;
    wheel.setUsable(on);
    if (!on) {
      $('now').textContent = snapshot ? 'The colors come from a theme' : 'Nothing to steer now';
      $('go-bar').hidden = true;
      wheel.draw([]);
      wheel.explain([]);
      wheel.paint(250);
    }
  }
  if (!snapshot) return;
  const shown = look();
  if (!free()) chosen = 0;
  for (const [name, {read, text, shown: isShown}] of Object.entries(SLIDERS)) {
    const value = read();
    $(name).value = String(value);
    $(`${name}-value`).textContent = text(value);
    $(`${name}-row`).hidden = isShown ? !isShown() : false;
  }
  all('input[name="scheme"]').forEach(input => { input.checked = input.value === shown.scheme; });
  all('input[name="top"]').forEach(input => { input.checked = input.value === shown.top; });
  $('complement').checked = shown.complement;
  $('complement-row').hidden = !map.hasComplement(shown);
  $('which').hidden = !free();
  all('input[name="which"]').forEach((input, index) => { input.checked = index === chosen; });
  $('time').disabled = way() === 'cut';
  $('go-bar').hidden = !on || !draft || live() || !steers();
  $('go').disabled = $('undo').disabled = busy;
  $('go').textContent = draft ? `Transition: ${map.describe(draft)}` : '';
  for (const button of all('[data-nudge], #home, #turn-on, #turn-off, #save')) button.disabled = busy;
  drawLines();
  drawMarks();
  if (on && steers()) explain();
}

function drawLayers() {
  const {structure} = snapshot;
  const layers = map.partLayers(structure);
  const parts = partThemes(structure);
  $('unused').hidden = layers.some(layer => parts.includes(layer.theme));
  $('layers').replaceChildren(...layers.map(layer => {
    if (!parts.includes(layer.theme)) ownThemes.set(layer.name, layer.theme);
    const own = ownThemes.get(layer.name);
    const id = `layer-${layer.index}`;
    const select = h('select', {id, onChange: () => send({layer: layer.index, theme: select.value})},
      parts.map(part => h('option', {value: part}, PART_LABELS[part] || part)),
      own ? h('option', {value: own}, `Its own theme: ${own}`) : null);
    select.value = layer.theme;
    return h('div', {className: 'field layer-part-row'}, h('label', {className: 'field-label', for: id}, layer.name), select);
  }));
  if (!layers.length) $('layers').append(h('p', {className: 'meta'}, 'No bars layer is showing.'));
}

// ---- Talking to the running FFT --------------------------------------------------------

function took(next) {
  report = next;
  receivedAt = performance.now();
  stamp($('last-updated'));
}

function gone(text) {
  snapshot = report = null; // what is picked waits: the phone may only have lost the network
  showBanner($('stopped'), text);
  refresh();
}

let first = true;
let again = false; // an answer that came during a send is out of date
async function load() {
  if (busy || streaming) return;
  again = false;
  try {
    if (!snapshot) { // asked first, as a stopped FFT answers the next one with an error
      const status = await api.status();
      if (status.visualization_id !== 'fft' || status.state !== 'running') {
        gone(STOPPED);
        return;
      }
    }
    const next = await api.runtimeColors();
    if (busy || again) return;
    if (!next.preview) throw Object.assign(new Error(), {code: 'unsupported'});
    if (!snapshot || next.revision !== report?.revision || next.run_id !== report?.run_id) {
      const read = await api.runtime();
      if (busy || again) return;
      snapshot = read;
      took(next);
      drawLayers();
    } else took(next);
    if (first) takeUp();
    first = false;
    showBanner($('stopped'), '');
    if (draft && !live() && !draftPreview) preview();
    refresh();
  } catch (error) {
    if (error.status === 0) gone(error.message);
    else gone(STOPPED);
  }
}

async function working(task) {
  if (busy) return false;
  busy = true;
  again = true;
  refresh();
  try {
    await task();
    say('');
    return true;
  } catch (error) {
    say(error.code === 'revision_conflict' || error.code === 'stale_run'
      ? 'Music FFT was changed elsewhere meanwhile. This page shows it now; try again.' : error.message, 'error');
    return false;
  } finally {
    busy = false;
    if (snapshot) refresh();
  }
}

// One steering command. It acts at once.
const steer = command => working(async () => took(await api.steerColors(snapshot.run_id, command)));

// A change of the structure: the map on or off, or a layer's part.
async function send(change) {
  const done = await working(async () => {
    snapshot = await api.runtimeAction(snapshot.run_id, snapshot.revision, 'structure.set',
      map.changedDocument(snapshot.structure, change));
    took(await api.runtimeColors());
  });
  if (!done) await load(); // someone else's change, or this one refused: show what runs
  if (snapshot) {
    drawLayers();
    refresh();
  }
}

async function saveScene(event) {
  event.preventDefault();
  const name = $('scene-name').value.trim();
  if (!name) {
    say('Give the scene a name first.', 'error');
    return;
  }
  const {output_backend: backend, layers, colors} = snapshot.structure;
  const saved = await working(() => api.createPreset(presetBody({
    name, backend, layers, colors: {...colors, ...report.look},
  })));
  if (!saved) return;
  announceSaved('presets');
  $('scene-name').value = '';
  say(`Saved ${name}. Load it under Scenes on Music FFT.`);
}

// ---- Start -----------------------------------------------------------------------------

$('time').append(...map.TIMES.map(([seconds, label]) => h('option', {value: seconds}, label)));
$('time').value = '3';
buildSliders();
buildDials();
buildLines();

const steering = {
  down(place) {
    if (!report) return;
    held = take(place);
    if (held === 'tap' || held === 'shade') drag(place); // a dot only moves when dragged
    else refresh();
  },
  move(place) {
    if (held && report) drag(place);
  },
  up() {
    held = null;
  },
};

// The page has two uses for the wheel: the display's colors, and making a theme.
function setMode(mode, linked) {
  const making = mode === 'theme';
  all('input[name="mode"]').forEach(input => { input.checked = input.value === mode; });
  $('theme').hidden = !making;
  $('display').hidden = making;
  $('theme-others').hidden = !making;
  $('turn-off').hidden = $('live-row').hidden = $('go-bar').hidden = true;
  if (making) maker.show(wheel, linked);
  else {
    wheel.take(steering);
    refresh();
  }
}
all('input[name="mode"]').forEach(input => input.addEventListener('change', () => setMode(input.value)));

$('way').addEventListener('change', refresh);
$('live').addEventListener('change', () => {
  if (live()) stream(); // what was picked before goes too
  refresh();
});
$('complement').addEventListener('change', () => pick({...look(), complement: $('complement').checked}));
all('input[name="which"]').forEach((input, index) => input.addEventListener('change', () => {
  chosen = index;
  refresh();
}));
$('undo').addEventListener('click', () => {
  forget();
  refresh();
});
$('go').addEventListener('click', async () => {
  const sent = draft;
  if (await steer({do: 'go', look: sent, ...timing()}) && draft === sent) forget();
  refresh();
});
for (const button of all('[data-nudge]')) {
  button.addEventListener('click', () => {
    forget();
    steer({do: 'nudge', point: free() ? ['bottom', 'top'][chosen] : 'both', kind: button.dataset.nudge, ...timing()});
  });
}
$('home').addEventListener('click', () => {
  forget();
  steer({do: 'home', ...timing()});
});
$('turn-on').addEventListener('click', () => send({colors: {source: 'map'}}));
// The theme keeps the scheme that was steered.
$('turn-off').addEventListener('click', () => {
  const {scheme, distance, complement, angles} = report.look;
  forget();
  send({colors: {source: 'theme', scheme, distance, complement, angles}});
});
$('save-form').addEventListener('submit', saveScene);

async function start() {
  const linked = window.location.hash.slice(1); // a theme's name, or `themes`
  setMode(linked ? 'theme' : 'display', linked);
  await load();
  if (!linked && !snapshot) setMode('theme'); // nothing runs to be steered
  poll(1000, load);
}
start();
