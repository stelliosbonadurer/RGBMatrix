// Evolvi Music layer graph rules (web-control-refactor M5 slice 2, D-058–D-060).
// Pure, so node --test covers it; fft_graph.js draws from it.
//
// projectionLayout is core.analysis_plan.projection_layout (D-023) in JavaScript,
// pinned to tests/fixtures/projection_layout_vectors.json: numpy's linspace,
// logspace, and rfftfreq, half-open bar membership, arithmetic bar centers, and
// np.interp over the points sorted by position.

// The fields the graph draws from. It edits all but `scale` directly; the scale
// (structure.bin_layout's spacing rule) is the layer's own dropdown.
export const GRAPH_FIELDS = Object.freeze({
  min: 'min_freq',
  max: 'max_freq',
  scale: 'frequency_scale',
  floorFrom: 'noise_floor_from',
  floor: 'noise_floor_dbfs',
  floorPoints: 'floor_points',
  points: 'weight_points',
});

// The point lists positioned along a layer's range, and each one's value field.
// Both convert on a scale switch (fft-frequency-projection D-014).
export const POINT_FIELDS = Object.freeze({weight_points: 'weight', floor_points: 'offset_db'});

export const STRIP_LOW_HZ = 20; // the strip's left end (D-058)
export const RANGE_RATIO = 1.05; // the narrowest range a drag makes
export const WEIGHT_AXIS = Object.freeze([0.1, 100]); // log, plus an "off" row (D-059)
export const FLOOR_AXIS = Object.freeze([-120, -20]); // dBFS, linear (fft-level-controls D-034)
export const FLOOR_TICKS = Object.freeze([-120, -100, -80, -60, -40, -20]);
export const FLOOR_OFFSET = Object.freeze([-100, 100]); // a floor point's dB offset (auto-noise-floor D-008)
export const NOISE_CALIBRATION_SECONDS = 10;
export const NOISE_CALIBRATION_MARGIN_DB = 5; // dB added above the room's fitted noise; raise for a quieter idle panel

// ---- Rounding (D-060) --------------------------------------------------------

export const clamp = (value, low, high) => Math.min(high, Math.max(low, value));
export const sig3 = value => (value === 0 ? 0 : Number(value.toPrecision(3)));
export const round3 = value => Math.round(value * 1000) / 1000;

// ---- The layout formula --------------------------------------------------------

export function linspace(start, stop, num) {
  const step = (stop - start) / (num - 1);
  const out = new Array(num);
  for (let index = 0; index < num; index += 1) out[index] = index * step + start;
  out[num - 1] = stop;
  return out;
}

// np.interp: linear between points, holding the end values beyond them.
export function interp(x, xp, fp) {
  if (x <= xp[0]) return fp[0];
  const last = xp.length - 1;
  if (x >= xp[last]) return fp[last];
  let index = 0;
  while (index < last - 1 && x >= xp[index + 1]) index += 1;
  return (fp[index + 1] - fp[index]) / (xp[index + 1] - xp[index]) * (x - xp[index]) + fp[index];
}

export const byPosition = points => [...points].sort((a, b) => a.position - b.position);

// A layer's frequency_scale values (fft-frequency-projection D-019).
// Its third value, notes, divides nothing: 12 bars fold every octave of the range
// together (ADR-0013). Curve points keep their places on the log scale meanwhile.
export const FREQUENCY_SCALES = Object.freeze(['log', 'linear']);
export const NOTES = 'notes';
export const axisScale = scale => (scale === NOTES ? 'log' : scale);

