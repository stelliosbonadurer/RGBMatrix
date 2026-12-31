// The Color Driver's own copy of the color map (programs/color_map.js), held to what
// themes/color_map.py gives, and the documents the page sends.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import * as map from '../../matrix_controller/static/js/programs/color_map.js';

const read = path => JSON.parse(readFileSync(new URL(path, import.meta.url)));
const vectors = read('../fixtures/color_map_vectors.json');
const {structure} = read('../../matrix_controller/static/fft_catalog.json');

const point = (hue, strength = 1, light = 1) => ({hue, strength, light});
const look = changes => ({points: [point(250)], top: 'same', top_distance: 50, scheme: 'neighbors', distance: 50,
  complement: false, angles: [-50, 50, 180], bottom_dim: 0, blend: [0, 0.5, 1],
  own_blends: [null, null, null, null], top_white: 1, ...changes});
const near = (value, expected, by, message) => assert.ok(Math.abs(value - expected) <= by, `${message}: ${value} for ${expected}`);

test('the wheel has the panel\'s colors', () => {
  for (const [hue, strength, light, expected] of vectors.colors) {
    map.colorAt(hue, strength, light).forEach((channel, index) => near(channel, expected[index], 1, `${hue} ${strength} ${light}`));
  }
});

test('Shuffle fits the scheme, and is random all over with the free one', () => {
  const hues = new Set();
  for (let time = 0; time < 200; time += 1) {
    const before = look({scheme: 'triad', top: 'white', distance: 25});
    const next = map.shuffled(before);
    const [{hue, strength, light}] = next.points;
    assert.ok(Math.abs(map.turn(hue - 250)) >= 59, `${hue} looks like 250`);
    assert.ok(Number.isInteger(hue) && strength >= 0.5 && strength <= 1 && light >= 0.6 && light <= 1, JSON.stringify(next.points));
    assert.deepEqual({...next, points: before.points}, before); // the scheme, its distance, and the rest
    assert.deepEqual(map.turnsOf(next), map.turnsOf(before));
    const free = map.shuffled(look({scheme: 'free', top: 'free', points: [point(250), point(40)]}));
    assert.ok(free.angles.every(angle => Number.isInteger(angle) && angle >= -180 && angle <= 180), `${free.angles}`);
    assert.equal(free.points.length, 2);
    [free.points[0].hue, ...free.angles.map(angle => angle + 1000), free.points[1].hue + 2000].forEach(value => hues.add(value));
  }
  assert.ok(hues.size > 300, `only ${hues.size} places`);
});

test('a color finds the same place on the page as on the panel', () => {
  for (const [rgb, [hue, strength, light]] of vectors.points) {
    const place = map.pointOf(rgb);
    near(place.strength, strength, 0.001, `${rgb}`);
    near(place.light, light, 0.001, `${rgb}`);
    if (strength > 0.01) near(place.hue, hue, 0.001, `${rgb}`);
  }
});

test('the music shifts a point on the page as on the panel', () => {
  for (const [[hue, strength, light], [turn, part], expected] of vectors.shifted) {
    const at = map.shifted(point(hue, strength, light), {hue: turn, strength: part});
    [at.hue, at.strength, at.light].forEach((value, index) => near(value, expected[index], 1e-5, `${hue} ${turn}`));
  }
});

test('a point and the turns move on the page as they do on the panel', () => {
  const move = {from: point(10, 0.2, 0.5), to: point(190), seconds: 4};
  for (const [way, now, expected] of vectors.moves) {
    const {at, shown} = map.moveAt({...move, way}, now);
    [at.hue, at.strength, at.light, shown].forEach((value, index) => near(value, expected[index], 1e-5, `${way} ${now}`));
  }
  assert.deepEqual(map.moveAt({from: [0, 10], to: [10, 30], seconds: 2, way: 'around'}, 1), {at: [5, 20], shown: 1});
  assert.deepEqual(map.moveAt({from: [0], to: [9], seconds: 0, way: 'cut'}, 0), {at: [9], shown: 1});
});

test('the schemes put the parts and the top where the panel does', () => {
  for (const [scheme, distance, complement, angles, expected] of vectors.schemes) {
    assert.deepEqual(map.turnsOf({scheme, distance, complement, angles}), expected);
  }
  for (const [top, distance, expected] of vectors.tops) {
    assert.equal(map.topAngle(look({top, top_distance: distance})), expected);
  }
  assert.deepEqual(new Set(vectors.schemes.map(([scheme]) => scheme)), new Set(map.SCHEMES.map(([name]) => name)));
});

