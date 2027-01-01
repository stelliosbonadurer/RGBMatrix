// fft-notes: add a Notes layer, see what each way to show the notes can be set to, and read
// the saved scene back. Frequency Bars no longer offer notes. See features/fft-layer-editor.md.
//
//   bin/rgbm-browser journey journeys/fft-notes.mjs --name fft-notes

import { saveScene } from "./shared/scenes.mjs";

const SHOWN = {
  grid: ["Fade (s)", "Brightness at rest (%)", "Jump needed (dB)"],
  staff: ["Speed (pixels/s)", "Brightness at rest (%)", "Jump needed (dB)"],
  bars: ["Gradient", "Overflow", "Gain", "Fall (s)"],
};
const EVERY = [...new Set(Object.values(SHOWN).flat())];

export default async function ({ page, step, check, api, base, run }) {
  const sceneName = `Notes scene ${run.run_id}`;
  const layers = page.getByRole("region", { name: "Layers" });
  const showAs = layers.getByRole("combobox", { name: "Show as", exact: true });
  // The new layer is the top one, and so the first in the list.
  const shown = async () => {
    const seen = [];
    for (const label of EVERY) if (await layers.getByLabel(label, { exact: true }).first().isVisible()) seen.push(label);
    return seen;
  };
  const same = (a, b) => JSON.stringify([...a].sort()) === JSON.stringify([...b].sort());

  await step("the layer types offer Notes, and bars only frequencies", async () => {
    await page.goto(base + "/programs/fft", { waitUntil: "networkidle" });
    const types = await layers.locator("select").filter({ hasText: "Music Automata" }).first().locator("option").allTextContents();
    check(same(types, ["Frequency Bars", "Notes", "Music Automata", "Clock", "Album Art"]), types.join());
    await layers.getByRole("button", { name: "Open current-bars" }).click();
    await layers.locator("summary").filter({ hasText: "Range & weighting" }).last().click();
    const spacing = await layers.getByRole("combobox", { name: "Spacing", exact: true }).locator("option").allTextContents();
    check(same(spacing, ["Logarithmic", "Linear"]), spacing.join());
  });

  await step("a new Notes layer is a grid of letters", async () => {
    await layers.locator("select").filter({ hasText: "Music Automata" }).first().selectOption("notes");
    await layers.getByRole("button", { name: "+ Add layer" }).click();
    await layers.getByRole("button", { name: "Close notes 2" }).waitFor();
    await layers.locator("summary").filter({ hasText: /^Listening/ }).first().click();
    check(await showAs.inputValue() === "grid", "default");
    check(same(await shown(), SHOWN.grid), `shown ${await shown()}`);
    check(/80 Hz–2 kHz/.test(await layers.locator(".layer-summary").first().innerText()), await layers.locator(".layer-summary").first().innerText());
    return layers;
  });

  for (const display of ["bars", "staff"]) {
    await step(`as ${display} it has other settings`, async () => {
      await showAs.selectOption(display);
      check(same(await shown(), SHOWN[display]), `shown ${await shown()}`);
      return layers;
    });
  }

  await step("the range must go up", async () => {
    const max = layers.getByRole("textbox", { name: "Max Hz" }).first();
    await max.fill("50");
    await max.press("Tab");
    await layers.getByText("Max Hz must be greater than Min Hz.").waitFor();
    await max.fill("2000");
    await max.press("Tab");
  });

  await step("save the scene and read it back", async () => {
    const stored = (await saveScene({ page, api }, sceneName)).layers;
    const { settings } = stored.find((layer) => layer.layer_type === "notes");
    check(settings.display === "staff" && settings.theme === "notes_each" && settings.max_freq === 2000, JSON.stringify(settings));
  });

  await step("the Library draws it", async () => {
    await page.goto(base + "/library", { waitUntil: "networkidle" });
    await page.getByText(sceneName).first().waitFor();
    return page.locator("main");
  });
}