// Bar edges, FFT bins per bar, bar centers, their 0–1 positions, and weights.
// `scale` spaces the edges and positions: log (logspace, log10(c/min)/log10(max/min))
// or linear (linspace, (c − min)/(max − min)). Null when the inputs can't make a
// layout (an invalid range or scale, or no points).
export function projectionLayout(minFreq, maxFreq, weightPoints, sampleRate, fftSize, numBars, scale = 'log') {
  if (!(minFreq > 0 && maxFreq > minFreq && sampleRate > 0 && fftSize > 0 && numBars > 0)) return null;
  if (!Array.isArray(weightPoints) || weightPoints.length === 0) return null;
  if (!FREQUENCY_SCALES.includes(scale)) return null;
  const linear = scale === 'linear';
  const binHz = 1 / (fftSize * (1 / sampleRate));
  const bins = Math.floor(fftSize / 2) + 1;
  const edges = linear
    ? linspace(minFreq, maxFreq, numBars + 1)
    : linspace(Math.log10(minFreq), Math.log10(maxFreq), numBars + 1).map(exponent => 10 ** exponent);
  // One pass: frequencies and edges both increase, so bar i holds the bins in
  // [edges[i], edges[i + 1]) exactly as numpy's masks do.
  const binCounts = new Array(numBars).fill(0);
  let bar = 0;
  for (let bin = 0; bin < bins; bin += 1) {
    const frequency = bin * binHz;
    if (frequency < edges[0]) continue;
    if (frequency >= edges[numBars]) break;
    while (bar < numBars - 1 && frequency >= edges[bar + 1]) bar += 1;
    binCounts[bar] += 1;
  }
  const points = byPosition(weightPoints);
  const xp = points.map(point => point.position);
  const fp = points.map(point => point.weight);
  const span = linear ? maxFreq - minFreq : Math.log10(maxFreq / minFreq);
  const centers = [];
  const positions = [];
  const weights = [];
  for (let index = 0; index < numBars; index += 1) {
    const center = (edges[index] + edges[index + 1]) / 2;
    const position = linear ? (center - minFreq) / span : Math.log10(center / minFreq) / span;
    centers.push(center);
    positions.push(position);
    weights.push(interp(position, xp, fp));
  }
  return {edges, binCounts, centers, positions, weights, binHz};
}

// Each 0–1 position's noise floor in dBFS (core.analysis_plan.floor_curve_dbfs,
// D-015): `base` plus the offset curve, linear between points and flat beyond the
// ends, clamped to FLOOR_AXIS. No points is a flat floor at `base`.
export function floorCurve(positions, base, floorPoints) {
  const points = byPosition(Array.isArray(floorPoints) ? floorPoints : []);
  const xp = points.map(point => point.position);
  const fp = points.map(point => point.offset_db);
  return positions.map(position =>
    clamp(base + (points.length ? interp(position, xp, fp) : 0), FLOOR_AXIS[0], FLOOR_AXIS[1]));
}

export const NOISE_CALIBRATION_PERCENTILE = 0.9;
export const NOISE_CALIBRATION_FIT_DB = 1; // the fit may sit at most this far below a bar
export const NOISE_CALIBRATION_OVER_DB = 1.5; // and at most this far above one
const MAX_FLOOR_POINTS = 16;
const UNSTABLE_MAD_DB = 3; // typical bar's spread across windows
const LOUD_WINDOW_DB = 6; // a window this far above the typical level is an event

const median = values => {
  const sorted = [...values].sort((a, b) => a - b);
  const middle = sorted.length >> 1;
  return sorted.length % 2 ? sorted[middle] : (sorted[middle - 1] + sorted[middle]) / 2;
};
// Nearest rank, so 40 windows at 0.9 is the 36th quietest.
const percentile = (values, fraction) => {
  const sorted = [...values].sort((a, b) => a - b);
  return sorted[Math.max(0, Math.ceil(fraction * sorted.length) - 1)];
};

// The piecewise-linear curve through `knots` (bar indices) at each bar.
function knotCurve(positions, values, knots) {
  const xp = knots.map(index => positions[index]);
  const fp = knots.map(index => values[index]);
  return positions.map(position => interp(position, xp, fp));
}

