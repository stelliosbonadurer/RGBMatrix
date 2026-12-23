// ca-elementary (cellular-automata M9, C8): the 1-D elementary rules on the real
// page and controller. Choosing Elementary shows its rule number (with density and
// seed for a random row, neither for one cell), refuses a rule number out of range
// on the page, disables library and starter starts, hides the library list, and
// offers its palettes, whose previews match ca_palettes.js; the editor paints only
// the newest (bottom) row wherever the finger lands, mirrored left-right but never
// top-bottom, refuses a two-row RLE paste, and saves a one-row pattern to the real
// controller (read back through the API), which a fresh page loads on the newest
// row. Then, with a faked Rule 90 run from one cell: pause, the waterfall shows in
// the palette's colors, Clear empties only the newest row, a tap paints it, and
// play (set_frame carries the new newest row and the unchanged older rows).
// Leaving Elementary hides its field and moves the one-cell start back to random.
// See features/ca-elementary.md. Needs a fresh run (no saved file).
//
//   bin/rgbm-browser journey journeys/ca-elementary.mjs --name ca-elementary

import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const SOURCE = process.env.RGBMATRIX_SOURCE
  || path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../../..');
const programs = path.join(SOURCE, 'matrix_controller/static/js/programs');
const BOARD = pathToFileURL(path.join(programs, 'ca_board.js')).href;
const PALETTES = pathToFileURL(path.join(programs, 'ca_palettes.js')).href;

// A Rule `number` waterfall after `steps` generations from one cell, as the engine
// draws it: each generation scrolls up a row and the bottom row is the newest.
function waterfall(model, number, steps) {
  const b = model.createBoard();
  const at = (x, y) => b.cells[y * 64 + ((x + 64) % 64)];
  b.cells[63 * 64 + 32] = 1;
  for (let n = 0; n < steps; n += 1) {
    const row = Array.from({ length: 64 }, (_unused, x) => (number >> (4 * at(x - 1, 63) + 2 * at(x, 63) + at(x + 1, 63))) & 1);
    b.cells.copyWithin(0, 64);
    b.cells.set(row, 63 * 64);
  }
  return b;
}

