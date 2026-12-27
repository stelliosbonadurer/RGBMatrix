// Flight Tracker's Live panel (flight-tracker D-015 to D-017): the flights in range
// as a list, and a map that is a radar plot or, once switched on, a street map on
// OpenStreetMap tiles. The run's snapshot carries every row already formatted in the
// chosen units, each flight's offset as a fraction of the radius, and, for the
// street map, the request circle (the rounded point adsb.lol is already sent) and
// home's offset from its centre. The view functions are pure, for node --test.
//
// The Home location section adds a place search (D-022): the phone asks
// OpenStreetMap's Nominatim, under its usage policy, and a chosen place fills in
// Latitude and Longitude like typing would.

import {createFileEditor} from '../file_editor.js';
import {h as element} from '../ui.js';

export const id = 'flight_tracker';

// D-017: the exact template OSM's tile policy names; web_service.py allows its host
// in this page's img-src (PROGRAM_PAGE_IMAGE_HOSTS), and a test keeps them equal.
export const TILE_TEMPLATE = 'https://tile.openstreetmap.org/{z}/{x}/{y}.png';
export const TILE_SIZE = 256;
// A view at most this many map pixels wide meets at most 3 tiles a side (9 tiles).
export const MAX_VIEW_PIXELS = 2 * TILE_SIZE;
export const MAX_ZOOM = 18;
export const STREET_MAP_KEY = 'rgbmatrix.flightTracker.streetMap';
export const STREET_MAP_NOTICE = 'Your phone asks openstreetmap.org for map pictures of this area.';
export const ATTRIBUTION = '\u00a9 OpenStreetMap contributors';
const KM_PER_DEGREE = 111.195;

// The home file's Restore button clears it (D-013).
export const fileText = {home: {restore: 'Clear home'}};

// D-022: web_service.py allows this host in this page's connect-src
// (PROGRAM_PAGE_CONNECT_HOSTS), and a test keeps them equal.
export const SEARCH_ENDPOINT = 'https://nominatim.openstreetmap.org/search';
export const SEARCH_LIMIT = 5;
// Nominatim's policy: at most one request a second, from the whole application.
export const SEARCH_GAP_MS = 1000;
export const SEARCH_TIMEOUT_MS = 10000;
export const SEARCH_NOTICE = 'Your phone sends what you type to openstreetmap.org.';
export const SEARCH_ATTRIBUTION = 'Data \u00a9 OpenStreetMap contributors, ODbL';
const SEARCH_DECIMALS = 5; // about 1 m

const tidyQuery = text => String(text ?? '').trim().replace(/\s+/g, ' ');

// The cache key: the same words in any case are the same query.
export function searchKey(text) {
  return tidyQuery(text).toLowerCase();
}

export function searchUrl(text) {
  const query = new URLSearchParams({q: tidyQuery(text), format: 'jsonv2', limit: String(SEARCH_LIMIT)});
  return `${SEARCH_ENDPOINT}?${query}`;
}

function coordinate(value, limit) {
  const number = typeof value === 'string' && value.trim() !== '' ? Number(value) : value;
  if (typeof number !== 'number' || !Number.isFinite(number) || Math.abs(number) > limit) return null;
  const scale = 10 ** SEARCH_DECIMALS;
  return Math.round(number * scale) / scale || 0; // never -0
}

// Nominatim's jsonv2 answer as [{name, latitude, longitude}], or null when it isn't
// a list. Entries without a name or usable coordinates are skipped.
export function parsePlaces(answer) {
  if (!Array.isArray(answer)) return null;
  const places = [];
  for (const item of answer) {
    const name = typeof item?.display_name === 'string' ? item.display_name.trim() : '';
    const latitude = coordinate(item?.lat, 90);
    const longitude = coordinate(item?.lon, 180);
    if (!name || latitude === null || longitude === null) continue;
    places.push({name, latitude, longitude});
    if (places.length === SEARCH_LIMIT) break;
  }
  return places;
}

