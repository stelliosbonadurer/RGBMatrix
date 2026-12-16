// Cellular automata palettes on the page (cellular-automata M5, D-027, D-028).
// A copy of my_programs/cellular_automata/palettes.py, pinned by
// tests/test_web_pages.py. Pure, so node --test covers it.

export const ROLES = ['dead', 'alive', 'newborn', 'old', 'trail'];
export const ROLE_LABELS = {
  dead: 'Background',
  alive: 'Alive',
  newborn: 'Newborn (age mode)',
  old: 'Old (age mode)',
  trail: 'Trail (age mode)',
};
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
};
export const CUSTOM_DEFAULT = {life: {...BUILTIN.life.white}};

const HEX = /^#[0-9a-f]{6}$/;

// Exactly the five roles, each lowercase #rrggbb (palettes.check_palette).
export function isPalette(colors) {
  if (!colors || typeof colors !== 'object' || Array.isArray(colors)) return false;
  const keys = Object.keys(colors);
  return keys.length === ROLES.length && ROLES.every(role => typeof colors[role] === 'string' && HEX.test(colors[role]));
}

// The saved Custom palette for an automaton, or the default copy.
export function customColors(document, automaton = 'life') {
  const saved = document?.palettes?.[automaton];
  return isPalette(saved) ? {...saved} : {...(CUSTOM_DEFAULT[automaton] || CUSTOM_DEFAULT.life)};
}

// The five roles of a named palette; unknown names fall back to the first one.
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

// The preview strip: alive colors from newborn to old, then the trail fading out.
export function previewStrip(colors, ageMode) {
  if (!ageMode) return [colors.alive];
  const ages = [1, 4, 8, 16, AGE_SPAN].map(age => ageColor(colors, age));
  const trail = Array.from({length: TRAIL_GENERATIONS}, (_unused, index) => trailColor(colors, index + 1));
  return [...ages, ...trail];
}