export default async function (ctx) {
  const { page, step, check, api, freshPage, base } = ctx;
  const model = await import(BOARD);
  const palettes = await import(PALETTES);
  const editor = (p) => p.getByRole('region', { name: 'Pattern editor' });
  const livePanel = (p) => p.getByRole('region', { name: 'Live controls' });
  const select = (name) => page.locator(`select[name="${name}"]`);
  const field = (name) => page.locator(`[name="${name}"]`);
  const rgb = (hex) => `rgb(${[1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16)).join(', ')})`;
  const previewColors = () => editor(page).locator('.ca-preview .ca-preview-cell').evaluateAll(
    (cells) => cells.map((cell) => getComputedStyle(cell).backgroundColor));
  const cellColor = (p, [x, y]) => editor(p).locator('canvas.ca-board').evaluate((canvas, [cx, cy]) => {
    const d = canvas.getContext('2d').getImageData(cx * 8 + 4, cy * 8 + 4, 1, 1).data;
    return `rgb(${d[0]}, ${d[1]}, ${d[2]})`;
  }, [x, y]);
  const isHidden = (name) => field(name).first().evaluate((el) => Boolean(el.closest('[hidden]')));
  const disabledOptions = (name) => select(name).locator('option').evaluateAll(
    (options) => options.filter((o) => o.disabled).map((o) => o.value));
  const librarySelect = (p) => editor(p).getByRole('combobox', { name: 'Library pattern' });
  const at = (box, [x, y]) => [box.x + (x + 0.5) * box.width / 64, box.y + (y + 0.5) * box.height / 64];

  async function tap(p, cell) {
    await editor(p).locator('canvas.ca-board').scrollIntoViewIfNeeded();
    const box = await editor(p).locator('canvas.ca-board').boundingBox();
    await p.mouse.click(...at(box, cell));
  }
  async function drag(from, to) {
    await editor(page).locator('canvas.ca-board').scrollIntoViewIfNeeded();
    const box = await editor(page).locator('canvas.ca-board').boundingBox();
    await page.mouse.move(...at(box, from));
    await page.mouse.down();
    await page.mouse.move(...at(box, to), { steps: 8 });
    await page.mouse.up();
  }

  // ---- The fake Rule 90 run ----
  const GENERATIONS = 20;
  const fake = { runId: 91, running: false, launchBody: null, actions: [], generation: 0, revision: 0, paused: false, edited: false, board: null, palette: null };
  const matrix = (await api('/api/v1/matrix-settings')).json.values;
  let fileRevision = 0;
  const snapshot = () => ({
    protocol_version: 1, run_id: fake.runId, visualization_id: 'cellular_automata', revision: fake.revision, connected: true,
    state: {
      generation: fake.generation, paused: fake.paused, reason: fake.paused ? 'user' : null, steps_back: fake.generation,
      edited: fake.edited, rule: 'W90', palette: fake.palette, age_mode: false, automaton: 'elementary', states: 2,
    },
  });
  const withFrame = () => ({ ...snapshot(), frame: { width: 64, height: 64, rows: model.encodeFrame(fake.board) } });
  await page.route('**/api/v1/run', async (route) => {
    fake.launchBody = route.request().postDataJSON();
    const parameters = fake.launchBody.parameters;
    fake.running = true;
    fake.palette = parameters.palette;
    fake.board = waterfall(model, 90, GENERATIONS);
    fake.generation = GENERATIONS;
    fileRevision = (await api('/api/v1/programs/cellular_automata/files/config')).json.revision;
    await route.fulfill({ json: { visualization_id: 'cellular_automata', parameters, pid: 4291, run_id: fake.runId } });
  });
  await page.route('**/api/v1/status', async (route) => {
    if (!fake.running) return route.continue();
    await route.fulfill({ json: {
      state: 'running', visualization_id: 'cellular_automata', parameters: fake.launchBody.parameters,
      matrix_settings: matrix, program_files: { config: fileRevision }, last_visualization_id: 'cellular_automata',
      pid: 4291, started_at: 1, run_id: fake.runId, last_exit_code: null, last_error: null,
      runtime_control: { available: true, connected: true }, frame_rate: null,
    } });
  });
  // The fake keeps the board of generation 20 while it "plays", so the paused
  // frame is a known waterfall.
  await page.route('**/api/v1/runtime', async (route) => route.fulfill({ json: snapshot() }));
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

  await step('Elementary shows its rule number, density, and seed and hides the rest', async () => {
    await page.goto(base + '/programs/cellular_automata', { waitUntil: 'networkidle' });
    const automata = await select('automaton').locator('option').allTextContents();
    check(JSON.stringify(automata) === JSON.stringify(['life', 'brians-brain', 'cyclic', 'wireworld', 'langtons-ant', 'elementary']), `automata ${automata}`);
    check(await isHidden('elementary_rule'), 'elementary_rule shown for Life');
    await select('automaton').selectOption('elementary');
    await editor(page).getByText('Snow palette · 2 states').waitFor();
    check(await select('start').inputValue() === 'random', `start ${await select('start').inputValue()}`);
    check(await select('palette').inputValue() === 'snow', `palette ${await select('palette').inputValue()}`);
    check(JSON.stringify(await disabledOptions('start')) === JSON.stringify(['library', 'starter']), `disabled starts ${await disabledOptions('start')}`);
    const disabled = await disabledOptions('palette');
    check(JSON.stringify(disabled) === JSON.stringify(['white', 'green', 'amber', 'ember', 'electric', 'flame', 'neon', 'rainbow', 'ocean', 'sunset', 'classic', 'copper', 'circuit', 'mono', 'heat', 'aurora']), `disabled palettes ${disabled}`);
    check(await field('elementary_rule').inputValue() === '30', `rule ${await field('elementary_rule').inputValue()}`);
    for (const name of ['elementary_rule', 'density', 'seed']) check(!(await isHidden(name)), `${name} hidden`);
    for (const name of ['rule', 'pattern', 'starter', 'age_mode', 'ant_rule', 'ant_count', 'cyclic_colors']) check(await isHidden(name), `${name} shown`);
    await page.getByText(/One cell lights the middle of the first row/).waitFor();
    await editor(page).getByText(/Only the newest \(bottom\) row can be edited/).waitFor();
    check(await librarySelect(page).isHidden(), 'library list shown for the 1-D rules');
    return page.locator('#options-panel');
  });

  await step('one cell hides density and seed; a rule number out of range is refused', async () => {
    await select('start').selectOption('one-cell');
    for (const name of ['density', 'seed']) check(await isHidden(name), `${name} shown for one cell`);
    await field('elementary_rule').fill('300');
    // The page's own number check answers first.
    await page.getByText('Elementary rule must be at most 255.').waitFor();
    await field('elementary_rule').fill('90');
    await page.getByText('Elementary rule must be at most 255.').waitFor({ state: 'detached' });
    return page.locator('#options-panel');
  });

  for (const name of ['snow', 'phosphor', 'rose']) {
    await step(`elementary ${name} palette preview`, async () => {
      await select('palette').selectOption(name);
      const label = name.charAt(0).toUpperCase() + name.slice(1);
      await editor(page).getByText(`${label} palette · 2 states`).waitFor();
      const shown = await previewColors();
      const expected = palettes.previewStrip(palettes.BUILTIN.elementary[name], false, 'elementary', 2).map(rgb);
      check(JSON.stringify(shown) === JSON.stringify(expected), `${name}: preview ${shown} != ${expected}`);
      return editor(page).locator('.ca-preview');
    });
  }

  await step('a drag anywhere paints the newest row, mirrored left-right only', async () => {
    await select('palette').selectOption('snow');
    const colors = palettes.BUILTIN.elementary.snow;
    await editor(page).getByRole('combobox', { name: 'Mirror' }).selectOption('both');
    await drag([10, 20], [14, 20]);
    for (const x of [10, 12, 14, 49, 53]) check(await cellColor(page, [x, 63]) === rgb(colors.alive), `newest row x ${x}: ${await cellColor(page, [x, 63])}`);
    for (const cell of [[12, 20], [12, 43], [12, 0], [51, 0], [15, 63], [48, 63]]) {
      check(await cellColor(page, cell) === rgb(colors.dead), `painted ${cell}: ${await cellColor(page, cell)}`);
    }
    await editor(page).getByRole('combobox', { name: 'Mirror' }).selectOption('off');
    return editor(page).locator('canvas.ca-board');
  });

  await step('a two-row RLE paste is refused', async () => {
    await editor(page).getByText('RLE text').click();
    await editor(page).getByRole('textbox', { name: 'RLE text' }).fill('x = 2, y = 2\no$bo!');
    await editor(page).getByRole('button', { name: 'Place on the board' }).click();
    await editor(page).getByText('A 1-D pattern is one row; this one is 2 rows high.').waitFor();
    check(await cellColor(page, [12, 63]) === rgb(palettes.BUILTIN.elementary.snow.alive), 'the refused paste changed the drawing');
    return editor(page).locator('.ca-rle-details');
  });

  await step('save the row: the file holds one row', async () => {
    await editor(page).getByRole('textbox', { name: 'Pattern name' }).fill('verify row');
    await editor(page).getByRole('button', { name: 'Save pattern' }).click();
    await page.getByText('Saved patterns and colors updated on the Pi.').waitFor();
    const saved = (await api('/api/v1/programs/cellular_automata/files/config')).json.document.patterns;
    check(saved.length === 1 && saved[0].automaton === 'elementary', JSON.stringify(saved));
    check(saved[0].rle.startsWith('x = 44, y = 1, rule = W90\n'), saved[0].rle);
    const pattern = model.decodeRle(saved[0].rle);
    check(model.liveCount(pattern) === 10, `live ${model.liveCount(pattern)}`);
    check(await select('start').inputValue() === 'saved' && await select('saved_pattern').inputValue() === 'verify row', 'Start did not switch to the saved pattern');
    return page.locator('#options-panel');
  });

  await step('a fresh page loads the saved row on the newest row', async () => {
    const other = await freshPage();
    await other.goto(base + '/programs/cellular_automata', { waitUntil: 'networkidle' });
    await other.locator('select[name="automaton"]').selectOption('elementary');
    const item = editor(other).locator('.ca-saved-item', { hasText: 'verify row' });
    await item.getByRole('button', { name: 'Load' }).click();
    await editor(other).getByText('Loaded "verify row".').waitFor();
    // 44 wide, centered: x 10..53 on row 63, as drawn.
    const alive = rgb(palettes.BUILTIN.elementary.snow.alive);
    for (const x of [10, 14, 49, 53]) check(await cellColor(other, [x, 63]) === alive, `loaded x ${x}: ${await cellColor(other, [x, 63])}`);
    check(await cellColor(other, [12, 62]) !== alive, 'loaded above the newest row');
    await other.close();
    return editor(page);
  });

  await step('launch Rule 90 from one cell (faked)', async () => {
    await select('start').selectOption('one-cell');
    await select('palette').selectOption('rose');
    await page.locator('#bottom-action').click();
    await livePanel(page).getByText(/Generation \d+ · playing/).waitFor();
    const p = fake.launchBody.parameters;
    check(p.automaton === 'elementary' && p.start === 'one-cell' && p.elementary_rule === 90 && p.palette === 'rose', JSON.stringify(p));
    return livePanel(page);
  });

  await step('pause: the waterfall shows in the run\'s colors', async () => {
    await livePanel(page).getByRole('button', { name: 'Pause' }).click();
    await editor(page).getByText(/Editing generation 20 of the paused run.*newest \(bottom\) row/).waitFor();
    const colors = palettes.BUILTIN.elementary.rose;
    // Generation 0 (the one cell) has scrolled up 20 rows; row 63 is generation 20,
    // whose 2^popcount(20) = 4 cells sit 12 and 20 from the middle.
    check(await cellColor(page, [32, 43]) === rgb(colors.alive), `apex ${await cellColor(page, [32, 43])}`);
    check(await cellColor(page, [31, 43]) === rgb(colors.dead), 'beside the apex is lit');
    for (const x of [12, 20, 44, 52]) check(await cellColor(page, [x, 63]) === rgb(colors.alive), `row 20 x ${x}`);
    return editor(page);
  });

  await step('Clear empties only the newest row; a tap paints it; play sends the frame', async () => {
    await editor(page).getByRole('button', { name: 'Clear', exact: true }).click();
    const colors = palettes.BUILTIN.elementary.rose;
    check(await cellColor(page, [12, 63]) === rgb(colors.dead), 'Clear left the newest row');
    check(await cellColor(page, [32, 43]) === rgb(colors.alive), 'Clear erased an older row');
    await editor(page).getByRole('button', { name: 'Draw', exact: true }).click();
    await tap(page, [5, 30]);
    check(await cellColor(page, [5, 63]) === rgb(colors.alive), 'the tap did not paint the newest row');
    check(await cellColor(page, [5, 30]) === rgb(colors.dead), 'the tap painted an older row');
    await editor(page).getByRole('button', { name: 'Play from here' }).click();
    await livePanel(page).getByText(/playing/).waitFor();
    const sent = fake.actions.find((item) => item.action === 'set_frame');
    check(sent, 'no set_frame sent');
    check(sent.args.ants === undefined, 'ants sent for the 1-D rules');
    const digits = sent.args.rows.join('');
    const expected = model.encodeFrame(waterfall(model, 90, GENERATIONS)).join('');
    check(digits.slice(0, 63 * 64) === expected.slice(0, 63 * 64), 'the older rows changed');
    const newest = digits.slice(63 * 64);
    check(newest === '0'.repeat(5) + '1' + '0'.repeat(58), `newest row ${newest}`);
    return livePanel(page);
  });

  await step('leaving Elementary hides its field and moves one cell back to random', async () => {
    await select('automaton').selectOption('life');
    check(await isHidden('elementary_rule'), 'elementary_rule shown for Life');
    check(await select('start').inputValue() === 'random', `start ${await select('start').inputValue()}`);
    check(JSON.stringify(await disabledOptions('start')) === JSON.stringify(['one-cell', 'starter']), `Life disabled starts ${await disabledOptions('start')}`);
    // The board area is hidden while the run plays; the library row itself is shown again.
    check(!(await editor(page).locator('select[aria-label="Library pattern"]').evaluate((el) => el.parentElement.hidden)), 'library row hidden for Life');
    return page.locator('#options-panel');
  });
}
