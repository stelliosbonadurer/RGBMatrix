// The Color Driver page (ADR-0016): steer the color map of a running Music FFT.
// What is picked on the wheel is a draft of the whole look, which one small command sends;
// with Live on it goes while the finger moves. What belongs to the structure (the map on
// or off, a layer's part) goes as a whole document, like everything else.

import {api} from './api.js';
import {announceSaved} from './fft_saved_assets.js';
import * as map from './programs/color_map.js';
import {partThemes} from './programs/fft_colors.js';
import {presetBody} from './programs/fft_presets.js';
import {h, poll, showBanner, showMessage, stamp} from './ui.js';

const $ = id => document.getElementById(id);
const all = selector => document.querySelectorAll(selector);
const SVG = 'http://www.w3.org/2000/svg';
const PART_LABELS = {display_main: 'Main', display_support: 'Support', display_accent: 'Accent', display_accent2: 'Accent 2'};
const PART_MARKS = {support: 'S', accent: 'A', accent2: '2'};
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

const SIZE = 320;
const CENTER = SIZE / 2;
const [RING_OUT, RING_IN, DISC] = [152, 92, 82]; // radii
const [POINT_TRACK, PART_TRACK] = [136, 108]; // the bars' two colors outside, the parts inside
// A finger this near a dot takes it. Less for the parts, so the ring outside them stays free.
const [POINT_REACH, PART_REACH] = [20, 16];
const STEPS = 32; // of strength and of light on the disc

function paintRing(context) {
  const image = context.createImageData(SIZE, SIZE);
  const table = Array.from({length: 360}, (_item, hue) => map.colorAt(hue, 1));
  for (let y = 0; y < SIZE; y += 1) {
    for (let x = 0; x < SIZE; x += 1) {
      const [dx, dy] = [x + 0.5 - CENTER, y + 0.5 - CENTER];
      const far = Math.hypot(dx, dy);
      const edge = Math.min(RING_OUT - far, far - RING_IN) + 0.5; // smooth rims
      if (edge > 0) image.data.set([...table[map.hueAt(dx, dy)], 255 * Math.min(1, edge)], (y * SIZE + x) * 4);
    }
  }
  return image;
}

// Each pixel of the disc: where it is among the STEPS, worked out once.
function discPlaces() {
  const places = [];
  for (let y = -DISC; y < DISC; y += 1) {
    for (let x = -DISC; x < DISC; x += 1) {
      const edge = DISC - Math.hypot(x + 0.5, y + 0.5) + 0.5;
      if (edge <= 0) continue;
      const {strength, light} = map.shadeAt((x + 0.5) / DISC, (y + 0.5) / DISC);
      places.push([((CENTER + y) * SIZE + CENTER + x) * 4, strength * STEPS,
        (light - map.LIGHT_MIN) / (1 - map.LIGHT_MIN) * STEPS, 255 * Math.min(1, edge)]);
    }
  }
  return places;
}

let wheelImage = null;
let places = null;
let discHue = null;

function paintWheel(hue) {
  if (hue === discHue) return;
  discHue = hue;
  const context = $('wheel').getContext('2d');
  wheelImage ||= paintRing(context);
  places ||= discPlaces();
  const table = Array.from({length: STEPS + 1}, (_item, strength) => Array.from({length: STEPS + 1}, (_other, light) =>
    map.colorAt(hue, strength / STEPS, map.LIGHT_MIN + (1 - map.LIGHT_MIN) * light / STEPS)));
  for (const [at, strength, light, alpha] of places) {
    const [s, l] = [Math.min(STEPS - 1, Math.floor(strength)), Math.min(STEPS - 1, Math.floor(light))];
    const [ps, pl] = [strength - s, light - l];
    for (let channel = 0; channel < 3; channel += 1) {
      wheelImage.data[at + channel] = (table[s][l][channel] * (1 - pl) + table[s][l + 1][channel] * pl) * (1 - ps) +
        (table[s + 1][l][channel] * (1 - pl) + table[s + 1][l + 1][channel] * pl) * ps;
    }
    wheelImage.data[at + 3] = alpha;
  }
  context.putImageData(wheelImage, 0, 0);
}

function svg(name, attributes, ...children) {
  const element = document.createElementNS(SVG, name);
  for (const [key, value] of Object.entries(attributes)) element.setAttribute(key, value);
  element.append(...children);
  return element;
}

const spot = ({x, y}, radius) => ({x: CENTER + x * radius, y: CENTER + y * radius});
const onRing = (hue, track) => spot(map.placeOnRing(hue), track);
const onDisc = point => spot(map.placeOnDisc(point), DISC);

