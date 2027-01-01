// Between the library and the running Evolvi Music (docs/plans/library-refactor/design.md): what a
// layer and a mood keep when they are saved, when two of them show the same, and the draft that a
// saved one makes. No DOM here. `info` is a structure with its capabilities.

import * as fft from './fft.js';
import {reconcileColors} from './fft_colors.js';
import {alike, bare} from './fft_moods.js';
import {contentKey, reconcile, reconcileLayer} from './fft_presets.js';
import {floorOf, ownFloor} from './fft_room.js';
import {find, followed} from './library.js';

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

// The draft layer of a saved one: {layer, replaced, ...}, as fft_presets.js's reconcileLayer has it.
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
