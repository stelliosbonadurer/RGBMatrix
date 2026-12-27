// Flight Tracker's Live panel view (flight-tracker D-015 to D-017). Made-up data only.
import test from 'node:test';
import assert from 'node:assert/strict';

import {
  ATTRIBUTION, MAX_VIEW_PIXELS, MAX_ZOOM, STREET_MAP_KEY, TILE_SIZE, TILE_TEMPLATE, ageText, fileText, liveView,
  radarModel, readStreetMap, rowText, streetModel, tileView, viewSpan, writeStreetMap, zoomFor,
} from '../../matrix_controller/static/js/programs/flight_tracker.js';

const status = {visualization_id: 'flight_tracker', state: 'running', run_id: 'r1'};
const row = (extra = {}) => ({
  hex: 'a1', title: 'TS123', airline: 'Test Air', route: 'AAA\u2192BBB', aircraft: 'B738 N12345',
  altitude: '12000FT', climb: '\u2193640', speed: '250KT', track: '90\u00b0', heading: 90, distance: '1.6NM E',
  turns: true, x: 0.2, y: 0, ...extra,
});
const state = (extra = {}) => ({
  screen: 'card', units: 'aviation', radius_km: 15, rings: ['4.0NM', '8.1NM'], age: 3, last_error: null,
  route_error: null, count: 1, flights: [row()], circle: {lat: 10, lon: 20.1, radius_km: 24.076},
  home_km: {east: -3.285, north: 4.448}, ...extra,
});
const snapshot = (extra = {}) => ({run_id: 'r1', state: state(extra)});

test('hidden unless this program runs, connecting until the snapshot is this run', () => {
  assert.deepEqual(liveView({...status, visualization_id: 'fft'}, snapshot()), {visible: false});
  assert.deepEqual(liveView({...status, state: 'idle'}, snapshot()), {visible: false});
  assert.equal(liveView(status, {...snapshot(), run_id: 'old'}).line, 'Connecting to the run…');
  assert.equal(liveView(status, null).state, null);
});

test('the line follows the panel screen', () => {
  assert.equal(liveView(status, snapshot()).line, '1 flight within 8.1NM. Data from just now.');
  assert.equal(liveView(status, snapshot({count: 3, age: 12})).line, '3 flights within 8.1NM. Data from 12 s ago.');
  assert.equal(liveView(status, snapshot({screen: 'quiet', count: 0, flights: []})).line,
    'No flights within 8.1NM. Data from just now.');
  assert.match(liveView(status, snapshot({screen: 'no_home', circle: null})).line, /^No home location is saved/);
  assert.equal(liveView(status, snapshot({screen: 'connecting', age: null})).line, 'Waiting for the first flight data…');
  const offline = liveView(status, snapshot({screen: 'offline', age: 185, last_error: 'timed out'}));
  assert.equal(offline.line, 'Offline: the last data is from 3 min ago.');
  assert.equal(offline.note, 'Last error: timed out.');
  assert.equal(liveView(status, snapshot({screen: 'offline', age: null})).line, 'Offline: no flight data yet.');
  assert.equal(liveView(status, snapshot({count: 30, route_error: 'HTTP 500'})).note,
    'Showing the nearest 1. Route lookups failed: HTTP 500.');
});

test('ageText', () => {
  assert.deepEqual([2, 12, 125, 7300].map(ageText), ['just now', '12 s ago', '2 min ago', '2 h ago']);
});

test('a row reads like the card', () => {
  assert.deepEqual(rowText(row()), {
    hex: 'a1', title: 'TS123', route: 'AAA \u2192 BBB', details: 'Test Air · B738 N12345',
    numbers: '12000FT \u2193640 · 250KT 90\u00b0 · 1.6NM E', turns: true,
  });
  const bare = rowText(row({route: null, airline: null, aircraft: null, climb: null, speed: null, track: null, turns: false}));
  assert.deepEqual([bare.route, bare.details, bare.numbers, bare.turns], ['', '', '12000FT · 1.6NM E', false]);
});

