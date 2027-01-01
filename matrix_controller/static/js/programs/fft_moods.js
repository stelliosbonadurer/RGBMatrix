// Moods (ADR-0019): the display's shared colors and how the music moves them, saved without
// layers. No DOM here; color_moods.js draws them.

import * as map from './color_map.js';
import {gradientCss} from './fft_themes.js';

export const MAX_MOODS = 32; // as in moods.py
export const MAX_NAME = 64;

const folded = name => name.toLowerCase();
export const find = (moods, name) => moods.find(mood => folded(mood.name) === folded(name));

// What is wrong with a new name, or ''. `renamed` is the mood that gets it, when one does.
export function nameTrouble(moods, name, renamed = null) {
  if (!name) return 'Give the mood a name first.';
  if ([...name].length > MAX_NAME) return `A name has at most ${MAX_NAME} characters.`;
  const taken = find(moods, name);
  if (renamed !== null && taken && taken.name !== renamed) return `There is already a mood ${taken.name}.`;
  return '';
}

// The list with a mood saved: in the place of the one with its name, or else at the end.
export function withMood(moods, name, colors) {
  const at = moods.indexOf(find(moods, name));
  return at < 0 ? [...moods, {name, colors}] : moods.map((mood, index) => (index === at ? {name, colors} : mood));
}
export const withName = (moods, name, next) => moods.map(mood => (mood.name === name ? {...mood, name: next} : mood));
export const without = (moods, name) => moods.filter(mood => mood.name !== name);

// What a mood has of `colors`: not the moods that big moments go to, as it would hold itself.
export const bare = ({music_moods: _moods, ...colors}) => colors;

// ---- The moods that big moments go to (ADR-0020): copies of a mood's look, with its name -----

// `moods` have the colors as the running FFT takes them. One from a theme has no look to go to.
export const forMusic = (moods, lookNames) => moods.filter(({colors}) => colors.source === 'map')
  .map(({name, colors}) => ({name, ...Object.fromEntries(lookNames.map(key => [key, colors[key]]))}));

// Those of the music after the saved moods changed: the same ones, with their new looks and names.
// `known` are the names before, so one that only a scene has stays. `renamed` is [from, to].
export function followed(entries, available, known, renamed = []) {
  return entries.flatMap(entry => {
    const name = entry.name === renamed[0] ? renamed[1] : entry.name;
    const now = available.find(one => one.name === name);
    return now ? [now] : known.includes(entry.name) ? [] : [entry];
  });
}

// Whether two values are the same, but for the rounding of a report.
export function alike(one, other) {
  if (typeof one === 'number' && typeof other === 'number') return Math.abs(one - other) < 0.006;
  if (!one || !other || typeof one !== 'object' || typeof other !== 'object') return one === other;
  const keys = Object.keys(one);
  return keys.length === Object.keys(other).length && keys.every(key => key in other && alike(one[key], other[key]));
}

// Its different colors, one stripe under the other, as a CSS background. `stops` are its theme's.
export function stripes(colors, stops = []) {
  const all = [...new Set(map.partStops(colors, stops).map(each => gradientCss(each)))];
  return all.map((css, index) => `${css} 0 ${all.length > 1 ? index * 100 / (all.length - 1) : 0}% / 100% ${100 / all.length}% no-repeat`).join(', ');
}

const joined = names => (names.length < 2 ? names.join('') : `${names.slice(0, -1).join(', ')} and ${names.at(-1)}`);

// What it is in words. `themeName` is its theme's, for one that doesn't come from the wheel.
export function describe(colors, themeName) {
  if (colors.source !== 'map') return `${themeName} · ${map.schemeLabel(colors.scheme)}`;
  const by = [colors.music_loudness && 'loudness', colors.music_tone && (colors.music_hue === 'notes' ? 'notes' : 'tone'),
    colors.music_beat && 'beat', colors.music_moments && 'big moments'].filter(Boolean);
  const part = Math.round(colors.music_influence * 100);
  return `${map.describe(colors)} · ${part && by.length ? `music ${part} %: ${joined(by)}` : 'the music moves nothing'}${{wander: ' · wanders', jump: ' · jumps'}[colors.drift] || ''}`;
}
