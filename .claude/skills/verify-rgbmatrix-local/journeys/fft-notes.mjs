// fft-notes: make a bars layer show notes and read the saved scene back. See features/fft-layer-editor.md.
//
//   bin/rgbm-browser journey journeys/fft-notes.mjs --name fft-notes

export default async function ({ page, step, check, api, base, run }) {
  const sceneName = `Notes scene ${run.run_id}`;
  const layers = page.getByRole("region", { name: "Layers" });
  const scenes = page.getByRole("region", { name: "Scenes" });
  const show = layers.getByRole("combobox", { name: "Bars show", exact: true });
  const frequencyOnly = [
    layers.getByRole("combobox", { name: "Bar aggregation" }), layers.getByText("Weighting points", { exact: true }).first(),
    layers.getByText("Floor points", { exact: true }).first(), layers.getByRole("button", { name: "Calibrate this layer's noise floor" }),
    layers.locator('[data-part="weighting"]'),
  ];
  const visible = () => Promise.all(frequencyOnly.map((item) => item.isVisible()));

  await step("frequencies by default", async () => {
    await page.goto(base + "/programs/fft", { waitUntil: "networkidle" });
    await layers.getByRole("button", { name: "Open current-bars" }).click();
    await layers.locator("summary").filter({ hasText: "Range & weighting" }).last().click();
    check(await show.inputValue() === "log", "default");
    check((await visible()).every(Boolean), `frequency controls ${await visible()}`);
    return layers;
  });

  await step("notes hide what only frequencies use", async () => {
    await show.selectOption("notes");
    check(!(await visible()).some(Boolean), `still shown ${await visible()}`);
    check(await layers.getByRole("textbox", { name: "Min Hz" }).isVisible() && await layers.getByRole("textbox", { name: /Base floor/ }).isVisible(), "range and floor");
    check(/Notes, 100 Hz/.test(await layers.locator(".layer-summary").first().innerText()), "summary");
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
    check(s.frequency_scale === "notes" && s.analysis_method === "shared" && s.weight_points.length > 0, `stored ${JSON.stringify(s)}`);
  });

  await step("and back to frequencies", async () => {
    await show.selectOption("log");
    check((await visible()).every(Boolean), `frequency controls ${await visible()}`);
  });
}
