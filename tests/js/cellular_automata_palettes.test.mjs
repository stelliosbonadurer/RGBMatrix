// Cellular automata palettes on the page (cellular-automata M5, B1 to B4; D-027,
// D-028). The palette values themselves are pinned to the program by
// tests/test_web_pages.py.
import test from 'node:test';
import assert from 'node:assert/strict';

import * as palettes from '../../matrix_controller/static/js/programs/ca_palettes.js';
import {rebaseDraft} from '../../matrix_controller/static/js/programs/ca_editor.js';
import {
  applyLive,
  createLiveController,
  liveFields,
  noticeFile,
} from '../../matrix_controller/static/js/programs/cellular_automata.js';

const CUSTOM = {dead: '#101010', alive: '#ff0000', newborn: '#00ff00', old: '#0000ff', trail: '#202020'};
const running = {visualization_id: 'cellular_automata', state: 'running', run_id: 7};
const snap = (extra = {}, revision = 3) => ({
  run_id: 7, revision,
  state: {generation: 3, paused: false, reason: null, steps_back: 3, edited: false, rule: 'B3/S23', palette: 'white', age_mode: false, ...extra},
});

function fakeApi(reply) {
  const calls = [];
  return {
    calls,
    runtime: async () => {
      calls.push(['runtime']);
      return reply('runtime');
    },
    runtimeAction: async (runId, revision, action, args) => {
      calls.push([action, args, revision]);
      return reply(action, args);
    },
  };
}

// ---- The palette model ----

test('the palette choices are the built-ins plus custom', () => {
  assert.deepEqual(Object.keys(palettes.BUILTIN.life), ['white', 'green', 'amber', 'ember']);
  for (const colors of Object.values(palettes.BUILTIN.life)) assert.ok(palettes.isPalette(colors));
});

test('isPalette wants exactly the five roles in lowercase hex', () => {
  assert.ok(palettes.isPalette(CUSTOM));
  assert.ok(!palettes.isPalette({...CUSTOM, alive: '#FF0000'}));
  assert.ok(!palettes.isPalette({...CUSTOM, extra: '#000000'}));
  assert.ok(!palettes.isPalette({alive: '#ffffff'}));
  assert.ok(!palettes.isPalette(null));
  assert.ok(!palettes.isPalette([]));
});

test('the Custom palette is the saved one or a copy of White', () => {
  assert.deepEqual(palettes.customColors({patterns: [], palettes: {life: CUSTOM}}), CUSTOM);
  assert.deepEqual(palettes.customColors({patterns: []}), palettes.BUILTIN.life.white);
  assert.deepEqual(palettes.customColors(null), palettes.BUILTIN.life.white);
  // A copy: editing it never changes the built-in.
  palettes.customColors(null).alive = '#123456';
  assert.equal(palettes.BUILTIN.life.white.alive, '#ffffff');
});

test('withCustom replaces one automaton\'s colors and keeps the patterns', () => {
  const document = {patterns: [{name: 'a', automaton: 'life', rle: 'x = 1, y = 1\no!'}]};
  const next = palettes.withCustom(document, 'life', CUSTOM);
  assert.deepEqual(next.patterns, document.patterns);
  assert.deepEqual(next.palettes.life, CUSTOM);
  assert.equal(document.palettes, undefined);
});

test('the preview shows the alive color, or in age mode the gradient and the trail', () => {
  const colors = palettes.paletteColors('amber');
  assert.deepEqual(palettes.previewStrip(colors, false), ['#ff9600']);
  const strip = palettes.previewStrip(colors, true);
  assert.equal(strip.length, 5 + palettes.TRAIL_GENERATIONS);
  assert.equal(strip[0], colors.newborn);
  assert.equal(strip[4], colors.old);
  assert.equal(strip[5], colors.trail);
});

// ---- Live palette changes (B3) ----

test('palette and age mode are the live fields', () => {
  assert.deepEqual(liveFields, ['palette', 'age_mode']);
});