// An editable floor curve from live pre-floor meter windows (auto-noise-floor
// D-004–D-007). Each displayed bar gets its own target: the 90th percentile of its
// window means plus `marginDb`, clamped to FLOOR_AXIS; bars with no reading follow
// their neighbors. A three-bar average may lift a narrow dip but never lowers a
// bar, so a steady hum keeps its peak. Then points are added one at a time where
// the curve sits furthest below a target (below counts double), until every bar is
// within NOISE_CALIBRATION_FIT_DB under and NOISE_CALIBRATION_OVER_DB over it, or
// there are 16 points. The base is the targets' median, moved only as far as the
// offsets need to keep the loudest target covered.
//
// Returns null without readings, else {base, points, targets, samples, unstable,
// clamped}: `points` are floor_points ({position, offset_db}), whole dB, rounded
// up so the curve stays at or above the fit.
export function calibratedFloorCurve(windows, positions, {marginDb = NOISE_CALIBRATION_MARGIN_DB} = {}) {
  const count = Array.isArray(positions) ? positions.length : 0;
  if (!count) return null;
  const byBar = Array.from({length: count}, () => []);
  let samples = 0;
  for (const bars of windows || []) {
    if (!Array.isArray(bars) || bars.length !== count) continue;
    let any = false;
    bars.forEach((bar, index) => {
      if (!Number.isFinite(bar?.mean)) return;
      byBar[index].push(bar.mean);
      any = true;
    });
    if (any) samples += 1;
  }
  const measured = byBar.map((values, index) => (values.length ? index : -1)).filter(index => index >= 0);
  if (!measured.length) return null;

  // Stability: a noisy typical bar, or enough loud windows to reach the percentile.
  const medians = byBar.map(values => (values.length ? median(values) : null));
  const spread = median(measured.map(index => median(byBar[index].map(value => Math.abs(value - medians[index])))));
  let loud = 0;
  for (const bars of windows || []) {
    if (!Array.isArray(bars) || bars.length !== count) continue;
    const rises = measured.filter(index => Number.isFinite(bars[index]?.mean))
      .map(index => bars[index].mean - medians[index]);
    if (rises.length && median(rises) > LOUD_WINDOW_DB) loud += 1;
  }
  const unstable = spread > UNSTABLE_MAD_DB || loud > Math.floor((1 - NOISE_CALIBRATION_PERCENTILE) * samples);

  const raw = new Array(count).fill(null);
  for (const index of measured) {
    raw[index] = clamp(percentile(byBar[index], NOISE_CALIBRATION_PERCENTILE) + marginDb, FLOOR_AXIS[0], FLOOR_AXIS[1]);
  }
  const filled = positions.map((position, index) => (raw[index] !== null ? raw[index]
    : interp(position, measured.map(at => positions[at]), measured.map(at => raw[at]))));
  const targets = filled.map((value, index) => {
    const near = filled.slice(Math.max(0, index - 1), index + 2);
    return Math.max(value, near.reduce((sum, item) => sum + item, 0) / near.length);
  });

  // Greedy fit over the measured span; flat beyond its ends, as the floor is.
  const first = measured[0];
  const last = measured[measured.length - 1];
  const knots = first === last ? [first] : [first, last];
  for (;;) {
    if (knots.length >= MAX_FLOOR_POINTS) break;
    const curve = knotCurve(positions, targets, knots);
    let worst = -1;
    let worstScore = 0;
    for (let index = first; index <= last; index += 1) {
      if (knots.includes(index)) continue;
      const under = targets[index] - curve[index];
      const score = under > NOISE_CALIBRATION_FIT_DB ? 2 * under
        : -under > NOISE_CALIBRATION_OVER_DB ? -under : 0;
      if (score > worstScore) {
        worstScore = score;
        worst = index;
      }
    }
    if (worst < 0) break;
    knots.push(worst);
    knots.sort((a, b) => a - b);
  }

  const values = knots.map(index => targets[index]);
  const top = Math.max(...values);
  const bottom = Math.min(...values);
  // Covering the loudest wins. With ±100 dB offsets over the 100 dB axis this never
  // lifts a point, but the rule stays if the limits narrow again.
  const lowest = Math.ceil(top) - FLOOR_OFFSET[1];
  const highest = Math.max(lowest, Math.floor(bottom) - FLOOR_OFFSET[0]);
  const base = clamp(clamp(Math.round(median(measured.map(index => targets[index]))), lowest, highest),
    FLOOR_AXIS[0], FLOOR_AXIS[1]);
  const bounds = offsetBounds(base);
  let clamped = false;
  const points = [];
  knots.forEach((index, at) => {
    const position = round3(positions[index]);
    if (points.length && points[points.length - 1].position === position) return;
    const wanted = Math.ceil(values[at] - base - 1e-9);
    const offset = clamp(wanted, bounds.low, bounds.high);
    if (offset !== wanted) clamped = true;
    points.push({position, offset_db: offset});
  });
  return {base, points, targets, samples, unstable, clamped};
}

export const emptyBars = layout => (layout ? layout.binCounts.filter(count => count === 0).length : 0);

// The detail caption's hatching sentence (fft-frequency-projection D-020); '' with
// no empty bar. The last sentence only when the rolling average can light them.
export function hatchCaption(empty, bars, binHz, averaged = false) {
  if (!(empty > 0)) return '';
  const text = `${empty} of ${bars} bars are hatched: each is narrower than the ${binHz.toFixed(1)} Hz ` +
    'spacing between FFT bins, so it holds no bin and measures nothing.';
  return averaged ? `${text} The rolling average can still light them on the panel from their neighbors.` : text;
}

// ---- Positions and Hz under a scale (D-019) -------------------------------------

