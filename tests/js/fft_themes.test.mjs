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

const theme = (changes = {}) => ({...themes.newTheme([]), ...changes});
const doc = (...list) => ({themes: list});

test('registry metadata categorizes built-ins and exposes only exact copy sources', () => {
  assert.deepEqual(builtinMetadata.map(item => item.name), builtins);
  assert.deepEqual(new Set(builtinMetadata.map(item => item.category)), new Set(['default', 'default_vice']));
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
  assert.deepEqual(result.changes.unavailable, [{label: 'Theme', from: 'my_gone', to: 'ocean'}]);
  assert.equal(presets.hasChanges(result.changes), true);
  assert.match(presets.reconcileNote('Party', result.changes, {saveTo: 'Party'}),
    /Its theme my_gone isn't available, so it uses ocean\. Save to Party to keep them\./);
  // A copied layer (reconcileLayer) reports it too.
  const copied = presets.reconcileLayer(content.layers[0], extended, structure.output_backend);
  assert.deepEqual(copied.unavailable, [{label: 'Theme', from: 'my_gone', to: 'ocean'}]);
});

test('the relaunch rule needs both a themes change and a custom-themed layer (D-018)', () => {
  const layers = names => names.map(name => ({settings: {theme: name}}));
  assert.equal(themes.themesNeedRelaunch(true, layers(['ocean', 'my_a'])), true);
  assert.equal(themes.themesNeedRelaunch(true, layers(['ocean', 'warm'])), false);
  assert.equal(themes.themesNeedRelaunch(false, layers(['my_a'])), false);
  const reasons = fft.relaunchReasons({status: {parameters: {}}, source: 'usb-mic', matrixChanged: false, themes: true});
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

test('a new theme is valid and takes the next free name', () => {
  assert.equal(themes.newTheme([]).name, 'my_theme_1');
  assert.equal(themes.newTheme([]).category, 'custom');
  assert.equal(themes.newTheme(['my_theme_1', 'my_theme_2']).name, 'my_theme_3');
  assert.deepEqual(themes.themeErrors(doc(themes.newTheme([]))), {});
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
  assert.match(errors(doc(theme({name: 'my_'})))['0.name'], /1 to 29/);
  assert.match(errors(doc(theme({name: 'my_Bad'})))['0.name'], /lowercase/);
  assert.match(errors(doc(theme({name: `my_${'a'.repeat(30)}`})))['0.name'], /1 to 29/);
  assert.deepEqual(errors(doc(theme({name: `my_${'a'.repeat(29)}`}))), {});
  assert.match(errors(doc(theme({name: 'my_a'}), theme({name: 'my_a'})))['1.name'], /already called my_a/);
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
    {name: '', description: '', category: 'custom', axis: 'height', stops: [], overflow: []});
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

test('the name suffix is what follows my_', () => {
  assert.equal(themes.nameSuffix('my_sunset'), 'sunset');
  assert.equal(themes.nameSuffix('sunset'), 'sunset');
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
  assert.deepEqual(groups.map(group => group.label), ['Default', 'Default Vice', 'Custom', 'Chill', 'zebra']);
  assert.deepEqual(groups.map(group => group.key), ['default', 'default vice', 'custom', 'chill', 'zebra']);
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
    ['Default', 'Default Vice', 'Custom', 'chill']);
});

test('copy names are unique, prefixed, and fit the suffix limit (D-023)', () => {
  assert.equal(themes.copyName('vice_city', []), 'my_vice_city');
  assert.equal(themes.copyName('vice_city', ['my_vice_city', 'my_vice_city_2']), 'my_vice_city_3');
  assert.equal(themes.copyName('my_sunset', []), 'my_sunset_copy');
  assert.equal(themes.copyName('my_sunset', ['my_sunset_copy']), 'my_sunset_copy_2');
  const long = `my_${'a'.repeat(themes.SUFFIX_MAX)}`;
  const first = themes.copyName(long, []);
  const second = themes.copyName(long, [first]);
  for (const name of [first, second]) {
    assert.equal(themes.isCustomName(name), true, name);
  }
  assert.ok(second.endsWith('_2'));
  assert.notEqual(first, second);
  assert.equal(themes.copyName('Weird Name!', []), 'my_weird_name');
  assert.equal(themes.copyName('', []), 'my_theme');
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
    const copy = themes.copyTheme(source, document.themes.map(item => item.name));
    const meta = builtinMetadata.find(item => item.name === source.name);
    assert.equal(copy.name, `my_${source.name}`);
    assert.equal(copy.description, `Copy of ${source.name}`);
    assert.equal(copy.category, meta.category);
    assert.equal(copy.axis, meta.copy_source.axis);
    assert.deepEqual(copy.stops, meta.copy_source.stops);
    assert.deepEqual(copy.overflow, meta.copy_source.overflow);
    copy.stops[0].color[0] = 1;
    copy.overflow[0]?.push({position: 1, color: [0, 0, 0]});
    assert.notDeepEqual(copy.stops, meta.copy_source.stops);
    document.themes.push(themes.copyTheme(source, [...document.themes.map(item => item.name), copy.name]));
  }
  assert.deepEqual(themes.themeErrors(document), {});
  assert.deepEqual(themes.editable(document), document);
  // A custom copy keeps the draft's own (even unsaved) values exactly.
  const draft = theme({name: 'my_a', category: 'Chill', axis: 'column'});
  const copy = themes.copyTheme(themes.themeSources([], [draft]).sources[0], ['my_a']);
  assert.deepEqual({...copy, name: draft.name, description: draft.description}, draft);
  assert.equal(copy.name, 'my_a_copy');
  copy.stops[0].color[1] = 99;
  assert.notEqual(draft.stops[0].color[1], 99);
});
