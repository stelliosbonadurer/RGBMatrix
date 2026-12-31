// Custom FFT theme rules on the page (fft-themes M3), run by tests/test_web_pages.py.
// tests/test_web_pages.py also feeds documents built here to the FFT's parser.
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';

import * as fft from '../../matrix_controller/static/js/programs/fft.js';
import * as presets from '../../matrix_controller/static/js/programs/fft_presets.js';
import * as themes from '../../matrix_controller/static/js/programs/fft_themes.js';

const catalog = JSON.parse(readFileSync(new URL('../../matrix_controller/static/fft_catalog.json', import.meta.url)));
const structure = catalog.structure;
const layerType = structure.layers[0].layer_type;
const builtins = themes.themeChoices(structure, layerType);
const builtinMetadata = themes.themeMetadata(structure, layerType);

// A valid theme; one given an ID and no display name shows its ID, as older files do.
const theme = (changes = {}) => {
  const made = themes.newTheme([]);
  return {...made, display_name: changes.name ?? made.display_name, ...changes};
};
const doc = (...list) => ({themes: list});

test('registry metadata categorizes built-ins and exposes only exact copy sources', () => {
  assert.deepEqual(builtinMetadata.map(item => item.name), builtins);
  assert.deepEqual(new Set(builtinMetadata.map(item => item.category)), new Set(['album', 'default', 'default_vice', 'notes', 'shared']));
  assert.equal(builtinMetadata.find(item => item.name === 'ocean').category_label, 'Default');
  assert.equal(builtinMetadata.find(item => item.name === 'ocean').copy_source, null);
  const vice = builtinMetadata.find(item => item.name === 'vice_city');
  assert.equal(vice.category_label, 'Default Vice');
  assert.deepEqual(vice.badge, vice.copy_source.stops);
});

test('saved metadata comes from a usable snapshot and defaults legacy categories', () => {
  const snapshot = {error: null, document: doc(
    theme({name: 'my_a', category: 'Night mixes'}),
    {...theme({name: 'my_b'}), category: undefined},
  )};
  assert.deepEqual(themes.savedThemeNames(snapshot), ['my_a', 'my_b']);
  const metadata = themes.savedThemeMetadata(snapshot);
  assert.equal(metadata[0].category, 'Night mixes');
  assert.equal(metadata[0].category_label, 'Night mixes');
  assert.equal(metadata[1].category, 'custom');
  assert.equal(metadata[1].category_label, 'Custom');
  assert.deepEqual(metadata[0].badge, metadata[0].copy_source.stops);
  assert.equal(themes.categoryLabel('constructor'), 'constructor');
  assert.deepEqual(themes.savedThemeNames({...snapshot, error: 'the saved custom themes file is not valid JSON'}), []);
  assert.deepEqual(themes.savedThemeNames({error: null, document: {themes: []}}), []);
  assert.deepEqual(themes.savedThemeNames(null), []);
});

test('saved names extend every Theme choice list without changing the structure', () => {
  const before = JSON.stringify(structure);
  const saved = themes.savedThemeMetadata({error: null, document: doc(theme({name: 'my_a'}))});
  const extended = themes.withThemeChoices(structure, [...saved, builtins[0]]);
  assert.deepEqual(themes.themeChoices(extended, layerType), [...builtins, 'my_a']);
  assert.deepEqual(themes.themeMetadata(extended, layerType).map(item => item.name), [...builtins, 'my_a']);
  assert.equal(JSON.stringify(structure), before);
  assert.equal(themes.withThemeChoices(structure, []), structure);
  assert.equal(themes.themeDefault(extended, layerType), 'ocean');
  assert.equal(themes.withThemeChoices(null, ['my_a']), null);
});

test('a run\'s loaded custom themes are choices only while it runs (review finding 1)', () => {
  const records = (...items) => themes.savedThemeMetadata({
    error: null, document: doc(...items.map(item => theme(
      typeof item === 'string' ? {name: item} : item
    ))),
  });
  const live = themes.withThemeChoices(structure, records(
    'my_loaded', {name: 'my_both', category: 'Live category'},
  ));
  const whileLive = themes.themeInfo(live, records(
    {name: 'my_both', category: 'Saved category'}, 'my_new',
  ), true);
  assert.deepEqual(themes.themeChoices(whileLive, layerType),
    [...builtins, 'my_loaded', 'my_both', 'my_new']);
  assert.deepEqual(themes.themeMetadata(whileLive, layerType).map(item => item.name),
    [...builtins, 'my_loaded', 'my_both', 'my_new']);
  assert.equal(themes.themeMetadata(whileLive, layerType).find(item => item.name === 'my_both').category,
    'Saved category');
  const afterStop = themes.themeInfo(live, records('my_both', 'my_new'), false);
  assert.deepEqual(themes.themeChoices(afterStop, layerType),
    [...builtins, 'my_both', 'my_new']);
  assert.deepEqual(themes.themeMetadata(afterStop, layerType).map(item => item.name),
    [...builtins, 'my_both', 'my_new']);
  assert.deepEqual(themes.themeChoices(themes.themeInfo(structure, [], false), layerType), builtins);
  // The particles' theme field follows, without a second copy of the metadata.
  const particle = info => info.capabilities.layer_types[0].settings.fields.find(field => field.name === 'particle_theme');
  assert.deepEqual(particle(whileLive).choices, [...builtins, 'my_loaded', 'my_both', 'my_new']);
  assert.deepEqual(particle(afterStop).choices, [...builtins, 'my_both', 'my_new']);
  assert.ok(!('choice_metadata' in particle(whileLive)));
});

