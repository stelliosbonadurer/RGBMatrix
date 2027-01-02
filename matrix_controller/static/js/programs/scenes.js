// Between the library and the running Evolvi Music (docs/plans/library-refactor/design.md): what a
// layer and a mood keep when they are saved, when two of them show the same, and the draft that a
// saved one makes. No DOM here. `info` is a structure with its capabilities.

import {partStops} from './color_map.js';
import * as fft from './fft.js';
import {partThemes, reconcileColors} from './fft_colors.js';
import {alike, bare} from './fft_moods.js';
import {contentKey, reconcile, reconcileLayer} from './fft_reconcile.js';
import {floorOf, ownFloor} from './fft_room.js';
import {THEME_FIELDS, THEME_LIST_FIELD} from './fft_themes.js';
import {find, followed, linkTo} from './library.js';

// ---- A layer ----------------------------------------------------------------------------------

// Its floor belongs to the room, unless it is the layer's own (ADR-0031).
function withoutRoom(settings) {
  const room = ownFloor(settings) ? {} : floorOf(settings);
  return Object.fromEntries(Object.entries(settings).filter(([name]) => !Object.hasOwn(room, name)));
}

// What the library keeps of a layer. Settings that the output fixes are as they were before: as
// `unlocked` has them, or else the saved layer it came from.
export function layerContent({layer_type, settings}, info, backend, {unlocked = {}, saved = null} = {}) {
  const fixed = [...fft.lockedNames(fft.descriptorFor(info, layer_type), backend)];
  const before = {...(saved?.layer_type === layer_type ? saved.settings : {}), ...unlocked};
  return structuredClone({layer_type, settings: withoutRoom({...settings,
    ...Object.fromEntries(fixed.filter(name => Object.hasOwn(before, name)).map(name => [name, before[name]]))})});
}

// With the default floor where the room's was left out: the page sets it from the room.
function drafted({layer_type, settings}, info, more = {}) {
  const descriptor = fft.descriptorFor(info, layer_type);
  return {layer_id: 'layer', visible: true, ...more, layer_type, analyzer_id: fft.analyzerIdsFor(info, layer_type)[0],
    settings: {...(descriptor ? floorOf(fft.defaultSettings(descriptor)) : {}), ...settings}};
}

// The draft layer of a saved one: {layer, replaced, ...}, as fft_reconcile.js's reconcileLayer has it.
export const layerDraft = (saved, info, backend, more) => reconcileLayer(drafted(saved, info, more), info, backend);

// ---- A mood --------------------------------------------------------------------------------------

const fittedColors = (colors, info) => bare(reconcileColors(colors, info).colors);
const onWheel = mood => mood?.colors.source === 'map'; // one from a theme has no place to go to

// The moods that big moments go to, as a structure has them: copies of the look, with the name.
export function entriesOf(library, ids, info) {
  const {look, max_music_moods: most} = info.capabilities.colors;
  return ids.map(id => find(library, 'moods', id)).filter(onWheel).slice(0, most).map(({name, colors}) => {
    const fitted = fittedColors(colors, info);
    return {name, ...Object.fromEntries(look.map(key => [key, fitted[key]]))};
  });
}

// The saved mood that such a copy is of, or null: by its name, or by its look when it was renamed since.
export function moodOfEntry(library, entry, info) {
  const {name, ...look} = entry;
  return library.moods.find(mood => onWheel(mood) && mood.name === name) ??
    library.moods.find(mood => onWheel(mood) && alike(look, (({name: _name, ...one}) => one)(entriesOf(library, [mood.id], info)[0]))) ?? null;
}

// What the library keeps of a structure's colors.
export function moodContent(library, colors, info) {
  const ids = (colors.music_moods ?? []).map(entry => moodOfEntry(library, entry, info)?.id).filter(Boolean);
  return structuredClone({colors: bare(colors), moods: [...new Set(ids)]});
}

// The colors that a saved mood gives a structure, and the choices in it that aren't there now.
export function moodColors(library, {colors, moods}, info) {
  const fitted = reconcileColors(colors, info);
  return {colors: {...fitted.colors, music_moods: entriesOf(library, moods, info)}, unavailable: fitted.unavailable};
}

// ---- The same --------------------------------------------------------------------------------------

