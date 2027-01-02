// The Theme Maker's rules: a list of colors on the color map, what Generate puts in it,
// and the custom theme it is saved as. No DOM here; theme_maker.js draws it.
//
// A list never changes: each function returns another one, so Undo only keeps the old ones.
// {colors, steps, placed, scheme, top, shades}, the first color at the bottom (or the left):
//   a color   {hue, strength, light, rgb, locked, at}. `rgb` is a saved color's exact
//             channels, until someone moves it, as the map can't hold every color
//   at        where it lies, 0 to 1; with `steps`, where its band starts
//   placed    someone moved a place, so they are no longer evenly spread

import {SCHEMES as MAP_SCHEMES, TOPS as MAP_TOPS, colorOf, nameOf, pointOf, toLab, topAngle, turn, turnsOf, wrap} from './color_map.js';
import * as themes from './fft_themes.js';

export const DARKEST = 0.2; // the disc's: built-in themes start darker than the driver goes
const ANY = 'any';
export const SCHEMES = [[ANY, 'Any'], ...MAP_SCHEMES.filter(([name]) => name !== 'free')];
export const TOPS = [[ANY, 'Any'], ['white', 'White'],
  ...MAP_TOPS.filter(([name]) => name !== 'free' && name !== 'white').map(([name, label]) => [name, name === 'same' ? 'One hue' : label])];
export const SHADES = [['rise', 'Deep to bright'], ['bright', 'All bright'], ['mixed', 'Mixed']];
export const OVERFLOWS = [['same', 'The same colors'], ['brighter', 'The same, brighter'], ['own', 'Colors of their own']];
const NEW_COLORS = 4;
const TOP_DISTANCE = 50;
const RULES = {scheme: ANY, top: ANY, shades: 'rise'};

const clamp = (value, low, high) => Math.min(high, Math.max(low, value));
const round3 = value => Math.round(value * 1000) / 1000;
const isEven = (value, other) => Math.abs(value - other) < 0.0051;
export const rgbOf = color => color.rgb || colorOf(color);
// Hard steps take two stops a color.
export const maxColors = list => (list.steps ? themes.MAX_STOPS / 2 : themes.MAX_STOPS);

// ---- Places --------------------------------------------------------------------------------

const evenAt = (index, count, steps) => round3(index / (steps ? count : count - 1));
const withPlaces = (list, places) => ({...list, colors: list.colors.map((color, index) => ({...color, at: places[index]}))});
const spread = list => withPlaces(list, list.colors.map((_color, index) => evenAt(index, list.colors.length, list.steps)));
// After the number of colors changed: the ends stay ends.
const settled = list => {
  if (!list.placed) return spread(list);
  return withPlaces(list, list.colors.map((color, index) => (index === 0 ? 0
    : index === list.colors.length - 1 && !list.steps ? 1 : color.at)));
};

// The colors whose place can change: a band's start, or a color between the ends.
export const hasPlace = (list, index) => index > 0 && (list.steps || index < list.colors.length - 1);

export function placed(list, index, at) {
  if (!hasPlace(list, index)) return list;
  const {colors} = list;
  const place = round3(clamp(at, colors[index - 1].at, colors[index + 1]?.at ?? 1));
  return {...list, placed: true, colors: colors.map((color, other) => (other === index ? {...color, at: place} : color))};
}

export function withSteps(list, steps) {
  const {colors} = list;
  if (steps === list.steps || (steps && colors.length > themes.MAX_STOPS / 2)) return list;
  if (!list.placed) return spread({...list, steps});
  const last = colors.length - 1;
  return withPlaces({...list, steps}, colors.map(({at}, index) => {
    if (index === 0) return 0;
    if (steps) return round3((colors[index - 1].at + at) / 2);
    return index === last ? 1 : round3((at + colors[index + 1].at) / 2);
  }));
}

// ---- To and from a theme's stops --------------------------------------------------------------

export function stopsOf({colors, steps}) {
  if (!steps) return colors.map(color => ({position: color.at, color: [...rgbOf(color)]}));
  return colors.flatMap((color, index) => [color.at, colors[index + 1]?.at ?? 1]
    .map(position => ({position, color: [...rgbOf(color)]})));
}

const sameColor = (one, other) => one.every((channel, index) => channel === other[index]);
const isSteps = stops => stops.length >= 4 && stops.length % 2 === 0 && stops.every((stop, index) =>
  (index % 2 ? sameColor(stop.color, stops[index - 1].color) : index === 0 || stop.position === stops[index - 1].position));

