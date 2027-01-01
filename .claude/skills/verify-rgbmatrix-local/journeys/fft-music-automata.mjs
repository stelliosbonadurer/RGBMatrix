// fft-music-automata: add a Music automata layer, share its notes out, give a faction another
// theme, send it to the running stand-in, and see it in Quick Change and a saved scene. Then
// base it on frequency ranges, with one of its own and cells that never die of age, let it save up and burst, step with the beat, and rain.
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
  const rangeOf = (faction) => layers.getByRole("group", { name: `Range of faction ${faction}`, exact: true });
  const ranges = () => layers.locator(".faction-range:visible").evaluateAll((rows) =>
    rows.map((row) => [...row.querySelectorAll("input")].map((input) => input.value).join("-")).join(" "));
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

  await step("base it on frequency ranges: four even ones", async () => {
    await layers.getByRole("combobox", { name: "Based on", exact: true }).selectOption("ranges");
    await rangeOf(1).waitFor();
    check(!(await layers.locator(".note-grid").isVisible()), "the notes still show");
    // Four factions, and the ranges were the even ones of three: nobody had seen them yet.
    check((await ranges()) === "50-200 200-800 800-3000 3000-10000", await ranges());
    return layers;
  });

  await step("three are bass, mid, and high", async () => {
    await count.fill("3");
    await count.press("Tab");
    await page.waitForFunction(() => [...document.querySelectorAll(".faction-range")].filter((row) => row.offsetParent).length === 3);
    check((await ranges()) === "50-250 250-2000 2000-10000", await ranges());
    check((await layers.locator(".faction-range:visible small").allInnerTexts()).join() === "bass,mid,high", "their names");
    check(await layers.getByRole("button", { name: "Bass, mid, high" }).isDisabled(), "they are that already");
    return layers;
  });

  await step("a range the wrong way round can't be sent, and one of my own can", async () => {
    await rangeOf(1).getByLabel("highest (Hz)").fill("40");
    await layers.getByText("Faction 1: the second number must be higher.").waitFor();
    check(await page.getByRole("button", { name: "Send update" }).isDisabled(), "a wrong range can be sent");
    await rangeOf(1).getByLabel("highest (Hz)").fill("120");
    await layers.getByText("Faction 1: the second number must be higher.").waitFor({ state: "hidden" });
    await layers.getByLabel("Cells die after (s)", { exact: true }).fill("0");
    await page.getByRole("button", { name: "Send update" }).click();
    await layers.locator(".layer-unsent:visible").first().waitFor({ state: "hidden" });
    const found = (await api("/api/v1/runtime")).json;
    const { settings: s } = (found.structure || found).layers.find((layer) => layer.layer_type === "music-automata");
    check(s.based_on === "ranges" && s.life_seconds === 0 && s.faction_ranges.length === 6 &&
      s.faction_ranges[0].low === 50 && s.faction_ranges[0].high === 120, JSON.stringify(s));
    return layers;
  });

  await step("save up and burst", async () => {
    await layers.locator("summary").filter({ hasText: /^New cells/ }).click();
    const fullness = layers.getByLabel("Fullness needed (%)", { exact: true });
    check(!(await fullness.isVisible()), "its settings show without it");
    await layers.getByLabel("Patches per hit", { exact: true }).fill("6");
    await layers.getByRole("combobox", { name: "Spawning", exact: true }).selectOption("bursts");
    check(!(await layers.getByLabel("Patches per hit", { exact: true }).isVisible()), "what is for hits still shows");
    await fullness.fill("75");
    await layers.getByLabel("Own jump sets it off", { exact: true }).uncheck();
    const drums = layers.getByLabel("Drums set off all", { exact: true });
    const drumJump = layers.getByLabel("Drum jump needed (dB)", { exact: true });
    check(await drums.isChecked(), "drums are off");
    await drums.uncheck();
    check(!(await drumJump.isVisible()), "the drums' jump shows without them");
    await drums.check();
    check((await drumJump.inputValue()) === "9", await drumJump.inputValue());
    await drumJump.fill("6");
    await page.getByRole("button", { name: "Send update" }).click();
    await layers.locator(".layer-unsent:visible").first().waitFor({ state: "hidden" });
    const found = (await api("/api/v1/runtime")).json;
    const { settings: s } = (found.structure || found).layers.find((layer) => layer.layer_type === "music-automata");
    check(s.spawning === "bursts" && s.hit_patches === 6 && s.burst_from === 0.75 && s.burst_on_jump === false && s.burst_on_drums === true && s.drum_jump_db === 6, JSON.stringify(s));
    return layers;
  });

  await step("generations with the beat", async () => {
    const perBeat = layers.getByLabel("Generations per beat", { exact: true });
    check(!(await perBeat.isVisible()), "it shows at a set speed");
    await layers.getByRole("combobox", { name: "Generations come", exact: true }).selectOption("rush");
    await perBeat.fill("8");
    check(await layers.getByLabel("Speed (generations/s)", { exact: true }).isVisible(), "the speed without a beat");
    await page.getByRole("button", { name: "Send update" }).click();
    await layers.locator(".layer-unsent:visible").first().waitFor({ state: "hidden" });
    const found = (await api("/api/v1/runtime")).json;
    const { settings: s } = (found.structure || found).layers.find((layer) => layer.layer_type === "music-automata");
    check(s.pace === "rush" && s.beat_generations === 8, JSON.stringify(s));
    return layers;
  });

  await step("gravity, with new cells along the top", async () => {
    const gravity = layers.getByLabel("Gravity (pixels/s)", { exact: true });
    check((await gravity.inputValue()) === "0", await gravity.inputValue());
    await gravity.fill("20");
    await layers.getByRole("combobox", { name: "Where", exact: true }).selectOption({ label: "Along the top" });
    await page.getByRole("button", { name: "Send update" }).click();
    await layers.locator(".layer-unsent:visible").first().waitFor({ state: "hidden" });
    const found = (await api("/api/v1/runtime")).json;
    const { settings: s } = (found.structure || found).layers.find((layer) => layer.layer_type === "music-automata");
    check(s.gravity === 20 && s.place === "top", JSON.stringify(s));
    return layers;
  });

  await step("Quick Change lists the factions", async () => {
    await page.locator("summary").filter({ hasText: /^Quick Change/ }).click();
    await page.getByText("automata 2 (faction 3)", { exact: true }).waitFor();
    const names = await page.locator(".quick-colors .field-label").allInnerTexts();
    check(names.filter((name) => name.startsWith("automata 2 (faction")).length === 3, names.join());
    return page.locator(".quick-colors");
  });
}