// `same(kind, one, other)`: whether two contents show the same in this structure with this output. What
// is saved is compared as the FFT would take it, so a setting that came later doesn't count as an edit.
export function comparer(library, info, backend) {
  const keys = new WeakMap();
  const of = (one, make) => {
    if (!keys.has(one)) keys.set(one, make());
    return keys.get(one);
  };
  const layerKey = one => of(one, () => {
    const {layer} = reconcileLayer(drafted(one, info), info, backend);
    return contentKey({layers: [layer ? {...layer, settings: withoutRoom(layer.settings)} : drafted(one, info)]},
      type => fft.descriptorFor(info, type));
  });
  const moodLook = one => of(one, () => ({colors: fittedColors(one.colors, info),
    moods: one.moods.filter(id => onWheel(find(library, 'moods', id))).sort()}));
  return (kind, one, other) => (kind === 'layers' ? layerKey(one) === layerKey(other) : alike(moodLook(one), moodLook(other)));
}

// ---- A scene ----------------------------------------------------------------------------------------

// What a page or the panel has, {backend, layers, colors}, as a scene with its links worked out. `links`
// is {mood, layer(layer)}, the saved ones that they are from; `unlocked(layer)` as in layerContent.
export function sceneOf(library, info, {backend, layers, colors}, links, same, unlocked = () => undefined) {
  return {
    output_backend: backend,
    layers: layers.map(layer => {
      const from = links.layer(layer) ?? null;
      const content = layerContent(layer, info, backend, {unlocked: unlocked(layer), saved: from && find(library, 'layers', from)});
      return {name: String(layer.layer_id).trim(), visible: layer.visible, ...linkTo(library, 'layers', from, content, same)};
    }),
    mood: colors ? linkTo(library, 'moods', links.mood, moodContent(library, colors, info), same) : null,
  };
}

// The Default scene, which is built in: what the FFT shows when it's launched with nothing.
export const defaultScene = (library, {output_backend, layers, colors}, info) =>
  sceneOf(library, info, {backend: output_backend, layers, colors}, {mood: null, layer: () => null});

// ---- Where a theme is used ----------------------------------------------------------------------------

function themesOfLayer({layer_type, settings}, info) {
  const fields = fft.descriptorFor(info, layer_type)?.fields ?? [];
  return fields.filter(({name}) => [...THEME_FIELDS, THEME_LIST_FIELD].includes(name)).filter(field => fft.isShown(field, settings, fields))
    .flatMap(({name}) => settings[name] ?? []);
}
const themesOfMood = ({colors}) => (colors.source === 'map' ? []
  : [colors.theme, ...(colors.rotation_enabled ? colors.rotation_themes : [])]);

// The saved layers, moods, and scenes that show a theme: a scene only for what is its own.
export function themeUses(library, theme, info) {
  const inLayer = one => themesOfLayer(one, info).includes(theme);
  const inMood = one => themesOfMood(one).includes(theme);
  return {
    layers: library.layers.filter(inLayer),
    moods: library.moods.filter(inMood),
    scenes: library.scenes.filter(({layers, mood}) => layers.some(({own}) => own && inLayer(own)) || Boolean(mood?.own && inMood(mood.own))),
  };
}

// The names of those, each with what it is.
export function themeUsers(library, theme, info) {
  const {layers, moods, scenes} = themeUses(library, theme, info);
  return [[layers, 'layer'], [moods, 'mood'], [scenes, 'scene']].flatMap(([items, word]) => items.map(({name}) => `${name} (${word})`));
}

// The theme that stands for a layer: its own, its first faction's, or none.
export function themeOf({layer_type, settings}, info) {
  const fields = fft.descriptorFor(info, layer_type)?.fields ?? [];
  return THEME_FIELDS.filter(name => fields.some(field => field.name === name && fft.isShown(field, settings, fields)))
    .map(name => settings[name]).filter(Boolean);
}

// The stops of any theme with these colors: Color 1 to 4 come from the wheel or Color 1's theme.
// `stopsOf(theme)` are the others'.
export function stopsWith(colors, info, stopsOf) {
  const parts = colors ? partStops(colors, stopsOf(colors.theme)) : [];
  return theme => parts[partThemes(info).indexOf(theme)] ?? stopsOf(theme);
}

// The draft of a saved scene: reconcile's {backend, layers, replaced, changes, colors}, with the saved
// layer that each of `layers` is from in `from`.
export function sceneDraft(library, scene, info) {
  const shown = followed(library, scene);
  const known = scene.layers.map(link => link.from).filter((_from, index) => fft.descriptorFor(info, shown.layers[index].layer_type));
  const result = reconcile({backend: shown.output_backend,
    layers: shown.layers.map(({name, visible, ...one}) => drafted(one, info, {layer_id: name, visible})),
    colors: shown.mood ? moodColors(library, shown.mood, info).colors : undefined}, info);
  return {...result, from: known};
}
