// The Lab's pictures. Every function draws one canvas from the data it is given.

import {BANDS, clock, decibels} from './lab_data.js';

const INK = {text: '#f5f7ff', muted: '#a6aec4', line: '#293044', surface: '#111522', raised: '#171c2b', wave: '#737c96', truth: '#f5f7ff'};
export const SERIES = {a: '#338ced', b: '#e76624'};
const FONT = '12px Inter, ui-sans-serif, system-ui, sans-serif';
export const GUTTER = 92; // room for the timeline's row names
const SPAN_DB = 50; // how far below the loudest bar the maps still show
const DIFFERENCE_DB = 20;

// One hue from the surface to light, for each pipeline's map.
const RAMPS = {
  a: [[17, 21, 34], [23, 87, 172], [51, 140, 237], [204, 227, 253]],
  b: [[17, 21, 34], [140, 54, 14], [231, 102, 36], [255, 224, 204]],
};
const GRAY = [56, 56, 60];

function mix(stops, at) {
  const place = Math.min(0.9999, Math.max(0, at)) * (stops.length - 1);
  const i = Math.floor(place);
  return stops[i].map((each, part) => each + (stops[i + 1][part] - each) * (place - i));
}
const table = color => {
  const out = new Uint8ClampedArray(256 * 3);
  for (let i = 0; i < 256; i += 1) out.set(color(i / 255).map(Math.round), i * 3);
  return out;
};
const MAPS = {
  a: table(at => mix(RAMPS.a, at)),
  b: table(at => mix(RAMPS.b, at)),
  difference: table(at => mix([[231, 102, 36], GRAY, [51, 140, 237]], at)),
};

// Sizes the canvas for the display and returns a context in page pixels.
export function prepare(canvas) {
  const width = canvas.clientWidth, height = canvas.clientHeight;
  const w = Math.round(width * devicePixelRatio), h = Math.round(height * devicePixelRatio);
  if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
  const ink = canvas.getContext('2d');
  ink.setTransform(devicePixelRatio, 0, 0, devicePixelRatio, 0, 0);
  ink.clearRect(0, 0, width, height);
  ink.font = FONT;
  return {ink, width, height};
}

function wave(ink, samples, from, to, left, width, top, height, color) {
  const middle = top + height / 2;
  ink.fillStyle = color;
  const each = (to - from) / width;
  if (each < 1) { // closer than the samples: a line through them
    ink.strokeStyle = color;
    ink.lineWidth = 1.5;
    ink.beginPath();
    for (let i = Math.max(0, Math.floor(from)); i <= Math.min(samples.length - 1, to + 1); i += 1) {
      ink.lineTo(left + (i - from) / each, middle - samples[i] * height / 2);
    }
    ink.stroke();
    return;
  }
  const stride = Math.max(1, Math.floor(each / 200)); // a whole song has too many to visit
  for (let x = 0; x < width; x += 1) {
    let low = 0, high = 0;
    const end = Math.min(samples.length, from + (x + 1) * each);
    for (let i = Math.max(0, Math.floor(from + x * each)); i < end; i += stride) {
      if (samples[i] < low) low = samples[i];
      if (samples[i] > high) high = samples[i];
    }
    ink.fillRect(left + x, middle - high * height / 2, 1, Math.max(1, (high - low) * height / 2));
  }
}

// The whole clip: its sound, how far each pipeline has analyzed, the part in view.
export function drawOverview(canvas, {clip, results, view, loop, at}) {
  const {ink, width, height} = prepare(canvas);
  ink.fillStyle = INK.surface;
  ink.fillRect(0, 0, width, height);
  if (!clip) return;
  const x = seconds => seconds / clip.seconds * width;
  if (loop) {
    ink.fillStyle = 'rgb(77 231 255 / 16%)';
    ink.fillRect(x(loop[0]), 0, x(loop[1]) - x(loop[0]), height);
  }
  if (!clip.overview || clip.overview.width !== canvas.width) {
    const kept = document.createElement('canvas');
    kept.width = canvas.width;
    kept.height = Math.round((height - 12) * devicePixelRatio);
    const wide = kept.getContext('2d');
    wide.scale(devicePixelRatio, devicePixelRatio);
    wave(wide, clip.samples, 0, clip.samples.length, 0, width, 0, height - 12, INK.wave);
    clip.overview = kept;
  }
  ink.drawImage(clip.overview, 0, 0, width, height - 12);
  ['a', 'b'].forEach((key, row) => {
    ink.fillStyle = SERIES[key];
    ink.fillRect(0, height - 10 + row * 5, x(results[key]?.until || 0), 4);
  });
  ink.strokeStyle = INK.muted;
  ink.strokeRect(x(view.from) + 0.5, 0.5, Math.max(3, x(view.to) - x(view.from)) - 1, height - 1);
  ink.fillStyle = INK.text;
  ink.fillRect(x(at) - 1, 0, 2, height);
}