// The frequency at 0–1 position `position` of minFreq–maxFreq. NaN for an unknown scale.
export function hzAt(position, minFreq, maxFreq, scale = 'log') {
  if (scale === 'linear') return minFreq + position * (maxFreq - minFreq);
  if (scale === 'log') return minFreq * (maxFreq / minFreq) ** position;
  return NaN;
}

// The 0–1 position of `frequency` in minFreq–maxFreq. NaN for an unknown scale.
export function positionAt(frequency, minFreq, maxFreq, scale = 'log') {
  if (scale === 'linear') return (frequency - minFreq) / (maxFreq - minFreq);
  if (scale === 'log') return Math.log10(frequency / minFreq) / Math.log10(maxFreq / minFreq);
  return NaN;
}

const CONVERT_TOLERANCE = 0.0005; // a converted point stays within 0.05 % of its Hz (D-028)
const roundTo = (value, places) => Number(value.toFixed(places));

// Weight points moved from scale `from` to scale `to` keeping each point's Hz
// (D-014): position → Hz under `from`, Hz → position under `to`. Each position
// takes the fewest decimals, 3 to 6, within CONVERT_TOLERANCE of its Hz (D-028);
// 0 and 1 stay exact. Points the rounding would leave out of order or tied get 6
// decimals, then the exact value. Points that share a position get the same new
// one, so a duplicate stays a duplicate (the draft already flags it). A position
// that isn't a number in 0–1 is kept as it is, and every other field of a point is
// kept. New objects; the input is unchanged.
export function convertPoints(points, minFreq, maxFreq, from, to) {
  const copies = points.map(point => ({...point}));
  const known = FREQUENCY_SCALES.includes(from) && FREQUENCY_SCALES.includes(to);
  if (from === to || !known || !(minFreq > 0 && maxFreq > minFreq)) return copies;
  const usable = point => Number.isFinite(point.position) && point.position >= 0 && point.position <= 1;
  const byPosition = new Map(); // one entry per distinct position
  for (const point of copies) {
    if (!usable(point)) continue;
    const {position} = point;
    if (byPosition.has(position)) {
      byPosition.get(position).points.push(point);
      continue;
    }
    let exact = position;
    let rounded = position;
    if (position > 0 && position < 1) {
      const frequency = hzAt(position, minFreq, maxFreq, from);
      exact = clamp(positionAt(frequency, minFreq, maxFreq, to), 0, 1);
      rounded = roundTo(exact, 6);
      for (let places = 3; places < 6; places += 1) {
        const candidate = roundTo(exact, places);
        if (Math.abs(hzAt(candidate, minFreq, maxFreq, to) - frequency) <= CONVERT_TOLERANCE * frequency) {
          rounded = candidate;
          break;
        }
      }
    }
    byPosition.set(position, {points: [point], original: position, exact, rounded});
  }
  // The conversion is strictly increasing, so the original order is the target order.
  const moved = [...byPosition.values()].sort((a, b) => a.original - b.original);
  for (const fallback of [item => roundTo(item.exact, 6), item => item.exact]) {
    let changed = true;
    while (changed) {
      changed = false;
      for (let index = 1; index < moved.length; index += 1) {
        const [low, high] = [moved[index - 1], moved[index]];
        if (high.rounded > low.rounded) continue;
        for (const item of [low, high]) {
          const next = item.original === 0 || item.original === 1 ? item.original : fallback(item);
          if (next !== item.rounded) {
            item.rounded = next;
            changed = true;
          }
        }
      }
    }
  }
  for (const item of moved) for (const point of item.points) point.position = item.rounded;
  return copies;
}

// Ticks for a linear detail axis `pixels` wide (D-027): the multiples, strictly
// inside the range, of the smallest 1-2-5 step at least `gap` px apart.
export function linearTicks(minFreq, maxFreq, pixels, gap = 62) {
  const pxPerHz = pixels / (maxFreq - minFreq);
  const step = NICE_HZ.find(value => value > 0 && value * pxPerHz >= gap);
  if (!step) return [];
  const ticks = [];
  for (let value = Math.floor(minFreq / step + 1) * step; value < maxFreq; value += step) {
    if (value > minFreq) ticks.push(value);
  }
  return ticks;
}

// ---- What the graph is drawn from (D-049; plan criterion 2) ---------------------

// The bar count the panel would use: its width, led_cols × led_chain. Pixel
// mappers are not predicted (the snapshot corrects it at launch).
export function matrixBars(values) {
  const cols = values?.led_cols;
  const chain = values?.led_chain;
  return Number.isInteger(cols) && Number.isInteger(chain) && cols > 0 && chain > 0 ? cols * chain : null;
}

