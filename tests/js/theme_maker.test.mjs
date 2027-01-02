// The Theme Maker's rules (programs/theme_maker.js), run by tests/test_web_pages.py, which
// also feeds themes made here to the FFT's parser.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import * as map from '../../matrix_controller/static/js/programs/color_map.js';
import * as themes from '../../matrix_controller/static/js/programs/fft_themes.js';
import * as maker from '../../matrix_controller/static/js/programs/theme_maker.js';

const catalog = JSON.parse(readFileSync(new URL('../../matrix_controller/static/fft_catalog.json', import.meta.url)));
const builtins = themes.themeMetadata(catalog.structure, catalog.structure.layers[0].layer_type).filter(item => item.copy_source);
const META = {name: 'my_a', display_name: 'A', description: '', category: 'custom'};

// Repeatable numbers from 0 to 1.
function dice(seed) {
  let state = seed;
  return () => {
    state = (state * 48271) % 2147483647;
    return state / 2147483647;
  };
}
const list = (changes = {}, seed = 7) => ({...maker.newList(dice(seed)), ...changes});
const places = made => made.colors.map(color => color.at);
const hues = made => made.colors.map(color => color.hue);
const lockedAt = (made, ...indexes) => indexes.reduce(maker.locked, made);
const apart = (one, other) => Math.abs(map.turn(one - other));
const near = (value, expected, by, message) => assert.ok(Math.abs(value - expected) <= by, `${message || ''} ${value} for ${expected}`);

test('a color finds its place on the map, and shows as it was until someone moves it', () => {
  for (const [hue, strength, light] of [[10, 1, 1], [90, 0.5, 0.8], [200, 0.8, 0.3], [330, 0.2, 0.6]]) {
    const place = map.pointOf(map.colorAt(hue, strength, light));
    near(place.hue, hue, 2.5, 'hue');
    near(place.strength, strength, 0.03, 'strength');
    near(place.light, light, 0.02, 'light');
  }
  assert.deepEqual(map.pointOf([0, 0, 0]).light, 0);
  near(map.pointOf([255, 255, 255]).strength, 0, 0.01);
  const pure = [0, 0, 255]; // the map lightens it, to be seen
  const [first] = maker.listOf([{position: 0, color: pure}, {position: 1, color: [9, 9, 9]}]).colors;
  assert.notDeepEqual(map.colorOf(first), pure);
  assert.deepEqual(maker.rgbOf(first), pure);
  const names = {'255,46,136': 'pink', '255,0,0': 'red', '255,122,46': 'orange', '0,0,0': 'black', '20,20,20': 'dark gray', '60,20,140': 'deep violet'};
  for (const [rgb, name] of Object.entries(names)) assert.equal(map.nameOf(map.pointOf(rgb.split(',').map(Number))), name, rgb);
});

test('every theme made of stops opens and saves unchanged', () => {
  assert.ok(builtins.length > 5);
  for (const {copy_source: source} of builtins) {
    const {axis, stops, overflow} = maker.themeOf(maker.draftOf(source), META);
    assert.deepEqual({axis, stops, overflow}, {axis: source.axis, stops: source.stops, overflow: source.overflow});
  }
  const uneven = [[0, 1], [0.125, 2], [0.125, 3], [0.9, 4], [1, 5]].map(([position, value]) => ({position, color: [value, value, value]}));
  const draft = maker.draftOf({axis: 'column', stops: uneven, overflow: [uneven]});
  assert.equal(draft.overflow, 'own');
  assert.equal(draft.lists[0].placed, true);
  assert.deepEqual(maker.themeOf(draft, META), {...META, axis: 'column', stops: uneven, overflow: [uneven]});
});

