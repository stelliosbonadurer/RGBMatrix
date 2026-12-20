// Cellular automata's page rules (cellular-automata M2, D-013 to D-015). Pure,
// so node --test covers it; program.js applies the result to the form. The server
// still checks the custom rule on every launch.

import {fieldDetails} from './ca_about.js';
import {createPatternEditor} from './ca_editor.js';
import {ELEMENTARY, LANGTONS_ANT, NEIGHBORHOOD_SIZES, antRuleProblem, elementaryRuleProblem, patternNames} from './ca_board.js';
import {CUSTOM, allPaletteNames, customColors, hasAgeMode, paletteNames} from './ca_palettes.js';

export const id = 'cellular_automata';

export const SEED_MAXIMUM = 2 ** 32 - 1;

// The pattern editor, the live panel, and the form rules share this (M4). The
// editor registers itself as `editor`, the panel as `live`; `values` is the
// form's last draft and `savedDocument` the saved-pattern file as last loaded.
export const hub = {editor: null, live: null, values: null, savedDocument: null, selectAfterSave: null};

// A uniform seed in 0..2^32-1. `fill` is crypto.getRandomValues, replaceable in tests.
export function randomSeed(fill = array => crypto.getRandomValues(array)) {
  return fill(new Uint32Array(1))[0];
}

// D-013: a button beside the seed writes a fresh seed into the draft. program.js
// adds each action's button and treats its value as an edit.
export const fieldActions = {
  seed: [{label: 'New seed', value: () => randomSeed()}],
};

// D-024: the saved-pattern name is a menu of the saved names (program.js draws a
// string field named here as a select, with the choices `applyRules` returns).
export const choiceFields = ['saved_pattern'];

// D-028: the palette and age mode apply at once while this program runs.
// program.js calls `applyLive` when one changes: true when the run took it, false
// when nothing runs here (an ordinary draft edit then). They never count as
// changed since launch, and they follow the run's values (`onLiveValues`).
export const liveFields = ['palette', 'age_mode'];

// D-035: only while the form's automaton is the run's; otherwise the palette is
// another automaton's and the change is an ordinary draft edit.
export async function applyLive(values, shared = hub) {
  if (!shared.live) return false;
  const running = shared.live.runAutomaton?.();
  if (running && running !== automatonOf(shared)) return false;
  return shared.live.setPalette(values.palette, Boolean(values.age_mode));
}

const automatonOf = shared => shared.values?.automaton || 'life';
// The run's automaton when one reports it, else the form's (D-035).
const runAutomatonOf = shared => shared.live?.runAutomaton?.() || automatonOf(shared);
const sameJson = (a, b) => JSON.stringify(a) === JSON.stringify(b);

// The page's editor for the saved-pattern file (D-024 to D-026), which also
// holds the Custom palette (D-028).
export const fileEditors = {
  config: (snapshot, options) => createPatternEditor(snapshot, {...options, hub}),
};
export const fileText = {
  config: {
    noun: 'saved patterns and colors',
    saved: 'Saved patterns and colors updated on the Pi.',
    outsideChange: 'Saved patterns or colors were changed on another device.',
  },
};

// program.js passes each snapshot of a program file before it reruns the rules.
// Custom colors saved while a run shows them are sent to it at once.
export function noticeFile(name, snapshot, shared = hub) {
  if (name !== 'config') return;
  const before = shared.savedDocument;
  shared.savedDocument = snapshot.document;
  const automaton = runAutomatonOf(shared);
  if (before && !sameJson(customColors(before, automaton), customColors(snapshot.document, automaton))) {
    shared.live?.resendCustom?.();
  }
}

// The saved names to offer for an automaton; a running value no longer saved
// stays listed so it isn't silently changed.
export function savedChoices(document, automaton, current) {
  const names = patternNames(document, automaton);
  const choices = ['', ...names];
  if (current && !names.includes(current)) choices.push(current);
  return choices;
}

