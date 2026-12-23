// ca-about (cellular automata, longer explanations): on the real page, the
// automaton field has a folded "How it works" that opens to the chosen
// automaton's explanation and follows the picker while staying open; every shown
// setting has a folded "More"; Wireworld's start explanation differs from Life's.
// Read-only: nothing is saved or launched.
//
//   bin/rgbm-browser journey journeys/ca-about.mjs --name ca-about

import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const SOURCE = process.env.RGBMATRIX_SOURCE
  || path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../../..');
const ABOUT = pathToFileURL(path.join(SOURCE, 'matrix_controller/static/js/programs/ca_about.js')).href;

export default async function (ctx) {
  const { page, step, check, base } = ctx;
  const about = await import(ABOUT);
  const fieldOf = (name) => page.locator(`.field[data-name="${name}"]`);
  const foldOf = (name) => fieldOf(name).locator('details.field-more');
  const bodyText = (name) => foldOf(name).locator('.field-more-body').innerText();

  await step('the page loads with every fold closed', async () => {
    await page.goto(base + '/programs/cellular_automata', { waitUntil: 'networkidle' });
    const summary = foldOf('automaton').locator('summary');
    check(await summary.isVisible(), 'automaton fold not visible');
    check(await summary.innerText() === 'How it works', `summary ${await summary.innerText()}`);
    const open = await page.locator('details.field-more[open]').count();
    check(open === 0, `${open} folds open`);
  });

  await step('How it works opens to Life', async () => {
    await foldOf('automaton').locator('summary').click();
    const text = await bodyText('automaton');
    check(text.includes('B3/S23') && text.includes('edges wrap'), 'Life text missing');
    await fieldOf('automaton').scrollIntoViewIfNeeded();
  });

  for (const automaton of ['brians-brain', 'cyclic', 'wireworld', 'langtons-ant', 'elementary']) {
    await step(`How it works follows the picker: ${automaton}`, async () => {
      await page.locator('select[name="automaton"]').selectOption(automaton);
      check(await foldOf('automaton').evaluate((el) => el.open), 'fold closed after picker change');
      const text = await bodyText('automaton');
      check(text.includes(about.AUTOMATON_ABOUT[automaton][0].slice(0, 40)), `text not ${automaton}'s`);
      await fieldOf('automaton').scrollIntoViewIfNeeded();
    });
  }

  await step('every shown setting has a More fold', async () => {
    for (const automaton of ['life', 'brians-brain', 'cyclic', 'wireworld', 'langtons-ant', 'elementary']) {
      await page.locator('select[name="automaton"]').selectOption(automaton);
      const missing = await page.locator('#options .field:not([hidden])').evaluateAll((fields) => fields
        .filter((f) => !f.dataset.name.startsWith('led_'))
        .filter((f) => { const d = f.querySelector('details.field-more'); return !d || d.hidden; })
        .map((f) => f.dataset.name));
      check(missing.length === 0, `${automaton}: no fold on ${missing}`);
    }
  });

  await step('Start explains Wireworld differently from Life', async () => {
    await page.locator('select[name="automaton"]').selectOption('wireworld');
    await foldOf('start').locator('summary').click();
    check((await bodyText('start')).includes('no random start'), 'Wireworld start text');
    await page.locator('select[name="automaton"]').selectOption('life');
    check((await bodyText('start')).includes('Library'), 'Life start text');
    await fieldOf('start').scrollIntoViewIfNeeded();
  });

  await step('Langton\'s Ant rule fold', async () => {
    await page.locator('select[name="automaton"]').selectOption('langtons-ant');
    await foldOf('ant_rule').locator('summary').click();
    check((await bodyText('ant_rule')).includes('U turns around'), 'ant rule text');
    await fieldOf('ant_rule').scrollIntoViewIfNeeded();
  });
}
