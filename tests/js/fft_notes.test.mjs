// The factions of a Music automata layer on the page (ADR-0025).
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';

import * as fft from '../../matrix_controller/static/js/programs/fft.js';
import * as library from '../../matrix_controller/static/js/programs/fft_library.js';
import * as notes from '../../matrix_controller/static/js/programs/fft_notes.js';
import * as themes from '../../matrix_controller/static/js/programs/fft_themes.js';

const {structure} = JSON.parse(readFileSync(new URL('../../matrix_controller/static/fft_catalog.json', import.meta.url)));
const descriptor = fft.descriptorFor(structure, 'music-automata');
const field = name => descriptor.fields.find(item => item.name === name);
const NAMES = field('note_factions').notes;

test('the notes are shared out as the program does', () => {
  assert.deepEqual(notes.evenNotes(3), field('note_factions').default);
  assert.equal(field('factions').max, notes.MAX_FACTIONS);
  for (const name of notes.FACTION_THEME_FIELDS) assert.ok(field(name), name);
  for (let count = 1; count <= 6; count += 1) {
    const sizes = Array.from({length: count}, (_, index) => notes.evenNotes(count).filter(item => item === index + 1).length);
    assert.ok(Math.max(...sizes) - Math.min(...sizes) <= 1, `${count}: ${sizes}`);
  }
});

test('a tap gives a note to the chosen faction, and a second one takes it out', () => {
  const start = notes.evenNotes(3);
  const given = notes.tapped(start, 0, 2);
  assert.deepEqual(given.slice(0, 2), [2, 1]);
  assert.equal(notes.tapped(given, 0, 2)[0], notes.NOBODY);
  assert.equal(start[0], 1); // a copy
});

test('another count shares evenly again only what was even', () => {
  assert.deepEqual(notes.afterCount(notes.evenNotes(3), 3, 4), notes.evenNotes(4));
  const own = notes.tapped(notes.evenNotes(3), 0, 3);
  assert.deepEqual(notes.afterCount(own, 3, 2), own);
  // Faction 3's notes are nobody's while there are two.
  assert.deepEqual(notes.noteLines(own, NAMES, 2), ['Faction 1: C#, D, D#', 'Faction 2: E, F, F#, G', 'Nobody: C, G#, A, A#, B']);
  assert.deepEqual(notes.noteLines(own, NAMES, 3), ['Faction 1: C#, D, D#', 'Faction 2: E, F, F#, G', 'Faction 3: C, G#, A, A#, B']);
});

const ranges = field('faction_ranges');
const {edges, min, max} = ranges;

test('even ranges are the program\'s, side by side, and bass, mid, and high for three', () => {
  assert.deepEqual(notes.evenRanges(3, edges), ranges.default);
  assert.deepEqual(notes.evenRanges(3, edges).slice(0, 3).map(notes.rangeName), ['bass', 'mid', 'high']);
  for (let count = 1; count <= 6; count += 1) {
    const even = notes.evenRanges(count, edges);
    assert.equal(even.length, 6);
    assert.equal(notes.rangesError(even, 6, min, max), null);
    assert.ok(even.slice(1, count).every(({low}, index) => low === even[index].high), `${count}`);
    assert.deepEqual([even[0].low, even[count - 1].high], [50, 10000]);
  }
});

test('another count spreads only ranges that were even', () => {
  const even = notes.evenRanges(3, edges);
  assert.deepEqual(notes.rangesAfterCount(even, edges, 3, 4), notes.evenRanges(4, edges));
  const own = even.map((range, index) => (index ? range : {low: 30, high: 90}));
  assert.equal(notes.rangesAfterCount(own, edges, 3, 4), own);
});

test('a wrong range names its faction, and one that isn\'t shown is never in the way', () => {
  const even = notes.evenRanges(3, edges);
  const change = (at, range) => even.map((item, index) => (index === at ? {...item, ...range} : item));
  assert.match(notes.rangesError(change(1, {low: 2000}), 3, min, max), /^Faction 2: .*higher/);
  for (const range of [{low: 19}, {high: 20001}, {high: NaN}]) {
    assert.match(notes.rangesError(change(0, range), 3, min, max), /^Faction 1: from 20 to 20000 Hz/);
  }
  const hidden = change(4, {low: NaN});
  assert.equal(notes.rangesError(hidden, 3, min, max), null);
  assert.deepEqual(notes.soundRanges(hidden, 3, edges, min, max), even);
});

