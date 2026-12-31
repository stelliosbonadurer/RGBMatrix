// The color map of the Color Driver page (ADR-0016), whose wheel and schemes the Theme Maker
// shares: the colors of the wheel, the schemes,
// what dragging a handle does, and the structure and scene bodies. No DOM here;
// color_wheel.js and color_driver.js draw it. themes/color_map.py and themes/harmony.py have the same math
// for the panel, and both sides are held to tests/fixtures/color_map_vectors.json.

import * as fft from './fft.js';
import {partThemes} from './fft_colors.js';

const SOFT_LIGHTNESS = 1;
const DARKEST_RIM = 0.52;
const DEGREES = 180 / Math.PI;

const linear = channel => (channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4);
const encoded = value => (value <= 0.0031308 ? value * 12.92 : 1.055 * value ** (1 / 2.4) - 0.055);

export function toLab(rgb) {
  const [r, g, b] = rgb.map(channel => linear(channel / 255));
  const long = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
  const middle = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
  const short = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
  return [
    0.2104542553 * long + 0.7936177850 * middle - 0.0040720468 * short,
    1.9779984951 * long - 2.4285922050 * middle + 0.4505937099 * short,
    0.0259040371 * long + 0.7827717662 * middle - 0.8086757660 * short,
  ];
}

function toLinear(lightness, a, b) {
  const long = (lightness + 0.3963377774 * a + 0.2158037573 * b) ** 3;
  const middle = (lightness - 0.1055613458 * a - 0.0638541728 * b) ** 3;
  const short = (lightness - 0.0894841775 * a - 1.2914855480 * b) ** 3;
  return [
    4.0767416621 * long - 3.3077115913 * middle + 0.2309699292 * short,
    -1.2684380046 * long + 2.6097574011 * middle - 0.3413193965 * short,
    -0.0041960863 * long - 0.7034186147 * middle + 1.7076147010 * short,
  ];
}

const shown = channels => Math.min(...channels) >= -0.0005 && Math.max(...channels) <= 1.0005;

function toRgb([lightness, a, b]) {
  let channels = toLinear(lightness, a, b);
  if (!shown(channels)) {
    let low = 0;
    let high = 1;
    for (let step = 0; step < 8; step += 1) {
      const part = (low + high) / 2;
      if (shown(toLinear(lightness, a * part, b * part))) low = part; else high = part;
    }
    channels = toLinear(lightness, a * low, b * low);
  }
  return channels.map(value => Math.round(255 * encoded(Math.min(1, Math.max(0, value)))));
}

// [lightness, chroma] of the strongest color at each whole degree of hue.
const RIM = (() => {
  const walk = [];
  for (const edge of [[255, null, 0], [null, 255, 0], [0, 255, null], [0, null, 255], [null, 0, 255], [255, 0, null]]) {
    for (let value = 0; value < 256; value += 3) {
      const [lightness, a, b] = toLab(edge.map(channel => channel ?? value));
      walk.push([(Math.atan2(b, a) * DEGREES + 360) % 360, lightness, Math.hypot(a, b)]);
    }
  }
  walk.sort((one, other) => one[0] - other[0] || one[1] - other[1] || one[2] - other[2]);
  const [first, last] = [walk[0], walk.at(-1)];
  walk.unshift([last[0] - 360, last[1], last[2]]);
  walk.push([first[0] + 360, first[1], first[2]]);
  let at = 0;
  return Array.from({length: 360}, (_item, degree) => {
    while (walk[at + 1][0] < degree) at += 1;
    const [[h0, l0, c0], [h1, l1, c1]] = [walk[at], walk[at + 1]];
    const part = h1 > h0 ? (degree - h0) / (h1 - h0) : 0;
    const lightness = l0 + (l1 - l0) * part;
    const chroma = c0 + (c1 - c0) * part;
    return lightness < DARKEST_RIM ? [DARKEST_RIM, chroma * (1 - DARKEST_RIM) / (1 - lightness)] : [lightness, chroma];
  });
})();

export const wrap = hue => ((hue % 360) + 360) % 360;