test('the swatches of Moods 1 to 4 have the panel\'s colors', () => {
  const alike = (stops, expected, said) => {
    assert.equal(stops.length, expected.length, said);
    stops.forEach(({position, color}, index) => {
      near(position, expected[index].position, 1e-4, said);
      color.forEach((channel, at) => near(channel, expected[index].color[at], 1, `${said} ${index}`));
    });
  };
  for (const [settings, expected] of vectors.previews) {
    map.partStops({...settings, source: 'map'}, []).forEach((stops, part) => alike(stops, expected[part], `Color ${part + 1}`));
  }
  for (const [rgb, angle, expected] of vectors.turned) {
    const [first, second] = map.partStops(look({source: 'theme', scheme: 'free', angles: [angle, 0, 0]}), [{position: 0.5, color: rgb}]);
    alike(first, [{position: 0.5, color: rgb}], `${rgb}`);
    alike(second, [{position: 0.5, color: expected}], `${rgb} ${angle}`);
  }
});

test('places on the ring and the disc are the inverse of their colors', () => {
  for (const hue of [0, 29, 90, 250, 359]) {
    const {x, y} = map.placeOnRing(hue);
    assert.equal(map.hueAt(x * 7, y * 7), hue);
  }
  assert.ok(map.placeOnRing(29).y < -0.99); // red at the top
  assert.ok(map.placeOnRing(110).x > 0.9); // yellow at the right
  for (const strength of [0, 0.3, 1]) {
    for (const light of [0.4, 0.7, 1]) {
      const {x, y} = map.placeOnDisc({strength, light});
      assert.ok(Math.hypot(x, y) <= 1 + 1e-9);
      assert.deepEqual(map.shadeAt(x, y), {strength, light});
    }
  }
  assert.deepEqual(map.shadeAt(5, -5), {strength: 1, light: 1}); // a drag past the rim
});

test('a color has a dot of its own unless the scheme repeats another', () => {
  const dots = changes => map.partHues(look(changes));
  assert.deepEqual(dots({}), [['color2', 200], ['color3', 300]]);
  assert.deepEqual(dots({complement: true, top: 'opposite'}), [['color2', 200], ['color3', 300], ['color4', 70]]);
  assert.deepEqual(dots({scheme: 'opposite'}), [['color2', 70]]);
  assert.deepEqual(dots({scheme: 'family'}), []);
});

test('a dragged handle ends under the finger, or turns everything with it', () => {
  const hueOf = (result, handle) => (handle === 'bottom' ? result.points[0].hue : handle === 'top' ? map.topPoint(result).hue
    : map.wrap(result.points[0].hue + map.turnsOf(result)[map.PARTS.indexOf(handle)]));
  const apart = (one, other) => Math.abs(map.turn(one - other));
  for (const [scheme] of map.SCHEMES) {
    for (const [top] of map.TOPS) {
      for (const complement of [false, true]) {
        const start = map.withTop(look({scheme, complement}), top);
        for (const handle of ['bottom', ...(['same', 'white'].includes(top) ? [] : ['top']), ...map.partHues(start).map(([name]) => name)]) {
          for (const by of [-12, 7, 25]) {
            const result = map.dragged(start, handle, hueOf(start, handle) + by);
            assert.ok(apart(hueOf(result, handle), hueOf(start, handle) + by) <= 1, `${scheme} ${top} ${handle} ${by}`);
            assert.equal(result.scheme, scheme);
          }
        }
      }
    }
  }
  assert.equal(map.dragged(look(), 'color3', 253).distance, 10); // not onto Mood 1
  assert.equal(map.dragged(look(), 'color3', 200).distance, -50); // the other side mirrors it
});

test('free starts from the last scheme with no dot on another, and going back drops the top\'s point', () => {
  assert.deepEqual(map.withScheme(look({scheme: 'tetrad', distance: 30}), 'free').angles, [30, -180, -150]);
  assert.deepEqual(map.withScheme(look(), 'free').angles, [-50, 50, -180]);
  assert.deepEqual(map.withScheme(look({scheme: 'family'}), 'free').angles, [-50, 50, 180]);
  assert.deepEqual(map.withScheme(look({scheme: 'opposite'}), 'free').angles, [-180, -50, 50]);
  const free = map.withTop(look({top: 'opposite'}), 'free');
  assert.deepEqual(free.points, [point(250), point(70)]);
  assert.deepEqual(map.withTop(look(), 'free').points[1].hue, 300);
  assert.equal(map.withTop(free, 'free'), free);
  assert.deepEqual(map.withTop(free, 'triad').points, [point(250)]);
  assert.deepEqual(map.withShade(free, 1, {strength: 0.5}).points, [point(250), point(70, 0.5)]);
  assert.deepEqual(map.withShade(look(), 1, {light: 0.5}).points, [point(250, 1, 0.5)]);
});

