// The website's Screen: the controller and the FFT program in Pyodide (studio/engine/host.py).
//
// In:  {type: 'start' | 'sound' | 'backend' | 'active' | 'resize', ...}
// Out: {type: 'status' | 'ready' | 'picture' | 'stats' | 'reply' | 'error', ...}

importScripts('python.js');
const STATE_DIR = '/home/pyodide/state';
const SAMPLE_RATE = 44100;
const KEEP_HEADERS = new Set(['content-type', 'cache-control']);

let python, host;
let active = true;
let lastSound = 0, quietSince = 0;
let drawn = 0, spent = 0, reportAt = 0;
let markReady;
const ready = new Promise(resolve => { markReady = resolve; });
const say = text => postMessage({type: 'status', text});

const sync = populate => new Promise((resolve, reject) =>
  python.FS.syncfs(populate, error => (error ? reject(error) : resolve())));
let syncTimer = null;
const syncSoon = () => {
  clearTimeout(syncTimer);
  syncTimer = setTimeout(() => sync(false).catch(error => console.warn('saving', error)), 300);
};

async function start() {
  python = await loadPython([['panel.zip', RGB_ROOT]], say);
  python.FS.mkdirTree(STATE_DIR);
  python.FS.mount(python.FS.filesystems.IDBFS, {}, STATE_DIR);
  await sync(true).catch(() => say('Saved scenes are not kept in this browser.'));
  host = python.pyimport('studio.engine.host').create(STATE_DIR, SAMPLE_RATE);
  setInterval(render, 1000 / 60);
  setInterval(() => host.sample(), host.sample_interval_seconds * 1000);
  markReady();
  postMessage({type: 'ready'});
}

function render() {
  if (!active) return;
  const now = performance.now();
  // Without a source the panel's microphone would still hear a quiet room.
  if (now - lastSound > 250) host.feed_silence(Math.floor(Math.min(now - quietSince, 100) / 1000 * SAMPLE_RATE));
  quietSince = now;
  if (host.tick()) {
    const picture = host.picture();
    if (picture) {
      const [width, height] = [picture.get(0), picture.get(1)];
      const bytes = picture.get(2);
      const view = bytes.getBuffer('u8');
      const rgba = new Uint8ClampedArray(view.data);
      view.release();
      bytes.destroy();
      picture.destroy();
      postMessage({type: 'picture', width, height, rgba}, [rgba.buffer]);
      drawn += 1;
    }
  }
  spent += performance.now() - now;
  if (now - reportAt >= 1000) {
    const status = JSON.parse(host.http('GET', '/api/v1/status')).body;
    const {state, visualization_id: program, last_error: error} = JSON.parse(status);
    const size = host.size.toJs();
    postMessage({type: 'stats', stats: {
      running: state === 'running', program, error, columns: size[0], rows: size[1],
      fps: drawn * 1000 / (now - reportAt), render_ms: drawn ? spent / drawn : null,
    }});
    [drawn, spent, reportAt] = [0, 0, now];
  }
}

// Requests of the phone's pages, from the service worker.
function serve(port) {
  port.onmessage = async ({data}) => {
    await ready;
    const raw = JSON.parse(host.http(data.method, data.target, data.body, data.method !== 'GET'));
    const headers = Object.fromEntries(Object.entries(raw.headers).filter(([name]) => KEEP_HEADERS.has(name.toLowerCase())));
    const body = [204, 205, 304].includes(raw.status) ? null : raw.body;
    port.postMessage({id: data.id, reply: {status: raw.status, headers, body}});
    if (data.method !== 'GET') syncSoon();
  };
}

onmessage = async ({data}) => {
  try {
    if (data.type === 'start') await start();
    else if (data.type === 'backend') serve(data.port);
    else if (data.type === 'active') active = data.value;
    else if (data.type === 'sound') {
      if (host && active) { lastSound = performance.now(); host.feed(data.samples); }
    } else if (data.type === 'resize') {
      await ready;
      let error = null;
      try { host.resize(data.columns, data.rows); } catch (problem) { error = String(problem.message).trim().split('\n').at(-1); }
      postMessage({type: 'reply', id: data.id, error});
    }
  } catch (error) {
    postMessage({type: 'error', message: String(error?.message || error)});
  }
};
