// fft-particles: turn on a bars layer's particles, change their settings, and read the saved scene back from the store. See features/fft-layer-editor.md.
//
//   bin/rgbm-browser journey journeys/fft-particles.mjs --name fft-particles

export default async function ({ page, step, check, api, base, run }) {
  const sceneName = `Particle scene ${run.run_id}`;
  const layers = page.getByRole("region", { name: "Layers" });
  const scenes = page.getByRole("region", { name: "Scenes" });
  const section = (name) => layers.locator("summary").filter({ hasText: name }).last();
  const setNumber = async (name, value) => {
    const field = layers.getByRole("textbox", { name, exact: true }).last();
    await field.fill(value);
    await field.press("Tab");
  };

  await step("the settings show only with particles on", async () => {
    await page.goto(base + "/programs/fft", { waitUntil: "networkidle" });
    await layers.getByRole("button", { name: "Open current-bars" }).click();
    await section("Particles").click();
    const kick = layers.getByRole("textbox", { name: "Kick", exact: true });
    check(!(await kick.isVisible()), "Kick shows with particles off");
    await layers.getByRole("checkbox", { name: "Particles", exact: true }).check();
    check(await kick.isVisible(), "Kick is hidden with particles on");
    return layers;
  });

  await step("change them", async () => {
    await setNumber("Count", "90");
    await setNumber("Radius", "15");
    await setNumber("Gravity (heights/s²)", "2.5");
    await setNumber("Fade after (s)", "0.5");
    await layers.getByRole("combobox", { name: "Particle color" }).selectOption("contrast");
    await layers.getByRole("checkbox", { name: "Interact with other particles" }).check();
    return layers;
  });

  await step("give them their own theme", async () => {
    const picker = layers.getByRole("button", { name: /^Particle theme/ });
    check(!(await picker.isVisible()), "Particle theme shows before the color is theme");
    await layers.getByRole("combobox", { name: "Particle color" }).selectOption("theme");
    await picker.click();
    await layers.locator('.theme-picker-panel:visible input[value="warm"]').evaluate((radio) => radio.click());
    await picker.click();
    check(/warm/.test(await picker.innerText()), "the picker doesn't show warm");
    return layers;
  });

  await step("a value out of range is refused", async () => {
    await setNumber("Kick", "9");
    check(await layers.getByText("Kick must be at most 4.").first().isVisible(), "no range error");
    await setNumber("Kick", "2");
    check(!(await layers.getByText("Kick must be at most 4.").first().isVisible()), "error stayed");
  });

  await step("save the scene and read it back", async () => {
    await scenes.getByRole("button", { name: "Save as new…" }).click();
    await scenes.getByRole("textbox", { name: "Name" }).fill(sceneName);
    await scenes.getByRole("button", { name: "Save", exact: true }).click();
    await scenes.getByRole("status").filter({ hasText: `Saved ${sceneName}` }).waitFor();
    const entry = (await api("/api/v1/presets")).json.presets.find((p) => p.name === sceneName);
    const stored = (await api(`/api/v1/presets/${encodeURIComponent(entry.preset_id)}`)).json.structure.layers;
    const layer = stored.find((l) => l.layer_type === "current-bars");
    const s = layer.settings;
    check(s.particles_enabled === true && s.particle_count === 90 && s.particle_radius === 15 && s.particle_gravity === 2.5 && s.particle_kick === 2 && s.particle_fade_seconds === 0.5 &&
      s.particle_color === "theme" && s.particle_interact === true && s.particle_theme === "warm" && s.theme === "ocean", `stored ${JSON.stringify(s)}`);
  });
}
