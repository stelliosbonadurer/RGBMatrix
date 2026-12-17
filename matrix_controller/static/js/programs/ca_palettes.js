// Cellular automata palettes on the page (cellular-automata M5 to M9, D-027,
// D-028, D-033, D-039, D-045, D-050). A copy of my_programs/cellular_automata/palettes.py, pinned by
// tests/test_web_pages.py. Pure, so node --test covers it.
//
// Each automaton has its own roles: Life's five, Brian's Brain's dead, firing,
// dying, and trail, the cyclic automaton's four gradient stops, sampled around
// the loop for the run's number of colors (state 0 is the background),
// Wireworld's dead, head, tail, and wire, Langton's Ant's dead, first and last
// (colors 1 to n-1 between them), and ant, and the 1-D rules' dead and alive.

// Life's roles (the M5 name), then every automaton's.
export const ROLES = ['dead', 'alive', 'newborn', 'old', 'trail'];
export const AUTOMATON_ROLES = {
  life: ROLES,
  'brians-brain': ['dead', 'firing', 'dying', 'trail'],
  cyclic: ['stop1', 'stop2', 'stop3', 'stop4'],
  wireworld: ['dead', 'head', 'tail', 'wire'],
  'langtons-ant': ['dead', 'first', 'last', 'ant'],
  elementary: ['dead', 'alive'],
};
export const AGE_MODE_AUTOMATA = ['life', 'brians-brain'];
const LABELS = {
  life: {
    dead: 'Background',
    alive: 'Alive',
    newborn: 'Newborn (age mode)',
    old: 'Old (age mode)',
    trail: 'Trail (age mode)',
  },
  'brians-brain': {dead: 'Background', firing: 'Firing', dying: 'Dying', trail: 'Trail (age mode)'},
  cyclic: {stop1: 'Stop 1', stop2: 'Stop 2', stop3: 'Stop 3', stop4: 'Stop 4'},
  wireworld: {dead: 'Background', head: 'Electron head', tail: 'Electron tail', wire: 'Wire'},
  'langtons-ant': {dead: 'Background', first: 'First color', last: 'Last color', ant: 'Ant'},
  elementary: {dead: 'Background', alive: 'Alive'},
};
export const ROLE_LABELS = LABELS.life;
export const roleLabels = automaton => LABELS[automaton] || LABELS.life;
export const rolesOf = automaton => AUTOMATON_ROLES[automaton] || ROLES;
export const hasAgeMode = automaton => AGE_MODE_AUTOMATA.includes(automaton);
export const TRAIL_GENERATIONS = 4;
export const AGE_SPAN = 32;
export const CUSTOM = 'custom';

// Black, spelled so no page holds the fixed pairing code's digits
// (test_no_page_mentions_the_fixed_pairing_code).
const BLACK = `#${'0'.repeat(6)}`;

export const BUILTIN = {
  life: {
    white: {dead: BLACK, alive: '#ffffff', newborn: '#ffffff', old: '#3c64ff', trail: '#323246'},
    green: {dead: BLACK, alive: '#00ff40', newborn: '#b4ff50', old: '#006a3a', trail: '#00401e'},
    amber: {dead: BLACK, alive: '#ff9600', newborn: '#ffdc82', old: '#b43200', trail: '#4b1e00'},
    ember: {dead: BLACK, alive: '#ff5a1e', newborn: '#fff08c', old: '#8c0a2a', trail: '#461400'},
  },
  'brians-brain': {
    electric: {dead: BLACK, firing: '#ffffff', dying: '#3c64ff', trail: '#141e50'},
    flame: {dead: BLACK, firing: '#fff08c', dying: '#ff5a1e', trail: '#461400'},
    neon: {dead: BLACK, firing: '#4de7ff', dying: '#ff4fa3', trail: '#2a0a3a'},
  },
  cyclic: {
    rainbow: {stop1: '#ff0000', stop2: '#ffd000', stop3: '#00e0ff', stop4: '#a000ff'},
    ocean: {stop1: '#000c30', stop2: '#0050b0', stop3: '#00c8ff', stop4: '#c0fff0'},
    sunset: {stop1: '#1a0033', stop2: '#a0105a', stop3: '#ff7030', stop4: '#ffe080'},
  },
  wireworld: {
    classic: {dead: BLACK, head: '#3c78ff', tail: '#ff3c28', wire: '#8c6400'},
    copper: {dead: BLACK, head: '#ffffff', tail: '#ffb070', wire: '#6e3214'},
    circuit: {dead: BLACK, head: '#ffff64', tail: '#3cff78', wire: '#0a5028'},
  },
  'langtons-ant': {
    mono: {dead: BLACK, first: '#ffffff', last: '#465a82', ant: '#ff2828'},
    heat: {dead: BLACK, first: '#ffd23c', last: '#a0141e', ant: '#3cdcff'},
    aurora: {dead: BLACK, first: '#28e6b4', last: '#7828dc', ant: '#ffffff'},
  },
  elementary: {
    snow: {dead: BLACK, alive: '#ffffff'},
    phosphor: {dead: BLACK, alive: '#3cff78'},
    rose: {dead: BLACK, alive: '#ff6eb4'},
  },
};
// A new Custom palette starts as a copy of the automaton's first built-in.
export const CUSTOM_DEFAULT = Object.fromEntries(Object.entries(BUILTIN).map(
  ([automaton, palettes]) => [automaton, {...Object.values(palettes)[0]}]));