export function listOf(stops) {
  const steps = isSteps(stops);
  const shown = steps ? stops.filter((_stop, index) => index % 2 === 0) : stops;
  return {...RULES, steps, placed: !shown.every(({position}, index) => isEven(position, evenAt(index, shown.length, steps))),
    colors: shown.map(({position, color}) => ({...pointOf(color), rgb: [...color], locked: false, at: position}))};
}

// ---- Generate ------------------------------------------------------------------------------------

const chroma = rgb => Math.hypot(...toLab(rgb).slice(1));
const distance = (one, other) => {
  const [first, second] = [toLab(one), toLab(other)];
  return Math.hypot(...first.map((value, index) => value - second[index]));
};
// 0 to 1: how much of their color two neighbors lose halfway between them. The panel blends
// red, green, and blue, so opposite hues meet in gray. Near white it doesn't show.
export function loss(one, other) {
  const middle = one.map((channel, index) => Math.round((channel + other[index]) / 2));
  const ends = (chroma(one) + chroma(other)) / 2;
  return ends < 0.07 || toLab(middle)[0] > 0.86 ? 0 : clamp(1 - chroma(middle) / ends, 0, 1);
}
const GRAY = 0.42;

// The first color that turns gray where it blends with the one before, or 0.
export function grayAt({colors, steps}) {
  if (steps) return 0;
  return Math.max(0, colors.findIndex((color, index) => index > 0 && color.at > colors[index - 1].at &&
    loss(rgbOf(colors[index - 1]), rgbOf(color)) > GRAY));
}

const between = random => (low, high) => low + random() * (high - low);

function shadeFor(shades, part, within) {
  if (shades === 'rise') {
    return {strength: clamp(within(0.95, 1.05) - part * within(0.1, 0.5), 0.3, 1),
      light: clamp(within(0.42, 0.6) + part * 0.55, 0.42, 1)};
  }
  if (shades === 'bright') return {strength: within(0.65, 1), light: within(0.92, 1)};
  return {strength: within(0.3, 1), light: within(0.5, 1)};
}

// Each color's turn from the first: the scheme's hues in order round the wheel. Where two
// that lie far apart would blend through gray and one of them is there twice, one of the
// two goes halfway instead.
function turnsFor(scheme, count, steps, within) {
  const side = within(0, 1) < 0.5 ? 1 : -1;
  const angles = [...new Set([0, ...turnsOf({scheme, distance: within(28, 62), complement: false})])]
    .sort((one, other) => one - other).map(angle => angle * side);
  const turns = Array.from({length: count}, (_item, index) => angles[Math.floor(index * angles.length / count)]);
  if (steps) return turns;
  for (let index = 1; index < count; index += 1) {
    if (Math.abs(turns[index] - turns[index - 1]) < 110) continue;
    const middle = (turns[index] + turns[index - 1]) / 2;
    const twice = [index > 1 && turns[index - 2] === turns[index - 1] ? index - 1 : 0,
      turns[index + 1] === turns[index] ? index : 0].filter(Boolean);
    if (twice.length) turns[twice[Math.floor(within(0, twice.length))]] = middle;
  }
  return turns;
}

// The last color as the rule has it, from the first.
export function topped(list) {
  const {colors, top} = list;
  const last = colors.at(-1);
  if (top === ANY || last.locked) return list;
  const white = top === 'white';
  const {rgb: _exact, ...rest} = last;
  const made = {...rest, hue: wrap(colors[0].hue + topAngle({top, top_distance: TOP_DISTANCE})),
    strength: white ? 0 : Math.max(0.55, last.strength), light: white ? 1 : Math.max(0.85, last.light)};
  return {...list, colors: [...colors.slice(0, -1), made]};
}

const TRIES = 40;

// Every color that isn't locked, new. The first locked one sets the hue; with none, `fresh`
// takes a random hue, and otherwise the first color keeps its own. Of the tries the best
// stays: neighbors that differ, and don't turn gray.
export function generated(list, {fresh = true, random = Math.random} = {}) {
  const within = between(random);
  const {colors, steps} = list;
  const count = colors.length;
  const lock = colors.findIndex(color => color.locked);
  const anchor = Math.max(0, lock);
  const hue = fresh && lock < 0 ? within(0, 360) : colors[anchor].hue;
  const known = SCHEMES.filter(([name]) => name !== ANY);
  const scheme = list.scheme === ANY ? known[Math.floor(within(0, known.length))][0] : list.scheme;
  let best = null;
  for (let turnOf = 0; turnOf < TRIES; turnOf += 1) {
    const turns = turnsFor(scheme, count, steps, within);
    const made = topped({...list, colors: colors.map((color, index) => (color.locked ? color : {
      hue: wrap(hue - turns[anchor] + turns[index] + (index === anchor ? 0 : within(-9, 9))),
      ...shadeFor(list.shades, index / (count - 1), within), locked: false, at: color.at,
    }))});
    const seen = made.colors.map(rgbOf);
    let score = 0;
    for (let index = 1; index < count; index += 1) {
      score -= (steps ? 0 : 2 * loss(seen[index - 1], seen[index])) + 4 * Math.max(0, 0.13 - distance(seen[index - 1], seen[index]));
    }
    if (!best || score > best.score) best = {score, made};
  }
  return best.made;
}