// The usage policy as code (D-022): a request only when asked, one at a time, at
// least SEARCH_GAP_MS apart, and each query's places kept for the page's life so a
// repeat sends nothing. `fetchJson(url)` resolves to the parsed answer or throws.
// The gap holds within one page; a reload or a second phone starts its own.
// `now` is a monotonic clock, so a wall-clock step can't stall a search.
export function createPlaceSearch({fetchJson, now = () => performance.now(), wait = ms => new Promise(done => setTimeout(done, ms))}) {
  const answers = new Map();
  let busy = false;
  let last = -Infinity;
  return {
    get busy() {
      return busy;
    },
    async search(text) {
      const key = searchKey(text);
      if (!key) return {kind: 'empty'};
      if (answers.has(key)) return {kind: 'places', places: answers.get(key), cached: true};
      if (busy) return {kind: 'busy'};
      busy = true;
      try {
        const gap = Math.min(SEARCH_GAP_MS, last + SEARCH_GAP_MS - now());
        if (gap > 0) await wait(gap);
        last = now();
        let answer;
        try {
          answer = await fetchJson(searchUrl(text));
        } catch (error) {
          return {kind: 'failed', error: error?.message || 'no answer'};
        }
        const places = parsePlaces(answer);
        if (places === null) return {kind: 'failed', error: 'the answer was not a list of places'};
        answers.set(key, places);
        return {kind: 'places', places};
      } finally {
        busy = false;
      }
    },
  };
}

export function searchMessage(result) {
  if (result.kind === 'empty') return 'Type a place name first.';
  if (result.kind === 'busy') return 'Still searching\u2026';
  if (result.kind === 'failed') return `The search failed (${result.error}). Try again, or type the coordinates.`;
  return result.places.length
    ? 'Choose a place to fill in Latitude and Longitude.'
    : 'No places found. Try another name, or add the country.';
}

// The phone's request: the controller's origin as the Referer, which identifies
// the application as the policy asks (the page itself sends none), and no cookies.
async function fetchPlaces(url) {
  const options = {referrerPolicy: 'strict-origin-when-cross-origin', credentials: 'omit', headers: {Accept: 'application/json'}};
  if (typeof AbortSignal !== 'undefined' && AbortSignal.timeout) options.signal = AbortSignal.timeout(SEARCH_TIMEOUT_MS);
  let response;
  try {
    response = await fetch(url, options);
  } catch (error) {
    throw new Error(error?.name === 'TimeoutError' ? 'no answer in time' : 'openstreetmap.org could not be reached');
  }
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  try {
    return await response.json();
  } catch (_error) {
    throw new Error('the answer was not JSON');
  }
}

// The generic home editor with the place search above its fields (D-022). A chosen
// place is written into the draft like typing; Launch or Send update saves it.
export function createHomeEditor(snapshot, options, {search = createPlaceSearch({fetchJson: fetchPlaces})} = {}) {
  const editor = createFileEditor(snapshot, options);
  let locked = false;
  const input = element('input', {
    type: 'text', id: 'ft-place-search', autocomplete: 'off', spellcheck: 'false', autocapitalize: 'off',
    enterkeyhint: 'search', placeholder: 'City, town, or address',
  });
  const button = element('button', {type: 'button', className: 'button small secondary'}, 'Search');
  // Always present, so a screen reader announces each new line.
  const message = element('p', {className: 'meta', 'aria-live': 'polite'});
  const places = element('ul', {className: 'ft-places', hidden: true});
  const credit = element('a', {
    className: 'meta ft-places-credit', href: 'https://www.openstreetmap.org/copyright',
    target: '_blank', rel: 'noopener', hidden: true,
  }, SEARCH_ATTRIBUTION);

  function show(text) {
    message.textContent = text;
  }

  function choose(place) {
    editor.write({latitude: place.latitude, longitude: place.longitude});
    options.onInput?.();
    show(`Filled in ${place.name}. Launch or Send update saves it on the Pi.`);
  }

  function list(found) {
    places.replaceChildren(...found.map(place => element('li', {},
      element('button', {type: 'button', className: 'ft-place', disabled: locked, onClick: () => choose(place)},
        place.name))));
    places.hidden = found.length === 0;
    credit.hidden = found.length === 0;
  }

  async function run() {
    if (locked || search.busy) return;
    button.disabled = true;
    show('Searching\u2026');
    const result = await search.search(input.value);
    button.disabled = locked;
    list(result.kind === 'places' ? result.places : []);
    show(searchMessage(result));
  }

  button.addEventListener('click', run);
  input.addEventListener('keydown', event => {
    if (event.key !== 'Enter') return;
    event.preventDefault();
    run();
  });
  const block = element('div', {className: 'field ft-search'},
    element('label', {className: 'field-label', for: 'ft-place-search'}, 'Find by name'),
    element('div', {className: 'ft-search-row'}, input, button),
    element('p', {className: 'field-help'}, SEARCH_NOTICE),
    message,
    places,
    credit);
  editor.element.querySelector('.file-body').prepend(block);

  return {
    ...editor,
    setDisabled(state) {
      editor.setDisabled(state);
      locked = Boolean(state.editing || state.busy);
      input.disabled = locked;
      button.disabled = locked || search.busy;
      for (const choice of places.querySelectorAll('button')) choice.disabled = locked;
    },
  };
}

