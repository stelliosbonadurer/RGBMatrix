// The website's back end: the same Python in web workers. Nothing leaves the browser.

export function connect(say) {
  let picture = () => {};
  let stats = () => {};
  let worker = null;
  let ready = null;
  let nextId = 1;
  const replies = new Map();
  let clip = null;

  function serviceWorker(run) {
    const connectTo = target => {
      const channel = new MessageChannel();
      run.postMessage({type: 'backend', port: channel.port1}, [channel.port1]);
      target.postMessage({type: 'backend'}, [channel.port2]);
    };
    if (!navigator.serviceWorker) throw new Error('This browser blocks the service worker that the controls need.');
    navigator.serviceWorker.addEventListener('message', event => {
      if (event.data?.type === 'need-backend') connectTo(event.source);
    });
    return navigator.serviceWorker.register('sw.js', {scope: './'})
      .then(() => navigator.serviceWorker.ready)
      .then(async registration => {
        // The first visit: this page's own requests go through it only once it has claimed it.
        if (!navigator.serviceWorker.controller) {
          await new Promise(resolve => navigator.serviceWorker.addEventListener('controllerchange', resolve, {once: true}));
        }
        connectTo(registration.active);
      });
  }

  function start() { // Python is large, so only once the Screen is opened
    worker = new Worker('screen.worker.js');
    const loaded = new Promise((resolve, reject) => {
      worker.onerror = event => {
        const message = event.message || 'Python did not load.';
        say(message, true);
        reject(new Error(message));
      };
      worker.onmessage = ({data}) => {
        if (data.type === 'picture') picture(data.width, data.height, data.rgba);
        else if (data.type === 'stats') stats(data.stats);
        else if (data.type === 'status') say(data.text);
        else if (data.type === 'ready') { say(''); resolve(); }
        else if (data.type === 'error') { say(data.message, true); reject(new Error(data.message)); }
        else if (data.type === 'reply') {
          const {resolve: done, reject: refuse} = replies.get(data.id);
          replies.delete(data.id);
          if (data.error) refuse(new Error(data.error));
          else done();
        }
      };
    });
    worker.postMessage({type: 'start'});
    ready = Promise.all([loaded, serviceWorker(worker)]);
    return ready;
  }

  return {
    kind: 'web',
    phoneUrl: 'phone/programs/fft',
    screen: {
      get ready() { return ready || start(); },
      onPicture(callback) { picture = callback; },
      onStats(callback) { stats = callback; },
      sound: samples => worker?.postMessage({type: 'sound', samples}, [samples.buffer]),
      resize(columns, rows) {
        return new Promise((resolve, reject) => {
          const id = nextId++;
          replies.set(id, {resolve, reject});
          worker.postMessage({type: 'resize', id, columns, rows});
        });
      },
      setActive(value) { worker?.postMessage({type: 'active', value}); },
    },
    lab: {
      canReload: false,
      versions: async () => (await (await fetch('versions.json')).json()).versions,
      async setClip(samples) { clip = samples; },
      open(version, onMessage) {
        const run = new Worker('lab.worker.js');
        let sent = null;
        run.onmessage = ({data}) => onMessage(data.header, data.payload);
        run.onerror = event => onMessage({type: 'error', message: event.message || 'Python did not load.'}, null);
        run.postMessage({type: 'start', version});
        return {
          send(request) {
            if (request.type === 'run' && clip && sent !== clip) {
              sent = clip;
              run.postMessage({type: 'clip', samples: clip});
            }
            run.postMessage({type: 'request', request});
          },
          close() { run.onmessage = null; run.terminate(); },
        };
      },
    },
  };
}
