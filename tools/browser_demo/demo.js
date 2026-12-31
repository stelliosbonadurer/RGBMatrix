// Demo page: starts "the Pi" (runtime worker), connects the service worker that
// serves the phone pages to it, routes audio into it, and draws its panel.

import {startSynth} from './synth.js';

const $ = id => document.getElementById(id);
const panel = $('panel').getContext('2d');
const SOURCES = ['src-synth', 'src-mic', 'src-off'];

const say = (text, error = false) => {
  $('status').textContent = text;
  $('status').classList.toggle('error', error);
};

// Audio exists from the start so the Pi knows its sample rate; it resumes on the
// first source click (browsers start it suspended).
const ctx = new AudioContext();
const worker = new Worker('runtime.worker.js');
worker.postMessage({type: 'init', bundleUrl: new URL('dist/rgb_runtime.zip', location.href).href, sampleRate: ctx.sampleRate});

worker.onmessage = ({data}) => {
  if (data.type === 'status') {
    say(data.text);
    $('phone-loading').textContent = data.text;
  } else if (data.type === 'ready') {
    say(`The Pi is up (${(data.loadMs / 1000).toFixed(1)} s). Open Evolvi Music on the phone, then pick an audio source.`);
    showPhone();
    for (const id of [...SOURCES, 'src-file']) $(id).disabled = false;
  } else if (data.type === 'frame') drawFrame(new Uint8Array(data.pixels), data.width, data.height, data.brightness);
  else if (data.type === 'blank') clearPanel();
  else if (data.type === 'stats') {
    $('stats').textContent = data.running
      ? `${data.fps.toFixed(0)} fps · frame ${data.renderMeanMs.toFixed(2)} ms (p95 ${data.renderP95Ms.toFixed(2)}) · Pi busy ${data.busyPercent.toFixed(0)}%`
      : 'panel idle: start Evolvi Music on the phone';
  } else if (data.type === 'reset-done') location.reload();
  else if (data.type === 'error') say(data.message, true);
};

// -- service worker <-> runtime worker ------------------------------------------
function connectBackend(target) {
  const channel = new MessageChannel();
  worker.postMessage({type: 'backend-port', port: channel.port1}, [channel.port1]);
  target.postMessage({type: 'backend'}, [channel.port2]);
}

navigator.serviceWorker.addEventListener('message', event => {
  if (event.data?.type === 'need-backend') connectBackend(event.source);
});

const serviceWorkerReady = navigator.serviceWorker
  .register('sw.js', {scope: './'})
  .then(() => navigator.serviceWorker.ready)
  .then(registration => {
    connectBackend(registration.active);
    return registration;
  });

async function showPhone() {
  await serviceWorkerReady;
  const frame = $('phone');
  frame.src = 'phone/';
  frame.hidden = false;
  $('phone-loading').hidden = true;
}

// -- panel --------------------------------------------------------------------
function clearPanel() {
  panel.fillStyle = '#050605';
  panel.fillRect(0, 0, 512, 512);
  const cell = 512 / 64;
  panel.fillStyle = '#101211';
  for (let y = 0; y < 64; y += 1) for (let x = 0; x < 64; x += 1) panel.fillRect(x * cell + 1, y * cell + 1, cell - 2, cell - 2);
}
clearPanel();

function drawFrame(pixels, width, height, brightness) {
  const cell = 512 / Math.max(width, height);
  const scale = brightness / 100; // the panel's LED brightness, applied in the driver on the Pi
  panel.fillStyle = '#050605';
  panel.fillRect(0, 0, 512, 512);
  for (let y = 0; y < height; y += 1) {
    for (let x = 0; x < width; x += 1) {
      const i = (y * width + x) * 3;
      const r = pixels[i], g = pixels[i + 1], b = pixels[i + 2];
      panel.fillStyle = r | g | b
        ? `rgb(${Math.round(r * scale)},${Math.round(g * scale)},${Math.round(b * scale)})`
        : '#101211';
      panel.fillRect(x * cell + 1, y * cell + 1, cell - 2, cell - 2);
    }
  }
}

// -- audio into the "USB microphone" ---------------------------------------------
let capture = null;
let stopSource = null;
const speakers = ctx.createGain();
speakers.connect(ctx.destination);

async function captureNode() {
  if (capture) return capture;
  await ctx.audioWorklet.addModule('capture.worklet.js');
  capture = new AudioWorkletNode(ctx, 'rgb-capture', {processorOptions: {blockSize: 256}});
  capture.connect(ctx.destination); // silent output; keeps the node pulled
  const channel = new MessageChannel();
  capture.port.postMessage({type: 'target', port: channel.port1}, [channel.port1]);
  worker.postMessage({type: 'audio-port', port: channel.port2}, [channel.port2]);
  return capture;
}

async function useSource(id, connect) {
  try {
    await ctx.resume();
    const node = await captureNode();
    stopSource?.();
    stopSource = connect ? await connect(node) : null;
    for (const other of SOURCES) $(other).classList.toggle('active', other === id);
  } catch (error) {
    say(error.message, true);
  }
}

$('src-synth').onclick = () => useSource('src-synth', node => {
  const bus = ctx.createGain();
  bus.connect(speakers);
  bus.connect(node);
  const stop = startSynth(ctx, bus);
  return () => { stop(); bus.disconnect(); };
});

$('src-mic').onclick = () => useSource('src-mic', async node => {
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: {echoCancellation: false, noiseSuppression: false, autoGainControl: false},
  });
  const mic = ctx.createMediaStreamSource(stream);
  mic.connect(node);
  return () => { mic.disconnect(); stream.getTracks().forEach(track => track.stop()); };
});

$('src-file').onchange = async event => {
  const file = event.target.files[0];
  if (!file) return;
  const buffer = await ctx.decodeAudioData(await file.arrayBuffer());
  useSource('src-file', node => {
    const player = ctx.createBufferSource();
    player.buffer = buffer;
    player.loop = true;
    player.connect(speakers);
    player.connect(node);
    player.start();
    return () => { player.stop(); player.disconnect(); };
  });
};

$('src-off').onclick = () => useSource('src-off', null);

// An embedding page sizes its iframe from this (the layout stacks when narrow).
if (window.parent !== window) {
  const report = () => window.parent.postMessage(
    {type: 'evolvi-demo-height', height: Math.ceil(document.body.getBoundingClientRect().height)},
    location.origin,
  );
  new ResizeObserver(report).observe(document.body);
  report();
}

$('reset').onclick = () => {
  if (confirm('Forget saved scenes, matrix settings and custom themes in this browser?')) {
    worker.postMessage({type: 'reset'});
  }
};