test('hard steps are pairs of stops, and come back as one color each', () => {
  const steps = maker.withSteps(list(), true);
  assert.deepEqual(places(steps), [0, 0.25, 0.5, 0.75]);
  const stops = maker.stopsOf(steps);
  assert.deepEqual(stops.map(stop => stop.position), [0, 0.25, 0.25, 0.5, 0.5, 0.75, 0.75, 1]);
  const back = maker.listOf(stops);
  assert.equal(back.steps, true);
  assert.equal(back.placed, false);
  assert.deepEqual(maker.stopsOf(back), stops);
  assert.deepEqual(places(maker.withSteps(back, false)), [0, 0.333, 0.667, 1]);
  // Places set by hand are kept, as near as the other kind can.
  const moved = maker.withSteps(maker.placed(list(), 1, 0.6), true);
  assert.deepEqual(places(moved), [0, 0.3, 0.634, 0.834]);
  assert.equal(places(maker.withSteps(moved, false)).at(-1), 1);
  let many = list();
  while (many.colors.length < 9) many = maker.inserted(many, 1);
  assert.equal(maker.withSteps(many, true), many); // 18 stops are too many
});

test('generate keeps the locked colors and takes their hue', () => {
  const start = lockedAt(list(), 2);
  for (let seed = 1; seed < 30; seed += 1) {
    const made = maker.generated({...start, scheme: 'family'}, {random: dice(seed)});
    assert.equal(made.colors[2], start.colors[2]);
    assert.notDeepEqual(made.colors[0], start.colors[0]);
    assert.deepEqual(places(made), places(start));
    for (const hue of hues(made)) assert.ok(apart(hue, start.colors[2].hue) <= 9.01);
  }
  const all = lockedAt(list(), 0, 1, 2, 3);
  assert.deepEqual(maker.generated(all, {random: dice(3)}).colors, all.colors);
  // Choosing a scheme keeps the first color's hue; Generate takes another.
  assert.equal(maker.generated(list(), {fresh: false, random: dice(5)}).colors[0].hue, list().colors[0].hue);
  assert.notEqual(maker.generated(list(), {random: dice(5)}).colors[0].hue, list().colors[0].hue);
});

test('schemes give their hues, shades their light, and neighbors rarely turn gray', () => {
  let grays = 0;
  for (let seed = 1; seed <= 120; seed += 1) {
    const [scheme] = maker.SCHEMES[1 + seed % (maker.SCHEMES.length - 1)];
    const made = maker.generated({...list(), scheme}, {random: dice(seed * 101)});
    if (maker.grayAt(made)) grays += 1;
    const [first, , , last] = hues(made);
    if (scheme === 'opposite') assert.ok(apart(first, last) > 170 - 9, String(apart(first, last)));
    if (scheme === 'neighbors') assert.ok(apart(first, last) <= 2 * 62 + 9);
    assert.ok(made.colors.at(-1).light > made.colors[0].light);
    for (const color of made.colors) assert.ok(color.light >= 0.42 && color.light <= 1 && color.strength >= 0 && color.strength <= 1);
  }
  assert.ok(grays <= 12, `${grays} of 120`);
  for (const color of maker.generated({...list(), shades: 'bright'}, {random: dice(2)}).colors) assert.ok(color.light >= 0.92);
});

test('a gray blend is found, and a color between mends it', () => {
  const stops = [[0, 80, 255], [255, 140, 0]].map((color, index) => ({position: index, color}));
  const gray = maker.listOf(stops);
  assert.equal(maker.grayAt(gray), 1);
  assert.equal(maker.grayAt(maker.withSteps(gray, true)), 0);
  const mended = maker.inserted(gray, 1);
  assert.equal(mended.colors.length, 3);
  assert.deepEqual(places(mended), [0, 0.5, 1]);
  assert.equal(maker.grayAt(mended), 0);
  const jump = [[0, stops[0]], [0.5, stops[0]], [0.5, stops[1]], [1, stops[1]]].map(([position, {color}]) => ({position, color}));
  assert.equal(maker.grayAt(maker.listOf([...jump, {position: 1, color: [255, 140, 0]}])), 0); // two at one place don't blend
});

