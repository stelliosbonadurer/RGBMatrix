// Sound sources for the Screen, sent on in 256-sample blocks like the panel's microphone.

import {startSynth} from './synth.js';

export const SAMPLE_RATE = 44100; // the panel's USB microphone

export const microphone = deviceId => navigator.mediaDevices.getUserMedia({
  audio: {
    echoCancellation: false, noiseSuppression: false, autoGainControl: false,
    ...(deviceId ? {deviceId: {exact: deviceId}} : {}),
  },
});

export class SoundInput {
  constructor(onSamples) {
    this.context = new AudioContext({sampleRate: SAMPLE_RATE});
    this.onSamples = onSamples;
    this.capture = null;
    this.stopSource = null;
  }

  async node() {
    if (!this.capture) {
      this.capture = (async () => {
        await this.context.audioWorklet.addModule('capture.worklet.js');
        const node = new AudioWorkletNode(this.context, 'rgb-capture', {processorOptions: {blockSize: 256}});
        node.connect(this.context.destination); // silent, but keeps it running
        const channel = new MessageChannel();
        node.port.postMessage({type: 'target', port: channel.port1}, [channel.port1]);
        channel.port2.onmessage = event => this.onSamples(event.data);
        return node;
      })();
    }
    return this.capture;
  }

  // `open(context, capture)` connects a source and returns how to stop it.
  async use(open) {
    await this.context.resume();
    const capture = await this.node();
    const stop = open ? await open(this.context, capture) : null; // may be refused: the old one stays
    this.stopSource?.();
    this.stopSource = stop;
  }

  demo() {
    return this.use((context, capture) => {
      const bus = context.createGain();
      bus.connect(context.destination);
      bus.connect(capture);
      const stop = startSynth(context, bus);
      return () => { stop(); bus.disconnect(); };
    });
  }

  file(file) {
    return this.use(async (context, capture) => {
      const player = context.createBufferSource();
      player.buffer = await context.decodeAudioData(await file.arrayBuffer());
      player.loop = true;
      player.connect(context.destination);
      player.connect(capture);
      player.start();
      return () => { player.stop(); player.disconnect(); };
    });
  }

  stream(request) {
    return this.use(async (context, capture) => {
      const stream = await request();
      const end = () => stream.getTracks().forEach(track => track.stop());
      if (!stream.getAudioTracks().length) {
        end();
        throw new Error('No sound was shared. Turn on sharing of its audio in the dialog.');
      }
      const source = context.createMediaStreamSource(stream);
      source.connect(capture);
      return () => { source.disconnect(); end(); };
    });
  }

  off() {
    return this.use(null);
  }
}

// Mono samples of any file the browser can play, at the panel's rate.
export async function decode(file) {
  const context = new OfflineAudioContext(1, 1, SAMPLE_RATE);
  const buffer = await context.decodeAudioData(await file.arrayBuffer());
  const mono = new Float32Array(buffer.length);
  for (let channel = 0; channel < buffer.numberOfChannels; channel += 1) {
    const samples = buffer.getChannelData(channel);
    for (let i = 0; i < mono.length; i += 1) mono[i] += samples[i] / buffer.numberOfChannels;
  }
  return mono;
}

// Collects from the microphone until `stop` is called; that gives the samples.
export async function record() {
  const chunks = [];
  const input = new SoundInput(samples => chunks.push(samples));
  try {
    await input.stream(() => microphone());
  } catch (error) {
    input.context.close();
    throw error;
  }
  return {
    seconds: () => chunks.length * 256 / SAMPLE_RATE,
    async stop() {
      await input.off();
      input.context.close();
      const out = new Float32Array(chunks.length * 256);
      chunks.forEach((chunk, i) => out.set(chunk, i * 256));
      return out;
    },
  };
}
