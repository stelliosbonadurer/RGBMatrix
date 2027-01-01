// The Song recognition rules (programs/fft_song.js), on the generated catalog.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import * as fft from '../../matrix_controller/static/js/programs/fft.js';
import * as song from '../../matrix_controller/static/js/programs/fft_song.js';

const info = JSON.parse(readFileSync(
  new URL('../../matrix_controller/static/fft_catalog.json', import.meta.url), 'utf8')).structure;
const layer = (type, settings = {}) => ({
  layer_type: type,
  settings: {...fft.defaultSettings(fft.descriptorFor(info, type)), ...settings},
});

test('album art and album themes need the song; other layers do not', () => {
  assert.deepEqual([...song.albumThemes(info, 'current-bars')].sort(),
    ['album', 'album_contrast', 'album_skyline', 'album_vivid']);
  assert.equal(song.needsSong(layer('album-art'), info), true);
  assert.equal(song.needsSong(layer('clock'), info), false);
  assert.equal(song.needsSong(layer('music-automata'), info), false);
  assert.equal(song.needsSong(layer('current-bars'), info), false);
  assert.equal(song.needsSong(layer('current-bars', {theme: 'album_skyline'}), info), true);
  assert.equal(song.needsSong({layer_type: 'gone', settings: {}}, info), false);
});

test('a faction\'s theme counts only while there is such a faction', () => {
  const themed = {faction_4_theme: 'album'};
  assert.equal(song.needsSong(layer('music-automata', {...themed, factions: 3}), info), false);
  assert.equal(song.needsSong(layer('music-automata', {...themed, factions: 4}), info), true);
});

test('a particle theme counts only while it is in use', () => {
  const themed = {particle_theme: 'album', particle_color: 'theme'};
  assert.equal(song.needsSong(layer('current-bars', {...themed, particles_enabled: true}), info), true);
  assert.equal(song.needsSong(layer('current-bars', {...themed, particles_enabled: false}), info), false);
  assert.equal(song.needsSong(layer('current-bars', {...themed, particles_enabled: true, particle_color: 'white'}), info), false);
});

test('a rotation counts when it has an album theme or changes at a new song', () => {
  const needs = settings => song.needsSong(layer('current-bars', {rotation_enabled: true, ...settings}), info);
  assert.equal(needs({rotation_themes: ['warm']}), false);
  assert.equal(needs({rotation_themes: ['warm', 'album']}), true);
  assert.equal(needs({rotation_themes: ['album'], rotation_enabled: false}), false);
  assert.equal(needs({rotation_themes: ['warm'], rotation_change: 'song'}), true);
  assert.equal(needs({rotation_themes: ['warm'], rotation_change: 'time_or_song'}), true);
  assert.equal(needs({rotation_themes: ['warm'], rotation_change: 'moment'}), false);
  assert.equal(needs({rotation_themes: ['warm'], rotation_change: 'time_or_moment'}), false);
  assert.equal(needs({rotation_themes: [], rotation_change: 'song'}), false); // nothing to change to
});

test('the lines say what is happening and what is wrong', () => {
  const line = (enabled, state, needed = true) => song.statusLine({enabled, state}, needed);
  assert.equal(song.statusLine(null, true).text, '');
  assert.equal(line(false, 'off', false).text, '');
  assert.equal(line(false, 'off').tone, 'warning');
  for (const state of ['off', 'not_running', 'starting', 'listening', 'found']) {
    assert.equal(line(true, state).tone, 'info');
    assert.notEqual(line(true, state).text, 'On.');
  }
  for (const state of ['limited', 'error', 'unavailable', 'stopped']) assert.equal(line(true, state).tone, 'warning');
  assert.equal(line(true, 'unknown').text, 'On.');
  assert.deepEqual(song.summaryParts({enabled: false, state: 'off'}, true), ['song recognition off']);
  assert.deepEqual(song.summaryParts({enabled: false, state: 'off'}, false), []);
  assert.deepEqual(song.summaryParts({enabled: true, state: 'found'}, true), []);
  assert.equal(song.summaryParts({enabled: true, state: 'limited'}, true).length, 1);
});