// `snapshotLayout` is the current run's structure.bin_layout (null when the page
// has none); `catalogLayout` and `assumedUntilLaunch` come from fft_catalog.json.
// A draft source other than the running one makes the sample rate assumed.
export function binContext({snapshotLayout = null, catalogLayout = null, assumedUntilLaunch = [],
  matrixValues = null, sourceChanged = false} = {}) {
  if (snapshotLayout) {
    return {
      sampleRate: sourceChanged ? catalogLayout?.sample_rate ?? snapshotLayout.sample_rate : snapshotLayout.sample_rate,
      fftSize: snapshotLayout.fft_size,
      numBars: snapshotLayout.num_bars,
      assumed: new Set(sourceChanged ? ['sample_rate'] : []),
    };
  }
  // Without a run nothing is measured: the rate and bar count are always assumed
  // (a catalog that stopped listing sample_rate must not turn D-069's warning
  // into an error).
  const assumed = new Set([...assumedUntilLaunch, 'sample_rate', 'num_bars']);
  const fromMatrix = matrixBars(matrixValues);
  return {
    sampleRate: catalogLayout?.sample_rate ?? null,
    fftSize: catalogLayout?.fft_size ?? null,
    numBars: fromMatrix ?? catalogLayout?.num_bars ?? null,
    assumed,
  };
}

export const nyquistOf = context => (Number.isFinite(context?.sampleRate) ? context.sampleRate / 2 : null);

// ---- Scales (pixel layout of the prototype, D-058/D-059) ------------------------

// The strip spans 20 Hz to Nyquist, widened to include a range already outside it.
export function stripScale(width, minFreq, maxFreq, nyquist) {
  const low = Math.min(STRIP_LOW_HZ, minFreq);
  const high = Math.max(nyquist ?? maxFreq, maxFreq);
  const left = 12;
  const right = width - 12;
  const a = Math.log10(low);
  const b = Math.log10(high);
  return {
    low, high, left, right,
    pxPerDecade: (right - left) / (b - a),
    x: frequency => left + (Math.log10(frequency) - a) / (b - a) * (right - left),
    f: x => 10 ** (a + (x - left) / (right - left) * (b - a)),
  };
}

export const DETAIL_HEIGHT = 210;

export function detailScale(width) {
  const left = 38;
  const right = width - 14;
  const top = 12;
  const logBottom = 160;
  const offTop = 166;
  const offBottom = 184;
  const a = Math.log10(WEIGHT_AXIS[0]);
  const b = Math.log10(WEIGHT_AXIS[1]);
  return {
    left, right, top, logBottom, offTop, offBottom,
    x: position => left + position * (right - left),
    p: x => (x - left) / (right - left),
    // Weights between 0 and 0.1 sit on the axis floor; 0 sits in the off row.
    y: weight => (weight <= 0 ? (offTop + offBottom) / 2
      : weight < WEIGHT_AXIS[0] ? logBottom
        : logBottom - (Math.log10(weight) - a) / (b - a) * (logBottom - top)),
    w: y => {
      if (y > logBottom + 6) return 0;
      const t = (logBottom - clamp(y, top, logBottom)) / (logBottom - top);
      return 10 ** (a + t * (b - a));
    },
  };
}

// The floor graph (D-031): the detail graph's x (its bar columns line up), and
// dBFS on a linear y, quietest at the bottom. `baseX` is the noise floor's tab in
// the left margin, clear of a point at position 0.
export const FLOOR_GRAPH_HEIGHT = 150;

export function floorGraphScale(width) {
  const {left, right, x, p} = detailScale(width);
  const top = 10;
  const bottom = 122;
  const [a, b] = FLOOR_AXIS;
  return {
    left, right, top, bottom, x, p, baseX: left - 18,
    y: value => bottom - (clamp(value, a, b) - a) / (b - a) * (bottom - top),
    db: y => a + (bottom - clamp(y, top, bottom)) / (bottom - top) * (b - a),
  };
}

// ---- Level meter (fft-frequency-projection D-016, D-032, D-033) -----------------
//
// The runtime reports each running layer's bars before the floor, in dBFS. The
// page polls only while the floor graph is open (METER_POLL_MS).

export const METER_POLL_MS = 250;
// What decides which bins a bar covers and how they combine. Floor and weights
// don't change a reading, so editing them never hides the meter.
export const METER_FIELDS = Object.freeze(['min_freq', 'max_freq', 'frequency_scale', 'aggregation']);

