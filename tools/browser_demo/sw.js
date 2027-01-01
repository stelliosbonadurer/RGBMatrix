// Service worker: makes the phone iframe believe it is talking to the Pi.
//
// - <scope>phone/...           the controller's pages, from dist/phone/static/,
//                              with the build's __PHONE__/ token set to this path;
// - /api/v1/...                answered by the real request handler, which runs in
//                              the demo page's runtime worker (over a MessagePort).

const SCOPE = new URL(self.registration.scope).pathname;
const PHONE = `${SCOPE}phone/`;
const FILES = `${SCOPE}dist/phone/static/`;
const TOKEN = /__PHONE__\//g;
const PAGES = {
  '': 'home.html',
  'fft-library': 'fft_library.html',
  library: 'library.html',
  'color-driver': 'color_driver.html',
  telemetry: 'telemetry.html',
  setup: 'setup_demo.html',
};
const TYPES = {
  html: 'text/html; charset=utf-8',
  js: 'text/javascript; charset=utf-8',
  css: 'text/css; charset=utf-8',
  json: 'application/json; charset=utf-8',
};

self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', event => event.waitUntil(self.clients.claim()));

self.addEventListener('fetch', event => {
  const url = new URL(event.request.url);
  if (url.origin !== self.location.origin) return;
  if (url.pathname === '/api/v1' || url.pathname.startsWith('/api/v1/')) {
    event.respondWith(controllerRequest(event.request, url));
  } else if (url.pathname.startsWith(PHONE)) {
    event.respondWith(phoneFile(url.pathname.slice(PHONE.length)));
  }
});

async function phoneFile(rest) {
  let file;
  if (rest in PAGES) file = PAGES[rest];
  else if (/^programs\/[^/]+$/.test(rest)) file = 'program.html';
  else if (rest.startsWith('static/')) file = rest.slice('static/'.length);
  else return new Response('not found', {status: 404});
  const response = await fetch(FILES + file, {cache: 'no-cache'});
  if (!response.ok) return response;
  const extension = file.split('.').pop();
  const type = TYPES[extension] || response.headers.get('Content-Type') || 'application/octet-stream';
  if (extension === 'html' || extension === 'js') {
    const text = (await response.text()).replace(TOKEN, PHONE);
    return new Response(text, {headers: {'Content-Type': type, 'Cache-Control': 'no-store'}});
  }
  return new Response(response.body, {headers: {'Content-Type': type}});
}

// -- the controller, in the demo page's worker --------------------------------
let backend = null; // MessagePort to the runtime worker
let backendWaiters = [];
let nextId = 1;
const pending = new Map();

self.addEventListener('message', event => {
  if (event.data?.type !== 'backend' || !event.ports[0]) return;
  backend = event.ports[0];
  backend.onmessage = message => {
    const waiter = pending.get(message.data.id);
    pending.delete(message.data.id);
    waiter?.(message.data.reply);
  };
  backendWaiters.splice(0).forEach(resolve => resolve(backend));
});

async function backendPort() {
  if (backend) return backend;
  const pages = await self.clients.matchAll({type: 'window', includeUncontrolled: true});
  // The demo page itself: inside this scope, but not one of the phone's pages.
  const demo = pages.filter(client => {
    const path = new URL(client.url).pathname;
    return path.startsWith(SCOPE) && !path.startsWith(PHONE);
  });
  if (!demo.length) return null;
  const port = new Promise(resolve => backendWaiters.push(resolve));
  demo.forEach(client => client.postMessage({type: 'need-backend'}));
  return Promise.race([port, new Promise(resolve => setTimeout(() => resolve(null), 20000))]);
}

async function controllerRequest(request, url) {
  const port = await backendPort();
  if (!port) {
    return Response.json(
      {error: 'The demo page that runs the Pi is not open. Open the demo, not the phone page alone.'},
      {status: 503},
    );
  }
  const body = ['GET', 'HEAD'].includes(request.method) ? null : new Uint8Array(await request.arrayBuffer());
  const id = nextId++;
  const reply = await new Promise(resolve => {
    pending.set(id, resolve);
    port.postMessage({id, method: request.method, target: url.pathname + url.search, body}, body ? [body.buffer] : []);
  });
  return new Response(reply.body, {status: reply.status, headers: reply.headers});
}
