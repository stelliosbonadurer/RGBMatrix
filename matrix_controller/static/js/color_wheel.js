// The color wheel that the Color Driver and the Theme Maker share: a ring of hues round a
// disc of shades, the dots on it, and the small dials of the schemes. The colors and places
// are in programs/color_map.js; what a drag does is each page's own.

import * as map from './programs/color_map.js';
import {h} from './ui.js';

const SVG = 'http://www.w3.org/2000/svg';
const SIZE = 320;
export const CENTER = SIZE / 2;
export const [RING_OUT, RING_IN, DISC] = [152, 92, 82]; // radii
const STEPS = 32; // of strength and of light on the disc

export function svg(name, attributes, ...children) {
  const element = document.createElementNS(SVG, name);
  for (const [key, value] of Object.entries(attributes)) element.setAttribute(key, value);
  element.append(...children);
  return element;
}

const spot = ({x, y}, radius) => ({x: CENTER + x * radius, y: CENTER + y * radius});
export const onRing = (hue, track) => spot(map.placeOnRing(hue), track);
export const onDisc = (point, darkest) => spot(map.placeOnDisc(point, darkest), DISC);

// Whether a place, from the center, is on the dot at `spot`, for a finger.
const REACH = 20;
export const isNear = (dot, {x, y}) => Math.hypot(dot.x - CENTER - x, dot.y - CENTER - y) <= REACH;

// Whether text on a color must be white to be read.
export const isDark = ([r, g, b]) => 0.3 * r + 0.6 * g + 0.1 * b < 90;

export function mark({x, y}, className, radius, rgb, label = '') {
  const circle = svg('circle', {r: radius});
  circle.style.fill = map.css(rgb);
  const text = label ? [svg('text', {dy: '0.35em', class: isDark(rgb) ? 'on-dark' : ''}, label)] : [];
  return svg('g', {class: className, transform: `translate(${x.toFixed(1)} ${y.toFixed(1)})`}, circle, ...text);
}

// A small wheel with the main color at the top and a hand to each other one.
export function dial(hands, white = false) {
  const at = degrees => ({x: 17 + 11 * Math.sin(degrees * Math.PI / 180), y: 17 - 11 * Math.cos(degrees * Math.PI / 180)});
  return svg('svg', {viewBox: '0 0 34 34', 'aria-hidden': 'true'}, svg('circle', {class: 'rim', cx: 17, cy: 17, r: 15}),
    ...[0, ...hands].flatMap((degrees, index) => {
      const {x, y} = at(degrees);
      return [svg('line', {x1: 17, y1: 17, x2: x, y2: y}), svg('circle', {cx: x, cy: y, r: index ? 2.6 : 3.8})];
    }), ...(white ? [svg('circle', {class: 'white', cx: 17, cy: 17, r: 5})] : []));
}

// Where a color has been on the ring, as a line that starts at the rim and goes inward with time.
const TRAIL_SECONDS = 30;
const TRAIL_PIECES = 10; // each fainter than the one before
const [TRAIL_OUT, TRAIL_IN] = [RING_OUT - 3, RING_IN + 3];
const TRAIL_GAP = 60; // degrees from one reading to the next: a jump, not a way
export function createTrail() {
  const group = svg('g', {class: 'trail'});
  let places = []; // {at, hue}, the newest last
  return {
    group,
    clear() {
      if (places.length) group.replaceChildren();
      places = [];
    },
    add(hue, now = performance.now() / 1000) {
      places = [...places.filter(({at}) => now - at < TRAIL_SECONDS), {at: now, hue}];
      const paths = Array.from({length: TRAIL_PIECES}, () => '');
      const spotOf = ({at, hue: one}) => {
        const {x, y} = onRing(one, TRAIL_OUT + (TRAIL_IN - TRAIL_OUT) * (now - at) / TRAIL_SECONDS);
        return `${x.toFixed(1)} ${y.toFixed(1)}`;
      };
      places.slice(1).forEach((place, index) => {
        const last = places[index];
        const turn = map.wrap(place.hue - last.hue + 180) - 180;
        if (Math.abs(turn) > TRAIL_GAP || place.at - last.at > 2) return;
        const steps = Math.max(1, Math.ceil(Math.abs(turn) / 5)); // along the ring, not across a corner
        const way = Array.from({length: steps + 1}, (_item, step) => spotOf({hue: last.hue + turn * step / steps,
          at: last.at + (place.at - last.at) * step / steps}));
        paths[Math.min(TRAIL_PIECES - 1, Math.floor((now - last.at) / TRAIL_SECONDS * TRAIL_PIECES))] += `M${way.join('L')}`;
      });
      group.replaceChildren(...paths.flatMap((d, index) => (d ? ['trail-edge', 'trail-line'].map(name =>
        svg('path', {d, class: name, opacity: (1 - index / TRAIL_PIECES * 0.8).toFixed(2)})) : [])));
    },
  };
}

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
function discPlaces(darkest) {
  const places = [];
  for (let y = -DISC; y < DISC; y += 1) {
    for (let x = -DISC; x < DISC; x += 1) {
      const edge = DISC - Math.hypot(x + 0.5, y + 0.5) + 0.5;
      if (edge <= 0) continue;
      const {strength, light} = map.shadeAt((x + 0.5) / DISC, (y + 0.5) / DISC, darkest);
      places.push([((CENTER + y) * SIZE + CENTER + x) * 4, strength * STEPS,
        (light - darkest) / (1 - darkest) * STEPS, 255 * Math.min(1, edge)]);
    }
  }
  return places;
}

