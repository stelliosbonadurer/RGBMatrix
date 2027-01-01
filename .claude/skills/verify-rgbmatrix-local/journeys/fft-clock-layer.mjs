// fft-clock-layer: add a clock layer, change its settings, move it under the bars, and
// read the saved scene back from the store. See features/fft-layer-editor.md.
//
//   bin/rgbm-browser journey journeys/fft-clock-layer.mjs --name fft-clock-layer

import { saveScene } from "./shared/scenes.mjs";

export default async function ({ page, step, check, api, base, run }) {
  const sceneName = `Clock scene ${run.run_id}`;
  const layers = page.getByRole("region", { name: "Layers" });

  await step("add a clock layer", async () => {
    await page.goto(base + "/programs/fft", { waitUntil: "networkidle" });
    await layers.locator("select").filter({ hasText: "music-automata" }).first().selectOption("clock");
    await layers.getByRole("button", { name: "+ Add layer" }).click();
    await layers.getByRole("button", { name: "Close clock 2" }).waitFor();
    check(await layers.getByText("2 of 16").isVisible(), "count is not 2 of 16");
    return layers;
  });

  await step("24-hour hides AM/PM; seconds on", async () => {
    const amPm = layers.getByLabel("AM/PM", { exact: true });
    check(await amPm.isVisible(), "AM/PM should show for 12-hour");
    await layers.getByRole("combobox", { name: "Format" }).selectOption("24-hour");
    check(!(await amPm.isVisible()), "AM/PM should hide for 24-hour");
    await layers.getByLabel("Seconds", { exact: true }).check();
    return layers;
  });

  await step("look and placement", async () => {
    await layers.locator("summary").filter({ hasText: "Look" }).last().click();
    await layers.getByRole("combobox", { name: "Color" }).selectOption("cyan");
    await layers.locator("summary").filter({ hasText: "Placement" }).click();
    await layers.getByRole("combobox", { name: "Up and down" }).selectOption("bottom");
    const nudge = layers.getByRole("textbox", { name: "Nudge down (pixels)" });
    await nudge.fill("-4");
    await nudge.press("Tab");
    return layers;
  });

  await step("move it under the bars", async () => {
    await layers.getByRole("button", { name: "Move clock 2 down" }).click();
    check(await layers.getByRole("button", { name: "Move clock 2 down" }).isDisabled(), "clock is not at the bottom");
    return layers;
  });

  await step("save the scene and read it back", async () => {
    const stored = (await saveScene({ page, api }, sceneName)).layers;
    check(stored.map((l) => l.layer_type).join() === "clock,current-bars", `order ${stored.map((l) => l.layer_type)}`);
    const { settings: s } = stored[0];
    check(s.time_format === "24-hour" && s.show_seconds === true && s.color === "cyan" &&
      s.vertical === "bottom" && s.offset_y === -4, `stored ${JSON.stringify(s)}`);
  });
}
