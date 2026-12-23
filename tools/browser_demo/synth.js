// A small generated track (drums, bass, pad, arpeggio) so the demo has music with
// no audio file to license and no microphone prompt. Web Audio only.

const BPM = 112;
const STEP = 60 / BPM / 4; // sixteenth note, seconds
const CHORDS = [
  [57, 60, 64], // A minor
  [53, 57, 60], // F major
  [48, 52, 55], // C major
  [55, 59, 62], // G major
];
const BASS = [0, null, 0, null, 12, null, 0, 7, 0, null, 0, null, 12, 10, 7, null];
const ARP = [0, 1, 2, 1, 2, 0, 1, 2, 0, 2, 1, 2, 1, 0, 2, 1];

const hz = midi => 440 * 2 ** ((midi - 69) / 12);

export function startSynth(ctx, output) {
  const master = ctx.createGain();
  master.gain.value = 0.55;
  const compressor = ctx.createDynamicsCompressor();
  master.connect(compressor).connect(output);

  const noise = ctx.createBuffer(1, ctx.sampleRate, ctx.sampleRate);
  const samples = noise.getChannelData(0);
  for (let i = 0; i < samples.length; i += 1) samples[i] = Math.random() * 2 - 1;

  const envelope = (node, time, peak, attack, release) => {
    node.gain.setValueAtTime(0.0001, time);
    node.gain.exponentialRampToValueAtTime(peak, time + attack);
    node.gain.exponentialRampToValueAtTime(0.0001, time + attack + release);
  };

  const kick = time => {
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.frequency.setValueAtTime(150, time);
    osc.frequency.exponentialRampToValueAtTime(42, time + 0.14);
    envelope(gain, time, 1.0, 0.003, 0.35);
    osc.connect(gain).connect(master);
    osc.start(time);
    osc.stop(time + 0.4);
  };

  const noiseHit = (time, type, frequency, peak, release) => {
    const source = ctx.createBufferSource();
    source.buffer = noise;
    const filter = ctx.createBiquadFilter();
    filter.type = type;
    filter.frequency.value = frequency;
    const gain = ctx.createGain();
    envelope(gain, time, peak, 0.002, release);
    source.connect(filter).connect(gain).connect(master);
    source.start(time, Math.random() * 0.5);
    source.stop(time + release + 0.05);
  };

  const tone = (time, type, frequency, peak, attack, release, cutoff) => {
    const osc = ctx.createOscillator();
    osc.type = type;
    osc.frequency.value = frequency;
    const filter = ctx.createBiquadFilter();
    filter.type = 'lowpass';
    filter.frequency.setValueAtTime(cutoff, time);
    filter.frequency.exponentialRampToValueAtTime(Math.max(120, cutoff / 4), time + attack + release);
    const gain = ctx.createGain();
    envelope(gain, time, peak, attack, release);
    osc.connect(filter).connect(gain).connect(master);
    osc.start(time);
    osc.stop(time + attack + release + 0.05);
  };

  let step = 0;
  let nextTime = ctx.currentTime + 0.1;
  const schedule = () => {
    while (nextTime < ctx.currentTime + 0.12) {
      const inBar = step % 16;
      const chord = CHORDS[Math.floor(step / 16) % CHORDS.length];
      if (inBar % 4 === 0) kick(nextTime);
      if (inBar === 4 || inBar === 12) noiseHit(nextTime, 'bandpass', 1900, 0.5, 0.18);
      if (inBar % 2 === 0) noiseHit(nextTime, 'highpass', 8000, 0.12, 0.04);
      if (inBar % 4 === 2) noiseHit(nextTime, 'highpass', 7000, 0.16, 0.16);
      const bass = BASS[inBar];
      if (bass !== null) tone(nextTime, 'sawtooth', hz(chord[0] - 24 + bass), 0.35, 0.005, STEP * 1.6, 900);
      tone(nextTime, 'square', hz(chord[ARP[inBar]] + 12), 0.07, 0.004, STEP * 0.9, 3500);
      if (inBar === 0) {
        for (const note of chord) {
          for (const detune of [-6, 6]) {
            const time = nextTime;
            tone(time, 'sawtooth', hz(note) * 2 ** (detune / 1200), 0.05, 0.4, STEP * 15, 2200);
          }
        }
      }
      nextTime += STEP;
      step += 1;
    }
  };
  schedule();
  const timer = setInterval(schedule, 25);
  return () => {
    clearInterval(timer);
    master.disconnect();
  };
}