function mark({x, y}, className, radius, [r, g, b], label = '') {
  const circle = svg('circle', {r: radius});
  circle.style.fill = map.css([r, g, b]);
  const dark = 0.3 * r + 0.6 * g + 0.1 * b < 90;
  const text = label ? [svg('text', {dy: '0.35em', class: dark ? 'on-dark' : ''}, label)] : [];
  return svg('g', {class: className, transform: `translate(${x.toFixed(1)} ${y.toFixed(1)})`}, circle, ...text);
}

const elapsedOf = move => move.elapsed + (performance.now() - receivedAt) / 1000;
const moving = move => move.seconds > 0 && elapsedOf(move) < move.seconds;
const moves = () => [report.bottom, report.top, report.turns];

// The dots that can be dragged: [handle, hue, track].
function handles() {
  const shown = look();
  const top = map.wrap(map.topAngle(shown)) === 0 && !free() ? [] : [['top', map.topPoint(shown).hue, POINT_TRACK]];
  return [...map.partHues(shown).map(([name, hue]) => [name, hue, PART_TRACK]), ...top,
    ['bottom', shown.points[0].hue, POINT_TRACK]];
}

// Where the panel's colors are now, while they aren't where the dots are.
function runningMarks() {
  const [bottom, top, turns] = moves().map(move => map.moveAt(move, elapsedOf(move)).at);
  const middle = (bottom.hue + top.hue) / 2;
  const dot = (hue, track) => mark(onRing(hue, track), 'mark-running', 5, map.colorAt(hue, 1));
  return [...turns.filter(turn => map.wrap(turn) !== 0).map(turn => dot(middle + turn, PART_TRACK)),
    dot(top.hue, POINT_TRACK), dot(bottom.hue, POINT_TRACK),
    ...[top, bottom].map(point => mark(onDisc(point), 'mark-running', 4, map.colorOf(point)))];
}

function drawMarks() {
  cancelAnimationFrame(drawing);
  if (report?.source !== 'map') {
    $('marks').replaceChildren();
    return;
  }
  const shown = look();
  const some = moves().some(moving);
  const list = handles();
  const two = list.some(([name]) => name === 'top');
  const marks = list.map(([, hue]) => {
    const [from, to] = [onRing(hue, DISC + 3), onRing(hue, RING_IN)];
    return svg('line', {x1: from.x, y1: from.y, x2: to.x, y2: to.y});
  });
  for (const [name, hue, track] of list) {
    const point = name === 'top' ? map.topPoint(shown) : shown.points[0];
    const label = PART_MARKS[name] || (two ? name[0].toUpperCase() : 'M');
    marks.push(track === PART_TRACK
      ? mark(onRing(hue, track), 'mark-part', 10, map.colorAt(hue, 0.75), label)
      : mark(onRing(hue, track), 'mark-now', 12, map.colorOf(point), label));
  }
  shown.points.forEach((point, index) => marks.push(
    mark(onDisc(point), 'mark-now', 11, map.colorOf(point), free() ? 'BT'[index] : '')));
  // White has no place on the ring: its dot is only on the disc, and stays there.
  if (shown.top === 'white') marks.push(mark(onDisc(map.topPoint(shown)), 'mark-part', 9, [255, 255, 255], 'T'));
  if (some || draft) marks.push(...runningMarks());
  $('marks').replaceChildren(...marks);
  paintWheel(Math.round(shown.points[free() ? chosen : 0].hue) % 360);
  drawNow();
  if (some && !document.hidden) drawing = requestAnimationFrame(drawMarks);
}

function drawNow() {
  const left = Math.max(...moves().map(move => (moving(move) ? move.seconds - elapsedOf(move) : 0)));
  const text = left > 0 ? `Going to ${map.describe(report.look)}, ${Math.ceil(left)} s left` : map.describe(report.look);
  if ($('now').textContent !== text) $('now').textContent = text;
}

// ---- Picking ---------------------------------------------------------------------------

let held = null; // what the finger moves: a handle, 'tap' for the ring, or 'shade'

function placeOf(event) {
  const box = $('wheel').getBoundingClientRect();
  const scale = SIZE / box.width;
  return {x: (event.clientX - box.left) * scale - CENTER, y: (event.clientY - box.top) * scale - CENTER};
}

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
  if (live()) stream();
  else preview();
  refresh();
}