// The starts an automaton has no board for (rule_notation.check_start, D-034,
// D-037, D-048): the library is Life's, the starter circuits Wireworld's, one cell
// the 1-D rules', and Wireworld has no random start.
export function disabledStarts(automaton) {
  if (automaton === 'wireworld') return ['random', 'one-cell', 'library'];
  if (automaton === ELEMENTARY) return ['library', 'starter'];
  return automaton === 'life' ? ['one-cell', 'starter'] : ['one-cell', 'library', 'starter'];
}

// Life's disabled starter needs no note (M7 review); the others say why theirs are off.
const START_HELP = {
  life: undefined,
  wireworld: 'Wireworld starts from a starter circuit or a pattern you drew; random and library starts are for the other automata.',
  [ELEMENTARY]: 'One cell lights the middle of the first row; random fills the first row at the density. Library patterns are 2-D Life patterns.',
};
const OTHER_START_HELP = 'Library patterns are Life patterns; draw your own in the pattern editor.';

// Shows only the fields the chosen automaton, start, and rule use (D-014, D-015,
// D-024, D-032 to D-034, D-037, D-043, D-047, D-048). Hidden values are kept and still sent; the
// program ignores them. Another automaton's palettes and starts are disabled, and
// a draft on one of them moves to the automaton's first choice (Wireworld's
// starter, the others' random start). `details` are the longer fold-out texts
// (ca_about.js), which follow the automaton.
export function applyRules(values, _previousMst, shared = hub) {
  const next = {...values};
  const automaton = next.automaton || 'life';
  const life = automaton === 'life';
  const wireworld = automaton === 'wireworld';
  const ant = automaton === LANGTONS_ANT;
  const elementary = automaton === ELEMENTARY;
  const palettes = paletteNames(automaton);
  if (next.palette !== undefined && !palettes.includes(next.palette)) {
    // Back on the run's automaton, its palette (the live baseline), not the first (M6 review).
    const run = shared.live?.state?.();
    next.palette = run?.automaton === automaton && palettes.includes(run.palette) ? run.palette : palettes[0];
  }
  // A bad turn rule left behind on another automaton would still be sent and
  // refused (M8 review): it goes back to the default.
  if (!ant && next.ant_rule !== undefined && antRuleProblem(next.ant_rule)) next.ant_rule = 'RL';
  // The same for a rule number out of range (the registry checks it on every launch).
  if (!elementary && next.elementary_rule !== undefined && elementaryRuleProblem(next.elementary_rule)) next.elementary_rule = 30;
  const startsOff = disabledStarts(automaton);
  if (next.start !== undefined && startsOff.includes(next.start)) next.start = wireworld ? 'starter' : 'random';
  const select = shared.selectAfterSave;
  if (select) {
    shared.selectAfterSave = null;
    if (patternNames(shared.savedDocument, next.automaton).includes(select)) {
      next.start = 'saved';
      next.saved_pattern = select;
    }
  }
  shared.values = next;
  shared.editor?.noticeValues?.();
  const hidden = new Set();
  const start = next.start;
  if (start !== 'random') {
    hidden.add('density');
    hidden.add('seed');
  }
  // Langton's Ant starts on an empty board; the seed places ants after the first.
  if (automaton === 'cyclic' || ant) hidden.add('density');
  if (ant && Number(next.ant_count) <= 1) hidden.add('seed');
  // The ant count is the random start's; a saved pattern brings its own ants.
  if (!ant) hidden.add('ant_rule');
  if (!ant || start !== 'random') hidden.add('ant_count');
  if (!elementary) hidden.add('elementary_rule');
  if (start !== 'library') hidden.add('pattern');
  if (start !== 'starter') hidden.add('starter');
  if (start !== 'saved') hidden.add('saved_pattern');
  if (!life || next.rule !== 'custom') hidden.add('custom_rule');
  if (!life) hidden.add('rule');
  if (automaton !== 'cyclic') {
    for (const name of ['cyclic_colors', 'cyclic_threshold', 'cyclic_neighborhood']) hidden.add(name);
  }
  if (!hasAgeMode(automaton)) hidden.add('age_mode');
  if (next.scan_network === false) {
    for (const name of ['scan_interval', 'popup_seconds', 'forget_minutes', 'time_zone']) hidden.add(name);
  }
  const help = {};
  if (life && next.rule === 'pattern') {
    help.rule = start === 'library'
      ? "Uses the library pattern's own rule."
      : start === 'saved'
        ? "Uses the saved pattern's own rule."
        : 'A random start has no pattern, so this runs Life (B3/S23).';
  }
  const errors = {};
  if (ant) {
    const problem = antRuleProblem(next.ant_rule);
    if (problem) errors.ant_rule = problem;
    if (start === 'random') {
      help.ant_count = Number(next.ant_count) > 1
        ? 'The first ant starts in the middle facing up; the seed places the others.'
        : 'One ant in the middle of an empty board, facing up: the classic start.';
    }
  }
  if (elementary) {
    const problem = elementaryRuleProblem(next.elementary_rule);
    if (problem) errors.elementary_rule = problem;
  }
  if (automaton === 'cyclic') {
    const size = NEIGHBORHOOD_SIZES[next.cyclic_neighborhood];
    if (size && Number(next.cyclic_threshold) > size) {
      errors.cyclic_threshold = `At most ${size} with ${next.cyclic_neighborhood === 'moore' ? 'Moore' : 'von Neumann'} neighbors.`;
    }
  }
  const disabledChoices = {
    palette: allPaletteNames().filter(name => !palettes.includes(name)),
    start: startsOff,
  };
  const startHelp = automaton in START_HELP ? START_HELP[automaton] : OTHER_START_HELP;
  if (startHelp) help.start = startHelp;
  if (start === 'starter') help.starter = 'Load it in the pattern editor below to change it or draw your own.';
  const choices = {saved_pattern: savedChoices(shared.savedDocument, next.automaton, next.saved_pattern)};
  if (start === 'saved' && !next.saved_pattern) {
    errors.saved_pattern = choices.saved_pattern.length > 1
      ? 'Choose a saved pattern.'
      : 'No saved patterns yet. Draw one in the pattern editor below and save it.';
  }
  if (start === 'saved') {
    help.saved_pattern = 'Patterns you saved in the pattern editor below.';
  }
  return {values: next, mst: false, hidden, disabledChoices, errors, help, choices, details: fieldDetails(next)};
}