test('a live change sends set_palette with no revision and reports the run\'s values', async () => {
  const reported = [];
  const api = fakeApi((action, args) => (action === 'runtime' ? snap() : snap({palette: args.palette, age_mode: args.age_mode})));
  const shared = {};
  const controller = createLiveController({api, shared, onLiveValues: values => reported.push(values)});
  await controller.noticeStatus(running);
  api.calls.length = 0;
  assert.equal(await applyLive({palette: 'ember', age_mode: true}, shared), true);
  assert.deepEqual(api.calls, [['set_palette', {palette: 'ember', age_mode: true}, null]]);
  assert.deepEqual(reported.at(-1), {palette: 'ember', age_mode: true});
  assert.equal(controller.state().palette, 'ember');
});

test('custom sends the saved colors with it', async () => {
  const api = fakeApi((action, args) => (action === 'runtime' ? snap() : snap({palette: args.palette})));
  const shared = {savedDocument: {patterns: [], palettes: {life: CUSTOM}}};
  const controller = createLiveController({api, shared});
  await controller.noticeStatus(running);
  await controller.setPalette('custom', false);
  assert.deepEqual(api.calls.at(-1)[1], {palette: 'custom', age_mode: false, colors: CUSTOM});
});

test('with nothing running here, a change is an ordinary draft edit', async () => {
  const api = fakeApi(() => snap());
  const shared = {};
  const controller = createLiveController({api, shared});
  controller.noticeStatus({state: 'idle'});
  assert.equal(await applyLive({palette: 'green', age_mode: false}, shared), false);
  assert.equal(await applyLive({palette: 'green', age_mode: false}, {}), false);
  assert.ok(!api.calls.some(call => call[0] === 'set_palette'));
});

test('a refused change throws, so the page can put the field back', async () => {
  const api = fakeApi(action => {
    if (action === 'set_palette') throw new Error('unknown palette');
    return snap();
  });
  const shared = {};
  createLiveController({api, shared});
  await shared.live.noticeStatus(running);
  await assert.rejects(applyLive({palette: 'purple', age_mode: false}, shared), /unknown palette/);
});

test('an older reply never replaces a newer snapshot', async () => {
  const api = fakeApi(action => (action === 'set_palette' ? snap({palette: 'green'}, 4) : snap({paused: true}, 9)));
  const controller = createLiveController({api, shared: {}});
  await controller.noticeStatus(running);
  await controller.setPalette('green', false);
  assert.equal(controller.state().palette, 'white');
});

test('a palette reply while editing a paused frame keeps the frame', async () => {
  const replies = [];
  const editor = {
    unsentFrame: () => ['1'.repeat(128)],
    frameKey: () => '7:3',
    frameRevision: () => 3,
    noticeReply: reply => replies.push(reply),
    noticeStopped: () => {},
  };
  const api = fakeApi(action => (action === 'runtime' ? snap({paused: true}) : snap({paused: true, palette: 'amber'})));
  const controller = createLiveController({api, shared: {editor}});
  await controller.noticeStatus(running);
  await controller.setPalette('amber', false);
  assert.ok(!api.calls.some(call => call[0] === 'get_frame'), 'no frame reload');
  assert.equal(replies.at(-1).revision, 3);
  assert.equal(editor.unsentFrame().length, 1, 'the edit is still unsent');
});

test('saved custom colors reach a run showing custom, once they change', async () => {
  const api = fakeApi((action, args) => (action === 'runtime' ? snap({palette: 'custom'}) : snap({palette: args.palette})));
  const shared = {savedDocument: null};
  const controller = createLiveController({api, shared});
  await controller.noticeStatus(running);
  noticeFile('config', {document: {patterns: []}}, shared); // first load: nothing to send
  await new Promise(resolve => setTimeout(resolve, 0));
  assert.ok(!api.calls.some(call => call[0] === 'set_palette'));
  noticeFile('config', {document: {patterns: []}}, shared); // unchanged colors
  await new Promise(resolve => setTimeout(resolve, 0));
  assert.ok(!api.calls.some(call => call[0] === 'set_palette'));
  noticeFile('config', {document: {patterns: [], palettes: {life: CUSTOM}}}, shared);
  await new Promise(resolve => setTimeout(resolve, 0));
  assert.deepEqual(api.calls.at(-1)[1], {palette: 'custom', age_mode: false, colors: CUSTOM});
});

