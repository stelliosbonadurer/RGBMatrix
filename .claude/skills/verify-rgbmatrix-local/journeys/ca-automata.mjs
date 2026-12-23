// ca-automata (cellular-automata M6, C10): Brian's Brain and the cyclic automaton
// on the real page and controller. Choosing each automaton shows only its fields
// and palettes; every built-in palette's preview matches ca_palettes.js; the
// editor draws firing and dying cells in palette colors and saves a Brian's Brain
// pattern and Custom palette to the real controller (read back through the API);
// the cyclic fields refuse a threshold above the neighborhood. Then, with a faked
// cyclic run: launch, pause, edit the paused multi-state frame with the run's
// states and colors, play (set_frame carries the edit), and a palette change is
// sent live only while the form's automaton is the run's.
// See features/ca-automata.md. Needs a fresh run (no saved file).
//
//   bin/rgbm-browser journey journeys/ca-automata.mjs --name ca-automata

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
  const editor = (p) => p.getByRole('region', { name: 'Pattern editor' });
  const livePanel = (p) => p.getByRole('region', { name: 'Live controls' });
  const select = (name) => page.locator(`select[name="${name}"]`);
  const field = (name) => page.locator(`[name="${name}"]`);
  const ageSwitch = () => page.locator('input[name="age_mode"]');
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

  async function drag(from, to) {
    await editor(page).locator('canvas.ca-board').scrollIntoViewIfNeeded();
    const box = await editor(page).locator('canvas.ca-board').boundingBox();
    const at = ([x, y]) => [box.x + (x + 0.5) * box.width / 64, box.y + (y + 0.5) * box.height / 64];
    await page.mouse.move(...at(from));
    await page.mouse.down();
    await page.mouse.move(...at(to), { steps: 6 });
    await page.mouse.up();
  }

  // ---- The fake cyclic run ----
  const fake = { runId: 61, running: false, launchBody: null, actions: [], generation: 0, revision: 0, paused: false, edited: false, board: null, palette: null, states: 0 };
  const matrix = (await api('/api/v1/matrix-settings')).json.values;
  let fileRevision = 0;
  const snapshot = () => ({
    protocol_version: 1, run_id: fake.runId, visualization_id: 'cellular_automata', revision: fake.revision, connected: true,
    state: {
      generation: fake.generation, paused: fake.paused, reason: fake.paused ? 'user' : null, steps_back: fake.generation,
      edited: fake.edited, rule: 'R1/T1/C6/NN', palette: fake.palette, age_mode: false, automaton: 'cyclic', states: fake.states,
    },
  });
  const withFrame = () => ({ ...snapshot(), frame: { width: 64, height: 64, rows: model.encodeFrame(fake.board) } });
  await page.route('**/api/v1/run', async (route) => {
    fake.launchBody = route.request().postDataJSON();
    const parameters = fake.launchBody.parameters;
    fake.running = true;
    fake.palette = parameters.palette;
    fake.states = parameters.cyclic_colors;
    // A multi-state board: diagonal stripes through every color.
    fake.board = model.createBoard();
    for (let y = 0; y < 64; y += 1) for (let x = 0; x < 64; x += 1) fake.board.cells[y * 64 + x] = (x + y) % fake.states;
    fileRevision = (await api('/api/v1/programs/cellular_automata/files/config')).json.revision;
    await route.fulfill({ json: { visualization_id: 'cellular_automata', parameters, pid: 4261, run_id: fake.runId } });
  });
  await page.route('**/api/v1/status', async (route) => {
    if (!fake.running) return route.continue();
    await route.fulfill({ json: {
      state: 'running', visualization_id: 'cellular_automata', parameters: fake.launchBody.parameters,
      matrix_settings: matrix, program_files: { config: fileRevision }, last_visualization_id: 'cellular_automata',
      pid: 4261, started_at: 1, run_id: fake.runId, last_exit_code: null, last_error: null,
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

  await step("Brian's Brain shows only its fields and palettes", async () => {
    await page.goto(base + '/programs/cellular_automata', { waitUntil: 'networkidle' });
    const automata = await select('automaton').locator('option').allTextContents();
    check(JSON.stringify(automata) === JSON.stringify(['life', 'brians-brain', 'cyclic', 'wireworld', 'langtons-ant', 'elementary']), `automata ${automata}`);
    await select('automaton').selectOption('brians-brain');
    await editor(page).getByText('Electric palette · age mode off').waitFor();
    check(await select('palette').inputValue() === 'electric', `palette ${await select('palette').inputValue()}`);
    const disabled = await disabledOptions('palette');
    check(JSON.stringify(disabled) === JSON.stringify(['white', 'green', 'amber', 'ember', 'rainbow', 'ocean', 'sunset', 'classic', 'copper', 'circuit', 'mono', 'heat', 'aurora', 'snow', 'phosphor', 'rose']), `disabled palettes ${disabled}`);
    // M7 (D-037): the starter start is Wireworld's.
    check(JSON.stringify(await disabledOptions('start')) === JSON.stringify(['one-cell', 'library', 'starter']), 'one-cell, library, and starter starts not disabled');
    for (const name of ['rule', 'cyclic_colors', 'cyclic_threshold', 'cyclic_neighborhood']) check(await isHidden(name), `${name} shown`);
    for (const name of ['density', 'seed', 'age_mode']) check(!(await isHidden(name)), `${name} hidden`);
    await editor(page).getByRole('button', { name: 'Firing' }).waitFor();
    await editor(page).getByRole('button', { name: 'Dying' }).waitFor();
    return page.locator('#options-panel');
  });

  for (const name of ['electric', 'flame', 'neon']) {
    await step(`Brian's Brain ${name} palette, plain and age mode`, async () => {
      await select('palette').selectOption(name);
      const colors = palettes.BUILTIN['brians-brain'][name];
      const label = name.charAt(0).toUpperCase() + name.slice(1);
      for (const age of [false, true]) {
        await ageSwitch().setChecked(age);
        await editor(page).getByText(`${label} palette · age mode ${age ? 'on' : 'off'}`).waitFor();
        const shown = await previewColors();
        const expected = palettes.previewStrip(colors, age, 'brians-brain').map(rgb);
        check(JSON.stringify(shown) === JSON.stringify(expected), `${name} age ${age}: preview ${shown} != ${expected}`);
      }
      await ageSwitch().setChecked(false);
      return editor(page).locator('.ca-preview');
    });
  }

  await step('draw firing and dying cells in the palette colors', async () => {
    await select('palette').selectOption('electric');
    await editor(page).getByRole('button', { name: 'Firing' }).click();
    await drag([30, 31], [31, 31]);
    await editor(page).getByRole('button', { name: 'Dying' }).click();
    await drag([30, 30], [31, 30]);
    const colors = palettes.BUILTIN['brians-brain'].electric;
    check(await cellColor([30, 31]) === rgb(colors.firing), `firing cell ${await cellColor([30, 31])}`);
    check(await cellColor([31, 30]) === rgb(colors.dying), `dying cell ${await cellColor([31, 30])}`);
    check(await cellColor([10, 10]) === rgb(colors.dead), `background ${await cellColor([10, 10])}`);
    return editor(page).locator('canvas.ca-board');
  });

  await step("save the Brian's Brain pattern; the file tags it and keeps both states", async () => {
    await editor(page).getByRole('textbox', { name: 'Pattern name' }).fill('verify ship');
    await editor(page).getByRole('button', { name: 'Save pattern' }).click();
    await page.getByText('Saved patterns and colors updated on the Pi.').waitFor();
    const saved = (await api('/api/v1/programs/cellular_automata/files/config')).json.document.patterns;
    check(saved.length === 1 && saved[0].automaton === 'brians-brain', JSON.stringify(saved));
    check(saved[0].rle.includes('rule = B2/S/C3') && model.maxState(model.decodeRle(saved[0].rle)) === 2, saved[0].rle);
    check(await select('start').inputValue() === 'saved' && await select('saved_pattern').inputValue() === 'verify ship', 'Start did not switch to the saved pattern');
    return page.locator('#options-panel');
  });

  await step("Brian's Brain custom palette: its own roles, saved and read back", async () => {
    await select('palette').selectOption('custom');
    await editor(page).getByText('Custom palette', { exact: true }).click();
    await editor(page).getByLabel('Custom firing color').fill('#ff0000');
    await editor(page).getByLabel('Custom dying color').fill('#0000ff');
    check(await editor(page).getByLabel('Custom alive color').count() === 0, 'a Life role is offered');
    await editor(page).getByRole('button', { name: 'Save colors' }).click();
    await page.getByText('Saved patterns and colors updated on the Pi.').waitFor();
    const saved = (await api('/api/v1/programs/cellular_automata/files/config')).json.document.palettes;
    check(saved?.['brians-brain']?.firing === '#ff0000' && saved['brians-brain'].dying === '#0000ff', JSON.stringify(saved));
    check(await cellColor([30, 31]) === 'rgb(255, 0, 0)', `firing cell ${await cellColor([30, 31])}`);
    return editor(page).locator('.ca-custom');
  });

  await step('the cyclic automaton shows its fields, 12 rainbow colors, and 11 paint states', async () => {
    await select('automaton').selectOption('cyclic');
    // Custom is every automaton's, so it stays; the cyclic Custom has its own stops.
    check(await select('palette').inputValue() === 'custom', `palette ${await select('palette').inputValue()}`);
    await editor(page).getByText('Custom palette · 12 colors').waitFor();
    check(await editor(page).getByLabel('Custom stop 1 color').count() === 1, 'no cyclic stop pickers');
    await select('palette').selectOption('rainbow');
    await select('start').selectOption('random');
    await editor(page).getByText('Rainbow palette · 12 colors').waitFor();
    for (const name of ['cyclic_colors', 'cyclic_threshold', 'cyclic_neighborhood', 'seed']) check(!(await isHidden(name)), `${name} hidden`);
    for (const name of ['density', 'age_mode', 'rule']) check(await isHidden(name), `${name} shown`);
    const shown = await previewColors();
    const expected = palettes.cyclicColors(palettes.BUILTIN.cyclic.rainbow, 12).map(rgb);
    check(JSON.stringify(shown) === JSON.stringify(expected), `preview ${shown}`);
    const states = await editor(page).locator('.ca-states button').count();
    check(states === 11, `${states} paint states`);
    return page.locator('main');
  });

  await step('six colors, ocean and sunset palettes', async () => {
    await field('cyclic_colors').fill('6');
    await editor(page).getByText('Rainbow palette · 6 colors').waitFor();
    for (const name of ['ocean', 'sunset']) {
      await select('palette').selectOption(name);
      const label = name.charAt(0).toUpperCase() + name.slice(1);
      await editor(page).getByText(`${label} palette · 6 colors`).waitFor();
      const shown = await previewColors();
      const expected = palettes.cyclicColors(palettes.BUILTIN.cyclic[name], 6).map(rgb);
      check(JSON.stringify(shown) === JSON.stringify(expected), `${name} preview ${shown}`);
    }
    check(await editor(page).locator('.ca-states button').count() === 5, 'paint states for 6 colors');
    return editor(page);
  });

  await step('a threshold above the neighborhood is refused on the page', async () => {
    await field('cyclic_threshold').fill('5');
    await page.getByText('At most 4 with von Neumann neighbors.').waitFor();
    await select('cyclic_neighborhood').selectOption('moore');
    await page.getByText('At most 4 with von Neumann neighbors.').waitFor({ state: 'detached' });
    await select('cyclic_neighborhood').selectOption('von-neumann');
    await field('cyclic_threshold').fill('1');
    await page.getByText('At most 4 with von Neumann neighbors.').waitFor({ state: 'detached' });
    return page.locator('#options-panel');
  });

  await step('launch the cyclic run (faked)', async () => {
    await select('palette').selectOption('ocean');
    await page.locator('#bottom-action').click();
    await livePanel(page).getByText(/Generation \d+ · playing/).waitFor();
    const p = fake.launchBody.parameters;
    check(p.automaton === 'cyclic' && p.cyclic_colors === 6 && p.cyclic_threshold === 1 && p.cyclic_neighborhood === 'von-neumann' && p.palette === 'ocean', JSON.stringify(p));
    return livePanel(page);
  });

  await step("pause: the frame is edited with the run's states and colors", async () => {
    await livePanel(page).getByRole('button', { name: 'Pause' }).click();
    await editor(page).getByText(/Editing generation \d+ of the paused run/).waitFor();
    const colors = palettes.cyclicColors(palettes.BUILTIN.cyclic.ocean, 6);
    for (const cell of [[0, 0], [1, 0], [5, 0], [3, 2]]) {
      const expected = rgb(colors[(cell[0] + cell[1]) % 6]);
      check(await cellColor(cell) === expected, `cell ${cell}: ${await cellColor(cell)} != ${expected}`);
    }
    check(await editor(page).locator('.ca-states button').count() === 5, 'paint states for the run');
    return editor(page);
  });

  await step("the paused frame keeps the run's palette when the form switches automaton", async () => {
    // M6 review finding 1: the frame fell back to the form automaton's first palette.
    await select('automaton').selectOption('life');
    await editor(page).getByText('Ocean palette · 6 colors').waitFor();
    const colors = palettes.cyclicColors(palettes.BUILTIN.cyclic.ocean, 6);
    check(await cellColor([1, 0]) === rgb(colors[1]), `cell (1, 0) ${await cellColor([1, 0])} != ${rgb(colors[1])}`);
    await select('automaton').selectOption('cyclic');
    // Review finding 2: back on the run's automaton, the form shows the run's palette.
    check(await select('palette').inputValue() === 'ocean', `palette ${await select('palette').inputValue()}`);
    return editor(page);
  });

  await step('paint state 5 and play: set_frame carries it', async () => {
    await editor(page).getByRole('button', { name: 'State 5' }).click();
    await drag([20, 20], [20, 20]);
    check(await cellColor([20, 20]) === rgb(palettes.cyclicColors(palettes.BUILTIN.cyclic.ocean, 6)[5]), 'painted cell color');
    await editor(page).getByRole('button', { name: 'Play from here' }).click();
    await livePanel(page).getByText(/playing/).waitFor();
    const sent = fake.actions.find((item) => item.action === 'set_frame');
    check(sent, 'no set_frame sent');
    const digits = sent.args.rows.join('');
    check(digits[20 * 64 + 20] === '5', `cell (20, 20) sent as ${digits[20 * 64 + 20]}`);
    check(digits[21 * 64 + 20] === String((20 + 21) % 6), 'a neighbor changed');
    return livePanel(page);
  });

  await step("a palette change is live only while the form's automaton is the run's", async () => {
    let before = fake.actions.length;
    await select('palette').selectOption('sunset');
    await page.waitForTimeout(300);
    let sent = fake.actions.slice(before).filter((item) => item.action === 'set_palette');
    check(sent.length === 1 && sent[0].args.palette === 'sunset', `cyclic form: ${JSON.stringify(sent)}`);
    await select('automaton').selectOption('life');
    check(await select('palette').inputValue() === 'white', 'Life form kept a cyclic palette');
    before = fake.actions.length;
    await select('palette').selectOption('green');
    await page.waitForTimeout(300);
    sent = fake.actions.slice(before).filter((item) => item.action === 'set_palette');
    check(sent.length === 0, `Life form sent ${JSON.stringify(sent)} to the cyclic run`);
    return page.locator('#options-panel');
  });
}
