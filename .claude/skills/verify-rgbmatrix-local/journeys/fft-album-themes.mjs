// fft-album-themes: pick an album theme for the bars and read the saved scene back.
// See features/fft-layer-editor.md.
//
//   bin/rgbm-browser journey journeys/fft-album-themes.mjs --name fft-album-themes

import { saveScene } from "./shared/scenes.mjs";

export default async function (ctx) {
  const { page, step, check, api, base, run } = ctx;
  const sceneName = `Album theme scene ${run.run_id}`;
  const layers = page.getByRole("region", { name: "Layers" });

  // The particles have a picker of their own after the bars' one.
  await step("the picker has an Album Cover group of four", async () => {
    await page.goto(base + "/programs/fft", { waitUntil: "networkidle" });
    await layers.getByRole("button", { name: "current-bars", exact: true }).click();
    await layers.locator("summary").filter({ hasText: "Appearance" }).click();
    await layers.getByRole("button", { name: /^Theme ocean/ }).click();
    const group = layers.getByText("Album Cover", { exact: true }).first();
    await group.waitFor();
    if (!(await layers.locator('input[value="album"]').first().isVisible())) await group.click();
    for (const name of ["album", "album_contrast", "album_skyline", "album_vivid"]) {
      check(await layers.locator(`input[value="${name}"]`).first().isVisible(), `${name} is not shown`);
    }
    return layers;
  });

  await step("choose one and save the scene", async () => {
    // It needs Song recognition, which asks; fft-song-recognition covers the switch.
    ctx.answerDialogs = "dismiss";
    await layers.locator('input[value="album_skyline"]').first().check();
    const stored = (await saveScene(ctx, sceneName)).layers;
    check(stored[0].settings.theme === "album_skyline", `stored ${stored[0].settings.theme}`);
    return layers;
  });
}