// Live controls (cellular-automata M3, D-017 to D-019). program.js calls
// `createLivePanel` once and `noticeStatus` after each status it reads. The panel
// shows only while this program is the running one. While playing it reads the
// run's snapshot on the page's poll; while paused the last action's reply is
// exact, so it doesn't poll. Steps work only while paused (D-018).
//
// M4 (D-023): a paused run's frame is in the pattern editor. Play and Step
// forward send unsent edits first (`set_frame`); Step back is disabled while
// there are any; pausing and stepping ask for the frame in the same reply.

const stepWord = count => `${count} step${count === 1 ? '' : 's'}`;

function runningHere(status) {
  return status?.visualization_id === id && status?.state === 'running';
}

// The snapshot's state, when it belongs to the run `status` names.
function stateFor(status, snapshot) {
  if (!runningHere(status) || !snapshot || String(snapshot.run_id) !== String(status.run_id)) return null;
  const state = snapshot.state;
  return state && Number.isInteger(state.generation) ? state : null;
}

// What the panel shows. Pure, for node --test.
export function liveView(status, snapshot, {busy = false, unsentEdit = false} = {}) {
  if (!runningHere(status)) return {visible: false};
  const state = stateFor(status, snapshot);
  if (!state) {
    return {
      visible: true,
      line: 'Connecting to the run…',
      toggle: {label: 'Pause', action: 'pause', disabled: true},
      back: {disabled: true},
      forward: {disabled: true},
    };
  }
  const paused = Boolean(state.paused);
  const mode = !paused ? 'playing' : state.reason === 'still' ? 'paused: still board' : 'paused';
  const edited = state.edited ? ' (edited)' : '';
  const unsent = paused && unsentEdit ? ' · unsent edit' : '';
  // A random start that looped or emptied restarted with a new seed (cycles.py).
  const restarts = state.restarts > 0
    ? ` · restarted ${state.restarts === 1 ? 'once' : `${state.restarts} times`}, seed ${state.seed}`
    : '';
  return {
    visible: true,
    line: `Generation ${state.generation}${edited} · ${mode} · ${stepWord(state.steps_back)} back${restarts}${unsent}`,
    toggle: paused
      ? {label: 'Play', action: 'play', disabled: busy}
      : {label: 'Pause', action: 'pause', disabled: busy},
    back: {disabled: busy || !paused || state.steps_back <= 0 || unsentEdit},
    forward: {disabled: busy || !paused},
  };
}