export const fileEditors = {home: createHomeEditor};

function runningHere(status) {
  return status?.visualization_id === id && status?.state === 'running';
}

function stateFor(status, snapshot) {
  if (!runningHere(status) || !snapshot || String(snapshot.run_id) !== String(status.run_id)) return null;
  const state = snapshot.state;
  return state && Array.isArray(state.flights) ? state : null;
}

export function ageText(seconds) {
  const s = Math.max(0, Math.round(seconds));
  if (s < 5) return 'just now';
  if (s < 60) return `${s} s ago`;
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  return `${Math.floor(s / 3600)} h ago`;
}

const flightsWord = count => (count === 1 ? '1 flight' : `${count} flights`);

// What the panel says above the map: the screen, the data's age, the last error.
export function liveView(status, snapshot) {
  if (!runningHere(status)) return {visible: false};
  const state = stateFor(status, snapshot);
  if (!state) return {visible: true, line: 'Connecting to the run…', note: '', rows: [], state: null};
  const within = state.rings?.[1] || '';
  const notes = [];
  let line;
  if (state.screen === 'no_home') {
    line = 'No home location is saved, so nothing is fetched. Fill in Home location, then Send update.';
  } else if (state.screen === 'connecting') {
    line = 'Waiting for the first flight data…';
  } else if (state.screen === 'offline') {
    line = state.age === null ? 'Offline: no flight data yet.' : `Offline: the last data is from ${ageText(state.age)}.`;
    if (state.last_error) notes.push(`Last error: ${state.last_error}.`);
  } else {
    const count = state.screen === 'quiet' ? 'No flights' : flightsWord(state.count);
    line = `${count} within ${within}. Data from ${ageText(state.age)}.`;
    if (state.last_error) notes.push(`Last error: ${state.last_error}.`);
  }
  if (state.count > state.flights.length) notes.push(`Showing the nearest ${state.flights.length}.`);
  if (state.route_error) notes.push(`Route lookups failed: ${state.route_error}.`);
  return {visible: true, line, note: notes.join(' '), rows: state.flights.map(rowText), state};
}

// One flight for the list: who, from where to where, and the numbers.
export function rowText(flight) {
  const join = parts => parts.filter(Boolean).join(' · ');
  return {
    hex: flight.hex,
    title: flight.title,
    route: flight.route ? flight.route.replace('\u2192', ' \u2192 ') : '',
    details: join([flight.airline, flight.aircraft]),
    numbers: join([
      [flight.altitude, flight.climb].filter(Boolean).join(' '),
      [flight.speed, flight.track].filter(Boolean).join(' '),
      flight.distance,
    ]),
    turns: Boolean(flight.turns),
  };
}

// The radar plot in units of the radius, north up (SVG y grows down).
export function radarModel(state) {
  return {
    rings: [{r: 0.5, label: state.rings[0]}, {r: 1, label: state.rings[1]}],
    dots: state.flights.map(flight => ({
      hex: flight.hex,
      label: flight.title,
      x: flight.x,
      y: -flight.y,
      heading: flight.heading,
      turns: Boolean(flight.turns),
    })),
  };
}

// Web Mercator world pixels at zoom `z`.
export function worldX(lon, z) {
  return ((lon + 180) / 360) * TILE_SIZE * 2 ** z;
}

export function worldY(lat, z) {
  const phi = (lat * Math.PI) / 180;
  return ((1 - Math.log(Math.tan(phi) + 1 / Math.cos(phi)) / Math.PI) / 2) * TILE_SIZE * 2 ** z;
}

