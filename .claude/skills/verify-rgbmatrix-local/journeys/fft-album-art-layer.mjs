// fft-album-art-layer: add an album-art layer, change its settings, move it under the
// bars, and read the saved scene back from the store. See features/fft-layer-editor.md.
//
//   bin/rgbm-browser journey journeys/fft-album-art-layer.mjs --name fft-album-art-layer

export default async function (ctx) {
  const { page, step, check, api, base, run } = ctx;
  const sceneName = `Album art scene ${run.run_id}`;
  const layers = page.getByRole("region", { name: "Layers" });
  const scenes = page.getByRole("region", { name: "Scenes" });

  await step("add an album-art layer", async () => {
    await page.goto(base + "/programs/fft", { waitUntil: "networkidle" });
    await layers.locator("select").filter({ hasText: "music-automata" }).first().selectOption("album-art");
    // It needs Song recognition, which asks; fft-song-recognition covers the switch.
    ctx.answerDialogs = "dismiss";
    await layers.getByRole("button", { name: "+ Add layer" }).click();
    await layers.getByRole("button", { name: "Close art 2" }).waitFor();
    return layers;
  });

  await step("placement shows only for a smaller cover", async () => {
    const placement = layers.locator("summary").filter({ hasText: "Placement" });
    const across = layers.getByRole("combobox", { name: "Across" });
    if (await placement.isVisible()) await placement.click();
    check(!(await across.isVisible()), "Across should hide for a full cover");
    await layers.getByRole("combobox", { name: "Size" }).selectOption("medium");
    if (!(await across.isVisible())) await placement.click();
    await across.selectOption("right");
    return layers;
  });

  await step("the seconds show only with Only show new albums", async () => {
    const seconds = layers.getByRole("textbox", { name: "Show for (s)" });
    check(!(await seconds.isVisible()), "seconds should hide while it is off");
    await layers.getByRole("checkbox", { name: "Only show new albums" }).check();
    check(await seconds.isVisible(), "seconds should show");
    await seconds.fill("20");
    return layers;
  });

  await step("move it under the bars", async () => {
    await layers.getByRole("button", { name: "Move art 2 down" }).click();
    return layers;
  });

  await step("save the scene and read it back", async () => {
    await scenes.getByRole("button", { name: "Save as new…" }).click();
    await scenes.getByRole("textbox", { name: "Name" }).fill(sceneName);
    await scenes.getByRole("button", { name: "Save", exact: true }).click();
    await scenes.getByRole("status").filter({ hasText: `Saved ${sceneName}` }).waitFor();
    const entry = (await api("/api/v1/presets")).json.presets.find((p) => p.name === sceneName);
    const stored = (await api(`/api/v1/presets/${encodeURIComponent(entry.preset_id)}`)).json.structure.layers;
    check(stored.map((l) => l.layer_type).join() === "album-art,current-bars", `order ${stored.map((l) => l.layer_type)}`);
    const { settings: s } = stored[0];
    check(s.size === "medium" && s.horizontal === "right" && s.show_listening === true && s.new_only === true && s.new_seconds === 20, `stored ${JSON.stringify(s)}`);
  });
}
