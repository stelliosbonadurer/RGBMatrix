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