// Web Mercator's limit; the circle's edges are clamped to it near the poles.
const MAX_LATITUDE = 85.0511;
const clampLatitude = lat => Math.max(-MAX_LATITUDE, Math.min(MAX_LATITUDE, lat));

// The square view's side in map pixels at zoom `z`: twice the largest of the circle's
// east, north, and south extents (the poleward half is the taller one in Mercator).
export function viewSpan(circle, z) {
  const cos = Math.cos((circle.lat * Math.PI) / 180);
  const degrees = circle.radius_km / KM_PER_DEGREE;
  const centre = worldY(clampLatitude(circle.lat), z);
  const north = centre - worldY(clampLatitude(circle.lat + degrees), z);
  const south = worldY(clampLatitude(circle.lat - degrees), z) - centre;
  const east = worldX(circle.lon + circle.radius_km / (KM_PER_DEGREE * cos), z) - worldX(circle.lon, z);
  return 2 * Math.max(east, north, south);
}

// The deepest zoom at which that width fits MAX_VIEW_PIXELS.
export function zoomFor(circle) {
  for (let z = MAX_ZOOM; z > 0; z -= 1) {
    if (viewSpan(circle, z) <= MAX_VIEW_PIXELS) return z;
  }
  return 0;
}

export function tileUrl(z, x, y) {
  return TILE_TEMPLATE.replace('{z}', z).replace('{x}', x).replace('{y}', y);
}

// The fixed street-map view (D-017): the request circle, its tiles placed in view
// pixels, and a projection from km east and north of the circle's centre.
export function tileView(circle) {
  const z = zoomFor(circle);
  const n = 2 ** z;
  const cx = worldX(circle.lon, z);
  const cy = worldY(clampLatitude(circle.lat), z);
  const cos = Math.cos((circle.lat * Math.PI) / 180);
  const span = viewSpan(circle, z);
  const left = cx - span / 2;
  const top = cy - span / 2;
  const tiles = [];
  for (let ty = Math.floor(top / TILE_SIZE); ty <= Math.floor((top + span) / TILE_SIZE); ty += 1) {
    if (ty < 0 || ty >= n) continue;
    for (let tx = Math.floor(left / TILE_SIZE); tx <= Math.floor((left + span) / TILE_SIZE); tx += 1) {
      const wrapped = ((tx % n) + n) % n;
      tiles.push({url: tileUrl(z, wrapped, ty), left: tx * TILE_SIZE - left, top: ty * TILE_SIZE - top});
    }
  }
  const project = (east, north) => ({
    x: worldX(circle.lon + east / (KM_PER_DEGREE * cos), z) - left,
    y: worldY(clampLatitude(circle.lat + north / KM_PER_DEGREE), z) - top,
  });
  return {zoom: z, span, tiles, project};
}

// Home, its radius ring, and each flight in the street view's pixels.
export function streetModel(state, view) {
  const home = view.project(state.home_km.east, state.home_km.north);
  const edge = view.project(state.home_km.east, state.home_km.north + state.radius_km);
  return {
    home,
    ring: Math.abs(home.y - edge.y),
    dots: state.flights.map(flight => {
      const at = view.project(
        state.home_km.east + flight.x * state.radius_km,
        state.home_km.north + flight.y * state.radius_km,
      );
      return {hex: flight.hex, label: flight.title, x: at.x, y: at.y, heading: flight.heading, turns: Boolean(flight.turns)};
    }),
  };
}

export function readStreetMap(storage) {
  try {
    return storage?.getItem(STREET_MAP_KEY) === 'on';
  } catch (_error) {
    return false;
  }
}

export function writeStreetMap(storage, on) {
  try {
    if (on) storage?.setItem(STREET_MAP_KEY, 'on');
    else storage?.removeItem(STREET_MAP_KEY);
  } catch (_error) {
    // Private browsing: the choice lasts for this page only.
  }
}

const SVG_NS = 'http://www.w3.org/2000/svg';