// A color as [r, g, b]: its strength runs from white to the strongest, its light down to deep.
export function colorAt(hue, strength, light = 1) {
  const turn = wrap(hue);
  const first = Math.floor(turn) % 360;
  const part = turn - Math.floor(turn);
  const [[l0, c0], [l1, c1]] = [RIM[first], RIM[(first + 1) % 360]];
  const chroma = (c0 + (c1 - c0) * part) * strength * light;
  const lightness = l0 + (l1 - l0) * part;
  return toRgb([(SOFT_LIGHTNESS + (lightness - SOFT_LIGHTNESS) * strength) * light,
    chroma * Math.cos(turn / DEGREES), chroma * Math.sin(turn / DEGREES)]);
}

// The place of a color on the map, the other way round. Its light may be under LIGHT_MIN, and
// a color stronger than the map has, such as pure blue, gets the nearest one's place.
export function pointOf(rgb) {
  const [lightness, a, b] = toLab(rgb);
  const hue = wrap(Math.atan2(b, a) * DEGREES);
  const [rimLightness, rimChroma] = RIM[Math.floor(hue)];
  const ratio = lightness > 0 ? Math.hypot(a, b) / lightness : 0;
  const strength = Math.min(1, ratio / (rimChroma - ratio * (rimLightness - SOFT_LIGHTNESS)));
  return {hue, strength, light: Math.min(1, lightness / (SOFT_LIGHTNESS + (rimLightness - SOFT_LIGHTNESS) * strength))};
}

export const css = ([r, g, b]) => `rgb(${r}, ${g}, ${b})`;
export const colorOf = ({hue, strength, light}) => colorAt(hue, strength, light);

const blend = (from, to, part) => (Array.isArray(from) ? from.map((value, index) => value + (to[index] - value) * part)
  : Object.fromEntries(Object.keys(from).map(name => [name, from[name] + (to[name] - from[name]) * part])));

// Where a move of the report is after `elapsed` seconds: a point, or the parts' turns.
// `shown` is how much of it shows, in a dip.
export function moveAt({from, to, way, seconds}, elapsed) {
  let part = seconds > 0 ? Math.min(1, Math.max(0, elapsed / seconds)) : 1;
  if (part >= 1) return {at: to, shown: 1};
  if (way === 'dip') return {at: part < 0.5 ? from : to, shown: Math.abs(1 - 2 * part)};
  part *= part * (3 - 2 * part);
  return {at: blend(from, to, part), shown: 1};
}

// ---- The wheel: a ring of hues round a disc of shades -------------------------------------

export const LIGHT_MIN = 0.4;
const TOP_HUE = 29; // red at the top, then orange and yellow clockwise

// Both in parts of a radius, from the center, y down.
export function placeOnRing(hue) {
  const angle = (hue - TOP_HUE - 90) / DEGREES;
  return {x: Math.cos(angle), y: Math.sin(angle)};
}
export const hueAt = (x, y) => Math.round(wrap(Math.atan2(y, x) * DEGREES + 90 + TOP_HUE)) % 360;

// The disc is a square of strength (left to right) and light (top to bottom, down to
// `darkest`), rounded off.
export function placeOnDisc({strength, light}, darkest = LIGHT_MIN) {
  const x = strength * 2 - 1;
  const y = 1 - 2 * (Math.max(light, darkest) - darkest) / (1 - darkest);
  return {x: x * Math.sqrt(1 - y * y / 2), y: y * Math.sqrt(1 - x * x / 2)};
}
export function shadeAt(x, y, darkest = LIGHT_MIN) {
  const far = Math.max(1, Math.hypot(x, y));
  const [u, v] = [x / far, y / far];
  const side = (one, other) => {
    const [base, twice] = [2 + one * one - other * other, 2 * Math.SQRT2 * one];
    return (Math.sqrt(Math.max(0, base + twice)) - Math.sqrt(Math.max(0, base - twice))) / 2;
  };
  const part = value => Math.min(1, Math.max(0, (value + 1) / 2));
  return {
    strength: Math.round(part(side(u, v)) * 100) / 100,
    light: Math.round((1 - part(side(v, u)) * (1 - darkest)) * 100) / 100,
  };
}

// ---- Schemes: where the hues of Moods 2 to 4 lie from Mood 1's, and the top's from the bottom's

export const SCHEMES = [['family', 'One hue'], ['neighbors', 'Adjacent'], ['opposite', 'Opposite'],
  ['triad', 'Triad'], ['tetrad', 'Tetrad'], ['free', 'Free']];
