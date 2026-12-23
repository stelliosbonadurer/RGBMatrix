// ca-palettes (cellular-automata M5, B5): every palette, plain and age mode, in
// the pattern editor's Colors section and board; custom colors saved to the real
// controller and read back; then, with a faked run, palette and age-mode changes
// sent live (set_palette) without counting as unsent changes, custom colors resent
// when saved, a refused change put back, and a change from another device followed.
// See features/ca-palettes.md. Needs a fresh run (no saved file).
//
//   bin/rgbm-browser journey journeys/ca-palettes.mjs --name ca-palettes

import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const SOURCE = process.env.RGBMATRIX_SOURCE
  || path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../../..');
const PALETTES = pathToFileURL(path.join(SOURCE, 'matrix_controller/static/js/programs/ca_palettes.js')).href;

export default async function (ctx) {
  const { page, step, check, api, base } = ctx;
  const palettes = await import(PALETTES);
  const editor = (p) => p.getByRole('region', { name: 'Pattern editor' });
  const livePanel = (p) => p.getByRole('region', { name: 'Live controls' });
  const paletteSelect = () => page.locator('select[name="palette"]');
  const ageSwitch = () => page.locator('input[name="age_mode"]');
  const previewColors = () => editor(page).locator('.ca-preview .ca-preview-cell').evaluateAll(
    (cells) => cells.map((cell) => getComputedStyle(cell).backgroundColor));
  const rgb = (hex) => `rgb(${[1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16)).join(', ')})`;
  const dirtyText = async () => (await page.locator('#dirty-count').textContent()) || '';
  const lastAction = () => fake.actions.at(-1);

  async function drag(from, to) {
    await editor(page).locator('canvas.ca-board').scrollIntoViewIfNeeded();
    const box = await editor(page).locator('canvas.ca-board').boundingBox();
    const at = ([x, y]) => [box.x + (x + 0.5) * box.width / 64, box.y + (y + 0.5) * box.height / 64];
    await page.mouse.move(...at(from));
    await page.mouse.down();
    await page.mouse.move(...at(to), { steps: 8 });
    await page.mouse.up();
  }

  // The board's pixel at a cell's center, read from the canvas.
  const cellColor = ([x, y]) => editor(page).locator('canvas.ca-board').evaluate((canvas, [cx, cy]) => {
    const d = canvas.getContext('2d').getImageData(cx * 8 + 4, cy * 8 + 4, 1, 1).data;
    return `rgb(${d[0]}, ${d[1]}, ${d[2]})`;
  }, [x, y]);

  // ---- The fake run ----
  const fake = { runId: 52, running: false, launchBody: null, actions: [], generation: 0, palette: 'white', ageMode: false, refuseNext: false };
  const matrix = (await api('/api/v1/matrix-settings')).json.values;
  let fileRevision = 0;
  const snapshot = () => ({
    protocol_version: 1, run_id: fake.runId, visualization_id: 'cellular_automata', revision: 1, connected: true,
    state: { generation: fake.generation, paused: false, reason: null, steps_back: 3, edited: false, rule: 'B3/S23', palette: fake.palette, age_mode: fake.ageMode },
  });
  await page.route('**/api/v1/run', async (route) => {
    fake.launchBody = route.request().postDataJSON();
    fake.running = true;
    fake.palette = fake.launchBody.parameters.palette;
    fake.ageMode = fake.launchBody.parameters.age_mode;
    fileRevision = (await api('/api/v1/programs/cellular_automata/files/config')).json.revision;
    await route.fulfill({ json: { visualization_id: 'cellular_automata', parameters: fake.launchBody.parameters, pid: 4243, run_id: fake.runId } });
  });
  await page.route('**/api/v1/status', async (route) => {
    if (!fake.running) return route.continue();
    await route.fulfill({ json: {
      state: 'running', visualization_id: 'cellular_automata', parameters: fake.launchBody.parameters,
      matrix_settings: matrix, program_files: { config: fileRevision }, last_visualization_id: 'cellular_automata',
      pid: 4243, started_at: 1, run_id: fake.runId, last_exit_code: null, last_error: null,
      runtime_control: { available: true, connected: true }, frame_rate: null,
    } });
  });
  await page.route('**/api/v1/runtime', async (route) => {
    fake.generation += 3;
    await route.fulfill({ json: snapshot() });
  });
  await page.route('**/api/v1/runtime/actions', async (route) => {
    const body = route.request().postDataJSON();
    fake.actions.push(body);
    if (body.action === 'set_palette') {
      if (fake.refuseNext) {
        fake.refuseNext = false;
        return route.fulfill({ status: 400, json: { error: { code: 'invalid_value', message: 'the run refused the palette' } } });
      }
      fake.palette = body.args.palette;
      fake.ageMode = body.args.age_mode;
    }
    await route.fulfill({ json: snapshot() });
  });

  await step('page opens with the Colors section showing White', async () => {
    await page.goto(base + '/programs/cellular_automata', { waitUntil: 'networkidle' });
    await editor(page).getByText('White palette · age mode off').waitFor();
    // Since M6 (D-033) the select lists every automaton's palettes; Life's are the enabled ones.
    const options = await paletteSelect().locator('option:not([disabled])').allTextContents();
    check(JSON.stringify(options) === JSON.stringify(['white', 'green', 'amber', 'ember', 'custom']), `palette choices ${options}`);
    await drag([28, 30], [36, 30]); // something to see in each palette
    return editor(page);
  });

  for (const name of ['white', 'green', 'amber', 'ember']) {
    for (const age of [false, true]) {
      await step(`${name} palette, age mode ${age ? 'on' : 'off'}`, async () => {
        await paletteSelect().selectOption(name);
        await ageSwitch().setChecked(age);
        const label = name.charAt(0).toUpperCase() + name.slice(1);
        await editor(page).getByText(`${label} palette · age mode ${age ? 'on' : 'off'}`).waitFor();
        const colors = palettes.BUILTIN.life[name];
        const shown = await previewColors();
        const expected = palettes.previewStrip(colors, age).map(rgb);
        check(JSON.stringify(shown) === JSON.stringify(expected), `preview ${shown} != ${expected}`);
        check(await cellColor([30, 30]) === rgb(colors.alive), `board cell ${await cellColor([30, 30])}`);
        return editor(page).locator('.ca-preview');
      });
    }
  }

  await step('custom colors: edit, save to the controller, read back', async () => {
    await ageSwitch().setChecked(false);
    await paletteSelect().selectOption('custom');
    await editor(page).getByText('Custom palette', { exact: true }).click();
    await editor(page).getByLabel('Custom alive color').fill('#ff0000');
    await editor(page).getByLabel('Custom background color').fill('#101828');
    await editor(page).getByText('custom colors not saved').waitFor();
    check(await cellColor([30, 30]) === 'rgb(255, 0, 0)', 'the board does not show the unsaved custom alive color');
    await editor(page).getByRole('button', { name: 'Save colors' }).click();
    await page.getByText('Saved patterns and colors updated on the Pi.').waitFor();
    const files = await api('/api/v1/programs/cellular_automata/files/config');
    const saved = files.json.document.palettes?.life;
    check(saved?.alive === '#ff0000' && saved?.dead === '#101828', `saved ${JSON.stringify(saved)}`);
    check(await editor(page).getByRole('button', { name: 'Save colors' }).isDisabled(), 'Save colors still enabled after saving');
    return editor(page).locator('.ca-custom');
  });

  await step('another device saves a pattern meanwhile; saving colors keeps it', async () => {
    // M5 review finding 1: a save built on a stale draft dropped the other pattern.
    await editor(page).getByLabel('Custom alive color').fill('#123456');
    await editor(page).getByText('custom colors not saved').waitFor();
    const current = (await api('/api/v1/programs/cellular_automata/files/config')).json;
    const other = { name: 'from another phone', automaton: 'life', rle: 'x = 3, y = 1, rule = B3/S23\n3o!' };
    const put = await api('/api/v1/programs/cellular_automata/files/config', {
      method: 'PUT', body: { expected_revision: current.revision, document: { ...current.document, patterns: [...current.document.patterns, other] } },
    });
    check(put.status === 200, `other device's save: ${put.status} ${JSON.stringify(put.json)}`);
    await editor(page).getByText(other.name, { exact: true }).waitFor({ timeout: 10000 });
    check(await editor(page).getByText('Saved patterns have a change that was not sent.').isHidden(), 'pending row shown for the other device\'s pattern');
    await editor(page).getByRole('button', { name: 'Save colors' }).click();
    await page.getByText('Saved patterns and colors updated on the Pi.').waitFor();
    const saved = (await api('/api/v1/programs/cellular_automata/files/config')).json.document;
    check(saved.patterns.some((item) => item.name === other.name), `the other device's pattern was lost: ${JSON.stringify(saved.patterns)}`);
    check(saved.palettes?.life?.alive === '#123456', `colors ${JSON.stringify(saved.palettes)}`);
    return editor(page);
  });

  await step('launch with green; the live panel shows the run', async () => {
    await paletteSelect().selectOption('green');
    await page.locator('#bottom-action').click();
    await livePanel(page).getByText(/Generation \d+ · playing/).waitFor();
    check(fake.launchBody.parameters.palette === 'green' && fake.launchBody.parameters.age_mode === false, JSON.stringify(fake.launchBody.parameters));
    return page.locator('main');
  });

  await step('a palette change while running is sent at once and is not an unsent change', async () => {
    const before = fake.actions.length;
    await paletteSelect().selectOption('amber');
    await page.waitForTimeout(300);
    const sent = fake.actions.slice(before);
    check(sent.length === 1 && sent[0].action === 'set_palette', `sent ${JSON.stringify(sent)}`);
    check(JSON.stringify(sent[0].args) === JSON.stringify({ palette: 'amber', age_mode: false }), JSON.stringify(sent[0].args));
    check(!/unsent/.test(await dirtyText()), `dirty: ${await dirtyText()}`);
    return page.locator('#options-panel');
  });

  await step('age mode toggles live too', async () => {
    await ageSwitch().setChecked(true);
    await page.waitForTimeout(300);
    check(JSON.stringify(lastAction().args) === JSON.stringify({ palette: 'amber', age_mode: true }), JSON.stringify(lastAction()));
    check(!/unsent/.test(await dirtyText()), `dirty: ${await dirtyText()}`);
    await editor(page).getByText('Amber palette · age mode on').waitFor();
    return page.locator('#options-panel');
  });

  await step('custom while running sends the saved colors', async () => {
    await paletteSelect().selectOption('custom');
    await page.waitForTimeout(300);
    const args = lastAction().args;
    check(args.palette === 'custom' && args.colors?.alive === '#123456' && args.colors?.dead === '#101828', JSON.stringify(args));
    return page.locator('#options-panel');
  });

  await step('saving new custom colors resends them to the run', async () => {
    const before = fake.actions.length;
    await editor(page).getByLabel('Custom alive color').fill('#00ffaa');
    await editor(page).getByRole('button', { name: 'Save colors' }).click();
    await page.getByText('Saved patterns and colors updated on the Pi.').waitFor();
    await page.waitForTimeout(500);
    const resent = fake.actions.slice(before).filter((item) => item.action === 'set_palette');
    check(resent.length === 1 && resent[0].args.colors?.alive === '#00ffaa', `resent ${JSON.stringify(resent)}`);
    return editor(page).locator('.ca-custom');
  });

  await step('a refused change puts the field back and says why', async () => {
    fake.refuseNext = true;
    ctx.allowConsole.push(/status of 400 \(Bad Request\)/); // the faked refusal
    await paletteSelect().selectOption('white');
    await page.getByText('Could not change the colors').waitFor();
    check(await paletteSelect().inputValue() === 'custom', `palette is ${await paletteSelect().inputValue()}`);
    check(!/unsent/.test(await dirtyText()), `dirty: ${await dirtyText()}`);
    return page.locator('main');
  });

  await step('a change on another device is followed', async () => {
    fake.palette = 'ember';
    fake.ageMode = false;
    await page.waitForFunction(() => document.querySelector('select[name="palette"]')?.value === 'ember', null, { timeout: 10000 });
    check(await ageSwitch().isChecked() === false, 'age mode did not follow');
    check(!/unsent/.test(await dirtyText()), `dirty: ${await dirtyText()}`);
    await editor(page).getByText('Ember palette · age mode off').waitFor();
    return page.locator('#options-panel');
  });
}
