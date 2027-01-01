// fft-music-automata: add a Music automata layer, share its notes out, give a faction another
// theme, send it to the running stand-in, and see it in Quick Change and a saved scene.
// See features/fft-layer-editor.md. It needs a running Evolvi Music:
//
//   bin/rgbm-fft-standin journeys/fft-music-automata.mjs --name fft-music-automata

export default async function (ctx) {
  const { page, step, check, api, base, run } = ctx;
  ctx.allowConsole.push(/status of 50[13]/); // what the stand-in hasn't got
  const sceneName = `Factions ${run.run_id}`;
  const layers = page.getByRole("region", { name: "Layers" });
  const scenes = page.getByRole("region", { name: "Scenes" });
  const key = (name) => layers.locator(".note-key").filter({ has: page.getByText(name, { exact: true }) });
  const factions = () => layers.locator(".note-key").evaluateAll((keys) => keys.map((k) => k.querySelector(".note-faction").textContent).join(""));
  const count = layers.getByLabel("Number of factions", { exact: true });
  await step("a new layer has three factions of four notes", async () => {
    await page.goto(base + "/programs/fft", { waitUntil: "networkidle" });
    await layers.locator("select").filter({ hasText: "music-automata" }).first().selectOption("music-automata");
    await layers.getByRole("button", { name: "+ Add layer" }).click();
    await layers.getByRole("button", { name: "Close automata 2" }).waitFor();
    check((await factions()) === "111122223333", await factions());
    check((await layers.locator(".note-faction-choice").count()) === 3, "three factions to choose from");
    check(await layers.getByRole("button", { name: "Spread evenly" }).isDisabled(), "they are even already");
    return layers;
  });

  await step("a fourth faction gets its share", async () => {
    await count.fill("4");
    await count.press("Tab");
    await page.waitForFunction(() => document.querySelectorAll(".note-faction-choice").length === 4);
    check((await factions()) === "111222333444", await factions());
    check((await layers.locator('[data-name="faction_4_theme"]').isVisible()), "its theme shows");
    check(!(await layers.locator('[data-name="faction_5_theme"]').isVisible()), "a fifth theme shows");
    return layers;
  });

  await step("tap notes into another faction, and one to nobody", async () => {
    await layers.getByRole("button", { name: "Faction 4", exact: true }).click();
    await key("C").click();
    await key("E").click();
    await key("B").click();
    check((await factions()) === "411242333" + "44–", await factions());
    check((await key("B").getAttribute("aria-label")) === "B: nobody", "what it is called");
    return layers;
  });

  await step("a faction's theme, and Brian's Brain", async () => {
    const theme = layers.locator('[data-name="faction_4_theme"]');
    await theme.locator(".theme-picker-button").click();
    await theme.locator("summary").filter({ hasText: /^Default/ }).first().click();
    await theme.getByRole("radio", { name: /rainbow/i }).first().check();
    await theme.locator(".theme-picker-button").click();
    await layers.locator("summary").filter({ hasText: /^Automaton/ }).click();
    await layers.getByRole("combobox", { name: "Rule", exact: true }).selectOption("brain");
    return layers;
  });

  await step("send it to the running program", async () => {
    await page.getByRole("button", { name: "Send update" }).click();
    await layers.locator(".layer-unsent:visible").first().waitFor({ state: "hidden" });
    const found = (await api("/api/v1/runtime")).json;
    const sent = (found.structure || found).layers.find((layer) => layer.layer_type === "music-automata");
    check(sent?.settings.note_factions.join() === "4,1,1,2,4,2,3,3,3,4,4,0", JSON.stringify(sent));
    return layers;
  });

  await step("save the scene and read it back", async () => {
    await scenes.getByRole("button", { name: "Save as new…" }).click();
    await scenes.getByRole("textbox", { name: "Name" }).fill(sceneName);
    await scenes.getByRole("button", { name: "Save", exact: true }).click();
    await scenes.getByRole("status").filter({ hasText: `Saved ${sceneName}` }).waitFor();
    const entry = (await api("/api/v1/presets")).json.presets.find((p) => p.name === sceneName);
    const stored = (await api(`/api/v1/presets/${encodeURIComponent(entry.preset_id)}`)).json.structure.layers;
    const { analyzer_id, settings: s } = stored.find((layer) => layer.layer_type === "music-automata");
    check(analyzer_id === "main-audio", analyzer_id);
    check(s.factions === 4 && s.rule === "brain" && s.faction_4_theme === "rainbow" &&
      s.note_factions.join() === "4,1,1,2,4,2,3,3,3,4,4,0", JSON.stringify(s));
    return scenes;
  });

  await step("Quick Change lists the factions", async () => {
    await page.locator("summary").filter({ hasText: /^Quick Change/ }).click();
    await page.getByText("automata 2 (faction 4)", { exact: true }).waitFor();
    const names = await page.locator(".quick-colors .field-label").allInnerTexts();
    check(names.filter((name) => name.startsWith("automata 2 (faction")).length === 4, names.join());
    return page.locator(".quick-colors");
  });
}
