// fft-theme-rotation: turn a rotation on, pick and order its themes, and read the saved
// scene back. See features/fft-layer-editor.md.
//
//   bin/rgbm-browser journey journeys/fft-theme-rotation.mjs --name fft-theme-rotation

export default async function (ctx) {
  const { page, step, check, api, base, run } = ctx;
  const sceneName = `Rotation scene ${run.run_id}`;
  const layers = page.getByRole("region", { name: "Layers" });
  const scenes = page.getByRole("region", { name: "Scenes" });
  const field = (name) => layers.locator(`[data-name="${name}"]`);
  const chosen = () => field("rotation_themes").locator("li").evaluateAll((rows) => rows.map((row) => row.dataset.themeName));

  await step("the rotation settings show once it is on", async () => {
    await page.goto(base + "/programs/fft", { waitUntil: "networkidle" });
    await layers.getByRole("button", { name: "current-bars", exact: true }).click();
    await layers.locator("summary").filter({ hasText: "Appearance" }).click();
    check(!(await field("rotation_themes").isVisible()), "the list shows while rotation is off");
    await field("rotation_enabled").locator("input").check();
    for (const name of ["rotation_themes", "rotation_change", "rotation_seconds", "rotation_fade_seconds"]) {
      check(await field(name).isVisible(), `${name} is not shown`);
    }
    return field("rotation_enabled");
  });

  await step("pick three themes", async () => {
    const list = field("rotation_themes");
    await list.getByRole("button", { name: "+ Add themes" }).click();
    for (const name of ["warm", "dynamic", "rainbow"]) {
      const box = list.locator(`input[value="${name}"]`);
      if (!(await box.isVisible())) await list.locator("summary").filter({ hasText: /^Default ?·/ }).first().click();
      await box.check();
    }
    check((await chosen()).join() === "warm,dynamic,rainbow", `chosen ${await chosen()}`);
    check(await field("dynamic_cycle_speed").isVisible(), "a dynamic theme in the list doesn't show Cycle speed");
    return list;
  });

  await step("put them in order and remove one", async () => {
    const list = field("rotation_themes");
    await list.getByRole("button", { name: "Done" }).click();
    await list.getByRole("button", { name: "Earlier: rainbow" }).click();
    await list.getByRole("button", { name: "Remove dynamic" }).click();
    check((await chosen()).join() === "warm,rainbow", `chosen ${await chosen()}`);
    check(!(await field("dynamic_cycle_speed").isVisible()), "Cycle speed still shows");
    return list;
  });

  await step("changing only at a new song hides the time and asks for Song recognition", async () => {
    ctx.answerDialogs = "dismiss";
    await field("rotation_change").locator("select").selectOption("song");
    check(!(await field("rotation_seconds").isVisible()), "the time still shows");
    check(ctx.dialogs.length === 1 && ctx.dialogs[0].message.startsWith("This needs song recognition"),
      `asked ${JSON.stringify(ctx.dialogs)}`);
    return layers;
  });

  await step("save the scene and read it back", async () => {
    await field("rotation_change").locator("select").selectOption("time");
    await field("rotation_seconds").locator("input").fill("30");
    await scenes.getByRole("button", { name: "Save as new…" }).click();
    await scenes.getByRole("textbox", { name: "Name" }).fill(sceneName);
    await scenes.getByRole("button", { name: "Save", exact: true }).click();
    await scenes.getByRole("status").filter({ hasText: `Saved ${sceneName}` }).waitFor();
    const entry = (await api("/api/v1/presets")).json.presets.find((p) => p.name === sceneName);
    const saved = (await api(`/api/v1/presets/${encodeURIComponent(entry.preset_id)}`)).json.structure.layers[0].settings;
    check(saved.rotation_enabled === true && saved.rotation_seconds === 30 && saved.rotation_themes.join() === "warm,rainbow",
      `stored ${JSON.stringify([saved.rotation_enabled, saved.rotation_seconds, saved.rotation_themes])}`);
    return field("rotation_themes");
  });
}
