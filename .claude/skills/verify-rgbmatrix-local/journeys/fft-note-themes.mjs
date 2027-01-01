// fft-note-themes: pick a notes theme for the bars and read the saved scene back.
// See features/fft-layer-editor.md.
//
//   bin/rgbm-browser journey journeys/fft-note-themes.mjs --name fft-note-themes

import { saveScene } from "./shared/scenes.mjs";

export default async function (ctx) {
  const { page, step, check, api, base, run } = ctx;
  const sceneName = `Note theme scene ${run.run_id}`;
  const layers = page.getByRole("region", { name: "Layers" });

  // The particles have a picker of their own after the bars' one.
  await step("the picker has a Notes group of three", async () => {
    await page.goto(base + "/programs/fft", { waitUntil: "networkidle" });
    await layers.getByRole("button", { name: "current-bars", exact: true }).click();
    await layers.locator("summary").filter({ hasText: "Appearance" }).click();
    await layers.getByRole("button", { name: /^Theme ocean/ }).click();
    const group = layers.locator("summary").filter({ hasText: /^Notes/ }).first();
    await group.waitFor();
    if (!(await layers.locator('input[value="notes"]').first().isVisible())) await group.click();
    for (const name of ["notes", "notes_chord", "notes_each"]) {
      check(await layers.locator(`input[value="${name}"]`).first().isVisible(), `${name} is not shown`);
    }
    return layers;
  });

  await step("choose one and save the scene", async () => {
    // Unlike an album theme it needs no Song recognition, so nothing may ask.
    await layers.locator('input[value="notes_chord"]').first().check();
    const stored = (await saveScene(ctx, sceneName)).layers;
    check(stored[0].settings.theme === "notes_chord", `stored ${stored[0].settings.theme}`);
    return layers;
  });
}