export const newList = random => generated(spread({...RULES, steps: false, placed: false,
  colors: Array.from({length: NEW_COLORS}, () => ({hue: 0, strength: 1, light: 1, locked: false, at: 0}))}), {random});

// ---- Changes by hand ------------------------------------------------------------------------------

// A color with another hue, strength, light, or exact `rgb`. The last one, changed by hand,
// follows the first no more; and it follows when the first changes.
export function recolored(list, index, change) {
  const {rgb: _exact, ...rest} = list.colors[index];
  const next = change.rgb ? {...rest, ...pointOf(change.rgb), rgb: [...change.rgb]}
    : {...rest, light: Math.max(DARKEST, rest.light), ...change};
  const colors = list.colors.map((color, other) => (other === index ? next : color));
  if (index === colors.length - 1) return {...list, colors, top: ANY};
  return index === 0 ? topped({...list, colors}) : {...list, colors};
}

export const locked = (list, index) => ({...list,
  colors: list.colors.map((color, other) => (other === index ? {...color, locked: !color.locked} : color))});

// A new color before `index` (1 or more), halfway round the wheel between its neighbors.
export function inserted(list, index) {
  const {colors} = list;
  if (colors.length >= maxColors(list) || index < 1 || index >= colors.length) return list;
  const [one, other] = [colors[index - 1], colors[index]];
  // A color with no hue of its own takes the other's.
  const from = one.strength < 0.08 ? other.hue : one.hue;
  const to = other.strength < 0.08 ? one.hue : other.hue;
  const added = {hue: wrap(from + turn(to - from) / 2), strength: Math.max(0.6, (one.strength + other.strength) / 2),
    light: (one.light + other.light) / 2, locked: false, at: round3((one.at + other.at) / 2)};
  return settled({...list, colors: [...colors.slice(0, index), added, ...colors.slice(index)]});
}

export function removed(list, index) {
  if (list.colors.length <= themes.MIN_STOPS) return list;
  return settled({...list, colors: list.colors.filter((_color, other) => other !== index)});
}

// A color at another place in the list. The places stay where they are.
export function moved(list, from, to) {
  if (from === to || to < 0 || to >= list.colors.length) return list;
  const colors = [...list.colors];
  colors.splice(to, 0, ...colors.splice(from, 1));
  const ends = [0, colors.length - 1];
  return withPlaces({...list, colors, top: ends.includes(from) || ends.includes(to) ? ANY : list.top}, list.colors.map(color => color.at));
}

// ---- The whole theme: its main colors and those of the overflow --------------------------------------

// {axis, overflow, lists}: the main list, then the overflow's when they are its own.
const BRIGHTER = [0.35, 0.65]; // as the built-in themes do (themes/palettes.py)
const washed = stops => BRIGHTER.map(amount => stops.map(({position, color}) =>
  ({position, color: color.map(channel => Math.trunc(channel + (255 - channel) * amount))})));
const sameStops = (one, other) => JSON.stringify(one) === JSON.stringify(other);

export function draftOf({axis, stops, overflow}) {
  const plain = list => list.map(({position, color}) => ({position, color}));
  const own = overflow.map(plain);
  const kind = !own.length ? 'same' : sameStops(own, washed(plain(stops))) ? 'brighter' : 'own';
  return {axis, overflow: kind, lists: [plain(stops), ...(kind === 'own' ? own : [])].map(listOf)};
}

export const newDraft = random => ({axis: 'height', overflow: 'same', lists: [newList(random)]});

// `meta` is the theme's name, display name, description, and category.
export function themeOf({axis, overflow, lists}, meta) {
  const [stops, ...own] = lists.map(stopsOf);
  return {name: meta.name, display_name: meta.display_name, description: meta.description, category: meta.category,
    axis, stops, overflow: overflow === 'own' ? own : overflow === 'brighter' ? washed(stops) : []};
}

export function withOverflow(draft, overflow) {
  if (overflow === draft.overflow) return draft;
  const [main] = draft.lists;
  const own = overflow === 'own' ? washed(stopsOf(main)).map(listOf) : [];
  return {...draft, overflow, lists: [main, ...own]};
}
export const withList = (draft, index, list) => ({...draft, lists: draft.lists.map((old, other) => (other === index ? list : old))});
export const addedOverflow = draft => (draft.lists.length > themes.MAX_OVERFLOW ? draft
  : {...draft, lists: [...draft.lists, draft.lists.at(-1)]});