export const TOPS = [['same', 'Same'], ['white', 'White'], ['neighbors', 'Adjacent'], ['triad', 'Triad'],
  ['opposite', 'Opposite'], ['free', 'Free']];
export const PARTS = ['color2', 'color3', 'color4'];
export const DISTANCE = [10, 90];
const FREE_ANGLES = [-50, 50, 180];

const labelOf = (list, value) => list.find(([name]) => name === value)?.[1] || value;
export const schemeLabel = value => labelOf(SCHEMES, value);
export const turn = degrees => wrap(degrees + 180) - 180; // the shortest way, -180 to 180
export const hasDistance = look => ['neighbors', 'triad', 'tetrad'].includes(look.scheme);
export const hasComplement = look => ['neighbors', 'triad'].includes(look.scheme);
export const topHasDistance = look => ['neighbors', 'triad'].includes(look.top);

// For Moods 2 to 4. A scheme with fewer repeats its last.
export function turnsOf({scheme, distance, complement, angles}) {
  if (scheme === 'family') return [0, 0, 0];
  if (scheme === 'opposite') return [180, 180, 180];
  if (scheme === 'neighbors') return [-distance, distance, complement ? 180 : distance];
  if (scheme === 'triad') return [180 + distance, 180 - distance, complement ? 180 : 180 - distance];
  if (scheme === 'tetrad') return [distance, 180, 180 + distance];
  return [...angles];
}

export function topAngle({top, top_distance: distance, points}) {
  if (top === 'free') return turn(points[1].hue - points[0].hue);
  if (top === 'triad') return distance >= 0 ? 180 - distance : -180 - distance;
  return {same: 0, white: 0, neighbors: distance, opposite: 180}[top];
}

// A white top is `top_white` of the way from the bottom's color to white.
const whitened = ({strength, light}, part) => ({strength: strength * (1 - part), light: light + (1 - light) * part});
export const topPoint = look => look.points[1] || {...look.points[0],
  ...(look.top === 'white' ? whitened(look.points[0], look.top_white) : {}), hue: wrap(look.points[0].hue + topAngle(look))};

// A point as the music shows it, shifted by degrees and by a part of its strength.
export const shifted = (at, shift) => ({...at, hue: at.hue + shift.hue, strength: Math.min(1, at.strength * (1 + shift.strength))});

// ---- Where up the bars the bottom's color goes over into the top's --------------------------
// `blend`: only the bottom's up to the first place, only the top's from the last, and halfway
// between them at the second. The colors that are linked share it; any other has its own in
// `own_blends`, where a linked one has null. `part` is 0 for Mood 1, and so on.

export const EVEN = [0, 0.5, 1];
export const isEven = blend => blend.every((place, index) => place === EVEN[index]);
export const isLinked = (look, part) => !look.own_blends[part];
export const blendOf = (look, part) => look.own_blends[part] || look.blend;
const withOwn = (look, part, blend) => ({...look, own_blends: look.own_blends.map((own, at) => (at === part ? blend : own))});
export const withBlend = (look, part, blend) => (isLinked(look, part) ? {...look, blend} : withOwn(look, part, blend));

// Unlinked, a color keeps the places it had. Linked again it takes the others', or, with no
// other linked, gives them its own.
export function withLink(look, part, linked) {
  if (linked === isLinked(look, part)) return look;
  if (!linked) return withOwn(look, part, [...look.blend]);
  const alone = look.own_blends.every(Boolean);
  return {...withOwn(look, part, null), ...(alone ? {blend: look.own_blends[part]} : {})};
}
const round3 = value => Math.round(value * 1000) / 1000;
const between = (value, low, high) => Math.min(high, Math.max(low, value));

// One place moved. The crossover stays between the ends, and keeps its share of the way
// between them when one of those moves.
export function withPlace(look, part, index, at) {
  const [first, half, last] = blendOf(look, part);
  if (index === 1) return withBlend(look, part, [first, round3(between(at, first, last)), last]);
  const share = last > first ? (half - first) / (last - first) : 0.5;
  const ends = index === 0 ? [round3(between(at, 0, last)), last] : [first, round3(between(at, first, 1))];
  return withBlend(look, part, [ends[0], round3(ends[0] + share * (ends[1] - ends[0])), ends[1]]);
}

