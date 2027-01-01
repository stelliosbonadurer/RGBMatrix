// fft-rolling-average: average the bars across the panel and read the saved scene back.
// See features/fft-layer-editor.md.
//
//   bin/rgbm-browser journey journeys/fft-rolling-average.mjs --name fft-rolling-average

import { saveScene } from "./shared/scenes.mjs";

export default async function (ctx) {
  const { page, step, check, api, base, run } = ctx;
  const sceneName = `Rolling average ${run.run_id}`;
  const layers = page.getByRole("region", { name: "Layers" });
  const wide = layers.getByLabel("Rolling average (columns)", { exact: true });
  const strength = layers.getByLabel("Average strength (%)", { exact: true });

  await step("it is off at first, and the spread is gone", async () => {
    await page.goto(base + "/programs/fft", { waitUntil: "networkidle" });
    await layers.getByRole("button", { name: "current-bars", exact: true }).click();
    await layers.locator("summary").filter({ hasText: "Appearance" }).click();
    check((await wide.inputValue()) === "off", `it is ${await wide.inputValue()}`);
    check(!(await strength.isVisible()), "the strength shows while it is off");
    check((await layers.getByText("Spread", { exact: false }).count()) === 0, "the spread is still there");
    return layers;
  });

  await step("a window and a strength are saved", async () => {
    await wide.selectOption("9");
    await strength.waitFor();
    check((await strength.inputValue()) === "100", `the strength is ${await strength.inputValue()}`);
    await strength.fill("60");
    await strength.press("Tab");
    const { settings } = (await saveScene(ctx, sceneName)).layers[0];
    check(settings.average_window === "9" && settings.average_strength === 0.6, `${settings.average_window} ${settings.average_strength}`);
    return layers;
  });
}
