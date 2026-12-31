// fft-note-themes: pick a notes theme for the bars and read the saved scene back.
// See features/fft-layer-editor.md.
//
//   bin/rgbm-browser journey journeys/fft-note-themes.mjs --name fft-note-themes

export default async function (ctx) {
  const { page, step, check, api, base, run } = ctx;
  const sceneName = `Note theme scene ${run.run_id}`;
  const layers = page.getByRole("region", { name: "Layers" });
  const scenes = page.getByRole("region", { name: "Scenes" });

  // The particles have a picker of their own after the bars' one.
  await step("the picker has a Notes group of three", async () => {
    await page.goto(base + "/programs/fft", { waitUntil: "networkidle" });
    await layers.getByRole("button", { name: "current-bars", exact: true }).click();
    await layers.locator("summary").filter({ hasText: "Appearance" }).click();
    await layers.getByRole("button", { name: /^Theme ocean/ }).click();
    const group = layers.getByText("Notes", { exact: true }).first();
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
    await scenes.getByRole("button", { name: "Save as new…" }).click();
    await scenes.getByRole("textbox", { name: "Name" }).fill(sceneName);
    await scenes.getByRole("button", { name: "Save", exact: true }).click();
    await scenes.getByRole("status").filter({ hasText: `Saved ${sceneName}` }).waitFor();
    const entry = (await api("/api/v1/presets")).json.presets.find((p) => p.name === sceneName);
    const stored = (await api(`/api/v1/presets/${encodeURIComponent(entry.preset_id)}`)).json.structure.layers;
    check(stored[0].settings.theme === "notes_chord", `stored ${stored[0].settings.theme}`);
    return layers;
  });
}