// -- the timeline -----------------------------------------------------------------
export const ROWS = (() => {
  const rows = {ruler: [0, 18], wave: [20, 44]};
  let top = 70;
  for (const band of BANDS) { rows[band] = [top, 24]; top += 28; }
  for (const map of ['a', 'b', 'difference']) { rows[map] = [top, 56]; top += 60; }
  return rows;
})();

export function rowAt(y) {
  return Object.entries(ROWS).find(([, [top, height]]) => y >= top && y < top + height)?.[0];
}

function ruler(ink, view, width) {
  const span = view.to - view.from;
  const step = [0.005, 0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300]
    .find(each => each / span * width > 78) || 600;
  const digits = step < 0.01 ? 3 : step < 0.1 ? 2 : step < 1 ? 1 : 0;
  ink.fillStyle = INK.muted;
  for (let i = Math.ceil(view.from / step); i * step <= view.to; i += 1) {
    const x = GUTTER + (i * step - view.from) / span * width;
    ink.fillRect(x, 13, 1, 5);
    if (x < GUTTER + width - 40) ink.fillText(clock(i * step, digits), x + 4, 12);
  }
}

// Bars over time as an image: one column for each pixel, low bars at the bottom.
function map(ink, view, width, top, height, value, colors) {
  const columns = Math.max(1, Math.round(width));
  const bars = value.bars;
  const image = new ImageData(columns, bars);
  for (let x = 0; x < columns; x += 1) {
    const seconds = view.from + (x + 1) / columns * (view.to - view.from);
    const column = value.at(seconds);
    for (let bar = 0; bar < bars; bar += 1) {
      const place = ((bars - 1 - bar) * columns + x) * 4;
      const at = column ? column(bar) : null;
      if (at === null) continue; // stays clear
      const color = Math.min(255, Math.max(0, Math.round(at * 255))) * 3;
      image.data[place] = colors[color];
      image.data[place + 1] = colors[color + 1];
      image.data[place + 2] = colors[color + 2];
      image.data[place + 3] = 255;
    }
  }
  const kept = document.createElement('canvas');
  kept.width = columns;
  kept.height = bars;
  kept.getContext('2d').putImageData(image, 0, 0);
  ink.imageSmoothingEnabled = false;
  ink.drawImage(kept, GUTTER, top, width, height);
}

export function drawTimeline(canvas, {clip, results, view}) {
  const {ink, width: full, height} = prepare(canvas);
  const width = full - GUTTER;
  ink.fillStyle = INK.surface;
  ink.fillRect(0, 0, full, height);
  if (!clip) return;
  const x = seconds => GUTTER + (seconds - view.from) / (view.to - view.from) * width;
  const name = (text, row, line = 0) => {
    ink.fillStyle = line ? INK.muted : INK.text;
    ink.fillText(text, 10, ROWS[row][0] + 13 + line * 15);
  };
  ruler(ink, view, width);
  name('Sound', 'wave');
  wave(ink, clip.samples, view.from * clip.rate, view.to * clip.rate, GUTTER, width, ...ROWS.wave, INK.wave);

  for (const band of BANDS) {
    const [top, tall] = ROWS[band];
    name(`${band[0].toUpperCase()}${band.slice(1)} hits`, band);
    ink.fillStyle = INK.raised;
    ink.fillRect(GUTTER, top, width, tall);
    const ticks = (times, color, y, h) => {
      ink.fillStyle = color;
      for (const at of times) if (at >= view.from && at < view.to) ink.fillRect(Math.max(GUTTER, x(at) - 1), y, 2, h);
    };
    ticks(clip.truth?.[band] || [], INK.truth, top + 10, 4);
    ticks(results.a?.hits[band] || [], SERIES.a, top, 9);
    ticks(results.b?.hits[band] || [], SERIES.b, top + 15, 9);
  }

  const loudest = decibels(Math.max(results.a?.loudest || 0, results.b?.loudest || 0));
  const shade = (own, step) => {
    const bars = own.bars(step);
    return bar => (decibels(bars[bar]) - loudest) / SPAN_DB + 1;
  };
  for (const key of ['a', 'b']) {
    name(`${key.toUpperCase()} bars`, key);
    const own = results[key];
    if (!own?.count) continue;
    map(ink, view, width, ...ROWS[key], {
      bars: own.info.bars,
      at(seconds) {
        const step = seconds > own.until ? -1 : own.stepAt(seconds);
        return step < 0 ? null : shade(own, step);
      },
    }, MAPS[key]);
  }
  name('Difference', 'difference');
  const {a, b} = results;
  if (!a?.count || !b?.count) return;
  if (a.info.bars !== b.info.bars) {
    ink.fillStyle = INK.muted;
    ink.fillText('A and B have different numbers of bars.', GUTTER + 10, ROWS.difference[0] + 32);
    return;
  }
  map(ink, view, width, ...ROWS.difference, {
    bars: a.info.bars,
    at(seconds) {
      if (seconds > Math.min(a.until, b.until)) return null;
      const stepA = a.stepAt(seconds), stepB = b.stepAt(seconds);
      if (stepA < 0 || stepB < 0) return null;
      const barsA = a.bars(stepA), barsB = b.bars(stepB), floor = loudest - SPAN_DB;
      return bar => {
        const levelA = Math.max(floor, decibels(barsA[bar])), levelB = Math.max(floor, decibels(barsB[bar]));
        return levelA === floor && levelB === floor ? null : 0.5 + (levelA - levelB) / (2 * DIFFERENCE_DB);
      };
    },
  }, MAPS.difference);
}

