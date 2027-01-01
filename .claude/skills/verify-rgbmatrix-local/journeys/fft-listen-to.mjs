// fft-listen-to: let a bars layer listen to only the drums and read the saved scene back.
// See features/fft-layer-editor.md.
//
//   bin/rgbm-browser journey journeys/fft-listen-to.mjs --name fft-listen-to

export default async function (ctx) {
  const { page, step, check, api, base, run } = ctx;
  const sceneName = `Drums ${run.run_id}`;
  const layers = page.getByRole("region", { name: "Layers" });
  const scenes = page.getByRole("region", { name: "Scenes" });
  const part = layers.getByRole("combobox", { name: "Listen to", exact: true });
  const strength = layers.getByLabel("Split strength (%)", { exact: true });

  await step("a layer hears everything at first", async () => {
    await page.goto(base + "/programs/fft", { waitUntil: "networkidle" });
    await layers.getByRole("button", { name: "Open current-bars" }).click();
    if (!(await part.isVisible())) await layers.locator("summary").filter({ hasText: /^Analysis/ }).last().click();
    check((await part.inputValue()) === "everything", `it is ${await part.inputValue()}`);
    check((await part.locator("option").allInnerTexts()).join() === "Everything,Drums,Held sounds", "the choices");
    check(!(await strength.isVisible()), "the strength shows for everything");
    return layers;
  });

  await step("drums, and how strongly, are saved", async () => {
    await part.selectOption("drums");
    await strength.waitFor();
    check((await strength.inputValue()) === "50", `the strength is ${await strength.inputValue()}`);
    await strength.fill("80");
    await strength.press("Tab");
    await scenes.getByRole("button", { name: "Save as new…" }).click();
    await scenes.getByRole("textbox", { name: "Name" }).fill(sceneName);
    await scenes.getByRole("button", { name: "Save", exact: true }).click();
    await scenes.getByRole("status").filter({ hasText: `Saved ${sceneName}` }).waitFor();
    const entry = (await api("/api/v1/presets")).json.presets.find((p) => p.name === sceneName);
    const { settings } = (await api(`/api/v1/presets/${encodeURIComponent(entry.preset_id)}`)).json.structure.layers[0];
    check(settings.sound_part === "drums" && settings.sound_part_strength === 0.8, `${settings.sound_part} ${settings.sound_part_strength}`);
    return layers;
  });
}