// The page's one wheel: a canvas of SIZE by SIZE with the dots over it and a list that
// explains them. Who `take`s it gets the pointer: `down`, `move` (each with the place from the
// center), and `up`. A mouse may start anywhere. A finger drags only what `grabs(place)`
// says is a dot: elsewhere a swipe scrolls the page, and a tap is a `down` and an `up`.
const TAP = 10; // a finger that moves less is a tap
export function createWheel(canvas, marks, legend) {
  let image = null;
  let user = null;
  let shown = ''; // the disc's hue and darkest shade
  const places = new Map(); // darkest shade -> discPlaces

  // The disc shows the shades of one hue, a whole number of degrees, down to `darkest`.
  function paint(hue, darkest = map.LIGHT_MIN) {
    if (shown === `${hue} ${darkest}`) return;
    shown = `${hue} ${darkest}`;
    const context = canvas.getContext('2d');
    image ||= paintRing(context);
    if (!places.has(darkest)) places.set(darkest, discPlaces(darkest));
    const table = Array.from({length: STEPS + 1}, (_item, strength) => Array.from({length: STEPS + 1}, (_other, light) =>
      map.colorAt(hue, strength / STEPS, darkest + (1 - darkest) * light / STEPS)));
    for (const [at, strength, light, alpha] of places.get(darkest)) {
      const [s, l] = [Math.min(STEPS - 1, Math.floor(strength)), Math.min(STEPS - 1, Math.floor(light))];
      const [ps, pl] = [strength - s, light - l];
      for (let channel = 0; channel < 3; channel += 1) {
        image.data[at + channel] = (table[s][l][channel] * (1 - pl) + table[s][l + 1][channel] * pl) * (1 - ps) +
          (table[s + 1][l][channel] * (1 - pl) + table[s + 1][l + 1][channel] * pl) * ps;
      }
      image.data[at + 3] = alpha;
    }
    context.putImageData(image, 0, 0);
  }

  // Where a pointer is, from the center.
  function placeOf(event) {
    const box = canvas.getBoundingClientRect();
    const scale = SIZE / box.width;
    return {x: (event.clientX - box.left) * scale - CENTER, y: (event.clientY - box.top) * scale - CENTER};
  }

  let dragging = null; // the pointer that drags
  let tap = null; // a finger that may be a tap
  // The browser scrolls unless a touch is refused as it starts.
  canvas.addEventListener('touchstart', event => {
    if (event.touches.length === 1 && user?.grabs(placeOf(event.touches[0]))) event.preventDefault();
  }, {passive: false});
  canvas.addEventListener('pointerdown', event => {
    if (dragging !== null) return;
    const place = placeOf(event);
    tap = null;
    if (event.pointerType === 'touch' && !user?.grabs(place)) {
      if (event.isPrimary) tap = {place, id: event.pointerId, x: event.clientX, y: event.clientY};
      return;
    }
    dragging = event.pointerId;
    canvas.setPointerCapture(dragging);
    user?.down(place);
  });
  canvas.addEventListener('pointermove', event => {
    if (event.pointerId === dragging) user?.move(placeOf(event));
    else if (event.pointerId === tap?.id && Math.hypot(event.clientX - tap.x, event.clientY - tap.y) > TAP) tap = null;
  });
  canvas.addEventListener('pointerup', event => {
    if (event.pointerId === tap?.id) user?.down(tap.place);
    else if (event.pointerId !== dragging) return;
    dragging = tap = null;
    user?.up();
  });
  canvas.addEventListener('pointercancel', event => {
    tap = null;
    if (event.pointerId !== dragging) return;
    dragging = null;
    user?.up();
  });

  // Whoever uses the wheel next starts without dots. Not `usable`: dimmed, and still.
  function take(next) {
    user?.up();
    user = next;
    draw([]);
    explain([]);
    setUsable(true);
  }
  const setUsable = usable => canvas.parentElement.classList.toggle('idle', !usable);
  const draw = dots => marks.replaceChildren(...dots);

  // The legend: [[{rgb, label, small}, ...], text] for each kind of dot.
  let explained = '';
  function explain(entries) {
    const key = JSON.stringify(entries);
    if (key === explained) return;
    explained = key;
    legend.replaceChildren(...entries.map(([dots, text]) => h('li', {}, ...dots.map(({rgb, label = '', small}) => {
      const dot = h('i', {className: `${isDark(rgb) ? 'on-dark' : ''}${small ? ' small' : ''}`, 'aria-hidden': label ? null : 'true'}, label);
      dot.style.background = map.css(rgb);
      return dot;
    }), h('span', {}, text))));
  }

  return {paint, take, draw, explain, setUsable};
}
