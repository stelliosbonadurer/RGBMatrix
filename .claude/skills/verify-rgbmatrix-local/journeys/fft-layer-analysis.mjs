// fft-layer-analysis: give one bars layer its own analysis and read the saved scene back. See features/fft-layer-editor.md.
//
//   bin/rgbm-browser journey journeys/fft-layer-analysis.mjs --name fft-layer-analysis

export default async function ({ page, step, check, api, base, run }) {
  const sceneName = `Analysis scene ${run.run_id}`;
  const layers = page.getByRole("region", { name: "Layers" });
  const scenes = page.getByRole("region", { name: "Scenes" });
  const field = (name) => layers.getByRole("combobox", { name, exact: true });
  const shows = async (window, detail) =>
    check(await field("Window (samples)").isVisible() === window && await field("Detail against speed").isVisible() === detail, `window ${window}, detail ${detail}`);

  await step("same as Analyzer by default", async () => {
    await page.goto(base + "/programs/fft", { waitUntil: "networkidle" });
    await layers.getByRole("button", { name: "Open current-bars" }).click();
    if (!(await field("Analysis").isVisible())) await layers.locator("summary").filter({ hasText: /^Analysis/ }).last().click();
    check(await field("Analysis").inputValue() === "shared", "default");
    check(/Same as Analyzer/.test(await field("Analysis").locator("option:checked").innerText()), "label");
    await shows(false, false);
    return layers;
  });

  await step("a window per frequency has its own setting", async () => {
    await field("Analysis").selectOption("per_frequency");
    await shows(false, true);
    return layers;
  });

  await step("overlapping at 512", async () => {
    await field("Analysis").selectOption("overlapping");
    await shows(true, false);
    await field("Window (samples)").selectOption("512");
    return layers;
  });

  await step("save the scene and read it back", async () => {
    await scenes.getByRole("button", { name: "Save as new…" }).click();
    await scenes.getByRole("textbox", { name: "Name" }).fill(sceneName);
    await scenes.getByRole("button", { name: "Save", exact: true }).click();
    await scenes.getByRole("status").filter({ hasText: `Saved ${sceneName}` }).waitFor();
    const entry = (await api("/api/v1/presets")).json.presets.find((p) => p.name === sceneName);
    const stored = (await api(`/api/v1/presets/${encodeURIComponent(entry.preset_id)}`)).json.structure.layers;
    const s = stored.find((l) => l.layer_type === "current-bars").settings;
    check(s.analysis_method === "overlapping" && s.analysis_window === "512" && s.window_cycles === "16", `stored ${JSON.stringify(s)}`);
  });
}