// D-032: the running layer's levels belong to the draft's bars only when both
// have the same METER_FIELDS. `applied` is the row's running layer settings, or
// null for a layer not yet sent. Returns 'live', 'unsent', or 'changed'.
export function meterState(applied, draft) {
  if (!applied) return 'unsent';
  return METER_FIELDS.every(name => applied[name] === draft?.[name]) ? 'live' : 'changed';
}

export const METER_NOTES = Object.freeze({
  live: 'Live levels before the floor: the column is each bar\'s mean since the last reading, the tick its peak. ' +
    'A column above its step is noise the floor lets through.',
  changed: 'Send the range, scale, and aggregation changes to see live levels for these bars.',
  unsent: 'Send this layer to see its live levels.',
});

// D-033: per bar with a reading, a column half the bar wide from the bottom to
// the mean and a full-width tick at the peak, both held to the axis by
// `scale.y`. Nothing for empty (null) bars, or at all when the reading's bar
// count isn't the graph's. `scale` is floorGraphScale's.
export function meterMarks(bars, scale, count) {
  if (!Array.isArray(bars) || !count || bars.length !== count) return [];
  const width = (scale.right - scale.left) / count;
  const columnWidth = Math.max(0.6, width / 2);
  const marks = [];
  bars.forEach((bar, index) => {
    if (!bar || !Number.isFinite(bar.mean) || !Number.isFinite(bar.peak)) return;
    const x0 = scale.left + index * width;
    const mean = scale.y(bar.mean);
    marks.push({
      index,
      column: {x: x0 + (width - columnWidth) / 2, y: mean, width: columnWidth, height: scale.bottom - mean},
      tick: {x1: x0 + 0.5, x2: x0 + Math.max(1, width - 0.5), y: scale.y(bar.peak)},
    });
  });
  return marks;
}

// ---- Range edits: drags and nudges ----------------------------------------------
//
// `range` is {minFreq, maxFreq, top}. `top` is the highest Max Hz a drag may set:
// the Nyquist frequency, or the field's own maximum when that is lower (Infinity
// when neither is known). Range ends round to 3 significant figures; a value the
// rounding would carry past RANGE_RATIO rounds inward instead, and `top` is kept
// exactly (22,050 Hz would otherwise round up to 22,100).

// 3 significant figures, toward `direction` (-1 or +1) when the nearest one lies
// on the wrong side of `value` (beyond floating-point noise).
export function sig3Toward(value, direction) {
  const nearest = sig3(value);
  const slack = Math.abs(value) * 1e-9;
  if (direction < 0 ? nearest <= value + slack : nearest >= value - slack) return nearest;
  // The step is the third digit of `value` itself: 99.96 rounds to 100, and the
  // next one down is 99.9, not 99.
  const unit = 10 ** (Math.floor(Math.log10(Math.abs(value))) - 2);
  return Number((nearest + direction * unit).toPrecision(3));
}

// A new Min Hz: at least 20 Hz and at most Max Hz / RANGE_RATIO (the order wins).
export function setMin(frequency, {maxFreq}) {
  const high = maxFreq / RANGE_RATIO;
  const low = Math.min(STRIP_LOW_HZ, high);
  const value = sig3(clamp(frequency, low, high));
  return {min_freq: value > high ? sig3Toward(high, -1) : value};
}

// A new Max Hz: at least Min Hz × RANGE_RATIO and at most `top`. When Min Hz is
// too close to `top` for the ratio, `top` itself; empty when Min Hz is at or above it.
export function setMax(frequency, {minFreq, top = Infinity}) {
  const low = minFreq * RANGE_RATIO;
  if (low > top) return top > minFreq ? {max_freq: top} : {};
  const value = sig3(clamp(frequency, low, top));
  return {max_freq: Math.min(top, value < low ? sig3Toward(low, 1) : value)};
}

// Slides the range by `decades` on the log axis, keeping it inside 20 Hz–`top`
// (a range already outside may stay where it is but not move further out).
export function slideRange(decades, {minFreq, maxFreq, top = Infinity}) {
  const logMin = Math.log10(minFreq);
  const logMax = Math.log10(maxFreq);
  const lowest = Math.min(0, Math.log10(STRIP_LOW_HZ) - logMin);
  const highest = Math.max(0, Math.log10(top) - logMax);
  const delta = clamp(decades, lowest, highest);
  return {
    min_freq: sig3(10 ** (logMin + delta)),
    max_freq: Math.min(Math.max(maxFreq, top), sig3(10 ** (logMax + delta))),
  };
}