test('reconcile sets a theme the choices lack to the default and says so (D-013)', () => {
  const extended = themes.withThemeChoices(structure, ['my_here']);
  const settings = name => ({...structure.layers[0].settings, theme: name});
  const content = {
    backend: structure.output_backend,
    layers: [
      {...structure.layers[0], layer_id: 'a', settings: settings('my_gone')},
      {...structure.layers[0], layer_id: 'b', settings: settings('my_here')},
      {...structure.layers[0], layer_id: 'c', settings: settings('my_gone')},
    ],
  };
  const result = presets.reconcile(content, extended);
  assert.deepEqual(result.layers.map(layer => layer.settings.theme), ['ocean', 'my_here', 'ocean']);
  assert.deepEqual(result.changes.unavailable, [{field: 'theme', label: 'Theme', from: 'my_gone', to: 'ocean'}]);
  assert.equal(presets.hasChanges(result.changes), true);
  assert.match(presets.reconcileNote('Party', result.changes, {saveTo: 'Party'}),
    /Its theme my_gone isn't available, so it uses ocean\. Save to Party to keep them\./);
  // The page's last name for it is used when there is one (quick-items D-016).
  assert.match(presets.reconcileNote('Party', result.changes, {themeLabel: id => (id === 'my_gone' ? 'Dusk' : id)}),
    /Its theme Dusk isn't available, so it uses ocean\./);
  // A copied layer (reconcileLayer) reports it too.
  const copied = presets.reconcileLayer(content.layers[0], extended, structure.output_backend);
  assert.deepEqual(copied.unavailable, [{field: 'theme', label: 'Theme', from: 'my_gone', to: 'ocean'}]);
});

test('the relaunch rule needs both a themes change and a custom-themed layer (D-018)', () => {
  const layers = names => names.map(name => ({settings: {theme: name}}));
  assert.equal(themes.themesNeedRelaunch(true, layers(['ocean', 'my_a'])), true);
  assert.equal(themes.themesNeedRelaunch(true, layers(['ocean', 'warm'])), false);
  assert.equal(themes.themesNeedRelaunch(false, layers(['my_a'])), false);
  assert.equal(themes.themesNeedRelaunch(true, [{settings: {theme: 'ocean', particle_theme: 'my_a'}}]), true);
  assert.equal(themes.themesNeedRelaunch(true, [{settings: {theme: 'ocean', rotation_themes: ['warm', 'my_a']}}]), true);
  const reasons = fft.relaunchReasons({status: {parameters: {}}, draft: {source: 'usb-mic'}, specs: {}, matrixChanged: false, themes: true});
  assert.deepEqual(reasons, ['the custom themes changed since launch']);
});

test('the fallback note names each theme and its layers', () => {
  assert.equal(themes.fallbackNote([]), '');
  assert.equal(themes.fallbackNote(undefined), '');
  assert.equal(themes.fallbackNote([{layer_id: 'bass', theme: 'my_gone'}]),
    "my_gone isn't saved on the Pi, so layer bass uses ocean.");
  assert.equal(themes.fallbackNote([
    {layer_id: 'a', theme: 'my_x'}, {layer_id: 'b', theme: 'my_x'}, {layer_id: 'c', theme: 'my_x'},
    {layer_id: '', theme: 'my_y'},
  ]), "my_x isn't saved on the Pi, so layers a, b and c use ocean. my_y isn't saved on the Pi, so layer (no name) uses ocean.");
});

test('the fallback note says a rotation leaves a missing theme out', () => {
  assert.equal(themes.fallbackNote([
    {path: 'structure.layers[0].settings.theme', layer_id: 'a', theme: 'my_x'},
    {path: 'structure.layers[0].settings.rotation_themes', layer_id: 'a', theme: 'my_x'},
  ]), "my_x isn't saved on the Pi, so layer a uses ocean. my_x isn't saved on the Pi, so layer a leaves it out of the rotation.");
});

test('a theme moves within its list and never out of it', () => {
  const list = ['a', 'b', 'c'];
  assert.deepEqual(themes.moveTheme(list, 0, 1), ['b', 'a', 'c']);
  assert.deepEqual(themes.moveTheme(list, 2, -1), ['a', 'c', 'b']);
  assert.deepEqual(themes.moveTheme(list, 0, -1), list);
  assert.deepEqual(themes.moveTheme(list, 2, 1), list);
  assert.deepEqual(list, ['a', 'b', 'c']);
});

test('the fallback note and the layer summary use a theme\'s display name when it is known', () => {
  const labelOf = id => (id === 'my_x' ? 'Dusk' : id);
  assert.equal(themes.fallbackNote([{layer_id: 'a', theme: 'my_x'}, {layer_id: 'b', theme: 'my_y'}], 'ocean', labelOf),
    "Dusk isn't saved on the Pi, so layer a uses ocean. my_y isn't saved on the Pi, so layer b uses ocean.");
  const layer = {visible: true, settings: {theme: 'my_x'}};
  assert.deepEqual(fft.layerSummary(layer, labelOf), ['Dusk']);
  assert.deepEqual(fft.layerSummary(layer), ['my_x']);
});

test('a new theme is valid, with a random ID and the next free name (quick-items D-017, D-018)', () => {
  const first = themes.newTheme([]);
  assert.match(first.name, /^my_[0-9a-f]{16}$/);
  assert.equal(themes.isCustomName(first.name), true);
  assert.equal(first.display_name, 'Theme 1');
  assert.equal(first.category, 'custom');
  const second = themes.newTheme([first, theme({name: 'my_b', display_name: 'theme 2'})]);
  assert.equal(second.display_name, 'Theme 3');
  assert.notEqual(second.name, first.name);
  assert.deepEqual(themes.themeErrors(doc(first, second)), {});
});

test('a new ID is never one a theme already has (D-017)', () => {
  const draws = [new Uint8Array(8), new Uint8Array(8), new Uint8Array(8).fill(255)];
  assert.equal(themes.newId([{name: `my_${'0'.repeat(16)}`}], () => draws.shift()), `my_${'f'.repeat(16)}`);
});

test('a rename changes only the display name; swaps and equal names are fine (D-016, D-018)', () => {
  const saved = doc(theme({name: 'my_a', display_name: 'Dusk'}), theme({name: 'my_b', display_name: 'Dawn'}));
  const draft = themes.editable(saved);
  draft.themes[0].display_name = 'Dawn';
  draft.themes[1].display_name = 'Dusk';
  assert.deepEqual(themes.themeErrors(draft), {});
  assert.equal(themes.changedThemeCount(draft, saved), 2);
  const sent = themes.savedDocument(draft);
  assert.deepEqual(sent.themes.map(item => [item.name, item.display_name]), [['my_a', 'Dawn'], ['my_b', 'Dusk']]);
  assert.deepEqual(sent.themes.map(({display_name: _name, ...rest}) => rest),
    saved.themes.map(({display_name: _name, ...rest}) => rest));
  draft.themes[1].display_name = 'Dawn';
  assert.deepEqual(themes.themeErrors(draft), {});
});

test('a file without display names shows IDs and saves without the field (D-016)', () => {
  const {display_name: _none, ...old} = theme({name: 'my_old'});
  const saved = doc(old);
  const draft = themes.editable(saved);
  assert.equal(draft.themes[0].display_name, 'my_old');
  assert.equal(themes.changedThemeCount(draft, saved), 0);
  assert.deepEqual(themes.savedDocument(draft), saved);
  assert.equal(themes.savedThemeMetadata({error: null, document: saved})[0].display_name, 'my_old');
  draft.themes[0].display_name = 'Dusk';
  assert.equal(themes.savedDocument(draft).themes[0].display_name, 'Dusk');
  draft.themes[0].display_name = 'my_old'; // back to the ID: the field goes away again
  assert.deepEqual(themes.savedDocument(draft), saved);
  assert.equal(themes.displayName({name: 'ocean'}), 'ocean');
  assert.equal(themes.nameWithId({name: 'ocean'}), 'ocean');
  assert.equal(themes.nameWithId({name: 'my_a', display_name: 'Dusk'}), 'Dusk (my_a)');
});

test('the picker groups carry display names, and a built-in keeps its own (D-016)', () => {
  const saved = themes.savedThemeMetadata({error: null, document: doc(theme({name: 'my_a', display_name: 'Dusk Glow'}))});
  const info = themes.themeInfo(structure, saved, false);
  const groups = themes.themeGroups(themes.themeChoices(info, layerType), themes.themeMetadata(info, layerType));
  const shown = new Map(groups.flatMap(group => group.themes).map(item => [item.name, item.display_name]));
  assert.equal(shown.get('my_a'), 'Dusk Glow');
  assert.equal(shown.get('ocean'), 'ocean');
  assert.equal(themes.themeGroups(['my_live'], [])[0].themes[0].display_name, 'my_live');
});

test('stops: added in the widest gap, ends fixed, at most 16', () => {
  const two = [{position: 0, color: [0, 0, 0]}, {position: 1, color: [200, 100, 50]}];
  const three = themes.addStop(two);
  assert.deepEqual(three[1], {position: 0.5, color: [100, 50, 25]});
  const four = themes.addStop(three);
  assert.deepEqual(four.map(stop => stop.position), [0, 0.25, 0.5, 1]);
  let full = two;
  for (let index = 0; index < 20; index += 1) full = themes.addStop(full);
  assert.equal(full.length, themes.MAX_STOPS);
  assert.deepEqual(themes.themeErrors(doc(theme({stops: full}))), {});
  assert.equal(themes.canRemoveStop(three, 0), false);
  assert.equal(themes.canRemoveStop(three, 1), true);
  assert.equal(themes.canRemoveStop(three, 2), false);
  assert.equal(themes.canRemoveStop(two, 1), false);
});

test('errors mirror the parser limits', () => {
  const errors = document => themes.themeErrors(document);
  for (const name of ['my_', 'my_Bad', `my_${'a'.repeat(30)}`, 'ocean']) {
    assert.match(errors(doc(theme({name})))['0.name'], /ID isn't valid/, name);
  }
  assert.deepEqual(errors(doc(theme({name: `my_${'a'.repeat(29)}`}))), {});
  assert.match(errors(doc(theme({name: 'my_a'}), theme({name: 'my_a'})))['1.name'], /has the ID my_a/);
  assert.deepEqual(errors(doc(theme({display_name: '😀'.repeat(themes.MAX_DISPLAY_NAME)}))), {});
  assert.match(errors(doc(theme({display_name: 'x'.repeat(themes.MAX_DISPLAY_NAME + 1)})))['0.name'], /1 to 40/);
  assert.match(errors(doc(theme({display_name: ''})))['0.name'], /1 to 40/);
  assert.match(errors(doc(theme({display_name: ' Dusk'})))['0.name'], /whitespace/);
  for (const bad of ['Du\tsk', 'Du\u0000sk', 'Du\u007fsk', 'Du\u009fsk']) {
    assert.match(errors(doc(theme({display_name: bad})))['0.name'], /Control/, JSON.stringify(bad));
  }
  assert.deepEqual(errors(doc(theme({description: '😀'.repeat(80)}))), {}); // code points, as Python
  assert.match(errors(doc(theme({description: 'x'.repeat(81)})))['0.description'], /80/);
  assert.deepEqual(errors(doc(theme({category: 'x'.repeat(themes.MAX_CATEGORY)}))), {});
  assert.match(errors(doc(theme({category: ''})))['0.category'], /1 to 40/);
  assert.match(errors(doc(theme({category: 'x'.repeat(themes.MAX_CATEGORY + 1)})))['0.category'], /1 to 40/);
  assert.match(errors(doc(theme({category: ' custom'})))['0.category'], /whitespace/);
  const legacy = theme({name: 'my_legacy'});
  delete legacy.category;
  assert.deepEqual(errors(doc(legacy)), {});
  const stops = list => list.map(([position, color = [1, 2, 3]]) => ({position, color}));
  assert.match(errors(doc(theme({stops: stops([[0]])})))['0.stops'], /2 to 16/);
  assert.match(errors(doc(theme({stops: stops([[0], [0.6], [0.4], [1]])})))['0.stops'], /must not decrease/);
  assert.match(errors(doc(theme({stops: stops([[0.1], [1]])})))['0.stops'], /start at 0 and end at 1/);
  assert.match(errors(doc(theme({stops: stops([[0], [NaN], [1]])})))['0.stops'], /from 0 to 1/);
  assert.match(errors(doc(theme({stops: stops([[0, [0, 0, 256]], [1]])})))['0.stops'], /valid color/);
  assert.match(errors(doc(theme({overflow: [stops([[0]])]})))['0.overflow.0'], /Overflow 1 needs/);
  const five = Array.from({length: 5}, () => stops([[0], [1]]));
  assert.match(errors(doc(theme({overflow: five})))['0.overflow'], /At most 4/);
  const many = Array.from({length: 33}, (_unused, index) => theme({name: `my_t${index}`}));
  assert.match(errors(doc(...many)).document, /At most 32/);
});

test('the size check counts bytes as Python encodes them', () => {
  assert.equal(themes.compactSize({a: 'x'}), '{"a":"x"}'.length);
  assert.equal(themes.compactSize({a: 'é'}), '{"a":"\\u00e9"}'.length);
  assert.equal(themes.compactSize({a: '😀'}), '{"a":"\\ud83d\\ude00"}'.length);
  const big = Array.from({length: 32}, (_unused, index) => {
    let list = [{position: 0, color: [255, 255, 255]}, {position: 1, color: [255, 255, 255]}];
    for (let more = 0; more < 14; more += 1) list = themes.addStop(list);
    return theme({name: `my_t${index}`, stops: list, overflow: [list, list, list, list]});
  });
  assert.match(themes.themeErrors(doc(...big)).document, /too large to save/);
});

test('editable keeps a valid document exactly and counts changed themes', () => {
  const saved = doc(theme({name: 'my_a'}), theme({name: 'my_b', axis: 'column', overflow: [[
    {position: 0, color: [1, 2, 3]}, {position: 1, color: [4, 5, 6]}]]}));
  const draft = themes.editable(saved);
  assert.deepEqual(draft, saved);
  assert.equal(themes.changedThemeCount(draft, saved), 0);
  draft.themes[1].description = 'edited';
  draft.themes.push(theme({name: 'my_c'}));
  assert.equal(themes.changedThemeCount(draft, saved), 2);
  assert.equal(themes.changedThemeCount({themes: []}, saved), 2);
  assert.deepEqual(themes.editable({themes: [{name: 7}]}).themes[0],
    {name: '', display_name: '', description: '', category: 'custom', axis: 'height', stops: [], overflow: []});
  const legacy = theme({name: 'my_legacy'});
  delete legacy.category;
  assert.equal(themes.editable(doc(legacy)).themes[0].category, 'custom');
  assert.deepEqual(themes.editable(null), {themes: []});
});

test('the preview gradient is linear RGB from the stop positions', () => {
  const stops = [{position: 0, color: [255, 0, 0]}, {position: 0.25, color: [0, 255, 0]}, {position: 1, color: [0, 0, 255]}];
  assert.equal(themes.gradientCss(stops), 'linear-gradient(to right, #ff0000 0%, #00ff00 25%, #0000ff 100%)');
  assert.equal(themes.gradientCss(stops.slice(0, 1)), 'none');
  // A cleared position (NaN) is left out, so the preview still draws.
  assert.equal(themes.gradientCss([stops[0], {position: NaN, color: [9, 9, 9]}, stops[2]]),
    'linear-gradient(to right, #ff0000 0%, #0000ff 100%)');
});

test('only my_ names are custom theme IDs', () => {
  assert.equal(themes.isCustomName('my_sunset'), true);
  assert.equal(themes.isCustomName('ocean'), false);
});

// ---- The categorized picker and New theme (fft-authoring-workflow M4) --------------

const memoryStorage = (initial = {}) => {
  const data = new Map(Object.entries(initial));
  return {
    getItem: key => (data.has(key) ? data.get(key) : null),
    setItem: (key, value) => data.set(key, String(value)),
    data,
  };
};

test('picker groups follow the displayed label, ignoring case, built-ins first (D-022)', () => {
  const saved = themes.savedThemeMetadata({error: null, document: doc(
    theme({name: 'my_z', category: 'zebra'}),
    theme({name: 'my_a', category: 'Default Vice'}),
    theme({name: 'my_b', category: 'Chill'}),
    theme({name: 'my_c', category: 'chill'}),
    theme({name: 'my_d', category: 'CUSTOM'}),
    {...theme({name: 'my_e'}), category: undefined},
    theme({name: 'my_f', category: 'default'}),
  )});
  const extended = themes.withThemeChoices(structure, saved);
  const groups = themes.themeGroups(themes.themeChoices(extended, layerType), themes.themeMetadata(extended, layerType));
  assert.deepEqual(groups.map(group => group.label), ['Display Colors', 'Default', 'Default Vice', 'Album Cover', 'Notes', 'Custom', 'Chill', 'zebra']);
  assert.deepEqual(groups.map(group => group.key), ['display colors', 'default', 'default vice', 'album cover', 'notes', 'custom', 'chill', 'zebra']);
  const byLabel = Object.fromEntries(groups.map(group => [group.label, group.themes.map(item => item.name)]));
  assert.deepEqual(byLabel['Default'], [...builtinMetadata.filter(item => item.category === 'default').map(item => item.name), 'my_f']);
  assert.deepEqual(byLabel['Default Vice'], [...builtinMetadata.filter(item => item.category === 'default_vice').map(item => item.name), 'my_a']);
  assert.deepEqual(byLabel['Custom'], ['my_d', 'my_e']);
  assert.deepEqual(byLabel['Chill'], ['my_b', 'my_c']);
  // Every choice appears exactly once.
  const names = groups.flatMap(group => group.themes.map(item => item.name));
  assert.deepEqual([...names].sort(), [...themes.themeChoices(extended, layerType)].sort());
  assert.equal(themes.groupOf(groups, 'vice_city').label, 'Default Vice');
  assert.equal(themes.groupOf(groups, 'missing'), null);
  // A group headed by a user spelling keeps the first spelling.
  const flipped = themes.groupThemes([{name: 'my_c', category: 'chill'}, {name: 'my_b', category: 'Chill'}]);
  assert.equal(flipped[0].label, 'chill');
  assert.equal(themes.categoryKey('default_vice'), themes.categoryKey('DEFAULT VICE'));
  assert.equal(themes.categoryKey('  Night  '), 'night');
});

test('a choice without metadata still appears, with an empty badge', () => {
  const groups = themes.themeGroups(['ocean', 'my_live', 'mystery', 'ocean'], [builtinMetadata.find(item => item.name === 'ocean')]);
  assert.deepEqual(groups.map(group => [group.label, group.themes.map(item => item.name)]),
    [['Default', ['ocean']], ['Custom', ['my_live']], ['Other', ['mystery']]]);
  assert.deepEqual(groups[1].themes[0].badge, []);
  assert.equal(themes.gradientCss(groups[1].themes[0].badge), 'none');
  assert.deepEqual(themes.themeGroups(null, null), []);
});

test('badges are the editor\'s left-to-right tile for built-ins and saved themes', () => {
  for (const item of builtinMetadata) {
    assert.match(themes.gradientCss(item.badge), /^linear-gradient\(to right, /, item.name);
  }
  const saved = themes.savedThemeMetadata({error: null, document: doc(theme({name: 'my_a'}))})[0];
  assert.equal(themes.gradientCss(saved.badge), themes.gradientCss(theme({name: 'my_a'}).stops));
});

test('another list keeps its own open-category record with its own key bound (D-032)', () => {
  const storage = memoryStorage();
  const options = {memoryKey: 'rgbmatrix.music-fft.preset-categories.v1', keyMax: 87};
  const long = `preset:${'x'.repeat(80)}`; // past the theme bound, within this one
  const open = themes.withCategoryOpen([], long, true, options);
  assert.deepEqual(open, [long]);
  assert.equal(themes.writeOpenCategories(storage, open, options), true);
  assert.deepEqual(themes.readOpenCategories(storage, options), [long]);
  assert.equal(storage.data.has(themes.CATEGORY_STORAGE_KEY), false); // the theme record is untouched
  assert.deepEqual(themes.readOpenCategories(storage), []);
  assert.deepEqual(themes.withCategoryOpen([], long, true), []); // the theme bound still applies
});

test('open categories are shared, bounded, and safe when storage misbehaves (D-021)', () => {
  const storage = memoryStorage();
  assert.deepEqual(themes.readOpenCategories(storage), []);
  let open = themes.withCategoryOpen([], 'default vice', true);
  open = themes.withCategoryOpen(open, 'custom', true);
  open = themes.withCategoryOpen(open, 'default vice', true); // reopening moves it to newest
  assert.deepEqual(open, ['custom', 'default vice']);
  assert.equal(themes.writeOpenCategories(storage, open), true);
  assert.deepEqual(JSON.parse(storage.data.get(themes.CATEGORY_STORAGE_KEY)), {version: 1, open: ['custom', 'default vice']});
  assert.deepEqual(themes.readOpenCategories(storage), ['custom', 'default vice']);
  assert.deepEqual(themes.withCategoryOpen(open, 'custom', false), ['default vice']);

  const many = Array.from({length: themes.CATEGORY_MEMORY_LIMIT + 5}, (_item, index) => `c${index}`);
  themes.writeOpenCategories(storage, many);
  const kept = themes.readOpenCategories(storage);
  assert.equal(kept.length, themes.CATEGORY_MEMORY_LIMIT);
  assert.equal(kept.at(-1), many.at(-1));

  for (const raw of ['not json', '{"version":2,"open":["a"]}', '{"version":1,"open":"a"}', 'null']) {
    assert.deepEqual(themes.readOpenCategories(memoryStorage({[themes.CATEGORY_STORAGE_KEY]: raw})), [], raw);
  }
  const junk = JSON.stringify({version: 1, open: ['ok', '', 7, 'x'.repeat(2 * themes.MAX_CATEGORY + 1), 'ok']});
  assert.deepEqual(themes.readOpenCategories(memoryStorage({[themes.CATEGORY_STORAGE_KEY]: junk})), ['ok']);
  const blocked = {getItem() { throw new Error('blocked'); }, setItem() { throw new Error('blocked'); }};
  assert.deepEqual(themes.readOpenCategories(blocked), []);
  assert.equal(themes.writeOpenCategories(blocked, ['a']), false);
  assert.deepEqual(themes.readOpenCategories(null), []);
  assert.equal(themes.writeOpenCategories(null, ['a']), false);
});

test('category suggestions are the picker headings, Custom always included (D-024)', () => {
  assert.deepEqual(themes.categorySuggestions([]), ['Custom']);
  assert.deepEqual(themes.categorySuggestions([...builtinMetadata, theme({category: 'chill'}), theme({category: 'Chill'})]),
    ['Display Colors', 'Default', 'Default Vice', 'Album Cover', 'Notes', 'Custom', 'chill']);
});

test('starting display names are free, trimmed, and fit the limit (D-018)', () => {
  const named = name => ({name: 'my_x', display_name: name});
  assert.equal(themes.freeDisplayName('Dusk', [], ' copy'), 'Dusk copy');
  assert.equal(themes.freeDisplayName('Dusk', [named('dusk COPY')], ' copy'), 'Dusk copy 2');
  assert.equal(themes.freeDisplayName('Dusk', [named('Dusk copy'), named('Dusk copy 2')], ' copy'), 'Dusk copy 3');
  assert.equal(themes.freeDisplayName('', [], ' copy'), 'Theme copy');
  const long = '😀'.repeat(themes.MAX_DISPLAY_NAME);
  const first = themes.freeDisplayName(long, [], ' complementary');
  const second = themes.freeDisplayName(long, [named(first)], ' complementary');
  for (const name of [first, second]) assert.equal(themes.displayNameError(name), null, name);
  assert.ok(first.endsWith(' complementary'));
  assert.ok(second.endsWith(' complementary 2'));
  assert.equal(themes.displayNameError(themes.freeDisplayName('a\tb', [], ' copy')), null);
});

test('New theme sources: draft customs, then copyable built-ins; code themes excluded', () => {
  const draft = [theme({name: 'my_a', category: 'Chill'})];
  const {sources, excluded} = themes.themeSources([...builtinMetadata, ...builtinMetadata], draft);
  const copyable = builtinMetadata.filter(item => item.copy_source).map(item => item.name);
  const code = builtinMetadata.filter(item => !item.copy_source).map(item => item.name);
  assert.deepEqual(sources.map(item => item.name), ['my_a', ...copyable]);
  assert.deepEqual(excluded, code);
  assert.ok(code.includes('ocean'));
  assert.ok(copyable.includes('vice_city'));
  assert.equal(themes.excludedNote(['ocean']), 'ocean is drawn by code, so it has no color stops to copy.');
  assert.equal(themes.excludedNote(['a', 'b', 'c']), 'a, b and c are drawn by code, so they have no color stops to copy.');
  assert.equal(themes.excludedNote([]), '');
  // Live custom metadata is never a built-in source.
  const live = themes.savedThemeMetadata({error: null, document: doc(theme({name: 'my_live'}))});
  assert.deepEqual(themes.themeSources(live, []).sources, []);
});

test('every copyable built-in copies to an independent, valid custom theme', () => {
  const {sources} = themes.themeSources(builtinMetadata, []);
  assert.ok(sources.length > 0);
  const document = {themes: []};
  for (const source of sources) {
    const copy = themes.copyTheme(source, document.themes);
    const meta = builtinMetadata.find(item => item.name === source.name);
    assert.match(copy.name, /^my_[0-9a-f]{16}$/);
    assert.equal(copy.display_name, `${source.name} copy`);
    assert.equal(copy.description, `Copy of ${source.name}`);
    assert.equal(copy.category, meta.category);
    assert.equal(copy.axis, meta.copy_source.axis);
    assert.deepEqual(copy.stops, meta.copy_source.stops);
    assert.deepEqual(copy.overflow, meta.copy_source.overflow);
    copy.stops[0].color[0] = 1;
    copy.overflow[0]?.push({position: 1, color: [0, 0, 0]});
    assert.notDeepEqual(copy.stops, meta.copy_source.stops);
    document.themes.push(themes.copyTheme(source, [...document.themes, copy]));
  }
  assert.deepEqual(themes.themeErrors(document), {});
  assert.deepEqual(themes.editable(document), document);
  // A custom copy keeps the draft's own (even unsaved) values exactly.
  const draft = theme({name: 'my_a', display_name: 'Dusk', category: 'Chill', axis: 'column'});
  const copy = themes.copyTheme(themes.themeSources([], [draft]).sources[0], [draft]);
  assert.deepEqual({...copy, name: draft.name, display_name: 'Dusk', description: draft.description}, draft);
  assert.equal(copy.display_name, 'Dusk copy');
  assert.equal(copy.description, 'Copy of Dusk');
  copy.stops[0].color[1] = 99;
  assert.notEqual(draft.stops[0].color[1], 99);
});

// ---- Color tools (fft-authoring-workflow M5, D-026, D-027) -------------------------

const stopsAt = (...positions) => positions.map((position, index) => ({position, color: [index, index, index]}));

test('RGB text accepts the three pasted forms and rejects everything else (D-026)', () => {
  const pink = [255, 46, 136];
  for (const text of ['255, 46, 136', '255,46,136', '  255 ,46 , 136 ', 'rgb(255, 46, 136)', 'RGB( 255 , 46,136 )',
    'rgb (255,46,136)', '#FF2E88', '#ff2e88', 'ff2E88', ' #FF2E88 ', '255,046,136']) {
    assert.deepEqual(themes.parseColorText(text), pink, text);
  }
  assert.deepEqual(themes.parseColorText('0, 0, 0'), [0, 0, 0]);
  assert.deepEqual(themes.parseColorText('#ffffff'), [255, 255, 255]);
  for (const text of ['', '   ', '256, 0, 0', '255, 46', '255, 46, 136, 1', '-1, 0, 0', '12.5, 0, 0', '0255, 0, 0',
    '#F28', '#FF2E8', '#FF2E888', '#GG2E88', 'rgba(255, 46, 136, 1)', 'rgb(255 46 136)', 'rgb(100%, 0%, 0%)',
    'rgb(255, 46, 136', '255 46 136', 'pink', null, undefined, 255]) {
    assert.equal(themes.parseColorText(text), null, String(text));
  }
  assert.equal(themes.colorText(pink), '255, 46, 136');
  assert.deepEqual(themes.parseColorText(themes.colorText(pink)), pink);
});

test('hue rotation keeps saturation/lightness, pins its vectors, and keeps grays (D-026)', () => {
  assert.deepEqual(themes.complementColor([255, 46, 136]), [46, 255, 165]);
  assert.deepEqual(themes.complementColor([255, 0, 0]), [0, 255, 255]);
  assert.deepEqual(themes.complementColor([0, 0, 255]), [255, 255, 0]);
  for (const gray of [[0, 0, 0], [128, 128, 128], [255, 255, 255], [1, 1, 1]]) {
    assert.deepEqual(themes.complementColor(gray), gray);
    assert.deepEqual(themes.rotateHue(gray, 120), gray);
  }
  assert.deepEqual(themes.rotateHue([255, 0, 0], 120), [0, 255, 0]);
  assert.deepEqual(themes.rotateHue([255, 0, 0], -120), [0, 0, 255]);
  assert.deepEqual(themes.rotateHue([255, 0, 0], 480), [0, 255, 0]);
  let misses = 0;
  for (let r = 0; r < 256; r += 15) {
    for (let g = 0; g < 256; g += 15) {
      for (let b = 0; b < 256; b += 15) {
        if (themes.rotateHue([r, g, b], 0).join() !== [r, g, b].join()) misses += 1;
        if (themes.rotateHue([r, g, b], 360).join() !== [r, g, b].join()) misses += 1;
        const turned = themes.complementColor([r, g, b]);
        if (!turned.every(channel => Number.isInteger(channel) && channel >= 0 && channel <= 255)) misses += 1;
        // HSL complement keeps max + min, so each channel becomes max + min - channel.
        const sum = Math.max(r, g, b) + Math.min(r, g, b);
        if (Math.abs(turned[0] - (sum - r)) > 1 || Math.abs(turned[2] - (sum - b)) > 1) misses += 1;
      }
    }
  }
  assert.equal(misses, 0);
  const source = [10, 200, 30];
  themes.complementColor(source);
  assert.deepEqual(source, [10, 200, 30]);
});

test('Copy and Complement insert beside the source at a clamped midpoint (D-006, D-026)', () => {
  const three = stopsAt(0, 0.5, 1);
  const copied = themes.deriveStop(three, 0, [9, 9, 9]);
  assert.deepEqual(copied.map(stop => stop.position), [0, 0.25, 0.5, 1]);
  assert.deepEqual(copied[1].color, [9, 9, 9]);
  assert.equal(copied[0], three[0]);
  assert.deepEqual(themes.deriveStop(three, 1, [1, 2, 3]).map(stop => stop.position), [0, 0.5, 0.75, 1]);
  // The last point gets its new neighbor before it, halfway from the previous one.
  const last = themes.deriveStop(three, 2, [7, 7, 7]);
  assert.deepEqual(last.map(stop => stop.position), [0, 0.5, 0.75, 1]);
  assert.deepEqual(last[2].color, [7, 7, 7]);
  assert.deepEqual(last[3], three[2]);
  // Three decimals, then kept between neighbors that have more.
  assert.equal(themes.deriveStop(stopsAt(0, 0.3333, 1), 0, [0, 0, 0])[1].position, 0.167);
  const tight = themes.deriveStop(stopsAt(0, 0.1234, 0.1235, 1), 1, [0, 0, 0]);
  assert.ok(tight[2].position >= 0.1234 && tight[2].position <= 0.1235, String(tight[2].position));
  assert.deepEqual(themes.deriveStop(stopsAt(0, 0.4, 0.4, 1), 1, [0, 0, 0]).map(stop => stop.position), [0, 0.4, 0.4, 0.4, 1]);
  // The color is a copy, not the source's array.
  const color = [5, 6, 7];
  const derived = themes.deriveStop(three, 0, color);
  color[0] = 99;
  assert.equal(derived[1].color[0], 5);
  // Disabled: the cap, a blank position, a bad index.
  let full = stopsAt(0, 1);
  while (full.length < themes.MAX_STOPS) full = themes.addStop(full);
  assert.equal(themes.canDeriveStop(full, 0), false);
  assert.equal(themes.deriveStop(full, 0, [0, 0, 0]), full);
  assert.equal(themes.canDeriveStop(stopsAt(0, NaN, 1), 0), false);
  assert.equal(themes.canDeriveStop(stopsAt(0, NaN, 1), 1), false);
  assert.equal(themes.canDeriveStop(stopsAt(0, NaN, 1), 2), false); // the last uses the previous point
  assert.equal(themes.canDeriveStop(stopsAt(0, NaN, 0.5, 1), 2), true);
  assert.equal(themes.canDeriveStop(three, 3), false);
  assert.equal(themes.canDeriveStop(three, -1), false);
  // Every insertion into a valid list stays valid.
  let list = stopsAt(0, 1);
  for (let step = 0; list.length < themes.MAX_STOPS; step += 1) {
    list = themes.deriveStop(list, step % list.length, themes.complementColor([255, 46, 136]));
  }
  assert.deepEqual(themes.themeErrors(doc(theme({stops: list}))), {});
});

test('generated themes: offsets, even stops, inherited category/axis, unique names (D-011, D-026)', () => {
  const source = theme({name: 'my_sunset', display_name: 'Sunset', category: 'Night Mixes', axis: 'column',
    overflow: [stopsAt(0, 1)]});
  const before = JSON.stringify(source);
  const pink = [255, 46, 136];
  const complementary = themes.harmonyTheme(source, 1, pink, 'complementary', [source]);
  assert.match(complementary.name, /^my_[0-9a-f]{16}$/);
  assert.deepEqual(complementary, {
    name: complementary.name, display_name: 'Sunset complementary',
    description: 'Complementary from Sunset color 1', category: 'Night Mixes',
    axis: 'column', stops: [{position: 0, color: pink}, {position: 1, color: [46, 255, 165]}], overflow: [],
  });
  const analogous = themes.harmonyTheme(source, 2, pink, 'analogous', []);
  assert.deepEqual(analogous.stops.map(stop => stop.position), [0, 0.5, 1]);
  assert.deepEqual(analogous.stops.map(stop => stop.color),
    [themes.rotateHue(pink, -30), pink, themes.rotateHue(pink, 30)]);
  const triadic = themes.harmonyTheme(source, 3, [255, 0, 0], 'triadic', []);
  assert.deepEqual(triadic.stops.map(stop => stop.color), [[255, 0, 0], [0, 255, 0], [0, 0, 255]]);
  assert.equal(triadic.description, 'Triadic from Sunset color 3');
  assert.equal(JSON.stringify(source), before);
  assert.equal(themes.harmonyTheme(source, 1, pink, 'triadic', [triadic]).display_name, 'Sunset triadic 2');
  // A gray makes a gray theme; still a valid theme.
  assert.deepEqual(themes.harmonyTheme(source, 1, [90, 90, 90], 'triadic', []).stops.map(stop => stop.color),
    [[90, 90, 90], [90, 90, 90], [90, 90, 90]]);
  // Long names still fit; a legacy category-less theme lands in custom.
  const long = theme({name: 'my_long', display_name: 'a'.repeat(themes.MAX_DISPLAY_NAME)});
  delete long.category;
  const generated = themes.harmonyTheme(long, 16, pink, 'complementary', []);
  assert.equal(themes.isCustomName(generated.name), true);
  assert.equal(generated.category, 'custom');
  const document = doc(source, complementary, analogous, triadic, generated);
  assert.deepEqual(themes.themeErrors(document), {});
  for (const harmony of Object.keys(themes.HARMONIES)) {
    assert.equal(themes.harmonyStops(pink, harmony).length, themes.HARMONIES[harmony].offsets.length);
  }
});

test('dragging keeps stops between neighbors, rounds to 0.01, and ends never move (D-027)', () => {
  const list = stopsAt(0, 0.3, 0.6, 1);
  assert.equal(themes.isDraggable(list, 0), false);
  assert.equal(themes.isDraggable(list, 1), true);
  assert.equal(themes.isDraggable(list, 3), false);
  assert.deepEqual(themes.handleBounds(list, 1), {min: 0, max: 0.6});
  assert.equal(themes.dragPosition(list, 1, 0.4567), 0.46);
  assert.equal(themes.dragPosition(list, 1, 0.9), 0.6);
  assert.equal(themes.dragPosition(list, 1, -2), 0);
  assert.equal(themes.dragPosition(list, 2, 0.1), 0.3);
  assert.equal(themes.dragPosition(list, 1, NaN), 0.3);
  // Clamping after rounding keeps a neighbor's finer position exact.
  assert.equal(themes.dragPosition(stopsAt(0, 0.125, 0.3, 1), 2, 0.12), 0.125);
  // Keys: steps, pages, and the neighbor bounds.
  assert.equal(themes.keyPosition(list, 1, 'ArrowRight'), 0.31);
  assert.equal(themes.keyPosition(list, 1, 'ArrowUp'), 0.31);
  assert.equal(themes.keyPosition(list, 1, 'ArrowLeft'), 0.29);
  assert.equal(themes.keyPosition(list, 1, 'ArrowDown'), 0.29);
  assert.equal(themes.keyPosition(list, 1, 'PageUp'), 0.4);
  assert.equal(themes.keyPosition(list, 1, 'PageDown'), 0.2);
  assert.equal(themes.keyPosition(list, 1, 'Home'), 0);
  assert.equal(themes.keyPosition(list, 1, 'End'), 0.6);
  assert.equal(themes.keyPosition(stopsAt(0, 0.55, 0.6, 1), 1, 'PageUp'), 0.6);
  // Off the 0.01 grid (a midpoint insert), each direction steps to the next grid point.
  assert.equal(themes.keyPosition(stopsAt(0, 0.125, 1), 1, 'ArrowRight'), 0.13);
  assert.equal(themes.keyPosition(stopsAt(0, 0.125, 1), 1, 'ArrowLeft'), 0.12);
  assert.equal(themes.keyPosition(stopsAt(0, 0.125, 1), 1, 'PageUp'), 0.22);
  assert.equal(themes.keyPosition(stopsAt(0, 0.125, 1), 1, 'PageDown'), 0.03);
  // Every on-grid position steps by exactly one in each direction.
  for (let cents = 1; cents < 99; cents += 1) {
    const at = stopsAt(0, cents / 100, 1);
    assert.equal(themes.keyPosition(at, 1, 'ArrowRight'), (cents + 1) / 100, String(cents));
    assert.equal(themes.keyPosition(at, 1, 'ArrowLeft'), (cents - 1) / 100, String(cents));
  }
  assert.equal(themes.keyPosition(list, 1, 'Enter'), null);
  // Every move from every key leaves a valid order.
  for (const key of ['ArrowLeft', 'ArrowRight', 'PageUp', 'PageDown', 'Home', 'End']) {
    const moved = list.map(stop => ({...stop}));
    for (let index = 1; index < moved.length - 1; index += 1) {
      for (let press = 0; press < 30; press += 1) moved[index].position = themes.keyPosition(moved, index, key);
    }
    assert.equal(themes.positionsUsable(moved), true, key);
  }
});

test('handles are off while positions are invalid, and stacked handles separate (D-027)', () => {
  assert.equal(themes.positionsUsable(stopsAt(0, 0.5, 1)), true);
  assert.equal(themes.positionsUsable(stopsAt(0, 0.5, 0.5, 1)), true);
  assert.equal(themes.positionsUsable(stopsAt(0, NaN, 1)), false);
  assert.equal(themes.positionsUsable(stopsAt(0, 0.7, 0.3, 1)), false);
  assert.equal(themes.positionsUsable(stopsAt(0, 1.2, 1)), false);
  assert.equal(themes.positionsUsable(stopsAt(-0.1, 0.5, 1)), false);
  assert.equal(themes.positionsUsable(stopsAt(0)), false);
  const list = stopsAt(0, 0.2, 0.5, 0.5, 0.8, 1);
  const reach = 0.05;
  assert.deepEqual(themes.grabCandidates(list, 0.21, reach), [1]);
  assert.deepEqual(themes.grabCandidates(list, 0.35, reach), []);
  // Ends are never grabbed.
  assert.deepEqual(themes.grabCandidates(list, 0.99, reach), []);
  assert.deepEqual(themes.grabCandidates(list, 0.0, reach), []);
  const stacked = themes.grabCandidates(list, 0.52, reach);
  assert.deepEqual(stacked, [2, 3]);
  assert.equal(themes.pickHandle(stacked, -3), 2);
  assert.equal(themes.pickHandle(stacked, 4), 3);
  // Either way, the picked handle can move in that direction.
  assert.ok(themes.dragPosition(list, themes.pickHandle(stacked, -1), 0.4) < 0.5);
  assert.ok(themes.dragPosition(list, themes.pickHandle(stacked, 1), 0.6) > 0.5);
  assert.deepEqual(themes.grabCandidates(stopsAt(0, 1), 0.5, 1), []);
});

test('a press becomes a drag only after a mostly horizontal move (review finding 2)', () => {
  const zone = themes.DRAG_DEAD_ZONE;
  assert.equal(themes.dragIntent(0, 0), 'wait');
  assert.equal(themes.dragIntent(zone - 1, 0), 'wait');
  assert.equal(themes.dragIntent(-(zone - 1), zone - 1), 'wait');
  assert.equal(themes.dragIntent(zone, 0), 'drag');
  assert.equal(themes.dragIntent(-zone, 2), 'drag');
  assert.equal(themes.dragIntent(2, zone), 'scroll');
  assert.equal(themes.dragIntent(1, -zone), 'scroll');
  // A diagonal counts as a scroll, so the page wins a tie.
  assert.equal(themes.dragIntent(zone, zone), 'scroll');
  assert.equal(themes.dragIntent(zone + 1, zone), 'drag');
});
