// The Color Driver page: set the shared colors of a running Evolvi Music, or make a theme with the
// same wheel (theme_maker.js). Color 1 comes from the color map, which is steered on the wheel
// (ADR-0016), or from a theme, such as one of the saved ones the page lists.
// What is picked on the wheel is a draft of the whole look, which one small command sends;
// with Live on it goes while the finger moves. What belongs to the structure (Color 1's
// theme, a layer's theme) goes as a whole document, like everything else.

import {api} from './api.js';
import {createQuickChange} from './fft_quick_change.js';
import {createThemeList, createThemePicker} from './fft_theme_picker.js';
import {CENTER, DISC, RING_IN, createTrail, createWheel, dial, isNear, mark, onDisc, onRing, svg} from './color_wheel.js';
import {createMoods} from './color_moods.js';
import {createMusic} from './color_music.js';
import * as map from './programs/color_map.js';
import {descriptorFor, isShown, lockedNames, settingParameter} from './programs/fft.js';
import {colorsDescriptor, layerThemes, partName, partThemes, plainChoices, plainMetadata, reconcileColors, takesPart} from './programs/fft_colors.js';
import {alike} from './programs/fft_moods.js';
import {QUESTION, needsSong} from './programs/fft_song.js';
import * as fftThemes from './programs/fft_themes.js';
import * as maker from './theme_maker.js';
import {createField, foldLongHelp, h, poll, showBanner, showMessage, stamp, wireTips} from './ui.js';

const $ = id => document.getElementById(id);
const all = selector => document.querySelectorAll(selector);
foldLongHelp();
wireTips();
const numberOf = part => part.slice(-1); // color2: 2
const STOPPED = "Evolvi Music isn't running. Start it, and the Mood Colors show here.";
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

const say = (text, tone) => showMessage($('message'), text, tone);
const themed = () => report.source !== 'map';
const look = () => (themed() ? {...report.look, ...keptOf(shared())} : draft || report.look);
const free = () => look().top === 'free';
const live = () => $('live').checked;
const way = () => $('way').value;
const timing = () => ({seconds: way() === 'cut' ? 0 : Number($('time').value), way: way()});

// ---- The wheel -----------------------------------------------------------------------

const [POINT_TRACK, PART_TRACK] = [136, 108]; // the bars' two colors outside, the parts inside
// A finger this near a dot takes it. Less for the parts, so the ring outside them stays free.
const [POINT_REACH, PART_REACH] = [20, 16];

const wheel = createWheel($('wheel'), $('marks'), $('legend'));
const trail = createTrail(); // of Color 1, while the music moves it or it drifts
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

// Where the panel's colors are now, with what the music does, while they aren't where the dots are.
function runningMarks() {
  const shift = music.shiftNow();
  const [first, last, turns] = moves().map(move => map.moveAt(move, elapsedOf(move)).at);
  const [bottom, top] = [map.shifted(first, shift), map.shifted(last, shift)];
  const dot = (hue, track) => mark(onRing(hue, track), 'mark-running', 5, map.colorAt(hue, 1));
  return [...turns.filter(turn => map.wrap(turn) !== 0).map(turn => dot(bottom.hue + turn, PART_TRACK)),
    dot(top.hue, POINT_TRACK), dot(bottom.hue, POINT_TRACK),
    ...[top, bottom].map(point => mark(onDisc(point), 'mark-running', 4, map.colorOf(point)))];
}

// One reading of it for each report.
function drawTrail() {
  if (report?.source !== 'map' || !music.isOn()) trail.clear();
  else trail.add(map.moveAt(report.bottom, elapsedOf(report.bottom)).at.hue + report.shift.hue);
}