export function drawTimelineTop(canvas, {clip, view, loop, at, hover}) {
  const {ink, width: full, height} = prepare(canvas);
  if (!clip) return;
  const width = full - GUTTER;
  const x = seconds => GUTTER + (seconds - view.from) / (view.to - view.from) * width;
  ink.save();
  ink.beginPath();
  ink.rect(GUTTER, 0, width, height);
  ink.clip();
  if (loop) {
    ink.fillStyle = 'rgb(77 231 255 / 10%)';
    ink.fillRect(x(loop[0]), 0, x(loop[1]) - x(loop[0]), height);
    ink.fillStyle = '#4de7ff';
    ink.fillRect(x(loop[0]), 0, 1, height);
    ink.fillRect(x(loop[1]), 0, 1, height);
  }
  if (hover !== null) { ink.fillStyle = INK.muted; ink.fillRect(x(hover), 0, 1, height); }
  ink.fillStyle = INK.text;
  ink.fillRect(x(at) - 1, 0, 2, height);
  ink.restore();
}

export const legendItems = truth => [
  {color: SERIES.a, text: 'A: hits, analyzed so far'},
  {color: SERIES.b, text: 'B: hits, analyzed so far'},
  ...(truth ? [{color: INK.truth, text: 'When the test track really has a hit'}] : []),
  {ramp: 'linear-gradient(90deg, rgb(17 21 34), rgb(51 140 237), rgb(204 227 253))', text: `A bars, quiet to loud (${SPAN_DB} dB)`},
  {ramp: 'linear-gradient(90deg, rgb(17 21 34), rgb(231 102 36), rgb(255 224 204))', text: `B bars, quiet to loud (${SPAN_DB} dB)`},
  {ramp: 'linear-gradient(90deg, rgb(231 102 36), rgb(56 56 60), rgb(51 140 237))', text: `Difference: B louder, same, A louder (${DIFFERENCE_DB} dB)`},
];

// -- what is in one analyzer ----------------------------------------------------------
export const BUFFER_SAMPLES = 8192; // the longest window: both pipelines share this scale

// The window's own samples, right-aligned at now: as heard, and as the FFT gets them.
export function drawBuffer(canvas, contents, info, color) {
  const {ink, width, height} = prepare(canvas);
  const plot = height - 16;
  ink.fillStyle = INK.raised;
  ink.fillRect(0, 0, width, plot);
  const ms = BUFFER_SAMPLES / info.sample_rate * 1000;
  ink.fillStyle = INK.muted;
  ink.fillText(`${ms.toFixed(0)} ms ago`, 0, height - 2);
  ink.textAlign = 'right';
  ink.fillText('now', width, height - 2);
  ink.textAlign = 'left';
  if (!contents) return;
  const {samples, shape} = contents;
  const left = width * (1 - samples.length / BUFFER_SAMPLES);
  const wide = width - left;
  ink.fillStyle = INK.surface;
  ink.fillRect(left, 0, wide, plot);
  wave(ink, samples, 0, samples.length, left, wide, 0, plot, INK.wave);
  if (!contents.cycles) { // a window per frequency has no single shape
    wave(ink, samples.map((each, i) => each * shape[i]), 0, samples.length, left, wide, 0, plot, color);
  }
  ink.fillStyle = INK.muted;
  ink.fillRect(left, 0, 1, plot);
}

const LOW_HZ = 20, HIGH_HZ = 20000, LOW_DB = -100;

