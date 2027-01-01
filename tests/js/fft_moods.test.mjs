// Moods (programs/fft_moods.js), on the generated catalog's colors.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import {reconcileColors} from '../../matrix_controller/static/js/programs/fft_colors.js';
import * as moods from '../../matrix_controller/static/js/programs/fft_moods.js';

const {structure: info} = JSON.parse(readFileSync(new URL('../../matrix_controller/static/fft_catalog.json', import.meta.url)));
const colors = {...info.colors, source: 'map'};
const list = [{name: 'Slow', colors}, {name: 'Party', colors}];

test('a mood is saved at the end, or in the place of the one with its name', () => {
  const other = {...colors, bottom_dim: 0.3};
  assert.deepEqual(moods.withMood(list, 'New', other).map(({name}) => name), ['Slow', 'Party', 'New']);
  assert.deepEqual(moods.withMood(list, 'slow', other), [{name: 'slow', colors: other}, list[1]]);
  assert.deepEqual(moods.withName(list, 'Party', 'Loud').map(({name}) => name), ['Slow', 'Loud']);
  assert.deepEqual(moods.without(list, 'Slow'), [list[1]]);
});

test('names that cannot be used say why', () => {
  assert.match(moods.nameTrouble(list, ''), /name first/);
  assert.match(moods.nameTrouble(list, 'a'.repeat(65)), /at most 64/);
  assert.equal(moods.nameTrouble(list, 'slow'), ''); // saving asks to replace it
  assert.match(moods.nameTrouble(list, 'slow', 'Party'), /already a mood Slow/);
  assert.equal(moods.nameTrouble(list, 'SLOW', 'Slow'), '');
});

test('colors are alike but for the rounding of a report', () => {
  assert.ok(moods.alike(colors, {...JSON.parse(JSON.stringify(colors)), points: [{hue: 250.004, strength: 1, light: 1}]}));
  assert.ok(!moods.alike(colors, {...colors, points: [{hue: 251, strength: 1, light: 1}]}));
  assert.ok(!moods.alike(colors, {...colors, music_hue: 'notes'}));
  assert.ok(!moods.alike({own_blends: [null]}, {own_blends: [[0, 0.5, 1]]}));
  assert.ok(!moods.alike(colors, {...colors, more: 1}));
});

test('one from an older version gets the settings it lacks', () => {
  const {music_moments: _moments, music_hue: _hue, ...older} = colors;
  assert.deepEqual(reconcileColors(older, info).colors, colors);
  const going = {...colors, music_moods: [{name: 'A'}]};
  assert.deepEqual(reconcileColors(going, info).colors, going); // the list and all beside it stay
  assert.deepEqual(reconcileColors({...colors, theme: 'my_gone'}, info).unavailable.map(({from}) => from), ['my_gone']);
});

test('big moments go to copies of the moods, which follow the saved ones', () => {
  const names = ['points', 'scheme'];
  const all = [...list, {name: 'Sea', colors: {...colors, source: 'theme'}}];
  assert.ok(!('music_moods' in moods.bare(colors)));
  const entries = moods.forMusic(all, names);
  assert.deepEqual(entries, ['Slow', 'Party'].map(name => ({name, points: colors.points, scheme: colors.scheme})));
  const scene = {name: 'Old', scheme: 'triad'};
  const known = ['Slow', 'Party', 'Sea'];
  const triad = moods.forMusic([{name: 'Slow', colors: {...colors, scheme: 'triad'}}, list[1]], names);
  assert.deepEqual(moods.followed([entries[0], scene], triad, known), [triad[0], scene]); // updated
  assert.deepEqual(moods.followed(entries, [{...entries[0], name: 'Calm'}, entries[1]], known, ['Slow', 'Calm']).map(({name}) => name), ['Calm', 'Party']);
  assert.deepEqual(moods.followed(entries, [entries[1]], known), [entries[1]]); // deleted
});

test('a tile has a stripe for each different color', () => {
  const count = css => css.split('no-repeat').length - 1;
  assert.equal(count(moods.stripes({...colors, scheme: 'family'})), 1);
  assert.equal(count(moods.stripes({...colors, scheme: 'tetrad'})), 4);
  assert.equal(count(moods.stripes({...colors, source: 'theme', scheme: 'neighbors'}, [{position: 0, color: [255, 0, 0]}, {position: 1, color: [255, 255, 0]}])), 3);
});

test('its description says the colors and what the music does', () => {
  assert.match(moods.describe({...colors, scheme: 'triad'}), /· Triad · the music moves nothing$/);
  assert.match(moods.describe({...colors, music_influence: 0.5, music_hue: 'notes', music_moments: true}), /music 50 %: loudness, notes and big moments$/);
  assert.match(moods.describe({...colors, music_influence: 0.5, music_loudness: false, music_tone: false, music_beat: true}), /music 50 %: beat$/);
  assert.match(moods.describe({...colors, drift: 'wander'}), /the music moves nothing · wanders$/);
  assert.equal(moods.describe({...colors, source: 'theme'}, 'Ocean'), 'Ocean · Adjacent');
});