function drawMarks() {
  cancelAnimationFrame(drawing);
  if (report?.source !== 'map' || !steers()) return;
  const shown = look();
  const some = moves().some(moving) || music.gliding();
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
  // A white top keeps the bottom's hue: its dot is only on the disc, as far as it is white.
  if (shown.top === 'white') marks.push(mark(onDisc(map.topPoint(shown)), 'mark-part', 9, map.colorOf(map.topPoint(shown)), 'T'));
  if (moves().some(moving) || draft) marks.push(...runningMarks());
  else if (music.isOn()) marks.unshift(...runningMarks()); // under the dots, which they seldom leave far
  wheel.draw([trail.group, ...marks]);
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
    ...(draft || music.isOn() || moves().some(moving) ? [[[{rgb: map.colorOf(report.bottom.to), kind: 'small'}], 'On the panel now']] : []),
    ...(music.isOn() ? [[[{rgb: [255, 255, 255], kind: 'line'}], 'Where Color 1 was in the last 30 seconds, the newest outside']] : []),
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
  if (themed()) {
    setShared(keptOf(next), 200); // a slider may still be moving
    return;
  }
  // While a command is on its way, the report is of before it: the old look is a pick then.
  draft = !busy && !streaming && same(next, report.look) ? null : next;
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
  white: {label: 'White at the top', min: 10, max: 100, host: 'dim-host', shown: () => look().top === 'white',
    read: () => Math.round(look().top_white * 100), text: value => `${value} %`, write: value => ({...look(), top_white: value / 100})},
  dim: {label: 'Darker at the bottom', max: 60, host: 'dim-host', read: () => Math.round(look().bottom_dim * 100),
    text: value => (value ? `${value} %` : 'off'), write: value => ({...look(), bottom_dim: value / 100})},
  distance: {label: 'Angle', host: 'angle-host', min: map.DISTANCE[0], max: map.DISTANCE[1], shown: () => map.hasDistance(look()),
    read: () => Math.round(Math.abs(look().distance)), text: value => `${value}°`,
    write: value => ({...look(), distance: signed(value, look().distance)})},
  top: {label: 'Angle of the top', min: map.DISTANCE[0], max: map.DISTANCE[1], shown: () => map.topHasDistance(look()),
    read: () => Math.round(Math.abs(look().top_distance)), text: value => `${value}°`,
    write: value => ({...look(), top_distance: signed(value, look().top_distance)})},
};

