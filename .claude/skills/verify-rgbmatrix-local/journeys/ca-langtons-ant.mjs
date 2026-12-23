// ca-langtons-ant (cellular-automata M8, C9): Langton's Ant on the real page and
// controller. Choosing Langton's Ant shows its turn rule and ant count (the seed
// only for more than one ant), refuses a bad turn rule on the page, and offers its
// palettes, whose previews match ca_palettes.js; the editor's Ant tool places an
// ant facing up, turns it clockwise, and removes it; a drawing with ants saves to
// the real controller with #ant lines (read back through the API) and loads in a
// fresh page with its ant. Then, with a faked ant run: pause, turn one ant and
// place another on the paused frame, and play (set_frame carries the rows and the
// ants). Leaving the ant hides its fields and the Ant tool.
// See features/ca-langtons-ant.md. Needs a fresh run (no saved file).
//
//   bin/rgbm-browser journey journeys/ca-langtons-ant.mjs --name ca-langtons-ant

import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const SOURCE = process.env.RGBMATRIX_SOURCE
  || path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../../..');
const programs = path.join(SOURCE, 'matrix_controller/static/js/programs');
const BOARD = pathToFileURL(path.join(programs, 'ca_board.js')).href;
const PALETTES = pathToFileURL(path.join(programs, 'ca_palettes.js')).href;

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
  // The heading an ant's triangle shows: its wide base sits opposite its tip, so
  // the half of the cell with the most ant-colored pixels is behind it.
  const antHeading = (p, [x, y], hex) => editor(p).locator('canvas.ca-board').evaluate((canvas, [cx, cy, color]) => {
    const d = canvas.getContext('2d').getImageData(cx * 8, cy * 8, 8, 8).data;
    const want = [1, 3, 5].map((i) => parseInt(color.slice(i, i + 2), 16));
    const halves = { bottom: 0, left: 0, top: 0, right: 0 };
    for (let py = 0; py < 8; py += 1) {
      for (let px = 0; px < 8; px += 1) {
        const i = (py * 8 + px) * 4;
        if (Math.abs(d[i] - want[0]) + Math.abs(d[i + 1] - want[1]) + Math.abs(d[i + 2] - want[2]) > 40) continue;
        halves[py >= 4 ? 'bottom' : 'top'] += 1;
        halves[px < 4 ? 'left' : 'right'] += 1;
      }
    }
    const order = ['bottom', 'left', 'top', 'right']; // base behind heading up, right, down, left
    const best = order.reduce((a, b) => (halves[b] > halves[a] ? b : a));
    return halves[best] ? order.indexOf(best) : -1;
  }, [x, y, hex]);
  const isHidden = (name) => field(name).first().evaluate((el) => Boolean(el.closest('[hidden]')));
  const disabledOptions = (name) => select(name).locator('option').evaluateAll(
    (options) => options.filter((o) => o.disabled).map((o) => o.value));
  const antButton = (p) => editor(p).getByRole('button', { name: 'Ant', exact: true });

  async function tap(p, [x, y]) {
    await editor(p).locator('canvas.ca-board').scrollIntoViewIfNeeded();
    const box = await editor(p).locator('canvas.ca-board').boundingBox();
    await p.mouse.click(box.x + (x + 0.5) * box.width / 64, box.y + (y + 0.5) * box.height / 64);
  }
  async function drag(from, to) {
    await editor(page).locator('canvas.ca-board').scrollIntoViewIfNeeded();
    const box = await editor(page).locator('canvas.ca-board').boundingBox();
    const at = ([x, y]) => [box.x + (x + 0.5) * box.width / 64, box.y + (y + 0.5) * box.height / 64];
    await page.mouse.move(...at(from));
    await page.mouse.down();
    await page.mouse.move(...at(to), { steps: 8 });
    await page.mouse.up();
  }

  // ---- The fake ant run ----
  const fake = { runId: 81, running: false, launchBody: null, actions: [], generation: 0, revision: 0, paused: false, edited: false, board: null, palette: null };
  const matrix = (await api('/api/v1/matrix-settings')).json.values;
  let fileRevision = 0;
  const snapshot = () => ({
    protocol_version: 1, run_id: fake.runId, visualization_id: 'cellular_automata', revision: fake.revision, connected: true,
    state: {
      generation: fake.generation, paused: fake.paused, reason: fake.paused ? 'user' : null, steps_back: fake.generation,
      edited: fake.edited, rule: 'LLRR', palette: fake.palette, age_mode: false, automaton: 'langtons-ant', states: 4,
    },
  });
  const withFrame = () => ({ ...snapshot(), frame: { width: 64, height: 64, rows: model.encodeFrame(fake.board), ants: model.frameAnts(fake.board) } });
  await page.route('**/api/v1/run', async (route) => {
    fake.launchBody = route.request().postDataJSON();
    const parameters = fake.launchBody.parameters;
    fake.running = true;
    fake.palette = parameters.palette;
    // Two ants and a short trail of colors 1-3, as a few generations of LLRR leave.
    fake.board = model.createBoard();
    for (const [x, y, color] of [[31, 32, 1], [30, 32, 2], [30, 31, 3], [11, 10, 1]]) model.paint(fake.board, x, y, color);
    fake.board.ants = [[32, 32, 0], [10, 10, 1]];
    fileRevision = (await api('/api/v1/programs/cellular_automata/files/config')).json.revision;
    await route.fulfill({ json: { visualization_id: 'cellular_automata', parameters, pid: 4281, run_id: fake.runId } });
  });
  await page.route('**/api/v1/status', async (route) => {
    if (!fake.running) return route.continue();
    await route.fulfill({ json: {
      state: 'running', visualization_id: 'cellular_automata', parameters: fake.launchBody.parameters,
      matrix_settings: matrix, program_files: { config: fileRevision }, last_visualization_id: 'cellular_automata',
      pid: 4281, started_at: 1, run_id: fake.runId, last_exit_code: null, last_error: null,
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
      fake.board = model.decodeFrame({ width: 64, height: 64, rows: args.rows, ants: args.ants });
      fake.edited = true;
    }
    if (body.action !== 'get_frame') fake.revision += 1;
    const reply = fake.paused && (args.frame || body.action === 'set_frame' || body.action === 'get_frame') ? withFrame() : snapshot();
    await route.fulfill({ json: reply });
  });

  await step("Langton's Ant shows its turn rule and ant count and hides the rest", async () => {
    await page.goto(base + '/programs/cellular_automata', { waitUntil: 'networkidle' });
    const automata = await select('automaton').locator('option').allTextContents();
    check(JSON.stringify(automata) === JSON.stringify(['life', 'brians-brain', 'cyclic', 'wireworld', 'langtons-ant', 'elementary']), `automata ${automata}`);
    check(await antButton(page).isHidden(), 'Ant tool shown for Life');
    for (const name of ['ant_rule', 'ant_count']) check(await isHidden(name), `${name} shown for Life`);
    await select('automaton').selectOption('langtons-ant');
    await editor(page).getByText('Mono palette · 2 colors').waitFor();
    check(await select('start').inputValue() === 'random', `start ${await select('start').inputValue()}`);
    check(await select('palette').inputValue() === 'mono', `palette ${await select('palette').inputValue()}`);
    check(JSON.stringify(await disabledOptions('start')) === JSON.stringify(['one-cell', 'library', 'starter']), `disabled starts ${await disabledOptions('start')}`);
    const disabled = await disabledOptions('palette');
    check(JSON.stringify(disabled) === JSON.stringify(['white', 'green', 'amber', 'ember', 'electric', 'flame', 'neon', 'rainbow', 'ocean', 'sunset', 'classic', 'copper', 'circuit', 'snow', 'phosphor', 'rose']), `disabled palettes ${disabled}`);
    check(await field('ant_rule').inputValue() === 'RL', `rule ${await field('ant_rule').inputValue()}`);
    for (const name of ['ant_rule', 'ant_count']) check(!(await isHidden(name)), `${name} hidden`);
    for (const name of ['density', 'seed', 'rule', 'pattern', 'starter', 'age_mode', 'cyclic_colors']) check(await isHidden(name), `${name} shown`);
    await page.getByText('One ant in the middle of an empty board, facing up: the classic start.').waitFor();
    await field('ant_count').fill('2');
    await page.getByText('The first ant starts in the middle facing up; the seed places the others.').waitFor();
    check(!(await isHidden('seed')), 'seed hidden with two ants');
    await antButton(page).waitFor();
    return page.locator('#options-panel');
  });

  await step('a bad turn rule is refused on the page; LLRR gives four colors', async () => {
    const problem = 'Use 2-16 letters L, R, N, or U, one per color, like RL or LLRR.';
    await field('ant_rule').fill('RX');
    await page.getByText(problem).waitFor();
    await field('ant_rule').fill('LLRR');
    await page.getByText(problem).waitFor({ state: 'detached' });
    await editor(page).getByText('Mono palette · 4 colors').waitFor();
    check(await editor(page).locator('.ca-states button').count() === 3, 'paint states for four colors');
    return page.locator('#options-panel');
  });

  for (const name of ['mono', 'heat', 'aurora']) {
    await step(`ant ${name} palette preview`, async () => {
      await select('palette').selectOption(name);
      const label = name.charAt(0).toUpperCase() + name.slice(1);
      await editor(page).getByText(`${label} palette · 4 colors`).waitFor();
      const shown = await previewColors();
      const expected = palettes.previewStrip(palettes.BUILTIN['langtons-ant'][name], false, 'langtons-ant', 4).map(rgb);
      check(JSON.stringify(shown) === JSON.stringify(expected), `${name}: preview ${shown} != ${expected}`);
      return editor(page).locator('.ca-preview');
    });
  }

  await step('the Ant tool places an ant facing up, turns it, and removes it', async () => {
    await select('palette').selectOption('mono');
    const colors = palettes.BUILTIN['langtons-ant'].mono;
    await antButton(page).click();
    check(await antButton(page).getAttribute('aria-pressed') === 'true', 'Ant tool not pressed');
    await tap(page, [20, 20]);
    await editor(page).getByText('Ant placed, facing up.').waitFor();
    check(await cellColor(page, [20, 20]) === rgb(colors.ant), `ant ${await cellColor(page, [20, 20])}`);
    check(await antHeading(page, [20, 20], colors.ant) === 0, `heading ${await antHeading(page, [20, 20], colors.ant)}`);
    await tap(page, [20, 20]);
    await editor(page).getByText('Ant turned clockwise.').waitFor();
    check(await antHeading(page, [20, 20], colors.ant) === 1, `turned heading ${await antHeading(page, [20, 20], colors.ant)}`);
    // A second ant, turned three times and then removed by the fifth tap.
    for (let i = 0; i < 4; i += 1) await tap(page, [40, 30]);
    check(await antHeading(page, [40, 30], colors.ant) === 3, `left heading ${await antHeading(page, [40, 30], colors.ant)}`);
    await tap(page, [40, 30]);
    await editor(page).getByText('Ant removed.').waitFor();
    check(await cellColor(page, [40, 30]) === rgb(colors.dead), `removed ant left ${await cellColor(page, [40, 30])}`);
    return editor(page).locator('canvas.ca-board');
  });

  await step('draw colors beside the ant and save: the file keeps the ant', async () => {
    const colors = palettes.BUILTIN['langtons-ant'].mono;
    await editor(page).getByRole('button', { name: 'State 3', exact: true }).click();
    check(await antButton(page).getAttribute('aria-pressed') === 'false', 'a state button left the Ant tool on');
    await drag([22, 20], [26, 20]);
    check(await cellColor(page, [24, 20]) === rgb(palettes.stateColors('langtons-ant', colors, 4)[3]), `color 3 ${await cellColor(page, [24, 20])}`);
    check(await cellColor(page, [20, 20]) === rgb(colors.ant), 'drawing moved the ant');
    await editor(page).getByRole('textbox', { name: 'Pattern name' }).fill('verify ants');
    await editor(page).getByRole('button', { name: 'Save pattern' }).click();
    await page.getByText('Saved patterns and colors updated on the Pi.').waitFor();
    const saved = (await api('/api/v1/programs/cellular_automata/files/config')).json.document.patterns;
    check(saved.length === 1 && saved[0].automaton === 'langtons-ant', JSON.stringify(saved));
    check(saved[0].rle.startsWith('#ant 0 0 E\nx = 7, y = 1, rule = LLRR'), saved[0].rle);
    const pattern = model.decodeRle(saved[0].rle);
    check(JSON.stringify(pattern.ants) === JSON.stringify([[0, 0, 1]]) && model.maxState(pattern) === 3, saved[0].rle);
    check(await select('start').inputValue() === 'saved' && await select('saved_pattern').inputValue() === 'verify ants', 'Start did not switch to the saved pattern');
    return page.locator('#options-panel');
  });

  await step('a fresh page loads the saved pattern with its ant', async () => {
    const other = await freshPage();
    await other.goto(base + '/programs/cellular_automata', { waitUntil: 'networkidle' });
    await other.locator('select[name="automaton"]').selectOption('langtons-ant');
    await other.locator('[name="ant_rule"]').fill('LLRR');
    const item = editor(other).locator('.ca-saved-item', { hasText: 'verify ants' });
    await item.getByRole('button', { name: 'Load' }).click();
    await editor(other).getByText('Loaded "verify ants".').waitFor();
    // Centered: the 7x1 pattern's left end lands at x 28, y 31.
    const colors = palettes.BUILTIN['langtons-ant'].mono;
    check(await cellColor(other, [28, 31]) === rgb(colors.ant), `loaded ant ${await cellColor(other, [28, 31])}`);
    check(await antHeading(other, [28, 31], colors.ant) === 1, 'loaded ant does not face right');
    await other.close();
    return editor(page);
  });

  await step('launch two LLRR ants (faked)', async () => {
    await select('palette').selectOption('heat');
    await select('start').selectOption('random');
    await field('ant_count').fill('2');
    await page.locator('#bottom-action').click();
    await livePanel(page).getByText(/Generation \d+ · playing/).waitFor();
    const p = fake.launchBody.parameters;
    check(p.automaton === 'langtons-ant' && p.start === 'random' && p.ant_rule === 'LLRR' && p.ant_count === 2 && p.palette === 'heat', JSON.stringify(p));
    return livePanel(page);
  });

  await step("pause: the frame shows the run's ants in its colors", async () => {
    await livePanel(page).getByRole('button', { name: 'Pause' }).click();
    await editor(page).getByText(/Editing generation \d+ of the paused run/).waitFor();
    const colors = palettes.BUILTIN['langtons-ant'].heat;
    check(await cellColor(page, [32, 32]) === rgb(colors.ant), `ant 1 ${await cellColor(page, [32, 32])}`);
    check(await antHeading(page, [10, 10], colors.ant) === 1, 'ant 2 does not face right');
    check(await cellColor(page, [30, 31]) === rgb(palettes.stateColors('langtons-ant', colors, 4)[3]), `color 3 ${await cellColor(page, [30, 31])}`);
    return editor(page);
  });

  await step('turn one ant, place another, and play: set_frame carries the ants', async () => {
    await antButton(page).click();
    await tap(page, [10, 10]);
    await tap(page, [50, 50]);
    await editor(page).getByRole('button', { name: 'Play from here' }).click();
    await livePanel(page).getByText(/playing/).waitFor();
    const sent = fake.actions.find((item) => item.action === 'set_frame');
    check(sent, 'no set_frame sent');
    check(JSON.stringify(sent.args.ants) === JSON.stringify([[32, 32, 0], [10, 10, 2], [50, 50, 0]]), `ants ${JSON.stringify(sent.args.ants)}`);
    const digits = sent.args.rows.join('');
    check(digits[31 * 64 + 30] === '3' && digits[32 * 64 + 31] === '1', 'the colors changed');
    return livePanel(page);
  });

  await step('leaving the ant hides its fields and the Ant tool', async () => {
    await select('automaton').selectOption('life');
    for (const name of ['ant_rule', 'ant_count']) check(await isHidden(name), `${name} shown for Life`);
    check(!(await isHidden('density')), 'density hidden for Life');
    return page.locator('#options-panel');
  });
}