// Mood 1 at the three places: the bottom's, halfway, and the top's.
export function placeColors(look) {
  const [bottom, top] = [look.points[0], topPoint(look)];
  return [bottom, {hue: bottom.hue + topAngle(look) / 2, strength: (bottom.strength + top.strength) / 2,
    light: (bottom.light + top.light) / 2}, top];
}

// The stops of Moods 1 to 4 for a look, as the panel has them (themes/color_map.py).
function lookStops(look) {
  const [bottom, top] = [look.points[0], topPoint(look)];
  const span = topAngle(look);
  const count = span === 0 ? 3 : 9; // RGB between two far hues would be grayish
  const placesOf = ([first, half, last]) => [...(first > 0 ? [[0, 0]] : []),
    ...Array.from({length: count}, (_item, index) => index / (count - 1)).map(part =>
      [part <= 0.5 ? first + 2 * part * (half - first) : half + (2 * part - 1) * (last - half), part]),
    ...(last < 1 ? [[1, 1]] : [])];
  return [0, ...turnsOf(look)].map((angle, index) => placesOf(blendOf(look, index)).map(([position, part]) => ({position,
    color: colorAt(bottom.hue + angle + span * part, bottom.strength + (top.strength - bottom.strength) * part,
      (bottom.light + (top.light - bottom.light) * part) * (1 - look.bottom_dim * (1 - position)))})));
}

const turned = (rgb, angle) => {
  if (wrap(angle) === 0) return rgb;
  const {hue, strength, light} = pointOf(rgb);
  return colorAt(hue + angle, strength, light);
};

// What Moods 1 to 4 look like with the display's `colors`, for their swatches. `stops` are the
// shared theme's, which Moods 2 to 4 are turned from when the colors don't come from the map.
export function partStops(colors, stops) {
  if (colors.source === 'map') return lookStops(colors);
  return [0, ...turnsOf(colors)].map(angle =>
    stops.map(({position, color}) => ({position, color: turned(color, angle)})));
}

// The colors with a hue of their own, as [name, hue]: at the bottom of their bars.
export function partHues(look) {
  const turns = turnsOf(look);
  return PARTS.map((name, index) => [name, wrap(look.points[0].hue + turns[index])])
    .filter((_part, index) => ![0, ...turns.slice(0, index)].some(other => wrap(turns[index] - other) === 0));
}

const round = degrees => Math.round(wrap(degrees)) % 360;
const distanceOf = angle => (angle < 0 ? -1 : 1) * Math.round(Math.min(DISTANCE[1], Math.max(DISTANCE[0], Math.abs(angle))));
const rotated = (look, by) => ({...look, points: look.points.map(point => ({...point, hue: round(point.hue + by)}))});
const withPoint = (look, index, change) =>
  ({...look, points: look.points.map((point, at) => (at === index ? {...point, ...change} : point))});

// The shade is the top's own only when the top is free.
export const withShade = (look, index, shade) => withPoint(look, look.points[index] ? index : 0, shade);

// The look after dragging a handle to a hue. A handle that the scheme fixes to Mood 1 turns
// the whole wheel; the others change the distance.
export function dragged(look, handle, hue) {
  if (handle === 'bottom') return withPoint(look, 0, {hue: round(hue)});
  if (handle === 'top') {
    const angle = turn(hue - look.points[0].hue);
    if (look.top === 'free') return withPoint(look, 1, {hue: round(hue)});
    if (look.top === 'neighbors') return {...look, top_distance: distanceOf(angle)};
    if (look.top === 'triad') return {...look, top_distance: distanceOf(turn(180 - angle))};
    return rotated(look, angle - topAngle(look));
  }
  const index = PARTS.indexOf(handle);
  const angle = turn(hue - look.points[0].hue);
  const {scheme} = look;
  if (scheme === 'free') {
    return {...look, angles: look.angles.map((old, at) => (at === index ? Math.round(angle) : old))};
  }
  if (scheme === 'neighbors' && index < 2) return {...look, distance: distanceOf(index ? angle : -angle)};
  if (scheme === 'triad' && index < 2) return {...look, distance: distanceOf(index ? turn(180 - angle) : turn(angle - 180))};
  if (scheme === 'tetrad' && index !== 1) return {...look, distance: distanceOf(index ? turn(angle - 180) : angle)};
  return rotated(look, turn(angle - turnsOf(look)[index]));
}

