// ca-all-six (cellular-automata M10): one pass through all six automata on the
// real page, the local stand-in for M10's final Pi box. For each automaton, in a
// freshly loaded page: choose it and a built-in palette, launch (faked), change the
// palette while playing (sent live as set_palette), pause (the frame loads into the
// editor in the run's states), step forward and back one generation, paint a cell
// on the paused frame (Step back disables for the unsent edit), and play from
// there (set_frame carries the edit, the ants unchanged). The run can't start on
// the Mac, so POST /api/v1/run, the running status, and the runtime routes are
// faked with Playwright routes; per-automaton detail lives in the other ca-*
// journeys. See features/ca-all-six.md. Needs a fresh run.
//
//   bin/rgbm-browser journey journeys/ca-all-six.mjs --name ca-all-six

import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const SOURCE = process.env.RGBMATRIX_SOURCE
  || path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../../..');
const programs = path.join(SOURCE, 'matrix_controller/static/js/programs');
const BOARD = pathToFileURL(path.join(programs, 'ca_board.js')).href;

const AUTOMATA = ['life', 'brians-brain', 'cyclic', 'wireworld', 'langtons-ant', 'elementary'];

// Per automaton: launch palette, the palette changed live, extra launch fields, the
// snapshot's rule and state count, and the cell the edit paints (elementary paints
// the newest row wherever it is tapped).
const RUNS = {
  life: { palette: 'white', live: 'green', rule: 'B3/S23', states: () => 2, tap: [40, 40], painted: [40, 40] },
  'brians-brain': { palette: 'electric', live: 'flame', rule: 'B2/S/C3', states: () => 3, tap: [40, 40], painted: [40, 40] },
  cyclic: { palette: 'rainbow', live: 'ocean', rule: 'R1/T1/C12/NN', states: (p) => p.cyclic_colors, tap: [40, 40], painted: [40, 40] },
  wireworld: { palette: 'classic', live: 'copper', rule: 'WireWorld', states: () => 4, tap: [40, 40], painted: [40, 40] },
  'langtons-ant': { palette: 'mono', live: 'heat', rule: 'RL', states: (p) => p.ant_rule.length, tap: [40, 40], painted: [40, 40] },
  elementary: { palette: 'snow', live: 'phosphor', start: 'one-cell', rule: 'W30', states: () => 2, tap: [40, 20], painted: [40, 63] },
};

