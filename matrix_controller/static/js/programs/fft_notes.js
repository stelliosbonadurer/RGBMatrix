// The factions of a Music automata layer and the notes they share (ADR-0025). No DOM here;
// fft_note_picker.js draws the picker and tests/js/fft_notes.test.mjs covers this.
//
// A `notes` setting holds one faction number for each of the 12 notes, or 0 for nobody.
// Numbers above the count stay stored but feed nobody, so lowering the count and raising it
// again brings them back.
//
// A `ranges` setting holds {low, high} in Hz for each faction there can be (ADR-0026); those
// above the count stay stored too. `edges` are where even ones meet, for each count.

import {colorToHex} from '../model.js';

export const NOBODY = 0;
export const MAX_FACTIONS = 6;
export const factionThemeField = number => `faction_${number}_theme`;
export const FACTION_THEME_FIELDS = Object.freeze(
  Array.from({length: MAX_FACTIONS}, (_, index) => factionThemeField(index + 1)));

// As in core/music_automata.py even_notes: the notes in order, as evenly as they go.
export const evenNotes = (count, notes = 12) =>
  Array.from({length: notes}, (_, note) => 1 + Math.floor(note * count / notes));

const same = (one, other) => one.length === other.length && one.every((item, index) => item === other[index]);
export const isEven = (value, count) => same(value, evenNotes(count, value.length));

// The notes after the count changed: shared out evenly again if they were, else as they are.
export const afterCount = (value, before, count) =>
  (isEven(value, before) ? evenNotes(count, value.length) : value);

// A tap on `note` while `faction` is chosen: it gets the note, or gives it up.
export const tapped = (value, note, faction) =>
  value.map((item, index) => (index === note ? (item === faction ? NOBODY : faction) : item));

// The same for ranges, as in core/music_automata.py even_ranges: side by side, and the widest
// one for each faction that there isn't yet.
export const evenRanges = (count, edges) => edges.map((_edges, index) => {
  const [list, at] = index < count ? [edges[count - 1], index] : [edges[0], 0];
  return {low: list[at], high: list[at + 1]};
});
export const isEvenRanges = (value, edges, count) => {
  const even = evenRanges(count, edges);
  return value.slice(0, count).every(({low, high}, index) => low === even[index].low && high === even[index].high);
};
export const rangesAfterCount = (value, edges, before, count) =>
  (isEvenRanges(value, edges, before) ? evenRanges(count, edges) : value);

// What is wrong with the first `count` ranges, or null. A hidden one is never in the way: see
// `soundRanges`.
export function rangesError(value, count, lowest, highest) {
  for (const [index, {low, high}] of value.slice(0, count).entries()) {
    const ends = [low, high];
    if (ends.some(end => !Number.isFinite(end) || end < lowest || end > highest)) {
      return `Faction ${index + 1}: from ${lowest} to ${highest} Hz.`;
    }
    if (low >= high) return `Faction ${index + 1}: the second number must be higher.`;
  }
  return null;
}

// A wrong range of a faction that isn't there goes back to the widest one.
export const soundRanges = (value, count, edges, lowest, highest) => value.map((range, index) =>
  (index < count || !rangesError([range], 1, lowest, highest) ? range : evenRanges(0, edges)[0]));

// What a range is called: by its middle, in pitch. A very wide one is none of these.
export function rangeName({low, high}) {
  if (!(low > 0 && high > low) || high / low > 60) return '';
  const middle = Math.sqrt(low * high);
  return middle < 250 ? 'bass' : middle < 2500 ? 'mid' : 'high';
}

// Where a range is on a strip from the lowest to the highest frequency, in parts of it.
export function rangePlace({low, high}, lowest, highest) {
  if (!(low > 0 && high > low)) return null;
  const at = hz => Math.min(1, Math.max(0, Math.log(hz / lowest) / Math.log(highest / lowest)));
  return {from: at(low), to: at(high)};
}

export const rangeLines = (value, count) =>
  value.slice(0, count).map(({low, high}, index) => `Faction ${index + 1}: ${low} to ${high} Hz`);

export const factionOf = (item, count) => (item >= 1 && item <= count ? item : NOBODY);

// Each faction's notes as text, then those of nobody: ["Faction 1: C, C#", …, "Nobody: B"].
export function noteLines(value, names, count) {
  const of = number => names.filter((_name, index) => factionOf(value[index], count) === number).join(', ');
  const lines = Array.from({length: count}, (_, index) => `Faction ${index + 1}: ${of(index + 1) || 'none'}`);
  return of(NOBODY) ? [...lines, `Nobody: ${of(NOBODY)}`] : lines;
}

// A faction's color on the page: its theme about where its young cells are. `stops` are the
// theme's badge.
const YOUNG = 0.65;
export function factionColor(stops) {
  const sorted = (stops || []).filter(stop => Number.isFinite(stop?.position) && Array.isArray(stop.color))
    .sort((one, other) => one.position - other.position);
  if (!sorted.length) return null;
  const above = sorted.findIndex(stop => stop.position >= YOUNG);
  if (above === 0) return colorToHex(sorted[0].color.map(Math.round));
  if (above < 0) return colorToHex(sorted.at(-1).color.map(Math.round));
  const [low, high] = [sorted[above - 1], sorted[above]];
  const part = (YOUNG - low.position) / (high.position - low.position);
  return colorToHex(low.color.map((from, channel) => Math.round(from + (high.color[channel] - from) * part)));
}

// The factions' colors side by side, as one CSS background; 'none' without any.
export function factionsCss(colors) {
  const known = colors.map(color => color || '#444444');
  if (!known.length) return 'none';
  const edge = index => `${Math.round(1000 * index / known.length) / 10}%`;
  return `linear-gradient(to right, ${known.map((color, index) => `${color} ${edge(index)} ${edge(index + 1)}`).join(', ')})`;
}
