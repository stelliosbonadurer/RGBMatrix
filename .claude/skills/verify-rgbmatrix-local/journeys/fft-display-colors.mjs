// fft-display-colors: share one theme between two layers, change it and its scheme, and
// read the saved scene back; Quick change lists and changes each layer's theme. See features/fft-layer-editor.md.
//
//   bin/rgbm-browser journey journeys/fft-display-colors.mjs --name fft-display-colors

export default async function (ctx) {
  const { page, step, check, api, base, run } = ctx;
  const sceneName = `Colors scene ${run.run_id}`;
  const layers = page.getByRole("region", { name: "Layers" });
  const scenes = page.getByRole("region", { name: "Scenes" });
  const colors = page.locator(".colors-row");
  const summary = () => colors.locator(".summary-hint").first().textContent();
  const field = (name) => colors.locator(`[data-name="${name}"]`);

  async function pick(area, name, setting = "theme") {
    const theme = area.locator(`[data-name="${setting}"]`).first();
    await theme.locator(".theme-picker-button").click();
    const radio = theme.locator(`input[value="${name}"]`);
    for (const group of await theme.locator("details").all()) {
      if (await radio.isVisible()) break;
      if (!(await group.evaluate((node) => node.open))) await group.locator("summary").click();
      if (!(await radio.isVisible())) await group.locator("summary").click();
    }
    await radio.check();
    await theme.locator(".theme-picker-button").click();
  }

  await step("the section says that no layer uses it", async () => {
    await page.goto(base + "/programs/fft", { waitUntil: "networkidle" });
    check((await summary()) === "ocean · Adjacent · not used", `summary ${await summary()}`);
    const marker = colors.locator("> summary .changed-marker");
    check(!(await marker.isVisible()), "it says that something changed");
    await colors.locator("summary").first().click();
    check(await colors.locator(".note").isVisible(), "the hint isn't shown");
    check(!(await field("rotation_themes").isVisible()), "the list shows while rotation is off");
    return colors;
  });

  await step("two layers take a part, which hides the layer's own rotation", async () => {
    await layers.getByRole("button", { name: "current-bars", exact: true }).click();
    const first = layers.locator("li.layer-row").last();
    await first.locator("summary").filter({ hasText: "Appearance" }).click();
    check(await first.locator('[data-name="rotation_enabled"]').isVisible(), "rotation isn't offered");
    await pick(first, "display_color_1");
    check(!(await first.locator('[data-name="rotation_enabled"]').isVisible()), "rotation still shows");
    await layers.getByRole("button", { name: "+ Add layer" }).click();
    const second = layers.locator("li.layer-row").first();
    const appearance = second.locator("summary").filter({ hasText: "Appearance" });
    if (!(await appearance.evaluate((node) => node.parentElement.open))) await appearance.click();
    await pick(second, "display_color_3");
    check((await summary()) === "ocean · Adjacent · 2 layers", `summary ${await summary()}`);
    check(!(await colors.locator(".note").isVisible()), "the hint still shows");
    return layers;
  });

  await step("Quick change shows each layer's theme and changes it both ways", async () => {
    const quick = colors.getByRole("group", { name: "Quick change" });
    const lines = quick.locator('[data-name="quick_theme"]');
    const names = () => lines.locator(".theme-picker-name").allTextContents();
    const own = (index) => layers.locator("li.layer-row").nth(index).locator('[data-name="theme"] .theme-picker-name').textContent();
    check((await names()).join() === "display_color_3,display_color_1", `lists ${await names()}`);
    await pick(quick, "forest", "quick_theme");
    check((await names())[0] === "forest" && (await own(0)) === "forest", `the layer has ${await own(0)}`);
    check((await summary()) === "ocean · Adjacent · 1 layer", `summary ${await summary()}`);
    await layers.locator("li.layer-row").first().locator(".layer-line input.switch").uncheck();
    check((await names()).join() === "display_color_1", `a hidden layer is listed: ${await names()}`);
    await layers.locator("li.layer-row").first().locator(".layer-line input.switch").check();
    await layers.locator("li.layer-row").first().getByRole("button", { name: /^Move .*down$/ }).click();
    check((await names()).join() === "display_color_1,forest", `after a move ${await names()}`);
    await layers.locator("li.layer-row").last().getByRole("button", { name: /^Move .*up$/ }).click();
    await pick(layers.locator("li.layer-row").first(), "display_color_3");
    check((await names()).join() === "display_color_3,display_color_1", `after the layer's own ${await names()}`);
    return quick;
  });

  await step("the cards have their theme's colors, which follow the shared ones", async () => {
    const swatches = () => layers.locator(".layer-line-secondary > .theme-swatch").evaluateAll((all) =>
      all.map((one) => getComputedStyle(one).backgroundImage));
    const shared = () => field("theme").locator(".theme-picker-button .theme-swatch").evaluate((one) =>
      getComputedStyle(one).backgroundImage);
    const before = await swatches();
    check(before[1] === (await shared()), `Color 1 is ${before[1]}, the shared theme ${await shared()}`);
    check(before[0] !== before[1], "Color 3 looks like Color 1");
    await field("scheme").locator("select").selectOption("family");
    check((await swatches())[0] === before[1], "One hue left Color 3 another color");
    await field("scheme").locator("select").selectOption("neighbors");
    check((await swatches()).join() === before.join(), "the swatches didn't come back");
    return layers;
  });

  await step("choose the shared theme, scheme, and rotation", async () => {
    const names = await field("theme").locator("input[type=radio]").evaluateAll((all) => all.map((one) => one.value));
    check(names.includes("warm") && !names.some((name) => name.startsWith("display_")), `offers ${names}`);
    await pick(colors, "warm");
    await field("scheme").locator("select").selectOption("opposite");
    check(await colors.locator("> summary .changed-marker").isVisible(), "no mark for the change");
    await field("rotation_enabled").locator("input").check();
    await field("rotation_themes").getByRole("button", { name: "+ Add themes" }).click();
    const box = field("rotation_themes").locator('input[value="forest"]');
    if (!(await box.isVisible())) {
      await field("rotation_themes").locator("summary").filter({ hasText: /^Default ?·/ }).first().click();
    }
    await box.check();
    await field("rotation_themes").getByRole("button", { name: "Done" }).click();
    check((await summary()) === "warm + 1 · Opposite · 2 layers", `summary ${await summary()}`);
    return colors;
  });

  await step("the color map leaves only a link to the Color Driver", async () => {
    await field("source").locator("select").selectOption("map");
    const shown = await colors.locator("[data-name]").evaluateAll((all) =>
      all.filter((one) => one.offsetParent).map((one) => one.dataset.name));
    check(shown.filter((name) => !name.startsWith("quick_")).join() === "source", `it shows ${shown}`);
    check((await summary()) === "Color map · 2 layers", `summary ${await summary()}`);
    check(await colors.getByRole("link", { name: "Open the Color Driver" }).isVisible(), "no link");
    await field("source").locator("select").selectOption("theme");
    check((await summary()) === "warm + 1 · Opposite · 2 layers", `summary ${await summary()}`);
    return colors;
  });

  await step("a bad number is refused", async () => {
    await field("rotation_seconds").locator("input").fill("1");
    check(await field("rotation_seconds").locator(".field-error").isVisible(), "no error shows");
    await field("rotation_seconds").locator("input").fill("30");
    check(!(await field("rotation_seconds").locator(".field-error").isVisible()), "the error stays");
    return colors;
  });

  await step("a cover theme asks for Song recognition", async () => {
    ctx.answerDialogs = "dismiss";
    await pick(colors, "album");
    check(ctx.dialogs.length === 1 && ctx.dialogs[0].message.startsWith("This needs song recognition"),
      `asked ${JSON.stringify(ctx.dialogs)}`);
    await pick(colors, "warm");
    return colors;
  });

  await step("save the scene and read it back", async () => {
    await scenes.getByRole("button", { name: "Save as new…" }).click();
    await scenes.getByRole("textbox", { name: "Name" }).fill(sceneName);
    await scenes.getByRole("button", { name: "Save", exact: true }).click();
    await scenes.getByRole("status").filter({ hasText: `Saved ${sceneName}` }).waitFor();
    const entry = (await api("/api/v1/presets")).json.presets.find((p) => p.name === sceneName);
    const { structure } = (await api(`/api/v1/presets/${encodeURIComponent(entry.preset_id)}`)).json;
    const saved = structure.colors;
    check(saved.theme === "warm" && saved.scheme === "opposite" && saved.rotation_enabled === true &&
      saved.rotation_seconds === 30 && saved.rotation_themes.join() === "forest", `stored ${JSON.stringify(saved)}`);
    check(structure.layers.map((layer) => layer.settings.theme).join() === "display_color_1,display_color_3", "wrong parts");
    return scenes;
  });
}