test('the radar puts north up', () => {
  const model = radarModel(state({flights: [row({x: 0.5, y: 0.25})]}));
  assert.deepEqual(model.rings, [{r: 0.5, label: '4.0NM'}, {r: 1, label: '8.1NM'}]);
  assert.deepEqual(model.dots, [{hex: 'a1', label: 'TS123', x: 0.5, y: -0.25, heading: 90, turns: true}]);
});

test('the street map fits the request circle in at most 9 tiles at every size', () => {
  for (const radius of [9.26, 24.076, 100, 463]) {
    for (const lat of [0, 10, 52.5, 64, -45, -60, 84.9, -84.9]) {
      const circle = {lat, lon: 179.9, radius_km: radius};
      const view = tileView(circle);
      assert.ok(view.span <= MAX_VIEW_PIXELS, `${radius} ${lat}`);
      assert.ok(view.tiles.length <= 9 && view.tiles.length >= 1, `${radius} ${lat}`);
      assert.equal(view.zoom, zoomFor(circle));
      // One zoom deeper would not fit, so the view is the closest that does.
      if (view.zoom < MAX_ZOOM) assert.ok(viewSpan(circle, view.zoom + 1) > MAX_VIEW_PIXELS, `${radius} ${lat}`);
      // The whole circle is inside the view: north, south, east, and west edges.
      for (const [east, north] of [[0, radius], [0, -radius], [radius, 0], [-radius, 0]]) {
        const edge = view.project(east, north);
        assert.ok(edge.x >= -1e-6 && edge.x <= view.span + 1e-6 && edge.y >= -1e-6 && edge.y <= view.span + 1e-6,
          `${radius} ${lat} edge ${east},${north}: ${edge.x},${edge.y} of ${view.span}`);
      }
      for (const tile of view.tiles) {
        assert.match(tile.url, /^https:\/\/tile\.openstreetmap\.org\/\d+\/\d+\/\d+\.png$/);
        const [z, x] = tile.url.split('/').slice(3).map(Number);
        assert.ok(z === view.zoom && x >= 0 && x < 2 ** z, tile.url);  // wrapped at 180°
        assert.ok(tile.left > -TILE_SIZE && tile.left < view.span && tile.top > -TILE_SIZE && tile.top < view.span);
      }
      const centre = view.project(0, 0);
      assert.ok(Math.abs(centre.x - view.span / 2) < 1e-6 && Math.abs(centre.y - view.span / 2) < 1e-6);
    }
  }
  assert.equal(TILE_TEMPLATE, 'https://tile.openstreetmap.org/{z}/{x}/{y}.png');
  assert.equal(ATTRIBUTION, '\u00a9 OpenStreetMap contributors');
});

test('home and flights land where their offsets say', () => {
  const view = tileView(state().circle);
  const model = streetModel(state({flights: [row({x: 1, y: 0}), row({hex: 'b2', x: 0, y: -1})]}), view);
  assert.ok(model.home.x < view.span / 2 && model.home.y < view.span / 2);  // west and north of the centre
  const [east, south] = model.dots;
  assert.ok(Math.abs(east.y - model.home.y) < 1e-9 && east.x > model.home.x);
  assert.ok(Math.abs(south.x - model.home.x) < 1e-9 && Math.abs(south.y - model.home.y - model.ring) < 0.5);
  assert.ok(Math.abs(east.x - model.home.x - model.ring) / model.ring < 0.01);
});

test('the phone remembers only that the street map is on', () => {
  const items = new Map();
  const storage = {getItem: key => items.get(key) ?? null, setItem: (key, value) => items.set(key, value),
    removeItem: key => items.delete(key)};
  assert.equal(readStreetMap(storage), false);
  writeStreetMap(storage, true);
  assert.deepEqual([...items], [[STREET_MAP_KEY, 'on']]);
  assert.equal(readStreetMap(storage), true);
  writeStreetMap(storage, false);
  assert.equal(items.size, 0);
  const broken = {getItem() { throw new Error('denied'); }, setItem() { throw new Error('denied'); }};
  assert.equal(readStreetMap(broken), false);
  writeStreetMap(broken, true);
  assert.equal(readStreetMap(null), false);
});

test('the home file restores to no home', () => {
  assert.deepEqual(fileText, {home: {restore: 'Clear home'}});
});