function forget() {
  draft = draftPreview = null;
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
  distance: {label: 'Distance of the parts', min: map.DISTANCE[0], max: map.DISTANCE[1], shown: () => map.hasDistance(look()),
    read: () => Math.round(Math.abs(look().distance)), text: value => `${value}°`,
    write: value => ({...look(), distance: signed(value, look().distance)})},
  top: {label: 'Distance of the top', min: map.DISTANCE[0], max: map.DISTANCE[1], shown: () => map.topHasDistance(look()),
    read: () => Math.round(Math.abs(look().top_distance)), text: value => `${value}°`,
    write: value => ({...look(), top_distance: signed(value, look().top_distance)})},
};

function buildSliders() {
  $('sliders').replaceChildren(...Object.entries(SLIDERS).map(([name, {label, min = 0, max, write}]) => {
    const input = h('input', {id: name, type: 'range', min: String(min), max: String(max), step: '1',
      onInput: () => pick(write(Number(input.value)))});
    return h('div', {className: 'field driver-slider', id: `${name}-row`},
      h('div', {className: 'field-head'}, h('label', {className: 'field-label', for: name}, label),
        h('span', {id: `${name}-value`, className: 'meta'})), input);
  }));
}

// ---- The dials -------------------------------------------------------------------------

// A small wheel with the main color at the top and a hand to each other one.
function dial(hands, white = false) {
  const at = degrees => ({x: 17 + 11 * Math.sin(degrees * Math.PI / 180), y: 17 - 11 * Math.cos(degrees * Math.PI / 180)});
  return svg('svg', {viewBox: '0 0 34 34', 'aria-hidden': 'true'}, svg('circle', {class: 'rim', cx: 17, cy: 17, r: 15}),
    ...[0, ...hands].flatMap((degrees, index) => {
      const {x, y} = at(degrees);
      return [svg('line', {x1: 17, y1: 17, x2: x, y2: y}), svg('circle', {cx: x, cy: y, r: index ? 2.6 : 3.8})];
    }), ...(white ? [svg('circle', {class: 'white', cx: 17, cy: 17, r: 5})] : []));
}

const DIAL_LOOK = {distance: 42, complement: false, angles: [-75, 30, 150], top_distance: 42,
  points: [{hue: 0}, {hue: 75}]};

function buildDials() {
  const build = (box, name, list, hands, change) => box.replaceChildren(...list.map(([value, label]) =>
    h('label', {className: 'dial'},
      h('input', {type: 'radio', name, value, onChange: () => pick(change(look(), value))}), dial(hands(value), value === 'white'), h('span', {}, label))));
  build($('schemes'), 'scheme', map.SCHEMES, scheme => map.turnsOf({...DIAL_LOOK, scheme}), map.withScheme);
  build($('tops'), 'top', map.TOPS, top => [map.topAngle({...DIAL_LOOK, top})], map.withTop);
}

// ---- Drawing the page ------------------------------------------------------------------

function refresh() {
  const on = report?.source === 'map';
  $('driver').hidden = !on;
  $('off').hidden = on || !snapshot;
  $('match').hidden = !snapshot;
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
  $('go-bar').hidden = !draft || live();
  $('go').disabled = $('undo').disabled = busy;
  $('go').textContent = draft ? `Transition: ${map.describe(draft)}` : '';
  for (const button of all('[data-nudge], #home, #turn-on, #turn-off, #save')) button.disabled = busy;
  const colors = (draft && draftPreview?.colors) || report.preview;
  for (const [part, strip] of Object.entries(colors)) {
    $(`preview-${part}`).style.background = `linear-gradient(90deg, ${strip.map(map.css).join(', ')})`;
  }
  $('preview-accent2').hidden = $('accent2-label').hidden = same(colors.accent, colors.accent2);
  drawMarks();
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
  snapshot = report = null;
  forget();
  showBanner($('stopped'), text);
  refresh();
}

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
    showBanner($('stopped'), '');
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

const wheel = $('wheel');
wheel.addEventListener('pointerdown', event => {
  if (!report) return;
  wheel.setPointerCapture(event.pointerId);
  const place = placeOf(event);
  held = take(place);
  if (held === 'tap' || held === 'shade') drag(place); // a dot only moves when dragged
  else refresh();
});
wheel.addEventListener('pointermove', event => {
  if (held && report && wheel.hasPointerCapture(event.pointerId)) drag(placeOf(event));
});
for (const end of ['pointerup', 'pointercancel']) wheel.addEventListener(end, () => { held = null; });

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

poll(1000, load);
load();
