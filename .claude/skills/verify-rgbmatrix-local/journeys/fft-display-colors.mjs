// fft-display-colors: two layers share the display's colors, which a scene brings and keeps (the
// Color Driver page sets them); Quick Change lists and changes each layer's theme. See features/fft-layer-editor.md.
//
//   bin/rgbm-browser journey journeys/fft-display-colors.mjs --name fft-display-colors

import { revertScene, saveScene, sceneBox } from "./shared/scenes.mjs";

export default async function (ctx) {
  const { page, step, check, api, base, run } = ctx;
  const sceneName = `Colors scene ${run.run_id}`;
  const layers = page.getByRole("region", { name: "Layers" });
  const colors = page.locator(".colors-row");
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

  await step("the section says that no layer uses it", async () => {
    await page.goto(base + "/programs/fft", { waitUntil: "networkidle" });
    check((await colors.locator("> summary").innerText()).trim() === "Quick Change", "the section has another name");
    const marker = colors.locator("> summary .changed-marker");
    check(!(await marker.isVisible()), "it says that something changed");
    await colors.locator("summary").first().click();
    check(await colors.locator(".note").isVisible(), "the hint isn't shown");
    await colors.getByRole("button", { name: "About Quick Change" }).click();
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
    check(!(await colors.locator(".note").isVisible()), "the hint still shows");
    return layers;
  });

  await step("Quick Change shows each layer's theme and changes it both ways", async () => {
    const quick = colors.locator(".quick-colors");
    const lines = quick.locator('[data-name="quick_theme"]');
    const names = () => lines.locator(".theme-picker-name").allTextContents();
    const own = (index) => layers.locator("li.layer-row").nth(index).locator('[data-name="theme"] .theme-picker-name').textContent();
    check((await names()).join() === "Color 3,Color 1", `lists ${await names()}`);
    await pick(quick, "forest", "quick_theme");
    check((await names())[0] === "forest" && (await own(0)) === "forest", `the layer has ${await own(0)}`);
    await layers.locator("li.layer-row").first().locator(".layer-line input.switch").uncheck();
    check((await names()).join() === "Color 1", `a hidden layer is listed: ${await names()}`);
    await layers.locator("li.layer-row").first().locator(".layer-line input.switch").check();
    await layers.locator("li.layer-row").first().getByRole("button", { name: /^Move .*down$/ }).click();
    check((await names()).join() === "Color 1,forest", `after a move ${await names()}`);
    await layers.locator("li.layer-row").last().getByRole("button", { name: /^Move .*up$/ }).click();
    await pick(layers.locator("li.layer-row").first(), "display_color_3");
    check((await names()).join() === "Color 3,Color 1", `after the layer's own ${await names()}`);
    return quick;
  });

  let before;
  await step("save the scene and read it back", async () => {
    before = await swatches();
    check(before.length === 2 && before[0] !== before[1], "Color 3 looks like Color 1");
    const structure = await saveScene(ctx, sceneName);
    check(structure.colors.theme === "ocean" && structure.colors.source === "theme", JSON.stringify(structure.colors));
    check(structure.layers.map((layer) => layer.settings.theme).join() === "display_color_1,display_color_3", "wrong parts");
    return sceneBox(page);
  });

  await step("a scene brings its colors, to the cards too, and keeps them when saved", async () => {
    const wanted = { theme: "warm", scheme: "opposite", rotation_enabled: true, rotation_seconds: 45, rotation_themes: ["forest"] };
    const { revision, scenes } = (await api("/api/v1/library")).json;
    const { id, mood } = scenes.find(({ name }) => name === sceneName);
    const reply = await api(`/api/v1/library/scenes/${id}`, { method: "PATCH", body: { expected_revision: revision,
      mood: { ...mood, own: { ...mood.own, colors: { ...mood.own.colors, ...wanted } } } } }); // as another phone does
    check(reply.status < 300, JSON.stringify(reply.json));
    await sceneBox(page).getByText("Edited", { exact: true }).waitFor(); // the page heard of it
    await revertScene(ctx, sceneName);
    await colors.locator("> summary .changed-marker").waitFor(); // the colors changed
    const after = await swatches();
    check(after[0] !== before[0] && after[1] !== before[1], "the cards kept their colors");
    const kept = (await saveScene(ctx, `Again ${run.run_id}`)).colors;
    check(Object.keys(wanted).every((name) => String(kept[name]) === String(wanted[name])), JSON.stringify(kept));
    return page.getByRole("main");
  });
}
