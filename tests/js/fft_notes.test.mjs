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
