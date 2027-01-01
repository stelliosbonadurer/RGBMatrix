// One Lab pipeline on the website: studio/engine/pipeline.py in Pyodide, in its own worker.
//
// In:  {type: 'start', version}, {type: 'clip', samples}, {type: 'request', request}
// Out: {header, payload}, the engine's messages, and `status` while it loads

importScripts('python.js');
const CHECKOUT = '/home/pyodide/checkout';

let python, host;
let busy = false;
const send = (header, payload) => postMessage({header, payload: payload.buffer}, [payload.buffer]);
const say = text => postMessage({header: {type: 'status', text}, payload: null});

async function start(version) {
  const folder = version === 'here' ? RGB_ROOT : CHECKOUT;
  const bundles = [['panel.zip', RGB_ROOT]];
  if (version !== 'here') bundles.push([`versions/${version}.zip`, CHECKOUT]);
  python = await loadPython(bundles, say);
  self.sendMessage = (header, payload) => {
    const bytes = payload.toJs();
    payload.destroy?.();
    send(JSON.parse(header), bytes);
  };
  host = python.runPython(`
import json, sys
from js import sendMessage
from pyodide.ffi import create_proxy
from studio.engine import pipeline
sys.path.remove("${RGB_ROOT}")
sys.path[:0] = ["${folder}/my_programs/fft_program", "${folder}"]
pipeline.PipelineHost(lambda header, payload: sendMessage(json.dumps(header), create_proxy(payload)))
`);
}

// In slices, so that requests get their turn.
function work() {
  busy = host.work(0.05);
  if (busy) setTimeout(work);
}

let turn = Promise.resolve();
onmessage = ({data}) => {
  turn = turn.then(async () => {
    if (data.type === 'start') await start(data.version);
    else if (data.type === 'clip') host.set_clip(data.samples);
    else if (data.type === 'request') {
      host.handle(JSON.stringify(data.request));
      if (!busy) work();
    }
  }).catch(error => postMessage({header: {type: 'error', message: String(error?.message || error)}, payload: null}));
};
