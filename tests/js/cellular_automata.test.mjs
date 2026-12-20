// Cellular automata's page rules (cellular-automata M2, A5).
import test from 'node:test';
import assert from 'node:assert/strict';

import {
  SEED_MAXIMUM,
  applyRules,
  createLiveController,
  createLivePanel,
  fieldActions,
  id,
  liveView,
  randomSeed,
} from '../../matrix_controller/static/js/programs/cellular_automata.js';

const defaults = {
  automaton: 'life',
  start: 'random',
  pattern: 'classic/glider',
  saved_pattern: '',
  rule: 'pattern',
  custom_rule: 'B3/S23',
  density: 30,
  seed: 0,
  speed: 10,
  palette: 'white',
};

test('the module answers for the registry id', () => {
  assert.equal(id, 'cellular_automata');
});

test('a random start hides the pattern and the custom rule', () => {
  const result = applyRules(defaults);
  assert.deepEqual([...result.hidden].sort(), ['ant_count', 'ant_rule', 'custom_rule', 'cyclic_colors', 'cyclic_neighborhood', 'cyclic_threshold', 'elementary_rule', 'pattern', 'saved_pattern', 'starter']);
  assert.match(result.help.rule, /Life/);
  assert.deepEqual(result.values, defaults);
  assert.equal(result.mst, false);
  assert.deepEqual(result.errors, {});
});