test('the top follows the bottom until it is locked or changed by hand', () => {
  const white = maker.topped(list({top: 'white'}));
  assert.deepEqual(maker.rgbOf(white.colors.at(-1)), [255, 255, 255]);
  const opposite = maker.topped(list({top: 'opposite'}));
  near(apart(opposite.colors.at(-1).hue, opposite.colors[0].hue), 180, 0.01);
  const turned = maker.recolored(opposite, 0, {hue: 100});
  near(turned.colors.at(-1).hue, 280, 0.01);
  assert.equal(maker.recolored(opposite, 1, {hue: 100}).colors.at(-1), opposite.colors.at(-1));
  const byHand = maker.recolored(opposite, 3, {hue: 5});
  assert.equal(byHand.top, 'any');
  assert.equal(maker.recolored(byHand, 0, {hue: 100}).colors.at(-1).hue, 5);
  const kept = maker.locked(opposite, 3);
  assert.equal(maker.recolored(kept, 0, {hue: 100}).colors.at(-1), kept.colors.at(-1));
  assert.equal(maker.moved(opposite, 0, 1).top, 'any');
  assert.equal(maker.moved(opposite, 1, 2).top, 'opposite');
});

test('colors are added, removed, moved, and placed, and an old list never changes', () => {
  const start = list();
  const frozen = JSON.stringify(start);
  assert.deepEqual(places(maker.inserted(start, 2)), [0, 0.25, 0.5, 0.75, 1]);
  assert.equal(maker.inserted(start, 0), start);
  assert.deepEqual(places(maker.removed(start, 3)), [0, 0.5, 1]);
  const swapped = maker.moved(start, 0, 2);
  assert.deepEqual(hues(swapped), [1, 2, 0, 3].map(index => start.colors[index].hue));
  assert.deepEqual(places(swapped), places(start));
  const placed = maker.placed(start, 1, 0.9);
  assert.equal(placed.colors[1].at, 0.667); // no further than the next
  assert.equal(maker.placed(start, 0, 0.4), start);
  assert.equal(maker.placed(start, 3, 0.4), start);
  assert.deepEqual(places(maker.removed(maker.placed(start, 1, 0.1), 0)), [0, 0.667, 1]); // the ends stay ends
  let few = start;
  for (let more = 0; more < 5; more += 1) few = maker.removed(few, 0);
  assert.equal(few.colors.length, themes.MIN_STOPS);
  let full = start;
  for (let more = 0; more < 20; more += 1) full = maker.inserted(full, 1);
  assert.equal(full.colors.length, themes.MAX_STOPS);
  const exact = maker.recolored(start, 1, {rgb: [1, 2, 3]});
  assert.deepEqual(maker.rgbOf(exact.colors[1]), [1, 2, 3]);
  assert.equal(maker.recolored(exact, 1, {hue: 40}).colors[1].light, maker.DARKEST); // seen again once it is moved
  assert.equal(JSON.stringify(start), frozen);
});

test('overflow is the same, brighter as built-ins have it, or lists of its own', () => {
  const start = maker.newDraft(dice(3));
  assert.deepEqual(maker.themeOf(start, META).overflow, []);
  const brighter = maker.withOverflow(start, 'brighter');
  const {overflow} = maker.themeOf(brighter, META);
  assert.equal(overflow.length, 2);
  assert.equal(maker.draftOf(maker.themeOf(brighter, META)).overflow, 'brighter');
  assert.equal(maker.draftOf(builtins.find(item => item.name === 'vice_skyline').copy_source).overflow, 'brighter');
  const own = maker.withOverflow(brighter, 'own');
  assert.equal(own.lists.length, 3);
  assert.deepEqual(maker.themeOf(own, META).overflow, overflow);
  let more = own;
  for (let index = 0; index < 6; index += 1) more = maker.addedOverflow(more);
  assert.equal(more.lists.length, 1 + themes.MAX_OVERFLOW);
  assert.deepEqual(maker.removedOverflow(own, 1).lists, [own.lists[0], own.lists[2]]);
  const none = maker.removedOverflow(maker.removedOverflow(own, 1), 1);
  assert.deepEqual([none.overflow, none.lists.length], ['same', 1]);
});

