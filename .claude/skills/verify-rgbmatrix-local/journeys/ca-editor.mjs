// ca-editor (cellular-automata M4, A9): draw → save → launch from the saved
// pattern → pause → edit → play, on the real page and controller. The run itself
// can't start on the Mac, so POST /api/v1/run, the status while "running", and the
// runtime routes are faked with Playwright routes; saving the pattern goes to the
// real controller and is read back through the API and a fresh page.
// See features/ca-editor.md. Needs a fresh run (no saved patterns).
//
//   bin/rgbm-browser journey journeys/ca-editor.mjs --name ca-editor

import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const SOURCE = process.env.RGBMATRIX_SOURCE
  || path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../../..');
const BOARD = pathToFileURL(path.join(SOURCE, 'matrix_controller/static/js/programs/ca_board.js')).href;

export default async function ({ page, step, check, api, freshPage, base }) {
  const model = await import(BOARD);
  const name = 'verify spinner';
  const editor = (p) => p.getByRole('region', { name: 'Pattern editor' });
  const livePanel = (p) => p.getByRole('region', { name: 'Live controls' });

  async function drag(p, from, to) {
    await editor(p).locator('canvas.ca-board').scrollIntoViewIfNeeded();
    const box = await editor(p).locator('canvas.ca-board').boundingBox();
    const at = ([x, y]) => [box.x + (x + 0.5) * box.width / 64, box.y + (y + 0.5) * box.height / 64];
    await p.mouse.move(...at(from));
    await p.mouse.down();
    await p.mouse.move(...at(to), { steps: 8 });
    await p.mouse.up();
  }

  // ---- The fake run (status, runtime, actions) ----
  const fake = { runId: 42, running: false, launchBody: null, actions: [], generation: 0, revision: 0, paused: false, edited: false, board: null };
  const matrix = (await api('/api/v1/matrix-settings')).json.values;
  let fileRevision = 0;
  const snapshot = () => ({
    protocol_version: 1, run_id: fake.runId, visualization_id: 'cellular_automata', revision: fake.revision, connected: true,
    state: { generation: fake.generation, paused: fake.paused, reason: fake.paused ? 'user' : null, steps_back: fake.generation, edited: fake.edited, rule: 'B3/S23' },
  });
  const withFrame = () => ({ ...snapshot(), frame: { width: 64, height: 64, rows: model.encodeFrame(fake.board) } });
  await page.route('**/api/v1/run', async (route) => {
    fake.launchBody = route.request().postDataJSON();
    fake.running = true;
    const files = await api('/api/v1/programs/cellular_automata/files/config');
    fileRevision = files.json.revision;
    const saved = model.findPattern(files.json.document, 'life', fake.launchBody.parameters.saved_pattern);
    fake.board = model.placeCentered(model.decodeRle(saved.rle));
    fake.generation = 0;
    await route.fulfill({ json: { visualization_id: 'cellular_automata', parameters: fake.launchBody.parameters, pid: 4242, run_id: 42 } });
  });
  await page.route('**/api/v1/status', async (route) => {
    if (!fake.running) return route.continue();
    await route.fulfill({ json: {
      state: 'running', visualization_id: 'cellular_automata', parameters: fake.launchBody.parameters,
      matrix_settings: matrix, program_files: { config: fileRevision }, last_visualization_id: 'cellular_automata',
      pid: 4242, started_at: 1, run_id: fake.runId, last_exit_code: null, last_error: null,
      runtime_control: { available: true, connected: true }, frame_rate: null,
    } });
  });
  await page.route('**/api/v1/runtime', async (route) => {
    if (!fake.paused) fake.generation += 3; // the run keeps playing between polls
    await route.fulfill({ json: snapshot() });
  });
  await page.route('**/api/v1/runtime/actions', async (route) => {
    const body = route.request().postDataJSON();
    fake.actions.push(body);
    const args = body.args || {};
    if (body.action === 'pause') fake.paused = true;
    else if (body.action === 'play') { fake.paused = false; fake.edited = false; }
    else if (body.action === 'set_frame') {
      fake.board = model.decodeFrame({ width: 64, height: 64, rows: args.rows });
      fake.edited = true;
    }
    if (body.action !== 'get_frame') fake.revision += 1;
    const reply = fake.paused && (args.frame || body.action === 'set_frame' || body.action === 'get_frame') ? withFrame() : snapshot();
    await route.fulfill({ json: reply });
  });

  await step('page opens with the pattern editor in draw mode', async () => {
    await page.goto(base + '/programs/cellular_automata', { waitUntil: 'networkidle' });
    await editor(page).getByText('Draw a starting pattern').waitFor();
    await editor(page).getByText('No saved patterns yet').waitFor();
    return editor(page);
  });

  await step('library pattern loads into the board', async () => {
    await editor(page).getByRole('combobox', { name: 'Library pattern' }).selectOption('classic/pulsar');
    await editor(page).getByRole('button', { name: 'Load', exact: true }).click();
    await editor(page).getByText('Loaded classic/pulsar from the library.').waitFor();
    return editor(page);
  });

  await step('RLE paste places a pattern; Copy RLE writes it back', async () => {
    await editor(page).getByText('RLE text').click();
    const text = editor(page).getByRole('textbox', { name: 'RLE text' });
    await text.fill('x = 3, y = 1, rule = B3/S23\n3o!');
    await editor(page).getByRole('button', { name: 'Place on the board' }).click();
    await editor(page).getByRole('button', { name: 'Copy RLE' }).click();
    const copied = await text.inputValue();
    check(copied === 'x = 3, y = 1, rule = B3/S23\n3o!', `Copy RLE gave ${JSON.stringify(copied)}`);
    await text.fill('x = 65, y = 1\n65o!');
    await editor(page).getByRole('button', { name: 'Place on the board' }).click();
    await editor(page).getByText('The pattern is 65x1; the board is 64x64.').waitFor();
    return editor(page);
  });

  await step('draw with the mirror on both axes', async () => {
    await editor(page).getByRole('button', { name: 'Clear' }).click();
    await editor(page).getByRole('combobox', { name: 'Mirror' }).selectOption('both');
    await drag(page, [20, 20], [24, 20]);
    await editor(page).getByRole('combobox', { name: 'Mirror' }).selectOption('off');
    await editor(page).getByRole('button', { name: 'Copy RLE' }).click();
    const rle = await editor(page).getByRole('textbox', { name: 'RLE text' }).inputValue();
    const placed = model.decodeRle(rle);
    check(model.liveCount(placed) === 20, `expected 4 mirrored strokes of 5 cells, got ${model.liveCount(placed)}`);
    return editor(page);
  });

  await step('save the drawing; Start switches to it', async () => {
    await editor(page).getByRole('textbox', { name: 'Pattern name' }).fill(name);
    await editor(page).getByRole('button', { name: 'Save pattern' }).click();
    await page.getByText('Saved patterns and colors updated on the Pi.').waitFor();
    const files = await api('/api/v1/programs/cellular_automata/files/config');
    check(files.status === 200 && files.json.source === 'stored', `config file ${files.status} ${files.json.source}`);
    const saved = files.json.document.patterns;
    check(saved.length === 1 && saved[0].name === name && saved[0].automaton === 'life', JSON.stringify(saved));
    check(await page.locator('select[name="start"]').inputValue() === 'saved', 'Start did not switch to saved');
    check(await page.locator('select[name="saved_pattern"]').inputValue() === name, 'Saved pattern not selected');
    await editor(page).getByText(name, { exact: true }).waitFor();
    return page.locator('#options-panel');
  });

  await step('a fresh page sees the saved pattern', async () => {
    const other = await freshPage();
    await other.goto(base + '/programs/cellular_automata', { waitUntil: 'networkidle' });
    await editor(other).getByText(name, { exact: true }).waitFor();
    await other.locator('select[name="start"]').selectOption('saved');
    const options = await other.locator('select[name="saved_pattern"] option').allTextContents();
    check(options.includes(name), `fresh page menu: ${options}`);
    await other.close();
    return editor(page);
  });

  await step('launch sends start=saved with the name', async () => {
    await page.locator('#bottom-action').click();
    await livePanel(page).getByText(/Generation \d+ · playing/).waitFor();
    check(fake.launchBody.parameters.start === 'saved', JSON.stringify(fake.launchBody.parameters));
    check(fake.launchBody.parameters.saved_pattern === name, JSON.stringify(fake.launchBody.parameters));
    await editor(page).getByText('Pause the run to edit its board.').waitFor();
    return page.locator('main');
  });

  await step('pause loads the frame into the editor', async () => {
    await livePanel(page).getByRole('button', { name: 'Pause' }).click();
    await editor(page).getByText(/Editing generation \d+ of the paused run\./).waitFor();
    const pause = fake.actions.find((item) => item.action === 'pause');
    check(pause && pause.args.frame === true, JSON.stringify(pause));
    check(await livePanel(page).getByRole('button', { name: 'Step back one generation' }).isEnabled(), 'step back disabled before editing');
    return editor(page);
  });

  await step('edit a cell: step back is disabled and the edit is marked unsent', async () => {
    await drag(page, [5, 5], [5, 5]);
    await livePanel(page).getByText(/unsent edit$/).waitFor();
    check(await livePanel(page).getByRole('button', { name: 'Step back one generation' }).isDisabled(), 'step back still enabled');
    await editor(page).getByText('Edits are sent when you play or step forward.').waitFor();
    return livePanel(page);
  });

  await step('revert discards the edit, a new edit, then save frame as pattern is offered', async () => {
    await editor(page).getByRole('button', { name: 'Revert' }).click();
    check(await livePanel(page).getByRole('button', { name: 'Step back one generation' }).isEnabled(), 'revert left step back disabled');
    await drag(page, [5, 5], [5, 5]);
    await editor(page).getByRole('button', { name: 'Replace pattern' }).or(editor(page).getByRole('button', { name: 'Save frame as pattern' })).waitFor();
    return editor(page);
  });

  await step('play sends the edit, then plays, and the run continues from it', async () => {
    const before = fake.actions.length;
    await livePanel(page).getByRole('button', { name: 'Play' }).click();
    await livePanel(page).getByText(/· playing/).waitFor();
    const sent = fake.actions.slice(before).map((item) => item.action);
    check(JSON.stringify(sent) === JSON.stringify(['set_frame', 'play']), `sent ${sent}`);
    const edit = fake.actions[before];
    const board = model.decodeFrame({ width: 64, height: 64, rows: edit.args.rows });
    check(board.cells[5 * 64 + 5] === 1, 'the edited cell is not in the sent frame');
    // A tap changes exactly one cell: nothing moved under the pointer.
    const base = model.placeCentered(model.decodeRle(model.findPattern((await api('/api/v1/programs/cellular_automata/files/config')).json.document, 'life', name).rle));
    check(model.liveCount(board) === model.liveCount(base) + 1, `tap changed ${model.liveCount(board) - model.liveCount(base)} cells`);
    check(edit.args.rows.length === 32 && edit.args.rows.every((row) => row.length === 128), 'frame is not 32x128');
    await editor(page).getByText('Pause the run to edit its board.').waitFor();
    return page.locator('main');
  });

  await step('a relaunch elsewhere with a name this page lacks keeps that name', async () => {
    // Review finding 3: the select must not read back '' for an unknown value.
    fake.launchBody = { ...fake.launchBody, parameters: { ...fake.launchBody.parameters, saved_pattern: 'from elsewhere' } };
    fake.runId = 43;
    await page.waitForFunction(() => document.querySelector('select[name="saved_pattern"]')?.value === 'from elsewhere', null, { timeout: 10000 });
    const dirty = await page.locator('#dirty-count').textContent();
    check(!/unsent/.test(dirty || ''), `draft shows ${dirty}`);
    return page.locator('#options-panel');
  });
}