test('a library start hides density and seed and shows the pattern', () => {
  const result = applyRules({...defaults, start: 'library'});
  assert.deepEqual([...result.hidden].sort(), ['ant_count', 'ant_rule', 'custom_rule', 'cyclic_colors', 'cyclic_neighborhood', 'cyclic_threshold', 'density', 'elementary_rule', 'saved_pattern', 'seed', 'starter']);
  assert.match(result.help.rule, /pattern's own rule/);
});

test('the custom rule shows only for custom', () => {
  assert.ok(!applyRules({...defaults, rule: 'custom'}).hidden.has('custom_rule'));
  for (const rule of ['pattern', 'life', 'highlife', 'day-and-night', 'seeds', 'maze']) {
    assert.ok(applyRules({...defaults, rule}).hidden.has('custom_rule'), rule);
  }
  assert.equal(applyRules({...defaults, rule: 'life'}).help.rule, undefined);
});

test('the network settings show only while scanning is on', () => {
  for (const [on, name] of [false, true].flatMap(on => ['scan_interval', 'popup_seconds', 'forget_minutes', 'time_zone'].map(name => [on, name]))) {
    assert.equal(applyRules({...defaults, scan_network: on}).hidden.has(name), !on, name);
  }
  assert.ok(!applyRules({...defaults, scan_network: false}).hidden.has('scan_network'));
});

test('rules never change a value, so hidden choices are kept', () => {
  const values = {...defaults, start: 'library', seed: 77, density: 12, custom_rule: 'B36/S23'};
  assert.deepEqual(applyRules(values).values, values);
});

test('New seed is the one field action, on seed', () => {
  assert.deepEqual(Object.keys(fieldActions), ['seed']);
  assert.equal(fieldActions.seed.length, 1);
  assert.equal(fieldActions.seed[0].label, 'New seed');
  const value = fieldActions.seed[0].value();
  assert.ok(Number.isInteger(value) && value >= 0 && value <= SEED_MAXIMUM, String(value));
});

test('randomSeed covers the whole seed range', () => {
  assert.equal(SEED_MAXIMUM, 4294967295);
  assert.equal(randomSeed(array => array.fill(0)), 0);
  assert.equal(randomSeed(array => array.fill(SEED_MAXIMUM)), SEED_MAXIMUM);
  assert.equal(randomSeed(array => array.fill(123)), 123);
});

// Live controls (cellular-automata M3, A9 and A10).

const running = {visualization_id: 'cellular_automata', state: 'running', run_id: 7};
const snap = (state, run_id = 7) => ({run_id, revision: 1, state: {generation: 12, paused: false, reason: null, steps_back: 12, ...state}});

test('the live panel shows only while this program is the running one', () => {
  assert.equal(liveView(null, null).visible, false);
  assert.equal(liveView({...running, visualization_id: 'fft'}, snap()).visible, false);
  assert.equal(liveView({...running, state: 'stopped'}, snap()).visible, false);
  assert.equal(liveView(running, snap()).visible, true);
});

test('a random run that restarted shows how often and its seed', () => {
  assert.equal(liveView(running, snap({restarts: 0, seed: 5})).line, 'Generation 12 · playing · 12 steps back');
  assert.equal(liveView(running, snap({restarts: 1, seed: 99})).line, 'Generation 12 · playing · 12 steps back · restarted once, seed 99');
  assert.equal(liveView(running, snap({restarts: 3, seed: 7})).line, 'Generation 12 · playing · 12 steps back · restarted 3 times, seed 7');
});

test('before a snapshot of this run arrives, every button is disabled', () => {
  for (const snapshot of [null, snap({}, 6), {run_id: 7, state: {}}]) {
    const view = liveView(running, snapshot);
    assert.equal(view.line, 'Connecting to the run…');
    assert.ok(view.toggle.disabled && view.back.disabled && view.forward.disabled);
  }
});

test('playing offers only Pause (D-018)', () => {
  const view = liveView(running, snap());
  assert.equal(view.line, 'Generation 12 · playing · 12 steps back');
  assert.deepEqual(view.toggle, {label: 'Pause', action: 'pause', disabled: false});
  assert.equal(view.back.disabled, true);
  assert.equal(view.forward.disabled, true);
});

test('paused offers Play and both steps, and step back stops at the oldest', () => {
  let view = liveView(running, snap({paused: true, reason: 'user', steps_back: 1}));
  assert.equal(view.line, 'Generation 12 · paused · 1 step back');
  assert.deepEqual(view.toggle, {label: 'Play', action: 'play', disabled: false});
  assert.equal(view.back.disabled, false);
  assert.equal(view.forward.disabled, false);
  view = liveView(running, snap({paused: true, reason: 'still', steps_back: 0}));
  assert.equal(view.line, 'Generation 12 · paused: still board · 0 steps back');
  assert.equal(view.back.disabled, true);
  assert.equal(view.forward.disabled, false);
});

test('a request in flight disables every button', () => {
  const view = liveView(running, snap({paused: true}), {busy: true});
  assert.ok(view.toggle.disabled && view.back.disabled && view.forward.disabled);
});

function fakeApi(replies) {
  const calls = [];
  return {
    calls,
    runtime: async () => {
      calls.push(['runtime']);
      return replies.runtime();
    },
    runtimeAction: async (runId, revision, action, args) => {
      calls.push(['action', runId, revision, action, args]);
      return replies.action(action);
    },
  };
}

test('the controller polls while playing and stops once paused', async () => {
  let current = snap();
  const api = fakeApi({runtime: () => current, action: () => current});
  const controller = createLiveController({api});
  await controller.noticeStatus(running);
  assert.equal(controller.view().line, 'Generation 12 · playing · 12 steps back');
  current = snap({generation: 131, paused: true, reason: 'still', steps_back: 131});
  await controller.noticeStatus(running);
  assert.match(controller.view().line, /still board/);
  assert.equal(controller.noticeStatus(running), null);
  assert.equal(api.calls.length, 2);
});

test('an action sends the run id, no revision, and shows the reply at once', async () => {
  const api = fakeApi({
    runtime: () => snap(),
    action: action => snap({paused: true, reason: 'user', generation: action === 'step_back' ? 11 : 12}),
  });
  const changes = [];
  const controller = createLiveController({api, onChange: () => changes.push(controller.view().toggle?.disabled)});
  await controller.noticeStatus(running);
  await controller.act('pause');
  // M4: pausing asks for the frame in the same reply (D-023).
  assert.deepEqual(api.calls[1], ['action', 7, null, 'pause', {frame: true}]);
  assert.ok(changes.includes(true), 'busy while the request is in flight');
  await controller.act('step_back');
  assert.equal(controller.view().line, 'Generation 11 · paused · 12 steps back');
});

test('a failed action shows a message and reads the snapshot again', async () => {
  const api = fakeApi({
    runtime: () => snap({paused: true}),
    action: () => { throw new Error('pause before stepping'); },
  });
  const messages = [];
  const controller = createLiveController({api, onMessage: (text, tone) => messages.push([text, tone])});
  await controller.noticeStatus(running);
  await controller.act('step_forward');
  assert.deepEqual(messages, [['Could not step forward: pause before stepping', 'error']]);
  assert.deepEqual(api.calls.map(call => call[0]), ['runtime', 'action', 'runtime']);
  assert.match(controller.view().line, /paused/);
});

test('a poll that overlaps an action never overwrites its reply', async () => {
  let release;
  const api = fakeApi({
    runtime: () => new Promise(resolve => { release = () => resolve(snap({generation: 5})); }),
    action: () => snap({paused: true, generation: 40}),
  });
  const controller = createLiveController({api});
  const poll = controller.noticeStatus(running);
  await controller.act('pause');
  release();
  await poll;
  assert.match(controller.view().line, /^Generation 40 · paused/);
});

test('leaving the run clears the snapshot', async () => {
  const api = fakeApi({runtime: () => snap({paused: true}), action: () => snap()});
  const controller = createLiveController({api});
  await controller.noticeStatus(running);
  controller.noticeStatus({...running, state: 'stopped'});
  assert.equal(controller.view().visible, false);
  controller.noticeStatus({...running, run_id: 8});
  assert.equal(controller.view().line, 'Connecting to the run…');
});

test('the panel hook builds its element with the injected helper (A10)', () => {
  const made = [];
  const h = (tag, props = {}, ...children) => {
    const node = {tag, props, children, dataset: {}, hidden: false, listeners: {}, addEventListener(type, fn) { this.listeners[type] = fn; }};
    made.push(node);
    return node;
  };
  const panel = createLivePanel({api: fakeApi({runtime: () => snap(), action: () => snap()}), h, onMessage: () => {}});
  assert.equal(panel.element.tag, 'section');
  assert.equal(panel.element.props.hidden, true);
  assert.equal(typeof panel.noticeStatus, 'function');
  assert.equal(made.filter(node => node.tag === 'button').length, 3);
  panel.noticeStatus({...running, visualization_id: 'fft'});
  assert.equal(panel.element.hidden, true);
});

test('a failed action during a poll keeps that poll\'s reply', async () => {
  let release;
  const api = fakeApi({
    runtime: () => new Promise(resolve => { release = () => resolve(snap({paused: true, generation: 30})); }),
    action: () => { throw new Error('busy'); },
  });
  const controller = createLiveController({api});
  const poll = controller.noticeStatus(running);
  await controller.act('pause');
  release();
  await poll;
  assert.match(controller.view().line, /^Generation 30 · paused/);
});
