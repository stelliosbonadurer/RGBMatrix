// Song recognition on the Evolvi Music page (ADR-0011): which layers need the switch,
// and what the Analyzer row says about it. No DOM here; fft_song_controls.js draws it
// and tests/js/fft_song.test.mjs covers it.

import * as colorRules from './fft_colors.js';
import * as fft from './fft.js';
import * as themes from './fft_themes.js';

const ALBUM_ART = 'album-art';
const ALBUM_CATEGORY = 'album';

// The album themes, from the running program's or the catalog's own theme metadata.
export function albumThemes(info, layerType) {
  return new Set((themes.themeMetadata(info, layerType) || [])
    .filter(theme => theme.category === ALBUM_CATEGORY && !themes.isCustomName(theme.name))
    .map(theme => theme.name));
}

const bySong = ({rotation_change}) => rotation_change === 'song' || rotation_change === 'time_or_song';

// Whether a draft layer uses the playing song, hidden or not: album art, an album
// theme in a theme field that is in use (a particle theme only counts when shown), or a
// rotation that has one or changes at a new song. A part of the display's shared `colors`
// needs what they need.
export function needsSong(layer, info, colors = null) {
  if (layer.layer_type === ALBUM_ART) return true;
  const fields = fft.descriptorFor(info, layer.layer_type)?.fields || [];
  const album = albumThemes(info, layer.layer_type);
  if (colors && colors.source !== 'map' && colorRules.takesPart(layer, info) && (album.has(colors.theme) ||
    (colors.rotation_enabled && colors.rotation_themes.length &&
      (bySong(colors) || colors.rotation_themes.some(name => album.has(name)))))) return true;
  const list = fields.find(field => field.name === themes.THEME_LIST_FIELD);
  const listed = layer.settings?.[themes.THEME_LIST_FIELD];
  if (list && Array.isArray(listed) && listed.length && fft.isShown(list, layer.settings, fields) &&
    (bySong(layer.settings) || listed.some(name => album.has(name)))) return true;
  return fields.some(field => themes.THEME_FIELDS.includes(field.name) &&
    album.has(layer.settings?.[field.name]) && fft.isShown(field, layer.settings, fields));
}

export const QUESTION = 'This needs song recognition, which is off. While a layer that uses it shows, ' +
  'the Pi sends Shazam a fingerprint of the sound (not a recording) about once a minute. Turn it on?';

export const HELP = 'Lets the Pi name the playing song, for album art layers, album themes, and theme rotations that change at a new song. ' +
  'It only works while a layer that uses it shows: then the Pi sends Shazam a fingerprint of the ' +
  'sound (not a recording) about once a minute, and gets the cover from Apple.';

const STATES = {
  off: 'On. No visible layer uses it right now, so nothing is sent.',
  not_running: 'On. Evolvi Music isn\'t running, so nothing is sent.',
  starting: 'On. Evolvi Music is starting.',
  listening: 'Listening for the song.',
  found: 'Found the playing song.',
  limited: 'Shazam is refusing lookups for now. The Pi tries again by itself.',
  error: 'The last lookup failed. The Pi tries again by itself.',
  unavailable: 'ShazamIO isn\'t installed on the Pi. Run deploy/album-art/install.sh there.',
  stopped: 'It stopped after an error. Relaunch Evolvi Music to start it again.',
};
const PROBLEMS = new Set(['limited', 'error', 'unavailable', 'stopped']);

// The line under the switch: {text, tone}. `status` is null until it was read.
export function statusLine(status, needed) {
  if (!status) return {text: '', tone: 'info'};
  if (!status.enabled) {
    return needed
      ? {text: 'Layers here use it, so they have no cover or cover colors until it is on.', tone: 'warning'}
      : {text: '', tone: 'info'};
  }
  return {
    text: STATES[status.state] || 'On.',
    tone: PROBLEMS.has(status.state) ? 'warning' : 'info',
  };
}

// What the collapsed Analyzer row adds to its summary.
export function summaryParts(status, needed) {
  if (!status || !needed) return [];
  if (!status.enabled) return ['song recognition off'];
  return PROBLEMS.has(status.state) ? ['song recognition has a problem'] : [];
}