export default async function (ctx) {
  const { page, step, check, api, base } = ctx;
  const model = await import(BOARD);
  const editor = (p) => p.getByRole('region', { name: 'Pattern editor' });
  const livePanel = (p) => p.getByRole('region', { name: 'Live controls' });
  const select = (name) => page.locator(`select[name="${name}"]`);
  const liveButton = (name) => livePanel(page).getByRole('button', { name, exact: true });

  async function tap([x, y]) {
    await editor(page).locator('canvas.ca-board').scrollIntoViewIfNeeded();
    const box = await editor(page).locator('canvas.ca-board').boundingBox();
    await page.mouse.click(box.x + (x + 0.5) * box.width / 64, box.y + (y + 0.5) * box.height / 64);
  }

  // ---- One fake run at a time, reset before each automaton ----
  const fake = {};
  const reset = (runId) => Object.assign(fake, {
    runId, running: false, launchBody: null, actions: [], generation: 0, stepsBack: 0,
    revision: 0, paused: false, edited: false, board: null, palette: null, automaton: null, states: 2, rule: '',
  });
  const matrix = (await api('/api/v1/matrix-settings')).json.values;
  let fileRevision = 0;
  const snapshot = () => ({
    protocol_version: 1, run_id: fake.runId, visualization_id: 'cellular_automata', revision: fake.revision, connected: true,
    state: {
      generation: fake.generation, paused: fake.paused, reason: fake.paused ? 'user' : null, steps_back: fake.stepsBack,
      edited: fake.edited, rule: fake.rule, palette: fake.palette, age_mode: false, automaton: fake.automaton, states: fake.states,
    },
  });
  const frameOf = (board) => {
    const frame = { width: 64, height: 64, rows: model.encodeFrame(board) };
    if (fake.automaton === 'langtons-ant') frame.ants = model.frameAnts(board);
    return frame;
  };
  const withFrame = () => ({ ...snapshot(), frame: frameOf(fake.board) });
  // A few cells in every state the run has; elementary's sit on the newest rows.
  function startBoard() {
    const board = model.createBoard();
    const top = fake.automaton === 'elementary' ? 61 : 10;
    for (let i = 0; i < 6; i += 1) model.paint(board, 10 + i, top + (i % 3), 1 + (i % (fake.states - 1)));
    if (fake.automaton === 'langtons-ant') board.ants = [[32, 32, 0]];
    return board;
  }
  await page.route('**/api/v1/run', async (route) => {
    fake.launchBody = route.request().postDataJSON();
    const parameters = fake.launchBody.parameters;
    const run = RUNS[parameters.automaton];
    Object.assign(fake, { running: true, palette: parameters.palette, automaton: parameters.automaton, rule: run.rule, states: run.states(parameters) });
    fake.board = startBoard();
    fake.generation = 0;
    fake.stepsBack = 0;
    fileRevision = (await api('/api/v1/programs/cellular_automata/files/config')).json.revision;
    await route.fulfill({ json: { visualization_id: 'cellular_automata', parameters, pid: 4200 + fake.runId, run_id: fake.runId } });
  });
  await page.route('**/api/v1/status', async (route) => {
    if (!fake.running) return route.continue();
    await route.fulfill({ json: {
      state: 'running', visualization_id: 'cellular_automata', parameters: fake.launchBody.parameters,
      matrix_settings: matrix, program_files: { config: fileRevision }, last_visualization_id: 'cellular_automata',
      pid: 4200 + fake.runId, started_at: 1, run_id: fake.runId, last_exit_code: null, last_error: null,
      runtime_control: { available: true, connected: true }, frame_rate: null,
    } });
  });
  await page.route('**/api/v1/runtime', async (route) => {
    if (fake.running && !fake.paused) { fake.generation += 3; fake.stepsBack = Math.min(1000, fake.stepsBack + 3); }
    await route.fulfill({ json: snapshot() });
  });
  await page.route('**/api/v1/runtime/actions', async (route) => {
    const body = route.request().postDataJSON();
    fake.actions.push(body);
    const args = body.args || {};
    if (body.action === 'pause') fake.paused = true;
    else if (body.action === 'play') { fake.paused = false; fake.edited = false; }
    else if (body.action === 'step_forward') { fake.generation += 1; fake.stepsBack += 1; fake.edited = false; }
    else if (body.action === 'step_back') { fake.generation -= 1; fake.stepsBack -= 1; fake.edited = false; }
    else if (body.action === 'set_palette') { fake.palette = args.palette; return route.fulfill({ json: snapshot() }); }
    else if (body.action === 'set_frame') {
      fake.board = model.decodeFrame({ width: 64, height: 64, rows: args.rows, ants: args.ants ?? model.frameAnts(fake.board) });
      fake.edited = true;
    }
    if (body.action !== 'get_frame') fake.revision += 1;
    const reply = fake.paused && (args.frame || body.action === 'set_frame' || body.action === 'get_frame') ? withFrame() : snapshot();
    await route.fulfill({ json: reply });
  });

  await step('the page offers exactly the six automata', async () => {
    reset(100);
    await page.goto(base + '/programs/cellular_automata', { waitUntil: 'networkidle' });
    const automata = await select('automaton').locator('option').allTextContents();
    check(JSON.stringify(automata) === JSON.stringify(AUTOMATA), `automata ${automata}`);
    return page.locator('#options-panel');
  });

  for (const [index, automaton] of AUTOMATA.entries()) {
    const run = RUNS[automaton];
    let pausedAt = 0;
    let before = null;

    await step(`${automaton}: launch (faked), then a palette change is sent live`, async () => {
      reset(101 + index);
      await page.goto(base + '/programs/cellular_automata', { waitUntil: 'networkidle' });
      await select('automaton').selectOption(automaton);
      if (run.start) await select('start').selectOption(run.start);
      await select('palette').selectOption(run.palette);
      await page.locator('#bottom-action').click();
      await livePanel(page).getByText(/Generation \d+ · playing/).waitFor();
      const p = fake.launchBody.parameters;
      check(p.automaton === automaton && p.palette === run.palette, JSON.stringify(p));
      if (run.start) check(p.start === run.start, `start ${p.start}`);
      // Wireworld has no random start; the page moves it to a starter circuit.
      if (automaton === 'wireworld') check(p.start === 'starter', `wireworld start ${p.start}`);
      const sentBefore = fake.actions.length;
      await select('palette').selectOption(run.live);
      await page.waitForTimeout(300);
      const sent = fake.actions.slice(sentBefore).filter((item) => item.action === 'set_palette');
      check(sent.length === 1 && sent[0].args.palette === run.live, `set_palette ${JSON.stringify(sent)}`);
      check(typeof sent[0].args.age_mode === 'boolean', `age_mode ${sent[0].args.age_mode}`);
      check(fake.palette === run.live, `run palette ${fake.palette}`);
      return livePanel(page);
    });

    await step(`${automaton}: pause, step forward one, step back one`, async () => {
      await liveButton('Pause').click();
      await editor(page).getByText(/Editing generation \d+ of the paused run/).waitFor();
      pausedAt = fake.generation;
      await livePanel(page).getByText(new RegExp(`Generation ${pausedAt} · paused`)).waitFor();
      const paintStates = await editor(page).locator('.ca-states button').count();
      if (fake.states > 2) check(paintStates === fake.states - 1, `${paintStates} paint states for ${fake.states} states`);
      await liveButton('Step forward one generation').click();
      await livePanel(page).getByText(new RegExp(`Generation ${pausedAt + 1} · paused`)).waitFor();
      await liveButton('Step back one generation').click();
      await livePanel(page).getByText(new RegExp(`Generation ${pausedAt} · paused`)).waitFor();
      const kinds = fake.actions.map((item) => item.action);
      check(kinds.includes('step_forward') && kinds.includes('step_back'), `actions ${kinds}`);
      before = model.encodeFrame(fake.board).join('');
      return editor(page);
    });

    await step(`${automaton}: paint a cell on the paused frame and play from there`, async () => {
      await tap(run.tap);
      await livePanel(page).getByText(/unsent edit/).waitFor();
      check(await liveButton('Step back one generation').isDisabled(), 'Step back enabled with an unsent edit');
      const sentBefore = fake.actions.length;
      await editor(page).getByRole('button', { name: 'Play from here' }).click();
      await livePanel(page).getByText(/playing/).waitFor();
      const sent = fake.actions.slice(sentBefore).find((item) => item.action === 'set_frame');
      check(sent, 'no set_frame sent');
      const digits = sent.args.rows.join('');
      const [x, y] = run.painted;
      const at = y * 64 + x;
      check(digits[at] !== '0', `painted cell (${x}, ${y}) sent as ${digits[at]}`);
      const changed = [...digits].filter((digit, i) => digit !== before[i]).length;
      check(changed === 1, `${changed} cells changed`);
      if (automaton === 'langtons-ant') check(JSON.stringify(sent.args.ants) === JSON.stringify([[32, 32, 0]]), `ants ${JSON.stringify(sent.args.ants)}`);
      else check(sent.args.ants === undefined, 'ants sent for a board without ants');
      check(fake.actions.slice(sentBefore).at(-1).action === 'play', 'play did not follow set_frame');
      return livePanel(page);
    });
  }
}
