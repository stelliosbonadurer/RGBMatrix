// ca-wireworld (cellular-automata M7, C9): Wireworld on the real page and
// controller. Choosing Wireworld shows its starter field, moves the start to a
// starter circuit (random and library disabled), and offers its palettes, whose
// previews match ca_palettes.js; the editor lists the starter circuits, loads one
// in palette colors, draws wire and an electron head (Wire is the default state),
// and saves a Wireworld pattern and Custom palette to the real controller (read
// back through the API). Then, with a faked Wireworld run launched from the OR-gate
// starter: pause, draw a wire branch on the paused four-state frame, and play
// (set_frame carries the branch). Leaving Wireworld moves the start back to random.
// See features/ca-wireworld.md. Needs a fresh run (no saved file).
//
//   bin/rgbm-browser journey journeys/ca-wireworld.mjs --name ca-wireworld

import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const SOURCE = process.env.RGBMATRIX_SOURCE
  || path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../../..');
const programs = path.join(SOURCE, 'matrix_controller/static/js/programs');
const BOARD = pathToFileURL(path.join(programs, 'ca_board.js')).href;
const PALETTES = pathToFileURL(path.join(programs, 'ca_palettes.js')).href;

export default async function (ctx) {
  const { page, step, check, api, base } = ctx;
  const model = await import(BOARD);
  const palettes = await import(PALETTES);
  const library = (await api('/static/ca_patterns.json')).json.patterns;
  const starter = (name) => model.placeCentered(model.decodeRle(library.find((entry) => entry.id === `wireworld/${name}`).rle));
  const editor = (p) => p.getByRole('region', { name: 'Pattern editor' });
  const livePanel = (p) => p.getByRole('region', { name: 'Live controls' });
  const select = (name) => page.locator(`select[name="${name}"]`);
  const field = (name) => page.locator(`[name="${name}"]`);
  const rgb = (hex) => `rgb(${[1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16)).join(', ')})`;
  const previewColors = () => editor(page).locator('.ca-preview .ca-preview-cell').evaluateAll(
    (cells) => cells.map((cell) => getComputedStyle(cell).backgroundColor));
  const cellColor = ([x, y]) => editor(page).locator('canvas.ca-board').evaluate((canvas, [cx, cy]) => {
    const d = canvas.getContext('2d').getImageData(cx * 8 + 4, cy * 8 + 4, 1, 1).data;
    return `rgb(${d[0]}, ${d[1]}, ${d[2]})`;
  }, [x, y]);
  const isHidden = (name) => field(name).first().evaluate((el) => Boolean(el.closest('[hidden]')));
  const disabledOptions = (name) => select(name).locator('option').evaluateAll(
    (options) => options.filter((o) => o.disabled).map((o) => o.value));
  const firstCell = (b, state) => {
    const index = b.cells.indexOf(state);
    return [index % b.width, Math.floor(index / b.width)];
  };

  async function drag(from, to) {
    await editor(page).locator('canvas.ca-board').scrollIntoViewIfNeeded();
    const box = await editor(page).locator('canvas.ca-board').boundingBox();
    const at = ([x, y]) => [box.x + (x + 0.5) * box.width / 64, box.y + (y + 0.5) * box.height / 64];
    await page.mouse.move(...at(from));
    await page.mouse.down();
    await page.mouse.move(...at(to), { steps: 8 });
    await page.mouse.up();
  }

  // ---- The fake Wireworld run ----
  const fake = { runId: 71, running: false, launchBody: null, actions: [], generation: 0, revision: 0, paused: false, edited: false, board: null, palette: null };
  const matrix = (await api('/api/v1/matrix-settings')).json.values;
  let fileRevision = 0;
  const snapshot = () => ({
    protocol_version: 1, run_id: fake.runId, visualization_id: 'cellular_automata', revision: fake.revision, connected: true,
    state: {
      generation: fake.generation, paused: fake.paused, reason: fake.paused ? 'user' : null, steps_back: fake.generation,
      edited: fake.edited, rule: 'WireWorld', palette: fake.palette, age_mode: false, automaton: 'wireworld', states: 4,
    },
  });
  const withFrame = () => ({ ...snapshot(), frame: { width: 64, height: 64, rows: model.encodeFrame(fake.board) } });
  await page.route('**/api/v1/run', async (route) => {
    fake.launchBody = route.request().postDataJSON();
    const parameters = fake.launchBody.parameters;
    fake.running = true;
    fake.palette = parameters.palette;
    fake.board = starter(parameters.starter);
    fileRevision = (await api('/api/v1/programs/cellular_automata/files/config')).json.revision;
    await route.fulfill({ json: { visualization_id: 'cellular_automata', parameters, pid: 4271, run_id: fake.runId } });
  });
  await page.route('**/api/v1/status', async (route) => {
    if (!fake.running) return route.continue();
    await route.fulfill({ json: {
      state: 'running', visualization_id: 'cellular_automata', parameters: fake.launchBody.parameters,
      matrix_settings: matrix, program_files: { config: fileRevision }, last_visualization_id: 'cellular_automata',
      pid: 4271, started_at: 1, run_id: fake.runId, last_exit_code: null, last_error: null,
      runtime_control: { available: true, connected: true }, frame_rate: null,
    } });
  });
  await page.route('**/api/v1/runtime', async (route) => {
    if (!fake.paused) fake.generation += 3;
    await route.fulfill({ json: snapshot() });
  });
  await page.route('**/api/v1/runtime/actions', async (route) => {
    const body = route.request().postDataJSON();
    fake.actions.push(body);
    const args = body.args || {};
    if (body.action === 'pause') fake.paused = true;
    else if (body.action === 'play') { fake.paused = false; fake.edited = false; }
    else if (body.action === 'set_palette') { fake.palette = args.palette; return route.fulfill({ json: snapshot() }); }
    else if (body.action === 'set_frame') {
      fake.board = model.decodeFrame({ width: 64, height: 64, rows: args.rows });
      fake.edited = true;
    }
    if (body.action !== 'get_frame') fake.revision += 1;
    const reply = fake.paused && (args.frame || body.action === 'set_frame' || body.action === 'get_frame') ? withFrame() : snapshot();
    await route.fulfill({ json: reply });
  });

  await step('Wireworld moves the start to a starter circuit and shows only its fields', async () => {
    await page.goto(base + '/programs/cellular_automata', { waitUntil: 'networkidle' });
    const automata = await select('automaton').locator('option').allTextContents();
    check(JSON.stringify(automata) === JSON.stringify(['life', 'brians-brain', 'cyclic', 'wireworld', 'langtons-ant', 'elementary']), `automata ${automata}`);
    check(JSON.stringify(await disabledOptions('start')) === JSON.stringify(['one-cell', 'starter']), 'Life: one-cell and starter starts not disabled');
    await select('automaton').selectOption('wireworld');
    await editor(page).getByText('Classic palette · 4 states').waitFor();
    check(await select('start').inputValue() === 'starter', `start ${await select('start').inputValue()}`);
    check(await select('palette').inputValue() === 'classic', `palette ${await select('palette').inputValue()}`);
    check(JSON.stringify(await disabledOptions('start')) === JSON.stringify(['random', 'one-cell', 'library']), `disabled starts ${await disabledOptions('start')}`);
    const disabled = await disabledOptions('palette');
    check(JSON.stringify(disabled) === JSON.stringify(['white', 'green', 'amber', 'ember', 'electric', 'flame', 'neon', 'rainbow', 'ocean', 'sunset', 'mono', 'heat', 'aurora', 'snow', 'phosphor', 'rose']), `disabled palettes ${disabled}`);
    const starters = await select('starter').locator('option').allTextContents();
    check(JSON.stringify(starters) === JSON.stringify(['clock', 'diode', 'or-gate']), `starters ${starters}`);
    check(!(await isHidden('starter')), 'starter hidden');
    for (const name of ['density', 'seed', 'rule', 'pattern', 'age_mode', 'cyclic_colors']) check(await isHidden(name), `${name} shown`);
    for (const name of ['Head', 'Tail', 'Wire']) await editor(page).getByRole('button', { name, exact: true }).waitFor();
    check(await editor(page).getByRole('button', { name: 'Wire', exact: true }).getAttribute('aria-pressed') === 'true', 'Wire is not the default state');
    return page.locator('#options-panel');
  });

  for (const name of ['classic', 'copper', 'circuit']) {
    await step(`Wireworld ${name} palette preview`, async () => {
      await select('palette').selectOption(name);
      const label = name.charAt(0).toUpperCase() + name.slice(1);
      await editor(page).getByText(`${label} palette · 4 states`).waitFor();
      const shown = await previewColors();
      const expected = palettes.previewStrip(palettes.BUILTIN.wireworld[name], false, 'wireworld').map(rgb);
      check(JSON.stringify(shown) === JSON.stringify(expected), `${name}: preview ${shown} != ${expected}`);
      return editor(page).locator('.ca-preview');
    });
  }

  await step('the editor lists the starter circuits and loads the diode in palette colors', async () => {
    await select('palette').selectOption('classic');
    const librarySelect = editor(page).getByRole('combobox', { name: 'Library pattern' });
    const ids = await librarySelect.locator('option').evaluateAll((options) => options.map((o) => o.value));
    check(JSON.stringify(ids) === JSON.stringify(['', 'wireworld/clock', 'wireworld/diode', 'wireworld/or-gate']), `library ${ids}`);
    await librarySelect.selectOption('wireworld/diode');
    await editor(page).getByRole('button', { name: 'Load', exact: true }).click();
    await editor(page).getByText('Loaded wireworld/diode from the library.').waitFor();
    const expected = starter('diode');
    const colors = palettes.BUILTIN.wireworld.classic;
    for (const [state, role] of [[1, 'head'], [2, 'tail'], [3, 'wire']]) {
      const cell = firstCell(expected, state);
      check(await cellColor(cell) === rgb(colors[role]), `${role} at ${cell}: ${await cellColor(cell)}`);
    }
    check(await cellColor([0, 0]) === rgb(colors.dead), `background ${await cellColor([0, 0])}`);
    return editor(page).locator('canvas.ca-board');
  });

  await step('draw a wire and an electron head (Wire is the default state)', async () => {
    await editor(page).getByRole('button', { name: 'Clear' }).click();
    await drag([10, 40], [50, 40]);
    await editor(page).getByRole('button', { name: 'Head', exact: true }).click();
    await drag([12, 40], [12, 40]);
    await editor(page).getByRole('button', { name: 'Tail', exact: true }).click();
    await drag([11, 40], [11, 40]);
    const colors = palettes.BUILTIN.wireworld.classic;
    check(await cellColor([30, 40]) === rgb(colors.wire), `wire ${await cellColor([30, 40])}`);
    check(await cellColor([12, 40]) === rgb(colors.head), `head ${await cellColor([12, 40])}`);
    check(await cellColor([11, 40]) === rgb(colors.tail), `tail ${await cellColor([11, 40])}`);
    return editor(page).locator('canvas.ca-board');
  });

  await step('save the Wireworld pattern; the file tags it with four states', async () => {
    await editor(page).getByRole('textbox', { name: 'Pattern name' }).fill('verify wire');
    await editor(page).getByRole('button', { name: 'Save pattern' }).click();
    await page.getByText('Saved patterns and colors updated on the Pi.').waitFor();
    const saved = (await api('/api/v1/programs/cellular_automata/files/config')).json.document.patterns;
    check(saved.length === 1 && saved[0].automaton === 'wireworld', JSON.stringify(saved));
    check(saved[0].rle.includes('rule = WireWorld') && model.maxState(model.decodeRle(saved[0].rle)) === 3, saved[0].rle);
    check(saved[0].rle.includes('BA'), `tail then head not saved: ${saved[0].rle}`);
    check(await select('start').inputValue() === 'saved' && await select('saved_pattern').inputValue() === 'verify wire', 'Start did not switch to the saved pattern');
    return page.locator('#options-panel');
  });

  await step('Wireworld custom palette: its own roles, saved and read back', async () => {
    await select('palette').selectOption('custom');
    await editor(page).getByText('Custom palette', { exact: true }).click();
    await editor(page).getByLabel('Custom wire color').fill('#00ff00');
    check(await editor(page).getByLabel('Custom firing color').count() === 0, "a Brian's Brain role is offered");
    await editor(page).getByRole('button', { name: 'Save colors' }).click();
    await page.getByText('Saved patterns and colors updated on the Pi.').waitFor();
    const saved = (await api('/api/v1/programs/cellular_automata/files/config')).json.document.palettes;
    check(saved?.wireworld?.wire === '#00ff00' && saved.wireworld.head === palettes.BUILTIN.wireworld.classic.head, JSON.stringify(saved));
    check(await cellColor([30, 40]) === 'rgb(0, 255, 0)', `wire ${await cellColor([30, 40])}`);
    return editor(page).locator('.ca-custom');
  });

  await step('launch the OR-gate starter (faked)', async () => {
    await select('palette').selectOption('copper');
    await select('start').selectOption('starter');
    await select('starter').selectOption('or-gate');
    await page.locator('#bottom-action').click();
    await livePanel(page).getByText(/Generation \d+ · playing/).waitFor();
    const p = fake.launchBody.parameters;
    check(p.automaton === 'wireworld' && p.start === 'starter' && p.starter === 'or-gate' && p.palette === 'copper', JSON.stringify(p));
    return livePanel(page);
  });

  await step("pause: the four-state frame is edited in the run's colors", async () => {
    await livePanel(page).getByRole('button', { name: 'Pause' }).click();
    await editor(page).getByText(/Editing generation \d+ of the paused run/).waitFor();
    const colors = palettes.BUILTIN.wireworld.copper;
    for (const [state, role] of [[1, 'head'], [2, 'tail'], [3, 'wire']]) {
      const cell = firstCell(fake.board, state);
      check(await cellColor(cell) === rgb(colors[role]), `${role} at ${cell}: ${await cellColor(cell)}`);
    }
    check(await editor(page).locator('.ca-states button').count() === 3, 'paint states for the run');
    return editor(page);
  });

  await step('draw a wire branch and play: set_frame carries it', async () => {
    // The OR gate's output wire is row 6 of the 46x13 pattern, centered on the board.
    const top = Math.floor((64 - 13) / 2);
    const left = Math.floor((64 - 46) / 2);
    const branch = left + 40;
    check(fake.board.cells[(top + 6) * 64 + branch] === 3, 'no output wire under the branch');
    await editor(page).getByRole('button', { name: 'Wire', exact: true }).click();
    await drag([branch, top + 7], [branch, top + 16]);
    await editor(page).getByRole('button', { name: 'Play from here' }).click();
    await livePanel(page).getByText(/playing/).waitFor();
    const sent = fake.actions.find((item) => item.action === 'set_frame');
    check(sent, 'no set_frame sent');
    const digits = sent.args.rows.join('');
    for (let y = top + 7; y <= top + 16; y += 1) check(digits[y * 64 + branch] === '3', `branch cell (${branch}, ${y}) sent as ${digits[y * 64 + branch]}`);
    check(digits[(top + 6) * 64 + branch] === '3', 'the output wire changed');
    return livePanel(page);
  });

  await step('leaving Wireworld moves the start back to random', async () => {
    await select('automaton').selectOption('life');
    check(await select('start').inputValue() === 'random', `start ${await select('start').inputValue()}`);
    check(await isHidden('starter'), 'starter shown for Life');
    check(!(await isHidden('density')), 'density hidden for Life');
    return page.locator('#options-panel');
  });
}