const keyOf = snapshot => `${snapshot.run_id}:${snapshot.revision}`;
const SENDS_EDIT = new Set(['play', 'step_forward']);

// The panel's state and requests, without the DOM. `api` is api.js's object.
export function createLiveController({api, onChange = () => {}, onMessage = () => {}, onLiveValues = () => {}, shared = hub}) {
  let status = null;
  let snapshot = null;
  let busy = false;
  let fetching = false;
  let actions = 0; // a reply to an older read never overwrites a newer action's

  const unsentEdit = () => Boolean(shared.editor?.unsentFrame());

  // `liveValues: false` for a poll that may predate a palette change in flight:
  // its palette could put the field back for a moment (M5 review).
  function tellEditor(reply, {liveValues = true} = {}) {
    shared.editor?.noticeReply(reply);
    const state = reply?.state;
    if (liveValues && state && typeof state.palette === 'string') {
      onLiveValues({palette: state.palette, age_mode: Boolean(state.age_mode)});
    }
  }

  let paletteSends = 0; // set_palette requests started
  let palettesInFlight = 0;

  // D-028: a color change works playing or paused and leaves the revision as it
  // is, so it never waits on, or spoils, a step or an edit.
  async function setPalette(palette, ageMode) {
    if (!runningHere(status)) return false;
    const args = {palette, age_mode: ageMode};
    if (palette === CUSTOM) args.colors = customColors(shared.savedDocument, runAutomatonOf(shared));
    actions += 1;
    paletteSends += 1;
    palettesInFlight += 1;
    let reply;
    try {
      reply = await api.runtimeAction(status.run_id, null, 'set_palette', args);
    } finally {
      palettesInFlight -= 1;
    }
    // Only a reply for the run shown now, and no older than what is shown: a
    // step's reply may have come back first (M5 review).
    if (stateFor(status, reply) && (!snapshot || !(reply.revision < snapshot.revision))) {
      snapshot = reply;
      tellEditor(reply);
    }
    onChange();
    return true;
  }

  // A paused run whose frame the editor doesn't hold yet (a page opened while
  // paused, or a still board found by polling).
  async function loadFrame() {
    const state = stateFor(status, snapshot);
    if (!state?.paused || !shared.editor || shared.editor.frameKey() === keyOf(snapshot) || busy) return;
    busy = true;
    onChange();
    try {
      snapshot = await api.runtimeAction(status.run_id, null, 'get_frame', {});
      tellEditor(snapshot);
    } catch (error) {
      onMessage(`Could not load the paused board: ${error.message}`, 'error');
      shared.editor?.noticeFrameError?.(error.message);
    } finally {
      busy = false;
      onChange();
    }
  }

  async function fetchSnapshot() {
    if (fetching || busy) return;
    fetching = true;
    const started = actions;
    const palettesAtStart = paletteSends;
    const paletteWasInFlight = palettesInFlight > 0;
    try {
      const reply = await api.runtime();
      // An older read still fills in after a failed action cleared the snapshot.
      if (!busy && (started === actions || !snapshot)) snapshot = reply;
    } catch (_error) {
      // Not connected yet, or the run ended; the next poll asks again.
    } finally {
      fetching = false;
      onChange();
    }
    if (stateFor(status, snapshot)) {
      const current = !paletteWasInFlight && palettesInFlight === 0 && paletteSends === palettesAtStart;
      tellEditor(snapshot, {liveValues: current});
      await loadFrame();
    }
  }

  const controller = {
    view: () => liveView(status, snapshot, {busy, unsentEdit: unsentEdit()}),
    busy: () => busy,
    redraw: () => onChange(),
    state: () => stateFor(status, snapshot),
    // The run's automaton: its snapshot's, else its launch parameters' before the
    // first snapshot (M6 review); undefined when nothing runs here.
    runAutomaton: () => stateFor(status, snapshot)?.automaton || (runningHere(status) ? status.parameters?.automaton : undefined),
    setPalette,
    // The saved Custom colors changed: a run showing them gets the new ones.
    async resendCustom() {
      const state = stateFor(status, snapshot);
      if (state?.palette !== CUSTOM) return;
      try {
        await setPalette(CUSTOM, Boolean(state.age_mode));
      } catch (error) {
        onMessage(`Could not send the new colors to the run: ${error.message}`, 'error');
      }
    },
    // Returns the fetch it started, if any, so tests can wait for it.
    noticeStatus(next) {
      status = next;
      let fetch = null;
      if (!runningHere(status)) {
        snapshot = null;
        shared.editor?.noticeStopped();
      } else {
        const state = stateFor(status, snapshot);
        if (!state || !state.paused) fetch = fetchSnapshot();
      }
      onChange();
      return fetch;
    },
    async act(action) {
      if (busy || !runningHere(status)) return;
      busy = true;
      actions += 1;
      onChange();
      let step = action;
      try {
        const rows = SENDS_EDIT.has(action) ? shared.editor?.unsentFrame() : null;
        if (rows) {
          step = 'set_frame';
          // Langton's ants go with the rows (D-042); other automata have none.
          const ants = shared.editor.unsentAnts?.();
          // The revision of the frame that was edited: refused if another
          // device has acted since (M4 review).
          snapshot = await api.runtimeAction(status.run_id, shared.editor.frameRevision(), 'set_frame', ants ? {rows, ants} : {rows});
          tellEditor(snapshot);
          step = action;
        }
        snapshot = await api.runtimeAction(status.run_id, null, action, action === 'play' ? {} : {frame: true});
        tellEditor(snapshot);
      } catch (error) {
        const what = step === 'set_frame' ? 'send your edit' : action.replace('_', ' ');
        const conflict = step === 'set_frame' && (error.code === 'revision_conflict' || error.status === 409);
        onMessage(conflict
          ? 'Your edit was not sent: the run changed on another device. The board now shows its current frame.'
          : `Could not ${what}: ${error.message}`, 'error');
        snapshot = null; // read it again rather than show a guess
      } finally {
        busy = false;
        onChange();
      }
      if (!snapshot) await fetchSnapshot();
    },
  };
  shared.live = controller;
  return controller;
}