function buildSliders() {
  for (const [name, {label, min = 0, max, write, host = 'sliders'}] of Object.entries(SLIDERS)) {
    const input = h('input', {id: name, type: 'range', min: String(min), max: String(max), step: '1',
      onInput: () => pick(write(Number(input.value)))});
    // A swipe that scrolls the page may have moved it first: then it goes back.
    let from = null;
    input.addEventListener('pointerdown', () => { from = look(); });
    input.addEventListener('pointercancel', () => {
      if (!same(look(), from)) pick(from);
    });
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
const lineColors = () => (themed()
  ? Object.fromEntries(map.partStops({...shared(), source: 'theme'}, sharedTheme()?.badge || [])
    .map((stops, index) => [`color${index + 1}`, stops]))
  : (draft && draftPreview?.colors) || (!draft && report.shown) || report.preview);
const percent = place => String(Number((place * 100).toFixed(1)));

const COLORS = ['color1', ...map.PARTS];
const SHARED = 'linked'; // the numbers of the linked colors, beside each other's own
const CHAIN = 'M10 13a5 5 0 0 0 7.5.5l3-3a5 5 0 0 0-7-7l-1.8 1.7M14 11a5 5 0 0 0-7.5-.5l-3 3a5 5 0 0 0 7 7l1.8-1.7';
const BROKEN = 'm18.8 12.3 1.8-1.8a5 5 0 0 0-7.1-7l-1.7 1.7M5.2 11.8l-1.8 1.7a5 5 0 0 0 7.1 7.1l1.7-1.7M8 2v3M2 8h3M16 19v3M19 16h3';
const listOf = (names, word = 'and') => (names.length < 2 ? names.join('') : `${names.slice(0, -1).join(', ')} ${word} ${names.at(-1)}`);
const linkedParts = () => [0, 1, 2, 3].filter(part => map.isLinked(look(), part));
// The part whose places a block of numbers has. The linked ones share them, so any does.
const partOf = key => (key === SHARED ? linkedParts()[0] : Number(key));

function placesBlock(key, name) {
  const input = (label, index) => h('label', {}, `${label} `, h('input', {type: 'number', min: '0', max: '100', step: '1',
    inputmode: 'decimal', 'aria-label': `${name}: ${label.toLowerCase()}`, 'data-place': index}));
  // Backquotes: with others test_web_pages reads the word before them as an import.
  return h('div', {className: 'places', 'data-places': key, role: 'group', 'aria-label': name},
    h('div', {className: 'line-places'}, input('Solid up to', 0), input('Crossover at', 1), input(`Solid from`, 2)),
    h('button', {type: 'button', className: 'link-button', 'data-even': ''}, 'Even blend'));
}

function buildLines() {
  $('previews').replaceChildren(...COLORS.map((color, part) => {
    const name = `Color ${part + 1}`;
    return h('div', {id: `${color}-row`, className: 'color-row'},
      h('div', {className: 'line-head'}, h('span', {}, name),
        h('button', {type: 'button', className: 'chain', 'data-chain': part},
          svg('svg', {viewBox: '0 0 24 24', 'aria-hidden': 'true'}, svg('path', {}))),
        h('label', {className: 'line-gradient'}, 'Gradient',
          h('input', {type: 'checkbox', className: 'switch', 'data-gradient': part, 'aria-label': `${name}: Gradient`})),
        h('button', {type: 'button', className: 'link-button save-color', 'data-color': color, 'aria-label': `Save ${name} as a theme`}, 'Save as theme')),
      h('div', {className: 'line', 'data-part': part}, h('i', {id: `preview-${color}`}), ...map.EVEN.map((_place, index) => h('b', {className: index === 1 ? 'half' : ''}))),
      placesBlock(part, name));
  }));
  $('linked-places').replaceChildren(h('p', {className: 'line-head', id: 'linked-names'}), placesBlock(SHARED, 'Linked colors'));
}

function drawLines() {
  const shown = look();
  const angles = [0, ...map.turnsOf(shown)];
  const linked = linkedParts();
  Object.values(lineColors()).forEach((stops, part) => {
    const row = $(`${COLORS[part]}-row`);
    const [strip, ...handles] = row.querySelector('.line').children;
    strip.style.background = fftThemes.gradientCss(stops);
    row.querySelector('.save-color').hidden = themed() && !sharedTheme()?.copy_source;
    const isLinked = linked.includes(part);
    const chain = row.querySelector('.chain');
    chain.setAttribute('aria-pressed', String(isLinked));
    chain.setAttribute('aria-label', `Color ${part + 1}: linked to the others`);
    chain.title = isLinked ? 'Linked: changes with the other linked colors' : 'Not linked: has settings of its own';
    chain.querySelector('path').setAttribute('d', isLinked ? CHAIN : BROKEN);
    row.querySelector('.places').hidden = themed() || isLinked;
    const places = map.blendOf(shown, part);
    map.placeColors(shown).forEach((color, index) => {
      handles[index].hidden = themed();
      handles[index].style.left = `${places[index] * 100}%`;
      handles[index].style.setProperty('--dot', map.css(map.colorOf({...color, hue: color.hue + angles[part]})));
    });
  });
  $('linked-places').hidden = themed() || !linked.length;
  $('linked-names').textContent = `${linked.length > 1 ? 'Colors' : 'Color'} ${listOf(linked.map(part => part + 1))}, linked`;
  for (const block of all('[data-places]')) {
    const part = partOf(block.dataset.places);
    if (part === undefined) continue;
    const places = map.blendOf(shown, part);
    block.querySelectorAll('input').forEach((input, index) => {
      if (document.activeElement !== input) input.value = percent(places[index]);
    });
    block.querySelector('[data-even]').hidden = map.isEven(places);
  }
}

// A finger that goes up or down scrolls the page instead, and puts a handle back.
$('previews').addEventListener('pointercancel', () => {
  if (sliding) pick(sliding.from);
});
// The handle nearest the finger moves. Of some at one place, the way the finger goes says which.
const SAME_PLACE = 2;
let sliding = null;
$('previews').addEventListener('pointerdown', event => {
  if (!event.target.matches('.line b')) return;
  const box = event.target.parentElement.getBoundingClientRect();
  const part = Number(event.target.parentElement.dataset.part);
  const blend = map.blendOf(look(), part);
  const far = blend.map(place => Math.abs(box.left + place * box.width - event.clientX));
  const nearest = blend[far.indexOf(Math.min(...far))];
  sliding = {part, x: event.clientX, wide: box.width, from: look(),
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
  const {from, part} = sliding;
  pick(map.withPlace(from, part, index, map.blendOf(from, part)[index] + by / sliding.wide));
});
for (const end of ['pointerup', 'pointercancel']) $('previews').addEventListener(end, () => { sliding = null; });
$('driver').addEventListener('change', ({target}) => {
  if (target.dataset.place) {
    const part = partOf(target.closest('[data-places]').dataset.places);
    const index = Number(target.dataset.place);
    if (target.value.trim() && Number.isFinite(Number(target.value))) pick(map.withPlace(look(), part, index, Number(target.value) / 100));
    target.value = percent(map.blendOf(look(), part)[index]);
  } else if (target.dataset.gradient) {
    send({indexes: gradientOf(Number(target.dataset.gradient)).indexes, settings: {gradient: target.checked}});
  }
});
$('driver').addEventListener('click', event => {
  const chain = event.target.closest('.chain');
  if (chain) setLinked(Number(chain.dataset.chain), chain.getAttribute('aria-pressed') !== 'true');
  if (!event.target.matches('[data-even]')) return;
  pick(map.withBlend(look(), partOf(event.target.closest('[data-places]').dataset.places), [...map.EVEN]));
});

// Gradient of the layers with a color, or with any that is linked to it.
function gradientOf(part) {
  const linked = linkedParts();
  const names = partThemes(snapshot.structure);
  return map.gradientOf(snapshot.structure, (linked.includes(part) ? linked : [part]).map(one => names[one]));
}

// A color is linked, or gets settings of its own, at once: what is picked and not sent stays so.
// Linked again it takes the others' places and Gradient.
async function setLinked(part, linked) {
  if (busy) return;
  const others = linkedParts();
  const {indexes} = gradientOf(part);
  const theirs = linked && others.length ? gradientOf(others[0]) : null;
  if (themed()) setShared({own_blends: map.withLink(look(), part, linked).own_blends});
  else if (live()) pick(map.withLink(look(), part, linked));
  else {
    if (draft) {
      draft = map.withLink(draft, part, linked);
      keep();
    }
    if (!await steer({do: 'go', look: map.withLink(report.look, part, linked), ...timing()})) return;
    if (draft) preview();
  }
  const {length} = theirs?.indexes || [];
  if (!length || !indexes.length || (theirs.on > 0 && theirs.on < length)) return;
  const gradient = theirs.on > 0;
  if (indexes.some(index => snapshot.structure.layers[index].settings.gradient !== gradient)) await send({indexes, settings: {gradient}});
}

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
    $('saved-color-text').textContent = `Saved Color ${numberOf(color)} as ${theme.display_name}. Evolvi Music shows it from its next launch.`;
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

// ---- The music's part --------------------------------------------------------------------

const music = createMusic({change: setShared, freeze: on => steer({do: 'freeze', on}),
  countBeat: rate => steer({do: 'beat', rate}), allMoods: () => moods.forMusic()});

// ---- Moods --------------------------------------------------------------------------------

const moods = createMoods({
  structure: () => snapshot?.structure ?? null,
  run: () => snapshot?.run_id ?? null,
  // As someone picked them: where the music took them from there is no edit.
  colors: () => (themed() ? shared() : {...shared(), ...(draft || report.picked)}),
  moved: () => !themed() && !draft && !alike(report.look, report.picked),
  async hold() {
    if (!themed() && !draft && !alike(report.look, report.picked)) await steer({do: 'go', look: report.look, seconds: 0, way: 'cut'});
  },
  change: setShared,
  stopsOf: name => plainMetadata(snapshot.structure).find(theme => theme.name === name)?.badge || [],
  nameOf: name => nameOf({name}),
  load: loadMood,
  say,
  busy: () => busy,
  drawn: refresh,
});

// Its colors become the start colors. On the wheel they go there first, with the time and way
// that are set: a structure whose colors are where a move already goes lets it run on.
// Returns what there is to say about them, or null when they weren't taken.
async function loadMood(saved, missing) {
  const {colors, unavailable} = reconcileColors(saved, snapshot.structure);
  const target = Object.fromEntries(Object.keys(report.look).map(key => [key, colors[key]]));
  const fromMap = colors.source === 'map';
  clearTimeout(waitTimer);
  waiting = null;
  forget();
  if (report.frozen && !await steer({do: 'freeze', on: false})) return null;
  if (fromMap && !themed() && !await steer({do: 'go', look: target, ...timing()})) return null;
  const before = songLayers();
  if (!await send({colors})) return null;
  // From a theme, the wheel may still be where it was steered before.
  if (fromMap && !alike(report.look, target) && !await steer({do: 'go', look: target, seconds: 0, way: 'cut'})) return null;
  const {structure} = snapshot;
  await askForSong(before);
  return [
    ...[...missing, ...unavailable].map(({label, from, to}) => `${label}: ${nameOf({name: from})} isn't there now${to ? `, so it is ${nameOf({name: to})}` : ''}.`),
    structure.layers.some(layer => layer.visible && takesPart(layer, structure)) ? '' : 'No layer shows the Mood Colors yet: give one a theme from Mood Colors, under Quick Change.',
  ].filter(Boolean).join(' ');
}

// ---- Drawing the page ------------------------------------------------------------------

function refresh() {
  const on = report?.source === 'map';
  $('wheel-controls').hidden = !snapshot || !steers();
  $('buttons-help').hidden = !on || !steers();
  $('driver').hidden = $('music').hidden = $('moods').hidden = $('match').hidden = !snapshot;
  if (!snapshot) $('freeze').hidden = true;
  maker.drawUse();
  $('mood-line').hidden = true; // moods.draw() shows it
  if (steers()) {
    $('live-row').hidden = !on;
    wheel.setUsable(on);
    if (!on) {
      $('now').textContent = snapshot ? `Color 1 is ${nameOf({name: shared().theme})} · ${map.schemeLabel(shared().scheme)}` : 'Nothing to steer now';
      $('go-bar').hidden = true;
      wheel.draw([]);
      wheel.explain([]);
      wheel.paint(250);
    }
  }
  if (!snapshot) return;
  all('.wheel-only').forEach(element => { element.hidden = !on; });
  $('fine-tune').hidden = !on;
  drawSource();
  const shown = look();
  music.draw(shared(), report, shown.points[0].strength);
  if (!free()) chosen = 0;
  for (const [name, {read, text, shown: isVisible}] of Object.entries(SLIDERS)) {
    const value = read();
    $(name).value = String(value);
    $(`${name}-value`).textContent = text(value);
    $(`${name}-row`).hidden = (!on && name !== 'distance') || (isVisible ? !isVisible() : false);
  }
  all('input[name="scheme"]').forEach(input => { input.checked = input.value === shown.scheme; });
  all('input[name="top"]').forEach(input => { input.checked = input.value === shown.top; });
  $('complement').checked = shown.complement;
  $('complement-row').hidden = !map.hasComplement(shown);
  $('which').hidden = !on || !free();
  all('input[name="which"]').forEach((input, index) => { input.checked = index === chosen; });
  $('time').disabled = way() === 'cut';
  $('go-bar').hidden = !on || !draft || live() || !steers();
  $('go').disabled = $('undo').disabled = busy;
  $('go').textContent = draft ? `Transition: ${map.describe(draft)}` : '';
  for (const button of all('[data-shuffle], #home, #freeze')) button.disabled = busy;
  drawLines();
  drawLayers();
  if (steers()) moods.draw();
  drawMarks();
  if (on && steers()) explain();
}

// ---- Where Color 1 comes from ------------------------------------------------------------

// The structure's colors, with what is on its way to it.
let waiting = null;
let waitTimer = 0;
const shared = () => ({...snapshot.structure.colors, ...waiting});
// What the wheel's look has that also counts with a theme.
const keptOf = ({scheme, distance, complement, angles, own_blends}) => ({scheme, distance, complement, angles, own_blends});
// A theme as the pickers name it: Evolvi Music's page has the same names.
const nameOf = ({name}) => (fftThemes.isCustomName(name) ? maker.nameOf(name) : partName(snapshot?.structure, name) ?? name);
const sharedTheme = () => plainMetadata(snapshot.structure).find(theme => theme.name === shared().theme);

// A change of the colors that belongs to the structure. It goes at once, or after `wait`.
function setShared(change, wait = 0) {
  waiting = {...waiting, ...change};
  clearTimeout(waitTimer);
  waitTimer = setTimeout(sendShared, wait);
  refresh();
}

async function sendShared() {
  if (busy) {
    waitTimer = setTimeout(sendShared, 100);
    return;
  }
  const sent = waiting;
  if (!snapshot || !sent) return;
  const before = songLayers();
  if (await send({colors: sent}, () => { if (waiting === sent) waiting = null; })) await askForSong(before);
}

let sourceFields = new Map(); // setting name -> its field
let sourceRun = null;
function buildSource() {
  const {structure} = snapshot;
  const metadata = () => plainMetadata(structure).map(theme => ({...theme, display_name: nameOf(theme), gone: maker.isGone(theme.name)}));
  const drawnElsewhere = ['source', ...Object.keys(keptOf({}))];
  const {fields} = colorsDescriptor(structure);
  sourceFields = new Map(fields.filter(field => !drawnElsewhere.includes(field.name)).map(field => {
    const parameter = settingParameter(field);
    const value = shared()[field.name];
    const changed = () => {
      const {value: next, error} = control.read();
      control.setError(error || null);
      if (!error) setShared({[field.name]: next});
    };
    let control;
    if (field.name === 'theme') control = createThemePicker(parameter, value, {onInput: changed, metadata});
    else if (field.type === 'themes') {
      control = createThemeList({...parameter, maxItems: field.max_items, choices: plainChoices(structure)}, value,
        {onInput: changed, metadata});
    } else if (field.type === 'number') {
      control = createField(parameter, value);
      control.input.addEventListener('change', changed); // once it is typed
    } else control = createField(parameter, value, {onInput: changed});
    return [field.name, {field, control}];
  }));
  $('source-fields').replaceChildren(...[...sourceFields.values()].map(({control}) => control.element));
}

let sourceKey = '';
function drawSource() {
  const colors = shared();
  all('input[name="source"]').forEach(input => { input.checked = input.value === colors.source; });
  $('source-fields').hidden = !themed();
  const live = !sharedTheme()?.copy_source;
  $('lines-note').hidden = !themed() || !(live || colors.rotation_enabled);
  $('lines-note').textContent = `${colors.rotation_enabled ? 'The lines show the first theme. ' : ''}${
    live ? 'The lines are a sample: this theme works out its colors as it runs.' : ''}`;
  if (snapshot.run_id !== sourceRun) {
    sourceRun = snapshot.run_id;
    buildSource(); // it may have other custom themes
  }
  const key = JSON.stringify(colors);
  if (key === sourceKey) return;
  sourceKey = key;
  const fields = [...sourceFields.values()].map(({field}) => field);
  for (const [name, {field, control}] of sourceFields) {
    if (document.activeElement !== control.input && !same(control.read().value, colors[name])) {
      control.write(colors[name]);
      control.setError(null);
    }
    control.setHidden(!isShown(field, colors, fields));
  }
}

// Color 1 from a theme or the wheel. What was steered stays, for the scheme and for the way back.
function setSource(change) {
  const steered = themed() ? {} : report.look;
  forget();
  setShared({...steered, ...change});
}
all('input[name="source"]').forEach(input => input.addEventListener('change', () => setSource({source: input.value})));

// ---- A custom theme as Color 1 -------------------------------------------------------------

// Whether the running FFT has the theme as it is saved. It loads the themes when it starts.
const isLoaded = theme => fftThemes.sameColors(theme,
  plainMetadata(snapshot.structure).find(({name}) => name === theme.name)?.copy_source);

maker.setHost({
  filed() { // the names may be others
    sourceRun = null;
    sourceKey = layersKey = '';
    if (snapshot) refresh();
  },
  useState(theme) {
    if (!snapshot) return {text: 'Set as Color 1', disabled: true, why: "Evolvi Music isn't running."};
    if (restarting) return {text: 'Restarting Evolvi Music…', disabled: true, why: ''};
    const isNow = themed() && shared().theme === theme.name && isLoaded(theme);
    return {text: isNow ? 'This is Color 1' : 'Set as Color 1', disabled: isNow || busy,
      why: isLoaded(theme) ? '' : 'It is new or changed, so Evolvi Music has to restart to show it.'};
  },
  async use(theme) {
    if (!snapshot || busy || !theme) return;
    if (isLoaded(theme)) {
      setSource({source: 'theme', theme: theme.name});
      return;
    }
    if (!window.confirm(`Restart Evolvi Music to show ${fftThemes.displayName(theme)}? The panel is dark for some seconds. Its layers and settings stay.`)) return;
    if (!await restartWith(theme.name)) $('message').scrollIntoView({block: 'center'});
  },
});

let restarting = false;
const RESTART_MS = 20000;
// The same launch again, with the layers and colors as they are now and this theme as Color 1.
async function restartWith(theme) {
  const document = map.changedDocument(snapshot.structure,
    {colors: {...(themed() ? {} : report.look), ...waiting, source: 'theme', theme}});
  restarting = true;
  forget();
  const done = await working(async () => {
    const before = await api.status();
    if (before.visualization_id !== 'fft' || String(before.run_id) !== String(snapshot.run_id)) {
      throw Object.assign(new Error(), {code: 'stale_run'});
    }
    const {run_id: run} = await api.run('fft', before.parameters, document);
    for (const end = Date.now() + RESTART_MS; ;) {
      const status = await api.status().catch(() => null);
      if (status?.state === 'failed') throw new Error(`Evolvi Music stopped: ${status.last_error || 'it gave no reason'}`);
      if (status && String(status.run_id) !== String(run)) throw new Error('Evolvi Music was stopped or replaced meanwhile.');
      const next = await api.runtime().catch(() => null);
      if (String(next?.run_id) === String(run)) {
        const colors = await api.runtimeColors();
        await moods.carry(snapshot.run_id, run).catch(() => {}); // then it's from nothing saved
        snapshot = next;
        took(colors);
        $('saved-color').hidden = true; // it says that a launch is needed
        break;
      }
      if (Date.now() > end) throw new Error("Evolvi Music is starting, but its layers haven't loaded yet.");
      await new Promise(again_ => { setTimeout(again_, 300); });
    }
    if (snapshot.structure.colors.theme !== theme) throw new Error("Evolvi Music couldn't load that theme.");
  }, () => { restarting = false; });
  if (!done) {
    snapshot = report = null; // whatever runs now
    await load();
  }
  refresh();
  return done;
}

// ---- What the layers have ---------------------------------------------------------------

// The picker's names, as Evolvi Music's page has them, and the colors on the panel now.
function themesOf(layerType) {
  const {structure} = snapshot;
  const themes = fftThemes.themeMetadata(structure, layerType);
  const now = report.source === 'map' ? Object.values(report.preview)
    : map.partStops(structure.colors, themes.find(theme => theme.name === structure.colors.theme)?.badge || []);
  return themes.map(theme => ({
    ...theme,
    display_name: nameOf(theme),
    gone: maker.isGone(theme.name),
    badge: now[partThemes(structure).indexOf(theme.name)] || theme.badge,
  }));
}

const quick = createQuickChange({
  choices: layerType => fftThemes.themeChoices(snapshot.structure, layerType),
  metadata: themesOf,
  pick: (item, theme) => pickTheme(item, theme),
});
$('layers').append(quick.element);

let picked = null; // {uid, field, theme} on its way, so that its line already shows it
async function pickTheme({uid: index, field}, theme) {
  const before = songLayers();
  picked = {uid: index, field, theme};
  const done = await send({indexes: [index], settings: {[field]: theme}}, () => { picked = null; });
  if (done) await askForSong(before);
}

// The layers whose colors or cover need the song, and the question when one more does.
function songLayers() {
  const {layers, colors} = snapshot.structure;
  return layers.flatMap((layer, index) => (needsSong(layer, snapshot.structure, colors) ? [index] : []));
}
async function askForSong(before) {
  if (!snapshot || songLayers().every(index => before.includes(index))) return;
  try {
    const {enabled} = await api.songRecognition();
    if (!enabled && window.confirm(QUESTION)) await api.setSongRecognition(true);
  } catch (error) {
    say(`Couldn't turn on song recognition: ${error.message}`, 'error');
  }
}

let layersKey = '';
let layersRun = null;
function drawLayers() {
  const {structure, run_id: run, revision} = snapshot;
  const key = JSON.stringify([run, revision, busy, report.source, report.preview, look().own_blends]);
  if (key === layersKey) return;
  layersKey = key;
  if (run !== layersRun) quick.clear(); // it may have other custom themes
  layersRun = run;
  const layers = structure.layers.map((layer, index) => ({...layer, uid: index}));
  const items = layerThemes(layers, structure).map(item => {
    const locked = lockedNames(descriptorFor(structure, item.layerType), structure.output_backend).has(item.field);
    const theme = picked?.uid === item.uid && picked.field === item.field ? picked.theme : item.theme;
    return {...item, theme, disabled: busy || locked};
  });
  quick.draw(items);
  quick.redraw();
  $('no-layers').hidden = items.length > 0;
  $('unused').hidden = !items.length || layers.some(layer => layer.visible && takesPart(layer, structure));
  drawGradients();
}

function drawGradients() {
  const none = [];
  let some = '';
  for (const input of all('[data-gradient]')) {
    const part = Number(input.dataset.gradient);
    const {indexes, on} = gradientOf(part);
    input.disabled = busy || !indexes.length;
    if (busy) continue; // it already shows what is on its way
    input.checked = on > 0 && on === indexes.length;
    input.indeterminate = on > 0 && on < indexes.length;
    if (!indexes.length) none.push(part + 1);
    if (input.indeterminate) some = `Gradient is on in ${on} of the ${indexes.length} layers with ${map.isLinked(look(), part) ? 'a linked color' : `Color ${part + 1}`}. `;
  }
  if (busy) return;
  $('gradient-some').textContent = some + (none.length ? `No layer has Color ${listOf(none, 'or')} yet, so Gradient does nothing there.` : '');
  $('gradient-some').hidden = !$('gradient-some').textContent;
}

// ---- Talking to the running FFT --------------------------------------------------------

function took(next) {
  report = next;
  drawTrail();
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
    // Not the last report's: that one may have come with a command, after a change elsewhere.
    if (!snapshot || next.revision !== snapshot.revision || String(next.run_id) !== String(snapshot.run_id)) {
      const read = await api.runtime();
      if (busy || again) return;
      snapshot = read;
    }
    took(next);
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

async function working(task, answered = () => {}) {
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
      ? 'Evolvi Music was changed elsewhere meanwhile. This page shows it now; try again.' : error.message, 'error');
    return false;
  } finally {
    busy = false;
    answered();
    if (snapshot) refresh();
  }
}

// One steering command. It acts at once.
const steer = command => working(async () => took(await api.steerColors(snapshot.run_id, command)));

// A change of the structure: the map on or off, or layers' settings. Whether it was taken.
async function send(change, answered = () => {}) {
  const done = await working(async () => {
    snapshot = await api.runtimeAction(snapshot.run_id, snapshot.revision, 'structure.set',
      map.changedDocument(snapshot.structure, change));
    took(await api.runtimeColors());
  }, answered);
  if (!done) await load(); // someone else's change, or this one refused: show what runs
  if (snapshot) refresh();
  return done;
}

// ---- Sections that close -----------------------------------------------------------------

// The closed ones stay so on this phone.
const CLOSED_KEY = 'rgbmatrix.color-driver.closed.v1';
const folds = [...all('.driver-fold')];
try {
  const closed = JSON.parse(localStorage.getItem(CLOSED_KEY));
  if (Array.isArray(closed)) folds.forEach(fold => { fold.open = !closed.includes(fold.id); });
} catch { /* All of them are open. */ }
folds.forEach(fold => fold.addEventListener('toggle', () => {
  try {
    localStorage.setItem(CLOSED_KEY, JSON.stringify(folds.filter(({open}) => !open).map(({id}) => id)));
  } catch { /* Without storage it lasts as long as the page. */ }
}));

// ---- Start -----------------------------------------------------------------------------

$('time').append(...map.TIMES.map(([seconds, label]) => h('option', {value: seconds}, label)));
$('time').value = '3';
buildSliders();
buildDials();
buildLines();

const steering = {
  grabs(place) {
    if (!report) return false;
    const what = take(place);
    return what === 'shade' ? isNear(onDisc(point()), place) : what !== 'tap';
  },
  down(place) {
    if (!report) return;
    held = take(place);
    if (free() && (held === 'top' || held === 'bottom')) chosen = held === 'top' ? 1 : 0;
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
  $('live-row').hidden = $('go-bar').hidden = $('wheel-controls').hidden = $('buttons-help').hidden = true;
  if (making) maker.show(wheel, linked);
  else {
    wheel.take(steering);
    maker.rest();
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
// What is picked and not sent yet counts: a scheme that waits is the one it fits.
for (const button of all('[data-shuffle]')) {
  button.addEventListener('click', () => {
    const from = look();
    forget();
    steer({do: 'shuffle', kind: button.dataset.shuffle, look: from, ...timing()});
  });
}
$('home').addEventListener('click', () => {
  forget();
  steer({do: 'home', ...timing()});
});

async function start() {
  const linked = window.location.hash.slice(1); // a theme's name, or `themes`
  setMode(linked ? 'theme' : 'display', linked);
  await Promise.all([moods.read(), load()]);
  moods.follow();
  if (!linked && !snapshot) setMode('theme'); // nothing runs to be steered
  // More often while the music moves the colors, for the meters and the lines.
  let ticks = 0;
  poll(250, async () => {
    ticks += 1;
    if (ticks % 4 === 0 || music.isMoving()) await load();
  });
}
start();
