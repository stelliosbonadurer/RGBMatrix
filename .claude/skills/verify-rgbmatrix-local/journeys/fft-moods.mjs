// fft-moods: the display's colors and how the music moves them, saved without the layers. It
// needs a running FFT, so it has its own runner. See features/fft-color-driver.md.
//
//   bin/rgbm-fft-standin journeys/fft-moods.mjs --name fft-moods

export default async function (ctx) {
  const { page, step, check, api, base } = ctx;
  const colors = async () => (await api("/api/v1/runtime/colors")).json;
  const running = async () => (await api("/api/v1/runtime")).json;
  const saved = async () => (await api("/api/v1/moods")).json;
  const tile = (name) => page.locator("#mood-tiles .maker-tile").filter({ hasText: name });
  const actions = page.locator("#mood-tiles .maker-actions");
  const button = (name) => actions.getByRole("button", { name, exact: true });
  const says = (text) => page.locator("#message").getByText(text).waitFor();
  const near = (one, other) => Math.abs(one - other) < 0.1;
  // The runner accepts a prompt without a text, so the page gets its answer here.
  const willType = (text) => page.evaluate((typed) => { window.prompt = () => typed; }, text);
  async function give(change, settings = {}) {
    const { run_id, revision, structure: { output_backend, layers, colors: shared } } = await running();
    layers[0] = { ...layers[0], settings: { ...layers[0].settings, ...settings } };
    const reply = await api("/api/v1/runtime/actions", { method: "POST", body: { run_id, expected_revision: revision,
      action: "structure.set", args: { output_backend, layers, colors: { ...shared, ...change } } } });
    check(reply.status === 200, JSON.stringify(reply.json));
  }
  async function save(name) {
    await page.locator("#mood-name").fill(name);
    await page.locator("#mood-save").click();
    await says(`Saved the mood ${name}.`);
  }
  async function load(name) {
    await page.locator("#message").evaluate((one) => { one.textContent = ""; }); // of the one before
    await tile(name).click();
    await says(`Started from ${name}.`);
  }

  await step("with none saved it says so, and a name is needed", async () => {
    await give({ source: "map", points: [{ hue: 40, strength: 0.9, light: 1 }], top: "white", scheme: "triad",
      music_influence: 0.6, music_tone_returns: false, music_moments: true }, { theme: "display_color_1" });
    await page.goto(base + "/color-driver"); // it never gets quiet: the music is followed
    await page.locator("#mood-none").waitFor();
    await page.locator("#mood-save").click();
    await says("Give the mood a name first.");
    check((await saved()).revision === 0, "something was saved");
    return page.locator("#moods");
  });

  await step("a mood keeps the colors and what the music does, not the layers", async () => {
    await save("Warm evening");
    const { moods } = await saved();
    const [{ name, colors: kept }] = moods;
    check(moods.length === 1 && name === "Warm evening" && !("layers" in kept), JSON.stringify(moods));
    check(kept.points[0].hue === 40 && kept.scheme === "triad" && kept.music_influence === 0.6 && kept.music_tone_returns === false &&
      kept.music_moments === true, JSON.stringify(kept));
    await actions.getByText(/Triad · music 60 %: loudness, tone and big moments/).waitFor();
    check(!(await button("Update to the colors now").count()), "it offers an update to the same colors");
    return page.locator("#moods");
  });

  await step("what is picked and not sent yet is what a second one keeps", async () => {
    await page.locator("#fine-tune summary").click();
    await page.locator("#hue").fill("250");
    await page.locator("#go").waitFor();
    await actions.getByText("The colors were changed since.").waitFor();
    await save("Cold");
    const { moods } = await saved();
    check(moods[1].colors.points[0].hue === 250, JSON.stringify(moods[1]));
    check((await colors()).look.points[0].hue === 40, "saving moved the panel");
    return page.locator("#moods");
  });

  await step("tapping one goes there with the time that is set, and makes it the start color", async () => {
    await give({ music_influence: 0 });
    await page.waitForFunction(() => document.querySelector("#music-influence").value === "0"); // the page has it
    await page.locator("#time").selectOption("3");
    await load("Warm evening"); // it is there already, so nothing moves
    await load("Cold");
    const report = await colors();
    check(report.bottom.way === "around" && report.bottom.seconds === 3 && report.bottom.elapsed < 3, `it jumped: ${JSON.stringify(report.bottom)}`);
    check(near(report.home.points[0].hue, 250) && near(report.look.points[0].hue, 250), JSON.stringify(report.look));
    const { structure } = await running();
    check(structure.colors.music_influence === 0.6 && structure.layers[0].settings.theme === "display_color_1", "the music's settings or the layers are others");
    return page.locator("#moods");
  });

  await step("steered away, a tap goes back to it", async () => {
    const { run_id } = await running();
    await api("/api/v1/runtime/colors", { method: "POST", body: { run_id, command: { do: "freeze", on: true } } });
    await api("/api/v1/runtime/colors", { method: "POST", body: { run_id, command: { do: "nudge", point: "both", kind: "warmer", seconds: 0, way: "cut" } } });
    await actions.getByText("The colors were changed since.").waitFor();
    await load("Cold");
    const report = await colors();
    check(near(report.look.points[0].hue, 250) && !report.frozen, JSON.stringify([report.look, report.frozen]));
    await actions.getByText("It is what the page shows.").waitFor();
    return page.locator("#moods");
  });

  await step("one from a theme works too, both ways", async () => {
    await page.locator('input[name="source"][value="theme"]').check();
    await page.waitForFunction(async () => (await (await fetch("/api/v1/runtime")).json()).structure.colors.source === "theme");
    await save("Sea");
    await actions.getByText(/ocean/i).waitFor();
    await load("Warm evening");
    let report = await colors();
    check(report.source === "map" && near(report.look.points[0].hue, 40), JSON.stringify(report.look));
    await load("Sea");
    check((await colors()).source === "theme", "it isn't the theme");
    await actions.getByText("It is what the page shows.").waitFor();
    await load("Cold");
    report = await colors();
    check(report.source === "map" && near(report.look.points[0].hue, 250), JSON.stringify(report.look));
    return page.locator("#moods");
  });

  await step("update, rename, and delete", async () => {
    await page.locator("#music-influence").fill("20");
    await button("Update to the colors now").click();
    await says("Saved the mood Cold.");
    let { moods } = await saved();
    check(moods.length === 3 && moods[1].colors.music_influence === 0.2, JSON.stringify(moods[1]));
    await willType("sea");
    await button("Rename").click();
    await says("There is already a mood Sea.");
    await willType("Ice");
    await button("Rename").click();
    await tile("Ice").waitFor();
    ctx.answerDialogs = "dismiss";
    await button("Delete").click();
    check(ctx.dialogs.at(-1).message.startsWith("Delete the mood Ice?") && (await saved()).moods.length === 3, "it was deleted without a yes");
    ctx.answerDialogs = "accept";
    await button("Delete").click();
    await page.waitForFunction(() => document.querySelectorAll("#mood-tiles .maker-tile").length === 2);
    ({ moods } = await saved());
    check(moods.map(({ name }) => name).join() === "Warm evening,Sea", JSON.stringify(moods.map(({ name }) => name)));
    return page.locator("#moods");
  });

  await step("a change elsewhere is taken over, not written over", async () => {
    ctx.allowConsole.push(/409/);
    const { revision, moods } = await saved();
    await api("/api/v1/moods", { method: "PUT", body: { expected_revision: revision, moods: moods.slice(0, 1) } });
    await page.locator("#mood-name").fill("Late");
    await page.locator("#mood-save").click();
    await says("The moods were changed elsewhere meanwhile.");
    check((await tile("Sea").count()) === 0 && (await saved()).moods.length === 1, "it was written over");
    return page.locator("#moods");
  });

  await step("a small phone shows all of it, and it is there after a reload", async () => {
    await page.setViewportSize({ width: 320, height: 640 });
    await page.reload();
    await load("Warm evening");
    check(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), "it is wider than the phone");
    return page.locator("#moods");
  });
}