// The DOM around the controller. `h` is ui.js's element helper, passed in so this
// module stays importable by node --test.
export function createLivePanel({api, h, onMessage, onLiveValues}) {
  const line = h('p', {className: 'meta', 'aria-live': 'polite'});
  const back = h('button', {type: 'button', className: 'button small secondary', 'aria-label': 'Step back one generation'}, '⏮ Step back');
  const toggle = h('button', {type: 'button', className: 'button small primary'}, 'Pause');
  const forward = h('button', {type: 'button', className: 'button small secondary', 'aria-label': 'Step forward one generation'}, 'Step forward ⏭');
  const element = h('section', {className: 'panel live-controls', 'aria-labelledby': 'live-controls-title', hidden: true},
    h('h2', {className: 'section-title', id: 'live-controls-title'}, 'Live controls'),
    line,
    h('div', {className: 'live-buttons'}, back, toggle, forward),
  );
  const draw = () => {
    const view = controller.view();
    element.hidden = !view.visible;
    if (!view.visible) return;
    line.textContent = view.line;
    toggle.textContent = view.toggle.label;
    toggle.dataset.action = view.toggle.action;
    toggle.disabled = view.toggle.disabled;
    back.disabled = view.back.disabled;
    forward.disabled = view.forward.disabled;
  };
  const controller = createLiveController({api, onChange: draw, onMessage, onLiveValues});
  toggle.addEventListener('click', () => controller.act(toggle.dataset.action));
  back.addEventListener('click', () => controller.act('step_back'));
  forward.addEventListener('click', () => controller.act('step_forward'));
  return {element, noticeStatus: next => controller.noticeStatus(next)};
}
