// The library's links (docs/plans/library-refactor/design.md): what a saved scene shows, and which
// scenes a saved layer or mood is in. No DOM here. `library` is GET /api/v1/library.
//
// A scene's layer, and its mood, is {from, own}: `from` alone follows the saved one, both is an
// edited one that remembers it, and `own` alone is only in this scene.

export const find = (library, kind, id) => library[kind].find(item => item.id === id) ?? null;

// The content of a link: its own, or the saved one's.
const content = (library, kind, link) => link.own ?? find(library, kind, link.from);

// A scene with every link followed: {output_backend, layers: [{name, visible, layer_type, settings}],
// mood: {colors, moods} or null}. Copies, so that changing them changes nothing saved.
export function followed(library, scene) {
  return structuredClone({
    output_backend: scene.output_backend,
    layers: scene.layers.map(link => {
      const {layer_type, settings} = content(library, 'layers', link);
      return {name: link.name, visible: link.visible, layer_type, settings};
    }),
    mood: scene.mood && (({colors, moods}) => ({colors, moods}))(content(library, 'moods', scene.mood)),
  });
}

// The items with this text in their name, folder, or description.
export function search(items, text) {
  const wanted = folded(text);
  return items.filter(({name, folder, description = ''}) => `${name}\n${folder}\n${description}`.toLowerCase().includes(wanted));
}

const linksOf = (scene, kind) => (kind === 'layers' ? scene.layers : scene.mood ? [scene.mood] : []);

// Where a saved layer or mood is used: `following`, the scenes that an Update changes; `edited`, those
// that only have a version of their own; and `moods`, whose big moments go to this mood.
export function usedIn(library, kind, id) {
  const scenes = own => library.scenes.filter(scene =>
    linksOf(scene, kind).some(link => link.from === id && Boolean(link.own) === own));
  const following = scenes(false);
  return {
    following,
    edited: scenes(true).filter(scene => !following.includes(scene)),
    moods: kind === 'moods' ? library.moods.filter(mood => mood.moods.includes(id)) : [],
  };
}

// Each folder's items, folders by name and what is in none of them last: [{folder, items}].
export function byFolder(items) {
  const folders = [...new Set(items.map(item => item.folder))]
    .sort((a, b) => Number(!a) - Number(!b) || a.localeCompare(b, undefined, {sensitivity: 'base'}));
  return folders.map(folder => ({folder, items: items.filter(item => item.folder === folder)
    .sort((a, b) => a.name.localeCompare(b.name, undefined, {sensitivity: 'base'}))}));
}

// ---- What a page shows, next to what is saved -------------------------------------------------

// `same(kind, one, other)` is whether two contents show the same (programs/scenes.js).

// The link that `content` is: a saved one's that isn't there any more is none, and one that is the
// same as the saved one follows it.
export function linkTo(library, kind, from, content, same) {
  const saved = from ? find(library, kind, from) : null;
  return {from: saved ? from : null, own: saved && same(kind, saved, content) ? null : content};
}

export const LINKED = 'linked';
export const EDITED = 'edited';
export const OWN = 'own';
export const stateOf = link => (link.own === null ? LINKED : link.from ? EDITED : OWN);

export function stateText(library, kind, link) {
  const state = stateOf(link);
  return state === OWN ? 'Only in this scene' : `${state === LINKED ? 'Linked' : 'Edited'} · ${find(library, kind, link.from).name}`;
}

const sameLink = (library, kind, one, other, same) => {
  const [a, b] = [one, other].map(link => linkTo(library, kind, link.from, content(library, kind, link), same));
  return a.from === b.from && (a.own === null) === (b.own === null) && (a.own === null || same(kind, a.own, b.own));
};

// Whether a page's scene, {output_backend, layers, mood}, is the saved one. Edited means different:
// names, order, and hiding count, as they belong to the scene.
export function sameScene(library, saved, now, same) {
  return saved.output_backend === now.output_backend && saved.layers.length === now.layers.length &&
    Boolean(saved.mood) === Boolean(now.mood) &&
    saved.layers.every((link, index) => link.name === now.layers[index].name && link.visible === now.layers[index].visible &&
      sameLink(library, 'layers', link, now.layers[index], same)) &&
    (!saved.mood || sameLink(library, 'moods', saved.mood, now.mood, same));
}

// ---- Names ----------------------------------------------------------------------------------

export const KINDS = ['scenes', 'layers', 'moods'];
export const ONE = {scenes: 'scene', layers: 'layer', moods: 'mood'};
export const NAME_MAX = 64; // as in library.py

const folded = name => name.trim().toLowerCase();
const named = (library, kind, name) => library[kind].find(item => folded(item.name) === folded(name));

// What is wrong with the name of a new one, or ''.
export function nameTrouble(library, kind, name) {
  if (!name.trim()) return 'Give it a name.';
  if ([...name.trim()].length > NAME_MAX) return `A name has at most ${NAME_MAX} characters.`;
  const taken = named(library, kind, name);
  return taken ? `There is already a ${ONE[kind]} ${taken.name}.` : '';
}

// The name, or the next free one: "Bass", "Bass 2", "Bass 3".
export function freeName(library, kind, name) {
  const [, stem] = /^(.*?)(?: \d+)?$/su.exec(name.trim());
  for (let number = 1; ; number += 1) {
    const next = number === 1 ? name.trim() : `${[...stem].slice(0, NAME_MAX - 4).join('')} ${number}`;
    if (!named(library, kind, next)) return next;
  }
}