// Arrow keys on a range handle: a semitone, or an octave with Shift.
export function nudgeRange(key, up, big, range) {
  const factor = 2 ** ((up ? 1 : -1) * (big ? 12 : 1) / 12);
  if (key === 'min') return setMin(range.minFreq * factor, range);
  if (key === 'max') return setMax(range.maxFreq * factor, range);
  if (key === 'band') return slideRange(Math.log10(factor), range);
  return {};
}

// ---- Floor edits ------------------------------------------------------------------

// The noise floor's tab: a drag sets whole dB on the axis.
export const dragBase = (y, scale) => Math.round(scale.db(y)) || 0;

// 1 dB, or 5 dB with Shift, kept inside the axis.
export function nudgeBase(value, up, big) {
  const step = (up ? 1 : -1) * (big ? 5 : 1);
  return clamp(Math.round((value + step) * 10) / 10, FLOOR_AXIS[0], FLOOR_AXIS[1]);
}

// The offsets a drag or nudge may set over `base`: whole dB within FLOOR_OFFSET
// that keep the point's floor on the axis. A typed offset may lie outside them.
export function offsetBounds(base) {
  return {
    low: Math.max(FLOOR_OFFSET[0], Math.ceil(FLOOR_AXIS[0] - base)),
    high: Math.min(FLOOR_OFFSET[1], Math.floor(FLOOR_AXIS[1] - base)),
  };
}

// A dragged floor point: its position as a weight point's, its height `db` (dBFS)
// as a whole-dB offset over `base`.
export function dragFloorPoint(position, db, base, bounds, current = position) {
  const {low, high} = offsetBounds(base);
  return {position: holdPosition(position, bounds, current), offset_db: clamp(Math.round(db - base), low, high) || 0};
}

// ←/→ move by 0.01 (0.1 with Shift); ↑/↓ change the offset by 1 dB (5 with Shift),
// inside offsetBounds. Null for other keys.
export function nudgeFloorPoint(point, key, big, bounds, base) {
  if (key === 'ArrowLeft' || key === 'ArrowRight') {
    const step = (big ? 0.1 : 0.01) * (key === 'ArrowRight' ? 1 : -1);
    return {position: holdPosition(point.position + step, bounds, point.position), offset_db: point.offset_db};
  }
  if (key === 'ArrowUp' || key === 'ArrowDown') {
    const {low, high} = offsetBounds(base);
    const step = (key === 'ArrowUp' ? 1 : -1) * (big ? 5 : 1);
    return {position: point.position, offset_db: clamp(Math.round((point.offset_db + step) * 10) / 10, low, high) || 0};
  }
  return null;
}

// ---- Point edits ------------------------------------------------------------------

// Where point `id` may move: strictly between its neighbors by position.
export function pointBounds(points, id, low = 0, high = 1) {
  const sorted = byPosition(points);
  const index = sorted.findIndex(point => point.id === id);
  return {
    low: index > 0 ? round3(sorted[index - 1].position + 0.001) : low,
    high: index >= 0 && index < sorted.length - 1 ? round3(sorted[index + 1].position - 0.001) : high,
  };
}

// Holds a position inside `bounds`. When the neighbors leave no room (typed less
// than 0.002 apart) the point keeps `current` rather than landing on one of them.
const holdPosition = (position, {low, high}, current) =>
  (low > high ? current : clamp(round3(position), low, high));

// A dragged weight: 0 in the off row, otherwise 0.1–100 at 3 significant figures.
export const dragWeight = weight => (weight === 0 ? 0 : sig3(clamp(weight, WEIGHT_AXIS[0], WEIGHT_AXIS[1])));

// `current` is the point's position before the drag step.
export function dragPoint(position, weight, bounds, current = position) {
  return {position: holdPosition(position, bounds, current), weight: dragWeight(weight)};
}

// ←/→ move by 0.01 (0.1 with Shift); ↑/↓ scale the weight by 1.1 (2 with
// Shift), with 0 below 0.1 and 0.1 up from 0. Null for other keys.
export function nudgePoint(point, key, big, bounds) {
  if (key === 'ArrowLeft' || key === 'ArrowRight') {
    const step = (big ? 0.1 : 0.01) * (key === 'ArrowRight' ? 1 : -1);
    return {position: holdPosition(point.position + step, bounds, point.position), weight: point.weight};
  }
  if (key === 'ArrowUp' || key === 'ArrowDown') {
    const factor = big ? 2 : 1.1;
    let weight;
    if (key === 'ArrowUp') weight = point.weight <= 0 ? WEIGHT_AXIS[0] : sig3(Math.min(WEIGHT_AXIS[1], point.weight * factor));
    else weight = point.weight / factor < WEIGHT_AXIS[0] ? 0 : sig3(point.weight / factor);
    return {position: point.position, weight};
  }
  return null;
}

