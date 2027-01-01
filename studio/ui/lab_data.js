// The Lab's numbers, without the page: one pipeline's results and how two compare.

export const BANDS = ['bass', 'mid', 'treble'];
export const SAME_HIT_SECONDS = 0.05;

// What one run has sent so far. A step row is `stride` 32-bit cells: the last sample
// heard (uint32), microseconds, signals, bars.
export class Results {
  constructor(started, clipSamples) {
    this.info = started;
    this.stride = 2 + started.signal_count + started.bars;
    this.count = 0;
    this.capacity = Math.ceil(clipSamples / started.block) + 2;
    this.floats = new Float32Array(this.capacity * this.stride);
    this.heard = new Uint32Array(this.floats.buffer);
    this.chunks = new Map(); // number of the chunk -> its compressed pictures
    this.frames = 0;
    this.until = 0;
    this.done = false;
    this.loudest = 0;
    this.hits = Object.fromEntries(BANDS.map(band => [band, []]));
  }

  addSteps(buffer, count) {
    const first = this.count;
    this.floats.set(new Float32Array(buffer, 0, count * this.stride), first * this.stride);
    this.count += count;
    const {signals, signal_count: signalCount} = this.info;
    for (let step = first; step < this.count; step += 1) {
      const row = step * this.stride;
      for (const band of BANDS) {
        const place = signals[`${band}.onset`]?.[0];
        if (place === undefined) continue;
        const before = step ? this.floats[row - this.stride + 2 + place] : 0;
        if (this.floats[row + 2 + place] > before) this.hits[band].push(this.time(step));
      }
      for (let i = row + 2 + signalCount; i < row + this.stride; i += 1) {
        if (this.floats[i] > this.loudest) this.loudest = this.floats[i];
      }
    }
  }

  time(step) { return this.heard[step * this.stride] / this.info.sample_rate; }

  // The newest step at `seconds`, or -1 before the first.
  stepAt(seconds) {
    let low = 0, high = this.count;
    while (low < high) {
      const middle = (low + high) >> 1;
      if (this.time(middle) <= seconds + 1e-6) low = middle + 1;
      else high = middle;
    }
    return low - 1;
  }

  bars(step) {
    const start = step * this.stride + 2 + this.info.signal_count;
    return this.floats.subarray(start, start + this.info.bars);
  }

  level(step, name) {
    const place = this.info.signals[name]?.[0];
    return place === undefined || step < 0 ? null : this.floats[step * this.stride + 2 + place];
  }

  frameAt(seconds) { return Math.min(this.frames - 1, Math.max(0, Math.floor(seconds * this.info.fps + 1e-6))); }

  cost() {
    if (!this.count) return null;
    const costs = Float32Array.from({length: this.count}, (_, step) => this.floats[step * this.stride + 1]).sort();
    return {
      mean: costs.reduce((sum, each) => sum + each, 0) / this.count,
      high: costs[Math.floor(this.count * 0.95)],
    };
  }

  stepMs() {
    return this.count > 2 ? 1000 * (this.time(this.count - 1) - this.time(0)) / (this.count - 1) : null;
  }
}

// Pairs hits of two sorted lists that are at most `within` seconds apart, each used once.
export function matchHits(first, second, within = SAME_HIT_SECONDS) {
  const pairs = [], onlyFirst = [], onlySecond = [];
  let i = 0, j = 0;
  while (i < first.length || j < second.length) {
    if (j >= second.length) onlyFirst.push(first[i++]);
    else if (i >= first.length) onlySecond.push(second[j++]);
    else if (Math.abs(first[i] - second[j]) <= within) pairs.push([first[i++], second[j++]]);
    else if (first[i] < second[j]) onlyFirst.push(first[i++]);
    else onlySecond.push(second[j++]);
  }
  const lags = pairs.map(([a, b]) => b - a).sort((a, b) => a - b);
  return {pairs, onlyFirst, onlySecond, lag: lags.length ? lags[lags.length >> 1] : null};
}

export const decibels = value => 20 * Math.log10(Math.max(value, 1e-7));

export function clock(seconds, digits = 3) {
  const whole = Math.max(0, seconds);
  const minutes = Math.floor(whole / 60);
  const rest = (whole - minutes * 60).toFixed(digits);
  return `${minutes}:${rest.padStart(digits ? digits + 3 : 2, '0')}`;
}

export function unpack(text) {
  const bytes = Uint8Array.from(atob(text), each => each.charCodeAt(0));
  return new Float32Array(bytes.buffer);
}