test('a save changes one theme of the document and says what is wrong', () => {
  const draft = maker.newDraft(dice(4));
  const others = {themes: [{name: 'my_b', description: '', axis: 'height', stops: maker.stopsOf(list()), overflow: []}]};
  const theme = maker.themeOf(draft, META);
  const added = maker.withTheme(others, theme);
  assert.deepEqual(added.themes, [others.themes[0], theme]); // an old entry stays as it was
  const renamed = {...theme, display_name: 'B'};
  assert.deepEqual(maker.withTheme(added, renamed).themes, [others.themes[0], renamed]);
  assert.deepEqual(maker.withoutTheme(added, 'my_b').themes, [theme]);
  assert.deepEqual(maker.withTheme({themes: [theme]}, others.themes[0], 0).themes, added.themes, 'an Undo puts it back where it was');
  assert.equal(maker.savedTheme(added, 'my_a'), theme);
  assert.equal(maker.savedTheme(null, 'my_a'), null);
  assert.equal(maker.problemOf(added, theme), '');
  const long = {...theme, category: 'x'.repeat(41)};
  assert.match(maker.problemOf(maker.withTheme(others, long), long), /^Folder: /);
  const full = {themes: Array.from({length: 32}, (_item, index) => ({...theme, name: `my_${index}`}))};
  assert.match(maker.problemOf(maker.withTheme(full, theme), theme), /At most 32/);
  assert.match(maker.suggestedName(draft, []), /^[A-Z]/);
  assert.match(maker.suggestedName(draft, [{display_name: maker.suggestedName(draft, [])}]), / 2$/);
});

test('the simulated panel blends as the FFT does', () => {
  const stops = [{position: 0, color: [0, 0, 0]}, {position: 0.5, color: [100, 200, 0]}, {position: 0.5, color: [0, 0, 255]}, {position: 1, color: [255, 0, 0]}];
  assert.deepEqual(maker.tableOf(stops, 5), [[0, 0, 0], [50, 100, 0], [100, 200, 0], [127, 0, 127], [255, 0, 0]]);
  for (const height of maker.simulatedBars(32, 1.3)) assert.ok(height >= 0.05 && height <= 1);
});

test('colors from the display become a theme with only the stops it needs', () => {
  const at = (position, ...color) => ({position, color});
  const straight = [at(0, 0, 0, 0), at(0.25, 26, 50, 25), at(0.5, 50, 100, 52), at(1, 100, 200, 100)];
  assert.deepEqual(maker.fewerStops(straight), [straight[0], straight[3]]);
  const bent = [at(0, 255, 0, 0), at(0.4, 255, 128, 128), at(0.8, 255, 255, 255), at(1, 255, 255, 255)];
  assert.deepEqual(maker.fewerStops(bent), [bent[0], bent[2], bent[3]]);
  const edge = [at(0, 9, 9, 9), at(0.5, 9, 9, 9), at(0.5, 90, 0, 90), at(0.5, 200, 0, 0), at(1, 200, 0, 0)];
  assert.deepEqual(maker.fewerStops(edge), [edge[0], edge[1], edge[3], edge[4]]);
  const theme = maker.themeOfColors(bent, []);
  assert.deepEqual([theme.stops, theme.axis, theme.overflow.length], [[bent[0], bent[2], bent[3]], 'height', 2]);
  assert.equal(maker.problemOf({themes: [theme]}, theme), '');
  assert.notEqual(maker.themeOfColors(bent, [theme]).display_name, theme.display_name);
});