test('a range has a name and a place on the strip', () => {
  assert.equal(notes.rangeName({low: 50, high: 10000}), '');
  assert.equal(notes.rangeName({low: 300, high: 200}), '');
  assert.deepEqual(notes.rangePlace({low: 20, high: 20000}, min, max), {from: 0, to: 1});
  assert.ok(Math.abs(notes.rangePlace({low: 200, high: 2000}, min, max).from - 1 / 3) < 1e-9);
  assert.equal(notes.rangePlace({low: NaN, high: 200}, min, max), null);
});

test('the notes show when it is based on them, and the ranges else', () => {
  const shown = based_on => ['note_factions', 'jump_db', 'note_window', 'faction_ranges', 'range_jump_db', 'range_window']
    .filter(name => fft.isShown(field(name), {based_on}, descriptor.fields));
  assert.deepEqual(shown('notes'), ['note_factions', 'jump_db', 'note_window']);
  assert.deepEqual(shown('ranges'), ['faction_ranges', 'range_jump_db', 'range_window']);
  const layer = {layer_type: 'music-automata', visible: true, settings: {...fft.defaultSettings(descriptor), based_on: 'ranges'}};
  const rows = library.layerDetail(layer, structure).sections.flatMap(section => section.rows);
  assert.deepEqual(rows.find(row => row.name === 'faction_ranges').text,
    ['Faction 1: 50 to 250 Hz', 'Faction 2: 250 to 2000 Hz', 'Faction 3: 2000 to 10000 Hz']);
});

test('what belongs to bursts shows only with them', () => {
  assert.equal(fft.isShown(field('hit_patches'), {spawning: 'bursts'}, descriptor.fields), false);
  assert.equal(fft.isShown(field('hit_patches'), {spawning: 'hits'}, descriptor.fields), true);
  const names = ['fill_seconds', 'burst_from', 'burst_patches', 'burst_on_drums', 'burst_on_jump', 'burst_loudness'];
  const shown = spawning => names.filter(name => fft.isShown(field(name), {spawning}, descriptor.fields));
  assert.equal(field('spawning').default, 'hits');
  assert.deepEqual(shown('hits'), []);
  assert.deepEqual(shown('bursts'), names);
});

test('the color of a faction is its theme where young cells are', () => {
  const stops = [{position: 1, color: [255, 255, 255]}, {position: 0, color: [0, 0, 0]}, {position: 0.5, color: [100, 0, 0]}];
  assert.equal(notes.factionColor(stops), '#934d4d');
  assert.equal(notes.factionColor([{position: 0, color: [1, 2, 3]}]), '#010203');
  assert.equal(notes.factionColor([]), null);
  assert.equal(notes.factionsCss(['#ff0000', null]), 'linear-gradient(to right, #ff0000 0% 50%, #444444 50% 100%)');
});

test('a faction\'s theme has the bars\' choices, saved themes too', () => {
  const saved = [{name: 'my_sea', display_name: 'Sea', category: 'custom', badge: [], copy_source: {}}];
  const info = themes.withThemeChoices(structure, saved);
  const choices = themes.themeChoices(info, 'current-bars');
  assert.ok(choices.includes('my_sea'));
  const fields = fft.descriptorFor(info, 'music-automata').fields;
  for (const name of notes.FACTION_THEME_FIELDS) {
    const item = fields.find(other => other.name === name);
    assert.deepEqual(item.choices, choices, name);
    assert.equal(item.choice_metadata, undefined, name); // sent once, with the bars' Theme
  }
  assert.deepEqual(themes.themeMetadata(info, 'music-automata'), themes.themeMetadata(info, 'current-bars'));
  assert.equal(themes.themeMetadata(info, 'clock'), null);
  assert.equal(themes.themeDefault(info, 'music-automata', 'faction_2_theme'), 'display_color_2');
  // And none of them after the run that had it.
  assert.equal(themes.themeChoices(themes.themeInfo(info, [], false), 'music-automata').includes('my_sea'), false);
});

test('only the themes of the factions there are show', () => {
  const shown = factions => notes.FACTION_THEME_FIELDS.filter(name => fft.isShown(field(name), {factions}, descriptor.fields)).length;
  assert.deepEqual([1, 3, 6].map(shown), [1, 3, 6]);
});

test('the library lists the notes of each faction, and the card says how many there are', () => {
  const settings = fft.defaultSettings(descriptor);
  const layer = {layer_type: 'music-automata', visible: true, settings};
  const rows = library.layerDetail(layer, structure).sections.flatMap(section => section.rows);
  assert.deepEqual(rows.find(row => row.name === 'note_factions').text,
    ['Faction 1: C, C#, D, D#', 'Faction 2: E, F, F#, G', 'Faction 3: G#, A, A#, B']);
  assert.ok(rows.every(row => !row.changed && !row.missing));
  assert.deepEqual(fft.layerSummary(layer), ['3 factions']);
});
