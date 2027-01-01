// The display's shared colors on the Evolvi Music page (ADR-0015): one theme and scheme
// beside the layers, and the parts of it that a layer can pick as its theme. No DOM here;
// fft_editor.js draws it and tests/js/fft_colors.test.mjs covers it.

import * as fft from './fft.js';
import * as themes from './fft_themes.js';

const copy = value => (value === undefined ? undefined : JSON.parse(JSON.stringify(value)));
const hasOwn = (object, key) => Object.prototype.hasOwnProperty.call(object, key);

// The parts, Color 1 to Color 4, as theme names; none from a controller without them.
export const partThemes = info => info?.capabilities?.colors?.part_themes || [];

// What the pages call a part, as Color 1; null for any other theme. Layers store its ID.
export const partName = (info, name) => (partThemes(info).includes(name)
  ? plainMetadata(info).find(theme => theme.name === name)?.display_name ?? null : null);

// The themes that can be listed or shared: every Theme choice but the parts.
export function plainChoices(info) {
  const type = fft.layerTypes(info).find(item => themes.themeChoices(info, item.layer_type));
  const parts = partThemes(info);
  return (type ? themes.themeChoices(info, type.layer_type) : []).filter(name => !parts.includes(name));
}

export function plainMetadata(info) {
  const type = fft.layerTypes(info).find(item => themes.themeMetadata(info, item.layer_type));
  return type ? themes.themeMetadata(info, type.layer_type) : [];
}

// The settings' fields in a layer descriptor's shape, with the Theme choices the
// controller doesn't send twice. Null when the controller has no shared colors.
export function colorsDescriptor(info) {
  const described = info?.capabilities?.colors;
  if (!described) return null;
  return {fields: described.fields.map(field =>
    (field.name === 'theme' ? {...field, choices: plainChoices(info)} : field))};
}

// What has no field: the Color Driver page's wheel and lines set it. The
// shape is checked, so that an odd scene loads; the FFT checks the values.
export const placedNames = info => Object.keys(info?.capabilities?.colors?.placed || {});
const like = (value, model) => (Array.isArray(model)
  ? Array.isArray(value) && (!model.length || (value.length > 0 && value.every(item => like(item, model[0]))))
  : model && typeof model === 'object'
    ? value && typeof value === 'object' && Object.keys(model).every(name => like(value[name], model[name]))
    : typeof value === typeof model);

// Stored colors against `info`: {colors, unavailable}. Colors a scene doesn't have are
// the defaults, without a word: such a scene has no layer that shows them.
export function reconcileColors(stored, info) {
  const descriptor = colorsDescriptor(info);
  if (!descriptor) return {colors: null, unavailable: []};
  const given = stored && typeof stored === 'object' ? stored : {};
  const plain = plainChoices(info);
  const colors = {};
  const unavailable = [];
  for (const field of descriptor.fields) {
    const value = hasOwn(given, field.name) ? copy(given[field.name]) : copy(field.default);
    if (field.type === 'themes' && Array.isArray(value)) {
      colors[field.name] = value.filter(name => plain.includes(name));
      for (const from of value.filter(name => !plain.includes(name))) {
        unavailable.push({field: field.name, label: field.label, from, to: null});
      }
    } else if (field.type === 'choice' && !field.choices.includes(value)) {
      colors[field.name] = copy(field.default);
      unavailable.push({field: field.name, label: field.label, from: value, to: field.default});
    } else {
      colors[field.name] = value;
    }
  }
  const {placed = {}} = info.capabilities.colors;
  // One that an older scene hasn't got is the default.
  const fits = Object.entries(placed).every(([name, model]) => !hasOwn(given, name) || like(given[name], model));
  for (const name of Object.keys(placed)) colors[name] = copy(fits && hasOwn(given, name) ? given[name] : placed[name]);
  return {colors, unavailable};
}

// The colors for a relaunch: where the Color Driver steered them (`report`, of the run that
// ends), unless they were changed here from the `running` document's, as by loading a scene.
export function withSteered(colors, running, report, where = 'look') {
  if (colors?.source !== 'map' || report?.source !== 'map') return colors;
  const chosen = Object.keys(report.look).some(name => JSON.stringify(colors[name]) !== JSON.stringify(running?.[name]));
  return chosen ? colors : {...colors, ...copy(report[where])};
}
// As someone last picked them, without where the music took them from there.
export const withPicked = (colors, running, report) => withSteered(colors, running, report, 'picked');

