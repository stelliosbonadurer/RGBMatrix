// Custom FFT theme rules on the page (fft-themes M3), run by tests/test_web_pages.py.
// tests/test_web_pages.py also feeds documents built here to the FFT's parser.
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';

import * as fft from '../../matrix_controller/static/js/programs/fft.js';
import * as rules from '../../matrix_controller/static/js/programs/fft_reconcile.js';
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
  const result = rules.reconcile(content, extended);
  assert.deepEqual(result.layers.map(layer => layer.settings.theme), ['ocean', 'my_here', 'ocean']);
  assert.deepEqual(result.changes.unavailable, [{field: 'theme', label: 'Theme', from: 'my_gone', to: 'ocean'}]);
  assert.match(rules.reconcileNote('Party', result.changes),
    /Its theme my_gone isn't available, so it uses ocean\./);
  // The page's last name for it is used when there is one (quick-items D-016).
  assert.match(rules.reconcileNote('Party', result.changes, {themeLabel: id => (id === 'my_gone' ? 'Dusk' : id)}),
    /Its theme Dusk isn't available, so it uses ocean\./);
  // A copied layer (reconcileLayer) reports it too.
  const copied = rules.reconcileLayer(content.layers[0], extended, structure.output_backend);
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
    const list = Array.from({length: themes.MAX_STOPS}, (_stop, at) => ({position: at / 15, color: [255, 255, 255]}));
    return theme({name: `my_t${index}`, stops: list, overflow: [list, list, list, list]});
  });
  assert.match(themes.themeErrors(doc(...big)).document, /too large to save/);
});

test('editable keeps a valid document exactly', () => {
  const saved = doc(theme({name: 'my_a'}), theme({name: 'my_b', axis: 'column', overflow: [[
    {position: 0, color: [1, 2, 3]}, {position: 1, color: [4, 5, 6]}]]}));
  const draft = themes.editable(saved);
  assert.deepEqual(draft, saved);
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
  assert.deepEqual(groups.map(group => group.label), ['Mood Colors', 'Default', 'Default Vice', 'Album Cover', 'Notes', 'Custom', 'Chill', 'zebra']);
  assert.deepEqual(groups.map(group => group.key), ['mood colors', 'default', 'default vice', 'album cover', 'notes', 'custom', 'chill', 'zebra']);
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

test('another record of open folders leaves the first one alone', () => {
  const storage = memoryStorage();
  const options = {memoryKey: 'rgbmatrix.music-fft.closed-theme-folders.v1'};
  assert.equal(themes.writeOpenCategories(storage, ['custom'], options), true);
  assert.deepEqual(themes.readOpenCategories(storage, options), ['custom']);
  assert.deepEqual(themes.readOpenCategories(storage), []);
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

test('the folders to choose are those in use, as the headings say them, and Custom', () => {
  assert.deepEqual(themes.folderOptions([]), [['custom', 'Custom']]);
  assert.deepEqual(themes.folderOptions([theme({category: 'chill'}), theme({category: 'Chill'}), theme({category: 'CUSTOM'})]),
    [['custom', 'Custom'], ['chill', 'chill']]);
});

test('a deleted theme that the run still has is offered only where it is in use', () => {
  const records = (...names) => themes.savedThemeMetadata({error: null, document: doc(...names.map(name => theme({name})))});
  const live = themes.withThemeChoices(structure, records('my_old', 'my_kept'));
  const names = (info, kept) => themes.themeGroups(themes.themeChoices(info, layerType), themes.themeMetadata(info, layerType), kept)
    .flatMap(group => group.themes).filter(({name}) => name.startsWith('my_')).map(item => item.display_name);
  const info = themes.themeInfo(live, records('my_kept'), true);
  assert.deepEqual(names(info), ['my_kept']);
  assert.deepEqual(names(info, ['my_old']), ['Deleted theme', 'my_kept']);
  assert.ok(themes.themeChoices(info, layerType).includes('my_old'), 'a layer that has it keeps it');
  assert.deepEqual(names(themes.themeInfo(live, null, true)), ['my_old', 'my_kept'], 'before the file is read, none is deleted');
  assert.deepEqual(names(themes.themeInfo(live, [], true)), []);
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
  assert.deepEqual(themes.parseColorText('255, 46, 136'), pink);
});

test('two themes are the same when they draw the same, whatever they are called', () => {
  const stops = [{position: 0, color: [255, 0, 0]}, {position: 1, color: [0, 0, 255]}];
  const turned = stops.map(({position, color}) => ({color, position}));
  const one = theme({name: 'my_one', stops, overflow: [stops]});
  assert.equal(themes.sameColors(one, {axis: 'height', stops: turned, overflow: [turned]}), true);
  assert.equal(themes.sameColors({stops}, {axis: 'height', stops, overflow: []}), true);
  assert.equal(themes.sameColors(one, {...one, axis: 'column'}), false);
  assert.equal(themes.sameColors(one, {...one, overflow: []}), false);
  assert.equal(themes.sameColors(one, undefined), false);
});