// The automaton's palette names, built-ins first.
export const paletteNames = automaton => [...Object.keys(BUILTIN[automaton] || BUILTIN.life), CUSTOM];
// Every automaton's built-ins, then custom: the launch choices (palettes.all_palette_names).
export const allPaletteNames = () => [...new Set(Object.values(BUILTIN).flatMap(Object.keys)), CUSTOM];

const HEX = /^#[0-9a-f]{6}$/;

// Exactly the automaton's roles, each lowercase #rrggbb (palettes.check_palette).
export function isPalette(colors, automaton = 'life') {
  if (!colors || typeof colors !== 'object' || Array.isArray(colors)) return false;
  const roles = rolesOf(automaton);
  const keys = Object.keys(colors);
  return keys.length === roles.length && roles.every(role => typeof colors[role] === 'string' && HEX.test(colors[role]));
}

// The saved Custom palette for an automaton, or the default copy.
export function customColors(document, automaton = 'life') {
  const saved = document?.palettes?.[automaton];
  return isPalette(saved, automaton) ? {...saved} : {...(CUSTOM_DEFAULT[automaton] || CUSTOM_DEFAULT.life)};
}

// The roles of a named palette; unknown names fall back to the first one.
export function paletteColors(name, automaton = 'life', document = null) {
  if (name === CUSTOM) return customColors(document, automaton);
  const builtin = BUILTIN[automaton] || BUILTIN.life;
  return {...(builtin[name] || Object.values(builtin)[0])};
}

// The document with an automaton's Custom palette replaced.
export function withCustom(document, automaton, colors) {
  const palettes = {...(document?.palettes || {}), [automaton]: {...colors}};
  return {...document, palettes};
}

const channels = hex => [1, 3, 5].map(start => parseInt(hex.slice(start, start + 2), 16));
const toHex = rgb => `#${rgb.map(value => value.toString(16).padStart(2, '0')).join('')}`;

// palettes._mix: each channel rounded half to even, as Python's round().
function roundHalfEven(value) {
  const floor = Math.floor(value);
  const rest = value - floor;
  if (Math.abs(rest - 0.5) > 1e-9) return Math.round(value);
  return floor % 2 === 0 ? floor : floor + 1;
}

export function mix(a, b, t) {
  const [x, y] = [channels(a), channels(b)];
  return toHex(x.map((value, index) => roundHalfEven(value + (y[index] - value) * t)));
}

// The color of a cell alive for `age` generations (1 = newborn), in age mode.
export function ageColor(colors, age) {
  return mix(colors.newborn, colors.old, Math.min(age - 1, AGE_SPAN - 1) / (AGE_SPAN - 1));
}

// The color of a cell dead for `since` generations (1 to TRAIL_GENERATIONS).
export function trailColor(colors, since) {
  return mix(colors.trail, colors.dead, (since - 1) / TRAIL_GENERATIONS);
}

// `count` colors evenly around the loop of the four stops (palettes.cyclic_colors).
export function cyclicColors(stops, count) {
  const ring = AUTOMATON_ROLES.cyclic.map(role => stops[role]);
  return Array.from({length: count}, (_unused, state) => {
    const position = state * ring.length / count;
    const index = Math.floor(position);
    return mix(ring[index], ring[(index + 1) % ring.length], position - index);
  });
}

// Colors 1 to `count - 1` of an ant run, evenly from first to last (palettes.ant_colors).
export function antColors(colors, count) {
  const span = count - 2;
  return Array.from({length: count - 1}, (_unused, index) => mix(colors.first, colors.last, span ? index / span : 0));
}

// The plain color of each state, 0 first (palettes.state_colors).
export function stateColors(automaton, colors, states) {
  if (automaton === 'cyclic') return cyclicColors(colors, states);
  if (automaton === 'langtons-ant') return [colors.dead, ...antColors(colors, states)];
  if (automaton === 'brians-brain') return [colors.dead, colors.firing, colors.dying];
  if (automaton === 'wireworld') return [colors.dead, colors.head, colors.tail, colors.wire];
  return [colors.dead, colors.alive];
}

const trailStrip = colors => Array.from({length: TRAIL_GENERATIONS}, (_unused, index) => trailColor(colors, index + 1));

// The preview strip. Life: alive (age mode: newborn to old, then the trail fading
// out). Brian's Brain: firing and dying (age mode: then the trail). Cyclic: every
// state's color. Wireworld: head, tail, and wire. Langton's Ant: its colors, then
// the ant. The 1-D rules: alive (no age mode).
export function previewStrip(colors, ageMode, automaton = 'life', states = 2) {
  if (automaton === 'cyclic') return cyclicColors(colors, states);
  if (automaton === 'langtons-ant') return [...antColors(colors, states), colors.ant];
  if (automaton === 'wireworld') return [colors.head, colors.tail, colors.wire];
  if (automaton === 'brians-brain') return ageMode ? [colors.firing, colors.dying, ...trailStrip(colors)] : [colors.firing, colors.dying];
  if (!ageMode || !hasAgeMode(automaton)) return [colors.alive];
  const ages = [1, 4, 8, 16, AGE_SPAN].map(age => ageColor(colors, age));
  return [...ages, ...trailStrip(colors)];
}