// ---- Axis labels --------------------------------------------------------------------

// 1-2-5 steps from 1 Hz to 50 kHz.
export const NICE_HZ = Object.freeze([0, 1, 2, 3, 4].flatMap(exponent =>
  [1, 2, 5].map(mantissa => mantissa * 10 ** exponent)));

export const hzTick = frequency => (frequency >= 1000 ? `${frequency / 1000}k` : `${frequency}`);

// ---- Weighting shapes ------------------------------------------------------

// The shapes that the Weighting part has a button for. Each replaces all the points.
export const WEIGHT_SHAPES = Object.freeze([
  {id: 'default', label: 'Default', help: 'the one a new layer has. It lifts the treble a lot, by about 27 dB from one end to the other.'},
  {id: 'flat', label: 'Flat', help: 'every bar at 1, so the bars show the sound as it is measured.'},
  {id: 'balanced', label: 'Balanced', help: 'lifts the treble by as much as music usually has less of it, so bass and treble get about as tall. ' +
    'It fits the range and the Bar aggregation that are set; press it again after you change them.'},
]);

// How loud music is along the range, in dB: [Hz, energy in an equal part of an octave]. Means
// of 200 songs, smoothed; above 6.4 kHz estimated (docs/benchmarks/2026-12-31-music-slope.md).
const MUSIC_LEVEL = Object.freeze([[100, 4], [400, 3], [800, 2], [1600, 0], [3200, -3], [6400, -8], [12800, -13], [25600, -18]]);
// What a bar reads less of it each octave, as a wider bar averages over more FFT bins. On a
// linear scale every bar holds as many, so all three ways are like the mean.
const WIDTH_LOSS = Object.freeze({mean: 3, max: 2, band_energy: 0});

function musicLevel(frequency, lossPerOctave) {
  const octaves = MUSIC_LEVEL.map(([hz]) => Math.log2(hz));
  return interp(Math.log2(frequency), octaves, MUSIC_LEVEL.map(([, db]) => db)) - lossPerOctave * Math.log2(frequency);
}

const SHAPE_POSITIONS = [0, 0.25, 0.5, 0.75, 1];

// The points of shape `id`, in the layer's `scale`, or null when the range isn't usable.
// The default is the field's own and comes from restoredPoints.
export function weightShape(id, scale, range, aggregation) {
  if (id === 'flat') return SHAPE_POSITIONS.map(position => ({position, weight: 1}));
  if (id !== 'balanced' || !(range?.[0] > 0 && range[1] > range[0])) return null;
  const loss = scale === 'linear' ? WIDTH_LOSS.mean : WIDTH_LOSS[aggregation] ?? WIDTH_LOSS.mean;
  const level = position => musicLevel(hzAt(position, ...range), loss);
  const points = SHAPE_POSITIONS.map(position =>
    ({position, weight: dragWeight(10 ** ((level(0.5) - level(position)) / 20))}));
  return convertPoints(points, range[0], range[1], 'log', scale);
}

// One press of the arrows: this much of the range, and this much weight.
const SHIFT_POSITION = 0.05;
const SHIFT_DB = 3;

// The weighting curve moved `steps` up and to the left, or below 0 down and to the right.
// What leaves the range is cut at its end, and the other end stays level. Weights stop at
// the graph's, and bars that are off stay off.
export function shiftWeights(points, steps) {
  const sorted = byPosition(points);
  const [places, weights] = [sorted.map(point => point.position), sorted.map(point => point.weight)];
  const by = steps * SHIFT_POSITION;
  const raise = 10 ** (steps * SHIFT_DB / 20);
  const moved = sorted.map(({position, weight}) => ({position: round3(position - by), weight}));
  const inside = moved.filter(({position}) => position > 0 && position < 1);
  for (const end of [0, 1]) {
    const beyond = end ? moved.some(({position}) => position >= 1) : moved.some(({position}) => position <= 0);
    if (beyond) inside.push({position: end, weight: interp(end + by, places, weights)});
  }
  return byPosition(inside).map(({position, weight}) => ({position, weight: dragWeight(weight * raise)}));
}