test('saved custom colors are not sent to a run showing another palette', async () => {
  const api = fakeApi(() => snap({palette: 'green'}));
  const shared = {savedDocument: {patterns: []}};
  const controller = createLiveController({api, shared});
  await controller.noticeStatus(running);
  noticeFile('config', {document: {patterns: [], palettes: {life: CUSTOM}}}, shared);
  await new Promise(resolve => setTimeout(resolve, 0));
  assert.ok(!api.calls.some(call => call[0] === 'set_palette'));
});

// ---- M5 review fixes ----

test('another device\'s save reaches the parts of the draft this page has not edited', () => {
  const p = {name: 'P', automaton: 'life', rle: 'x = 1, y = 1\no!'};
  const before = {patterns: []};
  const after = {patterns: [p]}; // another device saved P
  // This page changed only a custom color: the new patterns come through.
  const colorsOnly = palettes.withCustom(before, 'life', CUSTOM);
  assert.deepEqual(rebaseDraft(colorsOnly, before, after), {patterns: [p], palettes: {life: CUSTOM}});
  // An untouched draft follows the file.
  assert.deepEqual(rebaseDraft(before, before, after), after);
  // Colors saved elsewhere reach a draft with only a pattern change.
  const q = {...p, name: 'Q'};
  const withColors = palettes.withCustom(before, 'life', CUSTOM);
  assert.deepEqual(rebaseDraft({patterns: [q]}, before, withColors), {patterns: [q], palettes: {life: CUSTOM}});
  // Both edited: this page's colors win over the other device's.
  const other = {...CUSTOM, alive: '#00ff00'};
  assert.deepEqual(rebaseDraft(colorsOnly, before, palettes.withCustom(after, 'life', other)).palettes.life, CUSTOM);
});

test('a late palette reply never takes the editor out of a paused frame', async () => {
  const replies = [];
  const editor = {
    unsentFrame: () => null,
    frameKey: () => '7:5',
    frameRevision: () => 5,
    noticeReply: reply => replies.push(reply),
    noticeStopped: () => {},
  };
  let release;
  const gate = new Promise(resolve => { release = resolve; });
  const api = fakeApi(async action => {
    if (action === 'set_palette') {
      await gate; // answered after the pause
      return snap({palette: 'amber'}, 4); // playing, older revision
    }
    if (action === 'pause') return {...snap({paused: true}, 5), frame: {width: 64, height: 64, rows: []}};
    return snap({}, 3);
  });
  const reported = [];
  const controller = createLiveController({api, shared: {editor}, onLiveValues: values => reported.push(values)});
  await controller.noticeStatus(running);
  const sending = controller.setPalette('amber', false);
  await controller.act('pause');
  release();
  await sending;
  assert.ok(replies.every(reply => reply.state.paused || reply.revision !== 4), 'the stale playing reply reached the editor');
  assert.equal(controller.state().paused, true);
});

test('a palette reply from an older run is ignored', async () => {
  const replies = [];
  const editor = {unsentFrame: () => null, frameKey: () => null, frameRevision: () => null, noticeReply: r => replies.push(r), noticeStopped: () => {}};
  const api = fakeApi(action => (action === 'set_palette' ? {...snap({palette: 'amber'}), run_id: 6} : snap()));
  const controller = createLiveController({api, shared: {editor}});
  await controller.noticeStatus(running);
  replies.length = 0;
  await controller.setPalette('amber', false);
  assert.deepEqual(replies, []);
});

test('a poll overlapping a palette send does not report its palette', async () => {
  let release;
  const gate = new Promise(resolve => { release = resolve; });
  const api = fakeApi(async action => {
    if (action === 'set_palette') {
      await gate;
      return snap({palette: 'amber'}, 3);
    }
    return snap({}, 3); // still white: read before the change applied
  });
  const reported = [];
  const controller = createLiveController({api, shared: {}, onLiveValues: values => reported.push(values)});
  await controller.noticeStatus(running);
  reported.length = 0;
  const sending = controller.setPalette('amber', false);
  await controller.noticeStatus(running); // a poll while the send is in flight
  release();
  await sending;
  assert.deepEqual(reported, [{palette: 'amber', age_mode: false}]);
});