// Free starts from where the last scheme had the colors, but none on top of another.
export function withScheme(look, scheme) {
  if (scheme !== 'free' || look.scheme === 'free') return {...look, scheme};
  if (look.scheme === 'family') return {...look, scheme, angles: [...FREE_ANGLES]};
  const angles = [];
  for (const angle of turnsOf(look).map(turn)) {
    const clear = one => [0, ...angles].every(other => Math.abs(turn(one - other)) >= 10);
    angles.push(clear(angle) ? angle : [-180, -50, 50].find(clear));
  }
  return {...look, scheme, angles};
}

// New colors that fit the look's schemes. The hue is clearly another, and with the free scheme
// each goes anywhere, as a free top does. Distances stay as they are set. The shade is never so gray
// or dark that the colors, which share it, look the same. `random` is Math.random but in tests.
const [SHUFFLE_APART, SHUFFLE_STRENGTH, SHUFFLE_LIGHT] = [60, 0.5, 0.6]; // at least
export function shuffled(look, random = Math.random) {
  const from = (low, high) => low + (high - low) * random();
  const percent = low => Math.round(from(low, 1) * 100) / 100;
  const anywhere = () => Math.floor(from(0, 360));
  const point = hue => ({hue: round(hue), strength: percent(SHUFFLE_STRENGTH), light: percent(SHUFFLE_LIGHT)});
  const {points: [bottom, ...rest], angles, scheme} = look;
  const free = scheme === 'free';
  const hue = free ? anywhere() : bottom.hue + from(SHUFFLE_APART, 360 - SHUFFLE_APART);
  return {...look, points: [point(hue), ...rest.map(() => point(anywhere()))],
    angles: free ? angles.map(() => anywhere() - 180) : angles};
}

export function withTop(look, top) {
  const [bottom] = look.points;
  if (top !== 'free') return {...look, top, points: [bottom]};
  if (look.top === 'free') return look;
  const angle = topAngle(look) || look.top_distance;
  return {...look, top, points: [bottom, {...bottom, hue: round(bottom.hue + angle)}]};
}

const NAMES = [[14, 'pink'], [33, 'red'], [45, 'orange-red'], [72, 'orange'], [112, 'yellow'], [128, 'lime'], [160, 'green'],
  [185, 'turquoise'], [222, 'cyan'], [250, 'sky blue'], [282, 'blue'], [312, 'violet'], [338, 'magenta'], [361, 'pink']];

export function nameOf({hue, strength = 1, light = 1}) {
  if (light < 0.08) return 'black';
  const deep = light < 0.35 ? 'dark ' : light < 0.7 ? 'deep ' : '';
  if (strength < 0.08) return {'': 'white', 'deep ': 'gray', 'dark ': 'dark gray'}[deep];
  const name = NAMES.find(([end]) => wrap(hue) < end)[1];
  return `${deep}${strength < 0.45 ? 'soft ' : ''}${name}`;
}

export const describe = look => `${nameOf(look.points[0])}${look.top === 'same' ? '' : ` to ${nameOf(topPoint(look))}`}` +
  ` · ${schemeLabel(look.scheme)}`;

export const TIMES = [[0.5, 'half a second'], [1, '1 second'], [3, '3 seconds'], [10, '10 seconds'],
  [30, '30 seconds'], [60, '1 minute'], [300, '5 minutes']];

// ---- The running structure --------------------------------------------------------------

// Gradient of the layers whose bars have one of these shared colors, hidden ones too:
// {indexes, on} with how many of them have it on. Not of those whose output mode fixes it.
export function gradientOf(structure, parts = partThemes(structure)) {
  const indexes = (structure?.layers || []).flatMap(({layer_type: type, settings}, index) =>
    (parts.includes(settings?.theme) && 'gradient' in settings &&
      !fft.lockedNames(fft.descriptorFor(structure, type), structure.output_backend).has('gradient') ? [index] : []));
  return {indexes, on: indexes.filter(index => structure.layers[index].settings.gradient).length};
}

// A whole structure.set document with a change to the colors, or to the settings of the
// layers at `indexes`.
export function changedDocument(structure, {colors = {}, indexes = [], settings = {}} = {}) {
  const layers = structure.layers.map((item, index) =>
    (indexes.includes(index) ? {...item, settings: {...item.settings, ...settings}} : item));
  return fft.structureDocument(structure.output_backend, layers, {...structure.colors, ...colors});
}
