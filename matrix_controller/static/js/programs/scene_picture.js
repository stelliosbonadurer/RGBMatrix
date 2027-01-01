// A small picture of a scene for the Library: its layers in their colors, drawn from their settings on
// a sound that is made up, so it's what the scene is like and not what the panel shows now. No DOM here.

export const SIZE = 64;

// A chord with a beat under it: [Hz, how loud, how wide in octaves].
const SOUND = [[70, 0.95, 0.5], [165, 0.5, 0.35], [330, 0.75, 0.3], [660, 0.5, 0.3], [1300, 0.62, 0.35], [2600, 0.34, 0.5], [6000, 0.22, 0.7]];
const levelAt = hz => Math.min(1, 0.06 + SOUND.reduce((sum, [at, loud, width]) =>
  sum + loud * Math.exp(-((Math.log2(hz / at) / width) ** 2)), 0));

const clamp = (value, low, high) => Math.max(low, Math.min(high, value));

// The color of a theme's stops at a place from 0 to 1.
export function colorAt(stops, place) {
  if (!stops.length) return [90, 98, 120];
  const next = stops.findIndex(({position}) => position >= place);
  if (next <= 0) return stops.at(next).color;
  const [one, other] = [stops[next - 1], stops[next]];
  const part = (place - one.position) / (other.position - one.position || 1);
  return one.color.map((channel, index) => channel + (other.color[index] - channel) * part);
}

// The same numbers each time, from a text.
function dice(text) {
  let state = [...text].reduce((sum, character) => (sum * 31 + character.codePointAt(0)) >>> 0, 7);
  return () => {
    state = (Math.imul(state, 1664525) + 1013904223) >>> 0;
    return state / 2 ** 32;
  };
}

function bars(put, {settings}, colors) {
  const {min_freq: low, max_freq: high} = settings;
  for (let x = 0; x < SIZE; x += 1) {
    const at = settings.frequency_scale === 'linear' ? low + (high - low) * x / (SIZE - 1) : low * (high / low) ** (x / (SIZE - 1));
    const height = Math.round(levelAt(at) * SIZE * 0.86);
    for (let y = 0; y < height; y += 1) put(x, SIZE - 1 - y, colorAt(colors[0] ?? [], y / (SIZE - 1)));
  }
}

const SCALE = [9, 0, 0, 0, 7, 0, 0, 8, 0, 0, 0, 0]; // how long ago each note, C to B, was hit: 9 is now
// A staff step up from C2, and how far from the right, for some notes of a tune.
const TUNE = [[7, 44], [21, 44], [23, 36], [25, 28], [23, 20], [5, 12], [19, 12], [22, 4]];
function notes(put, {settings}, colors) {
  const stops = colors[0] ?? [];
  const colorOf = note => colorAt(stops, (note + 0.5) / 12);
  const fill = (left, top, width, height, color) => {
    for (let dot = 0; dot < width * height; dot += 1) put(left + dot % width, top + Math.floor(dot / width), color);
  };
  const rest = color => color.map(channel => channel * settings.rest_brightness);
  if (settings.display === 'bars') {
    SCALE.forEach((recent, note) => {
      const height = 6 + recent * 5;
      fill(2 + note * 5, SIZE - height, 4, height, colorOf(note));
    });
  } else if (settings.display === 'staff') {
    for (const step of [4, 6, 8, 10, 12, 16, 18, 20, 22, 24]) fill(0, 61 - 2 * step, SIZE, 1, rest([255, 255, 255]));
    for (const [step, right] of TUNE) {
      const color = colorOf([0, 2, 4, 5, 7, 9, 11][step % 7]);
      fill(SIZE - right - 4, 60 - 2 * step, 4, 3, color);
      fill(SIZE - right - 1, 53 - 2 * step, 1, 8, color);
    }
  } else {
    SCALE.forEach((recent, note) => {
      const [left, top] = [(note % 4) * 16, Math.floor(note / 4) * 21];
      const color = colorOf(note);
      if (recent) fill(left, top, 15, 20, color.map(channel => channel * (recent / 9) ** 3));
      const letter = recent ? [0, 0, 0] : rest(color);
      [...LETTERS['CCDDEFFGGAAB'[note]]].forEach((on, index) => {
        if (on === '1') fill(left + 4 + index % 3 * 2, top + 5 + Math.floor(index / 3) * 2, 2, 2, letter);
      });
    });
  }
}

