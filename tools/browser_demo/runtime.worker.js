// Runtime worker: "the Pi". Pyodide runs the repository's control plane and FFT
// child (browser_controller.py) off the page's main thread.
//
// In:  {type: 'init', bundleUrl, sampleRate}
//      {type: 'audio-port', port}    capture-worklet chunks (Float32Array)
//      {type: 'backend-port', port}  HTTP requests from the service worker
//      {type: 'reset'}               clear saved demo state
// Out: {type: 'status' | 'ready' | 'frame' | 'blank' | 'stats' | 'error', ...}

const PYODIDE_URL = 'https://cdn.jsdelivr.net/pyodide/v0.25.1/full/';
const RGB_ROOT = '/home/pyodide/rgb';
const STATE_DIR = '/home/pyodide/state';
const FRAME_MS = 1000 / 60;
importScripts(`${PYODIDE_URL}pyodide.js`);

let py = null;
let host = null;
let ready = null; // resolves once host exists; ports wait on it
let source = {pid: null};
let pixels = null;
const stats = {drawn: 0, chunks: 0, renderMs: [], feedMs: 0, httpMs: 0, requests: 0, since: performance.now()};

const say = text => postMessage({type: 'status', text});

async function init(bundleUrl, sampleRate) {
  const started = performance.now();
  say('Loading Python (Pyodide)…');
  py = await loadPyodide({indexURL: PYODIDE_URL});
  say('Loading NumPy…');
  await py.loadPackage(['numpy', 'pytz']);
  // The browser has no system time zone files; the clock layer reads pytz's copy.
  py.runPython('import os, pytz, zoneinfo; zoneinfo.reset_tzpath([os.path.join(os.path.dirname(pytz.__file__), "zoneinfo")])');
  say('Loading the controller and FFT runtime…');
  const bundle = await (await fetch(bundleUrl, {cache: 'no-cache'})).arrayBuffer();
  py.unpackArchive(new Uint8Array(bundle), 'zip', {extractDir: RGB_ROOT});
  // Saved scenes, matrix settings and custom themes survive a reload, like the
  // Pi's state files.
  py.FS.mkdirTree(STATE_DIR);
  py.FS.mount(py.FS.filesystems.IDBFS, {}, STATE_DIR);
  await syncState(true);
  py.runPython(`import sys; sys.path.insert(0, "${RGB_ROOT}/tools/browser_demo")`);
  host = py.pyimport('browser_controller').create(STATE_DIR, sampleRate);
  setInterval(renderOnce, FRAME_MS);
  setInterval(() => host.sample(), host.sample_interval_seconds * 1000);
  postMessage({type: 'ready', loadMs: Math.round(performance.now() - started)});
}

function syncState(populate) {
  return new Promise((resolve, reject) => py.FS.syncfs(populate, error => (error ? reject(error) : resolve())));
}
let syncTimer = null;
const scheduleSync = () => {
  clearTimeout(syncTimer);
  syncTimer = setTimeout(() => syncState(false).catch(error => console.warn('state sync', error)), 300);
};

// HTTP from the phone pages, through the service worker.
const KEEP_HEADERS = new Set(['content-type', 'cache-control', 'content-security-policy']);
function serveBackend(port) {
  port.onmessage = async ({data}) => {
    await ready;
    const t = performance.now();
    const raw = JSON.parse(host.http(data.method, data.target, data.body, data.method !== 'GET'));
    stats.httpMs += performance.now() - t;
    stats.requests += 1;
    const headers = Object.fromEntries(
      Object.entries(raw.headers).filter(([name]) => KEEP_HEADERS.has(name.toLowerCase())),
    );
    const body = [204, 205, 304].includes(raw.status) ? null : raw.body;
    port.postMessage({id: data.id, reply: {status: raw.status, headers, body}});
    if (data.method !== 'GET') scheduleSync();
  };
}

function takeAudio(port) {
  port.onmessage = ({data}) => {
    if (!host) return;
    const t = performance.now();
    host.feed(data);
    stats.feedMs += performance.now() - t;
    stats.chunks += 1;
  };
}

function renderOnce() {
  const t = performance.now();
  const drawn = host.tick();
  stats.renderMs.push(performance.now() - t);
  const next = JSON.parse(host.frame_source());
  if (next?.pid !== source.pid) {
    pixels?.destroy();
    pixels = next ? host.pixels() : null;
    if (!next) postMessage({type: 'blank'});
  }
  source = next || {pid: null};
  if (drawn && pixels) {
    const view = pixels.getBuffer('u8');
    const copy = new Uint8Array(view.data);
    view.release();
    postMessage(
      {type: 'frame', pixels: copy.buffer, width: next.width, height: next.height, brightness: next.led_brightness},
      [copy.buffer],
    );
    stats.drawn += 1;
  }
  const elapsed = performance.now() - stats.since;
  if (elapsed >= 1000) {
    const sorted = stats.renderMs.slice().sort((a, b) => a - b);
    const total = sorted.reduce((a, b) => a + b, 0);
    postMessage({
      type: 'stats',
      running: source.pid !== null,
      fps: (stats.drawn * 1000) / elapsed,
      renderP95Ms: sorted[Math.floor(sorted.length * 0.95)] || 0,
      renderMeanMs: total / Math.max(1, sorted.length),
      busyPercent: ((total + stats.feedMs + stats.httpMs) / elapsed) * 100,
      requests: stats.requests,
    });
    Object.assign(stats, {drawn: 0, chunks: 0, renderMs: [], feedMs: 0, httpMs: 0, requests: 0, since: performance.now()});
  }
}

let markReady;
ready = new Promise(resolve => { markReady = resolve; });

onmessage = async ({data}) => {
  try {
    if (data.type === 'init') {
      await init(data.bundleUrl, data.sampleRate);
      markReady();
    } else if (data.type === 'audio-port') takeAudio(data.port);
    else if (data.type === 'backend-port') serveBackend(data.port);
    else if (data.type === 'reset') {
      await ready;
      for (const name of py.FS.readdir(STATE_DIR)) {
        if (name === '.' || name === '..') continue;
        py.runPython(`import shutil, os; p = os.path.join("${STATE_DIR}", ${JSON.stringify(name)}); shutil.rmtree(p) if os.path.isdir(p) else os.remove(p)`);
      }
      await syncState(false);
      postMessage({type: 'reset-done'});
    }
  } catch (error) {
    postMessage({type: 'error', message: String((error && error.message) || error)});
  }
};