test('the ends of a blend stay in order, and the crossover keeps its share between them', () => {
  const moved = (blend, index, at) => map.withPlace(look({blend}), 0, index, at).blend;
  assert.deepEqual(moved([0, 0.5, 1], 0, 0.4), [0.4, 0.7, 1]);
  assert.deepEqual(moved([0, 0.25, 1], 2, 0.6), [0, 0.15, 0.6]);
  assert.deepEqual(moved([0.2, 0.5, 0.8], 1, 0.7), [0.2, 0.7, 0.8]);
  assert.deepEqual(moved([0.2, 0.5, 0.8], 1, 0.9), [0.2, 0.8, 0.8]);
  assert.deepEqual(moved([0.2, 0.5, 0.8], 0, 0.9), [0.8, 0.8, 0.8]);
  assert.deepEqual(moved([0.8, 0.8, 0.8], 0, -1), [0, 0.4, 0.8]);
  assert.deepEqual(moved([0.8, 0.8, 0.8], 2, 3), [0.8, 0.9, 1]);
  assert.ok(map.isEven([0, 0.5, 1]) && !map.isEven([0, 0.4, 1]));
  assert.deepEqual(map.placeColors(look({top: 'white'})), [point(250), point(250, 0.5), point(250, 0)]);
  assert.deepEqual(map.placeColors(look({top: 'neighbors'})).map(({hue}) => hue), [250, 275, 300]);
});

test('linked colors share their places, and any other has its own', () => {
  const start = look({blend: [0.1, 0.4, 0.9]});
  const own = map.withLink(start, 2, false);
  assert.deepEqual(own.own_blends, [null, null, [0.1, 0.4, 0.9], null]); // as it was
  assert.deepEqual(map.partStops({...own, source: 'map'}, []), map.partStops({...start, source: 'map'}, []));
  const moved = map.withPlace(map.withPlace(own, 2, 1, 0.8), 0, 1, 0.2);
  assert.deepEqual([0, 1, 2, 3].map(part => map.blendOf(moved, part)[1]), [0.2, 0.2, 0.8, 0.2]);
  assert.deepEqual(map.withLink(moved, 2, true), {...start, blend: [0.1, 0.2, 0.9]}); // the others'
  assert.equal(map.withLink(moved, 2, false), moved);
  const none = [0, 1, 2, 3].reduce((all, part) => map.withLink(all, part, false), start);
  const first = map.withLink(map.withPlace(none, 3, 1, 0.7), 3, true);
  assert.deepEqual([first.blend, map.isLinked(first, 3), map.isLinked(first, 0)], [[0.1, 0.7, 0.9], true, false]);
});

test('names say the hue, the strength, and the light', () => {
  assert.equal(map.nameOf(point(630)), 'blue');
  assert.equal(map.nameOf(point(55, 0.3)), 'soft orange');
  assert.equal(map.nameOf(point(55, 0.3, 0.5)), 'deep soft orange');
  assert.equal(map.nameOf(point(55, 0)), 'white');
  assert.equal(map.describe(look({top: 'white'})), 'blue to white · Adjacent');
  assert.equal(map.describe(look({top: 'white', top_white: 0.6})), 'blue to soft blue · Adjacent');
  assert.equal(map.describe(look({top: 'opposite', scheme: 'triad'})), 'blue to orange · Triad');
});

test('a document changes just the layers it is for', () => {
  const bars = structure.layers[0];
  const running = {...structure, layers: [bars, {...bars, layer_id: 'b', visible: false},
    {...bars, layer_id: 'c', layer_type: 'clock', settings: {}}]};
  const document = map.changedDocument(running, {indexes: [0], settings: {theme: 'display_color_1'}});
  assert.deepEqual(Object.keys(document).sort(), ['colors', 'layers', 'output_backend']);
  assert.equal(document.layers[0].settings.theme, 'display_color_1');
  assert.equal(document.layers[1].settings.theme, bars.settings.theme);
  assert.deepEqual(document.colors, structure.colors);
  assert.equal(bars.settings.theme === 'display_color_1', false);
  assert.deepEqual(map.changedDocument(running, {colors: {source: 'map'}}).colors, {...structure.colors, source: 'map'});
});

test('Gradient is for the layers with a shared color, hidden ones too', () => {
  const bars = (theme, gradient, visible = true) =>
    ({...structure.layers[0], visible, settings: {...structure.layers[0].settings, theme, gradient}});
  const running = {...structure, layers: [bars('ocean', true), bars('display_color_1', false),
    {...bars('ocean', false), layer_type: 'clock', settings: {}}, bars('display_color_3', true, false)]};
  assert.deepEqual(map.gradientOf(running), {indexes: [1, 3], on: 1});
  assert.deepEqual(map.gradientOf(running, ['display_color_1', 'display_color_2']), {indexes: [1], on: 0});
  assert.deepEqual(map.gradientOf({...running, output_backend: 'pillow-bulk'}), {indexes: [], on: 0});
  const {layers} = map.changedDocument(running, {indexes: [1, 3], settings: {gradient: true}});
  assert.deepEqual(layers.map(layer => layer.settings.gradient), [true, true, undefined, true]);
});