// Whether a layer shows a part, in its Theme or another theme setting that is in use.
export function takesPart(layer, info) {
  const parts = partThemes(info);
  const fields = fft.descriptorFor(info, layer.layer_type)?.fields || [];
  return fields.some(field => themes.THEME_FIELDS.includes(field.name) &&
    parts.includes(layer.settings?.[field.name]) && fft.isShown(field, layer.settings, fields));
}

// What Quick Change lists, the top layer first: each visible layer's Theme, and its
// particles' when they have their own, or those of its factions. Album Art and others without
// a theme have no entry.
export function layerThemes(layers, info) {
  return layers.filter(layer => layer.visible).reverse().flatMap(layer => {
    const {uid, layer_id: layerId, layer_type: layerType, settings} = layer;
    const fields = fft.descriptorFor(info, layerType)?.fields || [];
    return fields
      .filter(field => themes.THEME_FIELDS.includes(field.name) && fft.isShown(field, settings, fields))
      .map(({name, label}) => {
        const own = name === 'theme';
        const use = name === 'particle_theme' ? 'particles' : String(label || name).toLowerCase();
        // A part follows the display's rotation, never the layer's.
        const rotates = own && settings.rotation_enabled && !partThemes(info).includes(settings.theme);
        const others = rotates ? settings.rotation_themes.filter(theme => theme !== settings.theme).length : 0;
        return {
          uid, field: name, layerType, theme: settings[name],
          label: `${String(layerId).trim() || '(no name)'}${own ? '' : ` (${use})`}`,
          note: others ? `Rotates with ${plural(others, 'more theme')}` : '',
        };
      });
  });
}

const plural = (count, word) => `${count} ${word}${count === 1 ? '' : 's'}`;

// How far the music moves the colors with the whole influence, as in core/color_motion.py:
// parts of the strength, degrees round the wheel, and a big moment's least and most degrees.
// The beat's are with its whole amount too.
export const REACH = {strength: 0.4, hue: 40, jump: [90, 180], beat: {hue: 60, strength: 0.6}};

function momentReach({music_moments_to: to, music_moods: moods, scheme}, degrees) {
  if (to === 'scheme' || to === 'random') return 'each one goes all the way to new colors, at any influence.';
  if (to === 'moods' && moods.length) return 'each one goes all the way to a mood, at any influence.';
  return `each one turns ${scheme === 'free' ? 'each color by its own' : 'them'} ${degrees} round the wheel.`;
}

// What the influence that is set means for each effect that is on: [name, text].
export function musicReach(colors) {
  const at = whole => Math.round(whole * colors.music_influence);
  if (!colors.music_influence) return [];
  const degrees = at(REACH.hue);
  return [
    colors.music_loudness && ['Loudness', `loud parts are up to ${at(REACH.strength * 100)} % bolder, quiet parts as much softer.`],
    colors.music_tone && ['Hue', colors.music_hue !== 'notes'
      ? `bright sound turns them up to ${degrees}° round the wheel toward orange, dark sound toward blue.`
      : colors.music_tone_returns ? `they turn up to ${degrees}° round the wheel toward the strongest note's color.`
        : `they go all the way to the strongest note's color, up to ${degrees}° a second.`],
    colors.music_beat && ['Beat', colors.music_beat_moves === 'hue'
      ? `each beat turns them ${at(REACH.beat.hue * colors.music_beat_amount)}° round the wheel and back.`
      : `each beat makes them up to ${at(REACH.beat.strength * 100 * colors.music_beat_amount)} % softer, or pale ones as much bolder, and back.`],
    colors.music_moments && ['Big moments', momentReach(colors, `${at(REACH.jump[0])} to ${at(REACH.jump[1])}°`)],
  ].filter(Boolean);
}

// As on the Colors page.
export const UNUSED = 'No layer shows the Mood Colors yet. Give one a theme from Mood Colors.';