function svg(tag, attributes = {}, ...children) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [key, value] of Object.entries(attributes)) {
    if (value !== null && value !== undefined) node.setAttribute(key, String(value));
  }
  for (const child of children) {
    if (child === null || child === undefined) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

// A flight's dot, heading line, and label; `unit` scales them to the plot.
function flightMark(dot, unit, selected, onSelect) {
  const group = svg('g', {
    class: ['ft-dot', dot.turns ? 'ft-turns' : '', dot.hex === selected ? 'ft-selected' : ''].join(' ').trim(),
    role: 'button',
    tabindex: 0,
    'aria-label': dot.label,
  });
  if (dot.heading !== null && dot.heading !== undefined) {
    const angle = (dot.heading * Math.PI) / 180;
    group.append(svg('line', {
      x1: dot.x, y1: dot.y, x2: dot.x + 3 * unit * Math.sin(angle), y2: dot.y - 3 * unit * Math.cos(angle),
      class: 'ft-heading', 'stroke-width': unit * 0.4,
    }));
  }
  group.append(
    svg('circle', {cx: dot.x, cy: dot.y, r: unit}),
    svg('text', {x: dot.x + 1.5 * unit, y: dot.y - 1.2 * unit, 'font-size': 2 * unit}, dot.label),
  );
  group.addEventListener('click', () => onSelect(dot.hex));
  group.addEventListener('keydown', event => {
    if (event.key === 'Enter' || event.key === ' ') onSelect(dot.hex);
  });
  return group;
}

function radarSvg(state, selected, onSelect) {
  const model = radarModel(state);
  const unit = 0.025;
  const plot = svg('svg', {viewBox: '-1.15 -1.15 2.3 2.3', class: 'ft-plot', role: 'img', 'aria-label': 'Radar plot of the flights around home'});
  plot.append(
    svg('line', {x1: -1, y1: 0, x2: 1, y2: 0, class: 'ft-axis', 'stroke-width': 0.006}),
    svg('line', {x1: 0, y1: -1, x2: 0, y2: 1, class: 'ft-axis', 'stroke-width': 0.006}),
    ...model.rings.flatMap(ring => [
      svg('circle', {cx: 0, cy: 0, r: ring.r, class: 'ft-ring', 'stroke-width': 0.008}),
      // Inside the ring, below the east axis, so the top stays clear for N.
      svg('text', {x: ring.r - 0.02, y: 0.075, class: 'ft-ring-label', 'font-size': 0.06, 'text-anchor': 'end'}, ring.label),
    ]),
    svg('text', {x: 0, y: -1.06, class: 'ft-north', 'font-size': 0.07, 'text-anchor': 'middle'}, 'N'),
    svg('circle', {cx: 0, cy: 0, r: 0.022, class: 'ft-home'}),
    ...model.dots.map(dot => flightMark(dot, unit, selected, onSelect)),
  );
  return plot;
}

// Made only when the view moves: an image starts loading as soon as it has a src,
// even if it is never shown, so a redraw must not make new ones (OSM tile policy).
function tileImages(view, h) {
  const tiles = h('div', {className: 'ft-tiles'});
  for (const tile of view.tiles) {
    const image = h('img', {
      src: tile.url,
      alt: '',
      referrerpolicy: 'strict-origin-when-cross-origin',
      decoding: 'async',
      draggable: 'false',
    });
    // CSSOM, not a style attribute: the page's CSP allows no inline styles.
    image.style.left = `${(tile.left / view.span) * 100}%`;
    image.style.top = `${(tile.top / view.span) * 100}%`;
    image.style.width = `${(TILE_SIZE / view.span) * 100}%`;
    image.style.height = image.style.width;
    tiles.append(image);
  }
  return tiles;
}

function streetOverlay(state, view, selected, onSelect) {
  const model = streetModel(state, view);
  const unit = view.span / 80;
  const overlay = svg('svg', {viewBox: `0 0 ${view.span} ${view.span}`, class: 'ft-plot ft-overlay', role: 'img', 'aria-label': 'Street map of the flights around home'},
    svg('circle', {cx: model.home.x, cy: model.home.y, r: model.ring, class: 'ft-ring', 'stroke-width': unit * 0.3}),
    svg('circle', {cx: model.home.x, cy: model.home.y, r: unit * 0.9, class: 'ft-home'}),
    ...model.dots.map(dot => flightMark(dot, unit, selected, onSelect)),
  );
  return overlay;
}

export function createLivePanel({api, h}) {
  let status = null;
  let snapshot = null;
  let fetching = false;
  let selected = null;
  let drawnList = '';
  let drawnTiles = '';
  let storage = null;
  try {
    storage = window.localStorage;
  } catch (_error) {
    storage = null;
  }
  let street = readStreetMap(storage);

  const line = h('p', {className: 'meta', 'aria-live': 'polite'});
  const note = h('p', {className: 'meta'});
  const radarButton = h('button', {type: 'button', className: 'button small secondary'}, 'Radar');
  const streetButton = h('button', {type: 'button', className: 'button small secondary'}, 'Street map');
  const notice = h('p', {className: 'meta ft-notice'}, STREET_MAP_NOTICE);
  const map = h('div', {className: 'ft-map'});
  const tileLayer = h('div', {className: 'ft-layer'});
  const plotLayer = h('div', {className: 'ft-layer'});
  const attribution = h('a', {
    className: 'ft-attribution',
    href: 'https://www.openstreetmap.org/copyright',
    target: '_blank',
    rel: 'noopener',
  }, ATTRIBUTION);
  map.append(tileLayer, plotLayer, attribution);
  const list = h('ul', {className: 'ft-flights'});
  const element = h('section', {className: 'panel live-controls', 'aria-labelledby': 'ft-live-title', hidden: true},
    h('h2', {className: 'section-title', id: 'ft-live-title'}, 'Flights'),
    line,
    note,
    h('div', {className: 'live-buttons ft-modes'}, radarButton, streetButton),
    notice,
    map,
    list,
  );

  function select(hex) {
    selected = selected === hex ? null : hex;
    drawnList = '';
    draw();
  }

  function drawList(rows) {
    const key = JSON.stringify([rows, selected]);
    if (key === drawnList) return;
    drawnList = key;
    list.replaceChildren(...rows.map(row => h('li', {
      className: ['ft-flight', row.hex === selected ? 'ft-selected' : ''].join(' ').trim(),
      onClick: () => select(row.hex),
    },
    h('div', {className: 'ft-title'},
      h('strong', {}, row.title),
      row.route ? h('span', {className: 'ft-route'}, row.route) : null,
      row.turns ? h('span', {className: 'nw-tag ft-tag'}, 'on the panel') : null),
    row.details ? h('div', {className: 'ft-details'}, row.details) : null,
    h('div', {className: 'ft-numbers'}, row.numbers))));
  }

  function drawMap(state) {
    const streetOn = street && state.circle !== null;
    radarButton.setAttribute('aria-pressed', String(!street));
    streetButton.setAttribute('aria-pressed', String(street));
    notice.hidden = !street;
    attribution.hidden = !streetOn;
    map.hidden = state.screen === 'no_home';
    if (!streetOn) {
      if (drawnTiles) tileLayer.replaceChildren();
      drawnTiles = '';
      plotLayer.replaceChildren(radarSvg(state, selected, select));
      return;
    }
    const view = tileView(state.circle);
    // Rebuilt only when the view moves, so a poll doesn't ask for the tiles again.
    const key = JSON.stringify(view.tiles);
    if (key !== drawnTiles) {
      drawnTiles = key;
      tileLayer.replaceChildren(tileImages(view, h));
    }
    plotLayer.replaceChildren(streetOverlay(state, view, selected, select));
  }

  function draw() {
    const view = liveView(status, snapshot);
    element.hidden = !view.visible;
    if (!view.visible) return;
    line.textContent = view.line;
    note.textContent = view.note;
    note.hidden = !view.note;
    const state = view.state;
    if (!state) {
      map.hidden = true;
      notice.hidden = true;
      drawList([]);
      return;
    }
    if (selected && !view.rows.some(row => row.hex === selected)) selected = null;
    drawMap(state);
    drawList(view.rows);
  }

  function setStreet(on) {
    street = on;
    writeStreetMap(storage, on);
    draw();
  }

  async function fetchSnapshot() {
    if (fetching) return;
    fetching = true;
    try {
      snapshot = await api.runtime();
    } catch (_error) {
      // Not connected yet, or the run ended; the next poll asks again.
    } finally {
      fetching = false;
      draw();
    }
  }

  radarButton.addEventListener('click', () => setStreet(false));
  streetButton.addEventListener('click', () => setStreet(true));

  return {
    element,
    noticeStatus(next) {
      status = next;
      if (!runningHere(status)) snapshot = null;
      else fetchSnapshot();
      draw();
    },
  };
}
