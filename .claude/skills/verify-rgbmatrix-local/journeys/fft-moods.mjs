// fft-moods: a mood is the display's colors and how the music moves them, saved without the layers and
// followed by scenes. It needs a running FFT, so it has its own runner. See features/fft-color-driver.md.
//
//   bin/rgbm-fft-standin journeys/fft-moods.mjs --name fft-moods

export default async function (ctx) {
  const { page, step, check, api, base } = ctx;
  page.setDefaultTimeout(8000);
  const colors = async () => (await api("/api/v1/runtime/colors")).json;
  const running = async () => (await api("/api/v1/runtime")).json;
  const moods = async () => (await api("/api/v1/library")).json.moods;
  const mood = async (name) => (await moods()).find((one) => one.name === name);
  const tile = (name) => page.locator("#mood-tiles .maker-tile").filter({ hasText: name });
  const button = (name) => page.locator("#mood-buttons").getByRole("button", { name, exact: true });
  const dialog = page.locator("dialog.ask");
  const toast = (text) => page.locator(".toast").getByText(text).waitFor();
  const undo = () => page.locator(".toast").getByRole("button", { name: "Undo" }).click();
  const near = (one, other) => Math.abs(one - other) < 0.1;
  const is = async (name, state) => {
    await page.locator("#mood-now").getByText(name, { exact: true }).waitFor();
    await page.locator("#mood-state").getByText(state, { exact: true }).waitFor();
  };
  async function sent(name, value) { // the page waits a moment before it sends
    for (let tries = 0; (await running()).structure.colors[name] !== value; tries += 1) {
      check(tries < 50, `${name} isn't ${value}`);
      await page.waitForTimeout(100);
    }
  }
  async function command(body) {
    const { run_id } = await running();
    await api("/api/v1/runtime/colors", { method: "POST", body: { run_id, command: body } });
  }
  async function give(change, settings = {}) {
    const { run_id, revision, structure: { output_backend, layers, colors: shared } } = await running();
    layers[0] = { ...layers[0], settings: { ...layers[0].settings, ...settings } };
    const reply = await api("/api/v1/runtime/actions", { method: "POST", body: { run_id, expected_revision: revision,
      action: "structure.set", args: { output_backend, layers, colors: { ...shared, ...change } } } });
    check(reply.status === 200, JSON.stringify(reply.json));
  }
  async function save(press, name) {
    await button(press).click();
    await dialog.getByRole("textbox", { name: "Name" }).fill(name);
    await dialog.getByRole("button", { name: "Save", exact: true }).click();
    await toast(`Saved ${name}.`);
    await is(name, "Linked");
  }
  async function load(name) {
    await tile(name).click();
    await toast(`Started from ${name}.`);
    await is(name, "Linked");
  }

  await step("with none saved it says so, and a name is needed", async () => {
    await give({ source: "map", points: [{ hue: 40, strength: 0.9, light: 1 }], top: "white", scheme: "triad",
      music_influence: 0.6, music_tone_returns: false, music_moments: true }, { theme: "display_color_1" });
    await page.goto(base + "/color-driver"); // it never gets quiet: the music is followed
    await page.locator("#mood-none").waitFor();
    await is("New mood", "Only in this scene");
    check(!(await button("Revert").isVisible()), "there is nothing to go back to");
    await button("Save to Library").click();
    await dialog.getByRole("textbox", { name: "Name" }).fill(" ");
    await dialog.getByRole("button", { name: "Save", exact: true }).click();
    await dialog.getByText("Give it a name.").waitFor();
    await dialog.getByRole("button", { name: "Cancel" }).click();
    check((await moods()).length === 0, "something was saved");
    return page.locator("main > .panel").first();
  });

  await step("a mood keeps the colors and what the music does, not the layers", async () => {
    await save("Save to Library", "Warm evening");
    const [{ name, colors: kept, ...more }] = await moods();
    check(name === "Warm evening" && !("layers" in kept) && !("layers" in more), JSON.stringify(more));
    check(near(kept.points[0].hue, 40) && kept.scheme === "triad" && kept.music_influence === 0.6 && kept.music_tone_returns === false &&
      kept.music_moments === true, JSON.stringify(kept));
    check(/Triad · music 60 %: loudness, tone and big moments/.test(await tile("Warm evening").getAttribute("title")), "the tile doesn't say what it does");
    return page.locator("#moods");
  });

  await step("what is picked and not sent yet is what a second one keeps", async () => {
    await page.locator("#fine-tune summary").click();
    await page.locator("#hue").fill("250");
    await page.locator("#go").waitFor();
    await is("Warm evening", "Edited");
    await save("Save as new", "Cold");
    check(near((await mood("Cold")).colors.points[0].hue, 250) && near((await mood("Warm evening")).colors.points[0].hue, 40), JSON.stringify(await moods()));
    check(near((await colors()).picked.points[0].hue, 40), "saving moved the panel");
    return page.locator("main > .panel").first();
  });

  await step("tapping one goes there with the time that is set, and makes it the start color", async () => {
    await give({ music_influence: 0 });
    await page.waitForFunction(() => document.querySelector("#music-influence").value === "0"); // the page has it
    await page.locator("#time").selectOption("3");
    await load("Warm evening"); // it is there already, so nothing moves
    await tile("Cold").click();
    await toast("Started from Cold.");
    const report = await colors();
    check(report.bottom.way === "around" && report.bottom.seconds === 3 && report.bottom.elapsed < 3, `it jumped: ${JSON.stringify(report.bottom)}`);
    check(near(report.home.points[0].hue, 250) && near(report.look.points[0].hue, 250), JSON.stringify(report.look));
    const { structure } = await running();
    check(structure.colors.music_influence === 0.6 && structure.layers[0].settings.theme === "display_color_1", "the music's settings or the layers are others");
    await is("Cold", "Linked");
    await undo();
    await is("Warm evening", "Linked");
    check(near((await colors()).look.points[0].hue, 40), "Undo didn't go back");
    await load("Cold");
    return page.locator("#moods");
  });

  await step("steered away it is edited, and Revert or a tap goes back to it", async () => {
    for (const back of [() => button("Revert").click(), () => tile("Cold").click()]) {
      await command({ do: "freeze", on: true });
      await command({ do: "nudge", point: "both", kind: "warmer", seconds: 0, way: "cut" });
      await is("Cold", "Edited");
      await back();
      await is("Cold", "Linked");
      const report = await colors();
      check(near(report.look.points[0].hue, 250) && !report.frozen, JSON.stringify([report.look, report.frozen]));
    }
    return page.locator("main > .panel").first();
  });

  await step("one from a theme works too, both ways", async () => {
    await page.locator('input[name="source"][value="theme"]').check();
    await sent("source", "theme");
    await is("Cold", "Edited");
    await save("Save as new", "Sea");
    check(/ocean/i.test(await tile("Sea").getAttribute("title")), "its tile doesn't name the theme");
    await load("Warm evening");
    let report = await colors();
    check(report.source === "map" && near(report.look.points[0].hue, 40), JSON.stringify(report.look));
    await load("Sea");
    check((await colors()).source === "theme", "it isn't the theme");
    await load("Cold");
    report = await colors();
    check(report.source === "map" && near(report.look.points[0].hue, 250), JSON.stringify(report.look));
    return page.locator("#moods");
  });

  await step("Update asks first, and Undo takes it back", async () => {
    await page.locator("#music-influence").fill("20");
    await is("Cold", "Edited");
    await button("Update Cold").click();
    await dialog.getByText("No other scene follows it.").waitFor();
    await dialog.getByRole("button", { name: "Cancel" }).click();
    check((await mood("Cold")).colors.music_influence === 0.6, "it was changed without a yes");
    await button("Update Cold").click();
    await dialog.getByRole("button", { name: "Update", exact: true }).click();
    await toast("Updated Cold.");
    await is("Cold", "Linked");
    check((await mood("Cold")).colors.music_influence === 0.2, "it isn't changed");
    await undo();
    await is("Cold", "Edited");
    check((await mood("Cold")).colors.music_influence === 0.6, "it isn't undone");
    await button("Revert").click();
    await is("Cold", "Linked");
    return page.locator("main > .panel").first();
  });

  await step("a change elsewhere shows here, and one that is gone leaves the colors to the scene", async () => {
    const change = async (method, name, body = {}) => {
      const { revision } = (await api("/api/v1/library")).json;
      const reply = await api(`/api/v1/library/moods/${(await mood(name)).id}`, { method, body: { expected_revision: revision, ...body } });
      check(reply.status < 300, JSON.stringify(reply.json));
    };
    await change("PATCH", "Cold", { name: "Ice" });
    await is("Ice", "Linked");
    await change("DELETE", "Sea");
    await tile("Sea").waitFor({ state: "detached" });
    await change("DELETE", "Ice");
    await is("New mood", "Only in this scene");
    check(near((await colors()).look.points[0].hue, 250), "the panel moved");
    return page.locator("main > .panel").first();
  });

  await step("a small phone shows all of it, and it is there after a reload", async () => {
    await page.setViewportSize({ width: 320, height: 640 });
    await page.reload();
    await load("Warm evening");
    await page.locator("#music-influence").fill("30");
    await sent("music_influence", 0.3);
    await is("Warm evening", "Edited");
    await page.reload();
    await is("Warm evening", "Edited");
    check(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), "it is wider than the phone");
    return page.locator("main > .panel").first();
  });
}
