// The factions of a Music automata layer and the notes they share (ADR-0025). No DOM here;
// fft_note_picker.js draws the picker and tests/js/fft_notes.test.mjs covers this.
//
// A `notes` setting holds one faction number for each of the 12 notes, or 0 for nobody.
// Numbers above the count stay stored but feed nobody, so lowering the count and raising it
// again brings them back.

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