function cells(put, layer, colors) {
  const roll = dice(layer.name);
  const size = Number(layer.settings.cell_size) || 1;
  for (let patch = 0; patch < 14; patch += 1) {
    const color = colorAt(colors[patch % colors.length] ?? [], 0.35 + roll() * 0.6);
    const [left, top] = [roll() * SIZE, roll() * SIZE];
    for (let cell = 0; cell < 26; cell += 1) {
      const [x, y] = [left, top].map(at => Math.floor((at + (roll() + roll() - 1) * 11) / size) * size);
      for (let dot = 0; dot < size * size; dot += 1) put(x + dot % size, y + Math.floor(dot / size), color);
    }
  }
}

// Where something of this size goes.
const placed = ({horizontal, vertical}, width, height) => [
  {left: 1, right: SIZE - width - 1}[horizontal] ?? Math.round((SIZE - width) / 2),
  {top: 1, bottom: SIZE - height - 1}[vertical] ?? Math.round((SIZE - height) / 2)];

const DIGITS = {1: '010110010010111', 0: '111101101101111', ':': '000010000010000', 4: '101101111001001', 2: '111001111100111'};
const LETTERS = {C: '011100100100011', D: '110101101101110', E: '111100110100111', F: '111100110100100', G: '011100101101011',
  A: '010101111101101', B: '110101110101110'};
const INKS = {orange: [255, 140, 40], green: [70, 220, 90], blue: [70, 120, 255], red: [255, 70, 60], yellow: [255, 220, 60],
  lime: [170, 255, 60], cyan: [60, 225, 255], purple: [170, 90, 255], pink: [255, 110, 190]};
function clock(put, {settings}) {
  const size = {small: 1, medium: 2, large: 3}[settings.size] ?? 2;
  const [left, top] = placed(settings, 19 * size, 5 * size);
  [...'10:42'].forEach((digit, place) => [...DIGITS[digit]].forEach((on, index) => {
    for (let dot = 0; on === '1' && dot < size * size; dot += 1) {
      put(left + (place * 4 + index % 3) * size + dot % size, top + Math.floor(index / 3) * size + Math.floor(dot / size), INKS[settings.color] ?? [255, 255, 255]);
    }
  }));
}

const COVER = [[196, 92, 74], [232, 168, 84], [58, 86, 110], [34, 44, 66]]; // no cover in particular
function cover(put, {settings}) {
  const size = {full: SIZE, large: 48, medium: 32, small: 24}[settings.size] ?? SIZE;
  const [left, top] = size === SIZE ? [0, 0] : placed(settings, size, size);
  for (let y = 0; y < size; y += 1) {
    for (let x = 0; x < size; x += 1) {
      const [across, down] = [x / size, y / size];
      const sun = Math.hypot(across - 0.62, down - 0.38) < 0.2;
      put(left + x, top + y, COVER[sun ? 1 : down > 0.62 + 0.12 * Math.sin(across * 7) ? 3 : down > 0.45 ? 2 : 0]);
    }
  }
}

const DRAW = {'current-bars': bars, notes, 'music-automata': cells, clock, 'album-art': cover};

// `layers` are a scene's with its links followed, the bottom one first; `colorsOf(layer)` lists the
// stops of the themes that it shows. The reply is SIZE x SIZE pixels of RGBA, for a canvas.
export function pictureOf(layers, colorsOf) {
  const pixels = new Uint8ClampedArray(SIZE * SIZE * 4);
  for (let at = 3; at < pixels.length; at += 4) pixels[at] = 255;
  for (const layer of layers) {
    if (!layer.visible) continue;
    const bright = clamp(layer.settings.brightness ?? 1, 0, 1);
    DRAW[layer.layer_type]?.((x, y, color) => {
      if (x < 0 || y < 0 || x >= SIZE || y >= SIZE) return;
      color.forEach((channel, index) => { pixels[(y * SIZE + x) * 4 + index] = channel * bright; });
    }, layer, colorsOf(layer));
  }
  return pixels;
}
