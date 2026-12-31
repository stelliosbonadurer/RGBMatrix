// fft-display-colors: two layers share the display's colors, which a scene brings and keeps (the
// Color Driver page sets them); Quick change lists and changes each layer's theme. See features/fft-layer-editor.md.
//
//   bin/rgbm-browser journey journeys/fft-display-colors.mjs --name fft-display-colors

export default async function (ctx) {
  const { page, step, check, api, base, run } = ctx;
  const sceneName = `Colors scene ${run.run_id}`;
  const layers = page.getByRole("region", { name: "Layers" });
  const scenes = page.getByRole("region", { name: "Scenes" });
  const colors = page.locator(".colors-row");
  const summary = () => colors.locator(".summary-hint").first().textContent();
  const swatches = () => layers.locator(".layer-line-secondary > .theme-swatch").evaluateAll((all) =>
    all.map((one) => getComputedStyle(one).backgroundImage));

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

  async function sceneOf(name) {
    const entry = (await api("/api/v1/presets")).json.presets.find((preset) => preset.name === name);
    return (await api(`/api/v1/presets/${encodeURIComponent(entry.preset_id)}`)).json;
  }
  async function saveAs(name) {
    await scenes.getByRole("button", { name: "Save as new…" }).click();
    await scenes.getByRole("textbox", { name: "Name" }).fill(name);
    await scenes.getByRole("button", { name: "Save", exact: true }).click();
    await scenes.getByRole("status").filter({ hasText: `Saved ${name}` }).waitFor();
    return (await sceneOf(name)).structure;
  }

  await step("the section says that no layer uses it", async () => {
    await page.goto(base + "/programs/fft", { waitUntil: "networkidle" });
    check((await summary()) === "ocean · Adjacent · not used", `summary ${await summary()}`);
    const marker = colors.locator("> summary .changed-marker");
    check(!(await marker.isVisible()), "it says that something changed");
    await colors.locator("summary").first().click();
    check(await colors.locator(".note").isVisible(), "the hint isn't shown");
    check((await colors.getByRole("link", { name: "Colors" }).getAttribute("href")) === "/color-driver", "no link to the Colors page");
    check((await colors.locator("[data-name]:not([data-name^=quick_])").count()) === 0, "the colors can be set here too");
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

  let before;
  await step("save the scene and read it back", async () => {
    before = await swatches();
    check(before.length === 2 && before[0] !== before[1], "Color 3 looks like Color 1");
    const structure = await saveAs(sceneName);
    check(structure.colors.theme === "ocean" && structure.colors.source === "theme", JSON.stringify(structure.colors));
    check(structure.layers.map((layer) => layer.settings.theme).join() === "display_color_1,display_color_3", "wrong parts");
    return scenes;
  });

  await step("a scene brings its colors, to the cards too, and keeps them when saved", async () => {
    const { structure } = await sceneOf(sceneName);
    const wanted = { theme: "warm", scheme: "opposite", rotation_enabled: true, rotation_seconds: 45, rotation_themes: ["forest"] };
    const reply = await api("/api/v1/presets", { method: "POST", body: { name: `Warm ${run.run_id}`,
      structure: { ...structure, colors: { ...structure.colors, ...wanted } } } });
    check(reply.status < 300, JSON.stringify(reply.json));
    ctx.answerDialogs = "accept";
    await page.reload({ waitUntil: "networkidle" });
    await scenes.getByRole("button", { name: /^Scene / }).click();
    const choice = scenes.getByRole("radio", { name: new RegExp(`Warm ${run.run_id}`) });
    if (!(await choice.isVisible())) await scenes.locator("summary", { hasText: "Uncategorized" }).click();
    await choice.check();
    await scenes.getByRole("button", { name: "Load" }).click();
    await colors.locator(".summary-hint").filter({ hasText: "warm + 1 · Opposite · 2 layers" }).waitFor();
    check(await colors.locator("> summary .changed-marker").isVisible(), "no mark for the change");
    const after = await swatches();
    check(after[0] !== before[0] && after[1] !== before[1], "the cards kept their colors");
    const kept = (await saveAs(`Again ${run.run_id}`)).colors;
    check(Object.keys(wanted).every((name) => String(kept[name]) === String(wanted[name])), JSON.stringify(kept));
    return page.getByRole("main");
  });
}