export const removedOverflow = (draft, index) => (draft.lists.length === 2 ? {...draft, overflow: 'same', lists: [draft.lists[0]]}
  : {...draft, lists: draft.lists.filter((_list, other) => other !== index)});

// The stops without those that the blend between the others gives anyway, to a few steps of
// 255, which nobody sees.
const UNSEEN = 5;
export function fewerStops(stops) {
  // Of several at one place only the outer two show.
  const seen = stops.filter(({position}, index) => index === 0 || index === stops.length - 1
    || position !== stops[index - 1].position || position !== stops[index + 1].position);
  if (seen.length < stops.length) return fewerStops(seen);
  const [first, last] = [stops[0], stops.at(-1)];
  const span = last.position - first.position;
  const off = stops.map(({position, color}) => Math.max(...color.map((channel, index) =>
    Math.abs(channel - first.color[index] - (last.color[index] - first.color[index]) * (span > 0 ? (position - first.position) / span : 0)))));
  const worst = off.indexOf(Math.max(...off.slice(1, -1), 0), 1);
  if (stops.length <= 2 || off[worst] <= UNSEEN) return [first, last];
  return [...fewerStops(stops.slice(0, worst + 1)), ...fewerStops(stops.slice(worst)).slice(1)];
}

// A new theme of colors that the display shows, `stops`. Its overflow is as the color map's.
export function themeOfColors(stops, existing) {
  const made = {axis: 'height', overflow: 'brighter', lists: [listOf(fewerStops(stops))]};
  return themeOf(made, {...themes.newTheme(existing), display_name: suggestedName(made, existing)});
}

// A name to start from: what the ends look like.
export function suggestedName({lists: [{colors}]}, existing) {
  const [from, to] = [nameOf(colors[0]), nameOf(colors.at(-1))];
  const text = from === to ? from : `${from} to ${to}`;
  return themes.freeDisplayName(text[0].toUpperCase() + text.slice(1), existing);
}

// ---- The saved file ----------------------------------------------------------------------------------

const list = document => (Array.isArray(document?.themes) ? document.themes : []);
export const savedTheme = (document, name) => list(document).find(theme => theme.name === name) || null;

// The whole document with one theme added, last or `at` a place, or changed where it is.
export function withTheme(document, theme, at = Infinity) {
  const old = list(document);
  const next = old.some(({name}) => name === theme.name) ? old.map(other => (other.name === theme.name ? theme : other)) : [...old.slice(0, at), theme, ...old.slice(at)];
  return themes.savedDocument({themes: next});
}
export const withoutTheme = (document, name) => ({themes: list(document).filter(theme => theme.name !== name)});

// The first thing wrong with saving `theme` in this document, or ''.
export function problemOf(document, theme) {
  const errors = themes.themeErrors(document);
  const index = document.themes.findIndex(({name}) => name === theme.name);
  return errors[`${index}.name`] || (errors[`${index}.category`] && `Folder: ${errors[`${index}.category`]}`)
    || (errors[`${index}.description`] && `Description: ${errors[`${index}.description`]}`)
    || errors.document || Object.values(errors)[0] || '';
}

// ---- The simulated panel ------------------------------------------------------------------------------

// The colors at `size` places, blended as themes/color_stops.py does.
export function tableOf(stops, size) {
  let part = 0;
  return Array.from({length: size}, (_item, index) => {
    const at = index / (size - 1);
    while (part < stops.length - 2 && at > stops[part + 1].position) part += 1;
    const [low, high] = [stops[part], stops[part + 1]];
    const span = high.position - low.position;
    const blend = span > 0 ? clamp((at - low.position) / span, 0, 1) : 0;
    return low.color.map((channel, index2) => Math.trunc(channel + (high.color[index2] - channel) * blend));
  });
}

// How tall `columns` bars are at `seconds`, 0 to 1: made up, with a beat, bass at the left.
export function simulatedBars(columns, seconds) {
  const beat = Math.exp(-3 * ((seconds * 1.9) % 1));
  return Array.from({length: columns}, (_item, column) => {
    const across = column / columns;
    const wave = 0.5 + 0.24 * Math.sin(seconds * 2.1 + column * 0.55) + 0.2 * Math.sin(seconds * 3.7 - column * 0.31) +
      0.12 * Math.sin(seconds * 7 + column * 1.7);
    return clamp((wave + 0.4 * beat * (1 - across)) * (1.12 - 0.35 * across), 0.05, 1);
  });
}
