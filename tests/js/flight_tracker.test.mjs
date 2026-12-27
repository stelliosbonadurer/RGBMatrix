// Flight Tracker's Live panel view (flight-tracker D-015 to D-017). Made-up data only.
import test from 'node:test';
import assert from 'node:assert/strict';

import {
  ATTRIBUTION, MAX_VIEW_PIXELS, MAX_ZOOM, STREET_MAP_KEY, TILE_SIZE, TILE_TEMPLATE, ageText, fileText, liveView,
  radarModel, readStreetMap, rowText, streetModel, tileView, viewSpan, writeStreetMap, zoomFor,
  SEARCH_ATTRIBUTION, SEARCH_ENDPOINT, SEARCH_GAP_MS, SEARCH_LIMIT, SEARCH_NOTICE, createPlaceSearch, fileEditors,
  parsePlaces, searchKey, searchMessage, searchUrl,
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

// D-022: the place search. Made-up places only; no request leaves the test.
const place = (name, lat, lon) => ({display_name: name, lat, lon});

test('the search asks Nominatim for at most five places as jsonv2', () => {
  assert.equal(SEARCH_ENDPOINT, 'https://nominatim.openstreetmap.org/search');
  assert.equal(SEARCH_LIMIT, 5);
  assert.equal(searchUrl('  Test   Town, Nowhere '),
    'https://nominatim.openstreetmap.org/search?q=Test+Town%2C+Nowhere&format=jsonv2&limit=5');
  assert.equal(searchUrl('a&b=c'), 'https://nominatim.openstreetmap.org/search?q=a%26b%3Dc&format=jsonv2&limit=5');
  assert.equal(searchKey('  Test   TOWN '), 'test town');
  assert.equal(SEARCH_NOTICE, 'Your phone sends what you type to openstreetmap.org.');
  assert.equal(SEARCH_ATTRIBUTION, 'Data \u00a9 OpenStreetMap contributors, ODbL');
  assert.equal(typeof fileEditors.home, 'function');
});

test('answers become named places rounded to 5 decimals; unusable entries are skipped', () => {
  assert.deepEqual(parsePlaces([
    place('Test Town', '10.1234567', '-20.7654321'),
    place('Number Town', 1.5, -2.25),
    place('', '1', '2'),
    place('No Lat', '', '2'),
    place('Far North', '91', '2'),
    place('Far East', '1', '-180.5'),
    place('Bad', 'x', '2'),
    {lat: '1', lon: '2'},
    null,
    place('Tiny West', '0', '-0.000001'),
  ]), [
    {name: 'Test Town', latitude: 10.12346, longitude: -20.76543},
    {name: 'Number Town', latitude: 1.5, longitude: -2.25},
    {name: 'Tiny West', latitude: 0, longitude: 0},
  ]);
  assert.ok(Object.is(parsePlaces([place('Tiny West', '0', '-0.000001')])[0].longitude, 0));
  const many = Array.from({length: 8}, (_unused, index) => place(`Town ${index}`, String(index), '1'));
  assert.equal(parsePlaces(many).length, 5);
  assert.deepEqual(parsePlaces([]), []);
  for (const answer of [null, {}, 'text', 3]) assert.equal(parsePlaces(answer), null);
});

function fakeSearch(answers) {
  const calls = [];
  const waits = [];
  let clock = 50000;
  let release = null;
  const search = createPlaceSearch({
    fetchJson: url => {
      calls.push({url, at: clock});
      const answer = answers.shift();
      if (answer === 'hold') return new Promise(done => { release = done; });
      if (answer instanceof Error) return Promise.reject(answer);
      return Promise.resolve(answer);
    },
    now: () => clock,
    wait: ms => { waits.push(ms); clock += ms; return Promise.resolve(); },
  });
  return {search, calls, waits, tick: ms => { clock += ms; }, release: value => release(value)};
}

test('nothing is sent for an empty box, and a repeat is answered from memory', async () => {
  const fake = fakeSearch([[place('Test Town', '10', '20')]]);
  assert.deepEqual(await fake.search.search('   '), {kind: 'empty'});
  assert.equal(fake.calls.length, 0);
  const first = await fake.search.search('Test Town');
  assert.deepEqual(first, {kind: 'places', places: [{name: 'Test Town', latitude: 10, longitude: 20}]});
  const again = await fake.search.search('  test   town ');
  assert.equal(again.cached, true);
  assert.deepEqual(again.places, first.places);
  assert.equal(fake.calls.length, 1);
  assert.equal(fake.calls[0].url, searchUrl('Test Town'));
});

test('one search at a time, at least a second apart', async () => {
  const fake = fakeSearch(['hold', [], []]);
  const pending = fake.search.search('First');
  assert.equal(fake.search.busy, true);
  assert.deepEqual(await fake.search.search('Second'), {kind: 'busy'});
  assert.equal(fake.calls.length, 1);
  fake.tick(300);
  fake.release([]);
  assert.deepEqual(await pending, {kind: 'places', places: []});
  assert.equal(fake.search.busy, false);
  await fake.search.search('Second');
  assert.deepEqual(fake.waits, [SEARCH_GAP_MS - 300]);
  assert.equal(fake.calls[1].at - fake.calls[0].at, SEARCH_GAP_MS);
  fake.tick(5000);
  await fake.search.search('Third');
  assert.deepEqual(fake.waits, [SEARCH_GAP_MS - 300]);
  assert.equal(fake.calls.length, 3);
});

test('a clock that jumps back waits at most one gap', async () => {
  const fake = fakeSearch([[], []]);
  await fake.search.search('First');
  fake.tick(-3600000);
  await fake.search.search('Second');
  assert.deepEqual(fake.waits, [SEARCH_GAP_MS]);
});

test('a failure is reported, not remembered', async () => {
  const fake = fakeSearch([new Error('HTTP 503'), {error: 'odd'}, [place('Test Town', '10', '20')]]);
  assert.deepEqual(await fake.search.search('Test Town'), {kind: 'failed', error: 'HTTP 503'});
  assert.deepEqual(await fake.search.search('Test Town'),
    {kind: 'failed', error: 'the answer was not a list of places'});
  assert.equal((await fake.search.search('Test Town')).places.length, 1);
  assert.equal(fake.calls.length, 3);
});

test('each outcome has a plain line', () => {
  assert.equal(searchMessage({kind: 'empty'}), 'Type a place name first.');
  assert.equal(searchMessage({kind: 'busy'}), 'Still searching\u2026');
  assert.equal(searchMessage({kind: 'failed', error: 'HTTP 503'}),
    'The search failed (HTTP 503). Try again, or type the coordinates.');
  assert.equal(searchMessage({kind: 'places', places: []}), 'No places found. Try another name, or add the country.');
  assert.equal(searchMessage({kind: 'places', places: [{}]}), 'Choose a place to fill in Latitude and Longitude.');
});