export function drawSpectrum(canvas, contents, info, color) {
  const {ink, width: full, height} = prepare(canvas);
  const left = 34, width = full - left, plot = height - 16;
  const y = db => Math.min(1, Math.max(0, db / LOW_DB)) * plot;
  const x = hz => left + Math.log(hz / LOW_HZ) / Math.log(HIGH_HZ / LOW_HZ) * width;
  grid(ink, [0, -50, -100], y, left, width);
  for (const hz of [100, 1000, 10000]) {
    ink.fillStyle = INK.line;
    ink.fillRect(x(hz), 0, 1, plot);
    ink.fillStyle = INK.muted;
    ink.textAlign = 'center';
    ink.fillText(hz < 1000 ? `${hz} Hz` : `${hz / 1000} kHz`, x(hz), height - 2);
    ink.textAlign = 'left';
  }
  if (!contents?.spectrum) return;
  const each = info.sample_rate / contents.fft_size;
  ink.strokeStyle = color;
  ink.lineWidth = 1.5;
  ink.beginPath();
  for (let column = left; column < full; column += 1) { // the loudest bin of each pixel
    const from = LOW_HZ * (HIGH_HZ / LOW_HZ) ** ((column - left) / width);
    const to = LOW_HZ * (HIGH_HZ / LOW_HZ) ** ((column + 1 - left) / width);
    let loudest = -Infinity;
    for (let bin = Math.round(from / each); bin <= Math.round(to / each) && bin < contents.spectrum.length; bin += 1) {
      loudest = Math.max(loudest, contents.spectrum[bin]);
    }
    ink.lineTo(column, y(loudest));
  }
  ink.stroke();
}

function grid(ink, levels, y, left, width) {
  for (const db of levels) {
    ink.fillStyle = INK.line;
    ink.fillRect(left, Math.min(y(db), y(levels.at(-1)) - 1), width, 1);
    ink.fillStyle = INK.muted;
    ink.fillText(String(db), 0, Math.max(10, y(db)));
  }
}

// Each bar's level against its noise floor. What is under the floor doesn't show on the panel.
export function drawBars(canvas, contents, info, color) {
  const {ink, width: full, height} = prepare(canvas);
  const left = 34, width = full - left, plot = height - 16;
  const y = db => Math.min(1, Math.max(0, db / LOW_DB)) * plot;
  grid(ink, [0, -50, -100], y, left, width);
  const each = width / info.bars;
  const known = info.bar_hz.map((hz, bar) => [hz, bar]).filter(([hz]) => hz);
  ink.fillStyle = INK.muted;
  if (known.length) {
    const label = hz => (hz < 1000 ? `${Math.round(hz)} Hz` : `${(hz / 1000).toFixed(1)} kHz`);
    ink.fillText(label(known[0][0]), left, height - 2);
    ink.textAlign = 'right';
    ink.fillText(label(known.at(-1)[0]), full, height - 2);
    ink.textAlign = 'left';
  }
  if (!contents?.level) return;
  const gap = each > 5 ? 2 : each > 3 ? 1 : 0;
  contents.level.forEach((db, bar) => {
    const floor = contents.floor[bar];
    const from = left + bar * each;
    ink.fillStyle = INK.line;
    ink.fillRect(from, y(Math.min(db, floor)), each - gap, plot - y(Math.min(db, floor)));
    if (db > floor) {
      ink.fillStyle = color;
      ink.fillRect(from, y(db), each - gap, y(floor) - y(db));
    }
  });
  ink.fillStyle = INK.text;
  contents.floor.forEach((db, bar) => ink.fillRect(left + bar * each, y(db), each + 0.5, 1));
}

// Four levels 0-1, and a light for a hit in the last 0.12 s.
export function drawSignals(canvas, results, at, color) {
  const {ink, width} = prepare(canvas);
  const step = results ? results.stepAt(at) : -1;
  [...BANDS.map(band => `${band}.level`), 'loudness'].forEach((signal, row) => {
    const top = row * 18;
    const band = signal.split('.')[0];
    ink.fillStyle = INK.muted;
    ink.fillText(band[0].toUpperCase() + band.slice(1), 0, top + 12);
    const left = 66, wide = width - left - 24;
    ink.fillStyle = INK.raised;
    ink.fillRect(left, top + 3, wide, 10);
    const level = results?.level(step, signal);
    if (level === null || level === undefined) return;
    ink.fillStyle = color;
    ink.fillRect(left, top + 3, wide * Math.min(1, level), 10);
    const last = results.hits[band]?.findLast(each => each <= at + 1e-6);
    if (last !== undefined && at - last < 0.12) {
      ink.fillStyle = INK.text;
      ink.beginPath();
      ink.arc(width - 10, top + 8, 5, 0, Math.PI * 2);
      ink.fill();
    }
  });
}
