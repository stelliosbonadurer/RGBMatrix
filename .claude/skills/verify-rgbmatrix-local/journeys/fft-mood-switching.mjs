// fft-mood-switching: what a big moment does to the colors (ADR-0020). It needs a running FFT, so
// it has its own runner, whose sound gets loud every ten seconds. See features/fft-color-driver.md.
//
//   bin/rgbm-fft-standin journeys/fft-mood-switching.mjs --name fft-mood-switching

export default async function (ctx) {
  const { page, step, check, api, base } = ctx;
  const colors = async () => (await api("/api/v1/runtime/colors")).json;
  const running = async () => (await api("/api/v1/runtime")).json;
  const shared = async () => (await running()).structure.colors;
  const pick = (name, value) => page.locator(`#music input[name="${name}"][value="${value}"]`).check({ force: true });
  const mark = (name) => page.locator("#music-mood-tiles .maker-tile").filter({ hasText: name });
  const help = page.locator("#music-moments-help");
  const note = page.locator("#music-moods-note");
  async function until(what, holds, seconds = 24) {
    for (let tries = 0; tries < seconds * 10; tries += 1) {
      const report = await colors();
      if (holds(report)) return report;
      await page.waitForTimeout(100);
    }
    return check(false, `${what}: ${JSON.stringify(await colors())}`);
  }
  async function settled(what, holds) { // in the structure
    for (let tries = 0; tries < 60; tries += 1) {
      const now = await shared();
      if (holds(now)) return now;
      await page.waitForTimeout(100);
    }
    return check(false, `${what}: ${JSON.stringify(await shared())}`);
  }

  async function saveMood(name, { music_moods, ...now }, { hue, ...more }) {
    const { revision } = (await api("/api/v1/library")).json;
    const reply = await api("/api/v1/library/moods", { method: "POST", body: { expected_revision: revision, name, folder: "", moods: [],
      colors: { ...now, ...(hue === undefined ? {} : { points: [{ hue, strength: 0.9, light: 0.8 }] }), ...more } } });
    check(reply.status < 300, JSON.stringify(reply.json));
  }
  const change = async (method, name, body = {}) => {
    const { revision, moods } = (await api("/api/v1/library")).json;
    const reply = await api(`/api/v1/library/moods/${moods.find((one) => one.name === name).id}`, { method, body: { expected_revision: revision, ...body } });
    check(reply.status < 300, JSON.stringify(reply.json));
  };
  const state = (name, text) => page.locator("#mood-line").filter({ hasText: name }).filter({ hasText: text }).waitFor();
  const load = async (name) => {
    await page.locator("#mood-tiles .maker-tile").filter({ hasText: name }).click();
    await page.locator(".toast").getByText(`Started from ${name}.`).waitFor();
  };

  await step("each choice says what a big moment does", async () => {
    const { run_id, revision, structure: { output_backend, layers, colors: now } } = await running();
    layers[0].settings.theme = "display_color_1";
    const reply = await api("/api/v1/runtime/actions", { method: "POST", body: { run_id, expected_revision: revision, action: "structure.set",
      args: { output_backend, layers, colors: { ...now, source: "map", scheme: "triad", music_influence: 1, music_loudness: false, music_tone: false,
        music_moments: true, music_moments_return: false } } } });
    check(reply.status === 200, JSON.stringify(reply.json));
    await page.goto(base + "/color-driver");
    for (const name of ["Music influence", "what a big moment does"]) await page.getByRole("button", { name: `About ${name}` }).click();
    await help.getByText("jump round the wheel together").waitFor();
    check(!(await page.locator("#music-moods").isVisible()), "the moods show");
    await page.locator("#music-reach").getByText("turns them 90 to 180°").waitFor();
    await pick("moments-to", "scheme");
    await help.getByText("New colors that fit the scheme.").waitFor();
    await settled("scheme", (one) => one.music_moments_to === "scheme");
    return page.locator("#music");
  });

  await step("one shuffles the colors within the scheme, or takes any", async () => {
    const before = (await colors()).look;
    let { look } = await until("a shuffle", (r) => r.look.points[0].hue !== before.points[0].hue);
    check(look.scheme === "triad" && look.distance === before.distance, JSON.stringify(look));
    await pick("moments-to", "random");
    ({ look } = await until("random colors", (r) => r.look.scheme === "free"));
    await help.getByText("Any colors at all").waitFor();
    await page.locator('input[name="scheme"][value="free"]:checked').waitFor();
    return page.locator("main > .panel").first();
  });

  await step("without a mood it says so", async () => {
    await pick("moments-to", "moods");
    await note.getByText("There is no mood from the wheel yet.").waitFor();
    return page.locator("#music");
  });

  await step("a saved mood can be marked, with one from a theme left out", async () => {
    const now = await shared();
    for (const [name, change] of [["Warm", { hue: 40, scheme: "triad" }], ["Cold", { hue: 250, scheme: "tetrad" }], ["Sea", { hue: 1, scheme: "triad", source: "theme" }]])
      await saveMood(name, now, change);
    await page.goto(base + "/color-driver");
    await note.getByText("Mark at least one").waitFor();
    check((await page.locator("#music-mood-tiles .maker-tile").allTextContents()).join() === "Cold,Warm", "other tiles");
    await note.getByText("Moods from a theme aren't here").waitFor();
    await pick("moments-to", "turn");
    await settled("turn", (one) => one.music_moments_to === "turn");
    await page.waitForTimeout(400);
    await pick("moments-to", "moods"); // at first it takes all of them
    const { music_moods: list } = await settled("the moods", (one) => one.music_moods.length === 2);
    const warm = list.find(({ name }) => name === "Warm");
    check(warm.points[0].hue === 40 && !("music_influence" in warm), JSON.stringify(warm));
    await page.locator('#music-mood-tiles [aria-pressed="true"]').filter({ hasText: "Cold" }).waitFor();
    return page.locator("#music");
  });

  await step("big moments go from one to the other, and the page says to which", async () => {
    const first = await until("a mood", (r) => r.mood !== null);
    const at = { Warm: [40, "triad"], Cold: [250, "tetrad"] };
    const is = (r) => r.look.points[0].hue === at[r.mood][0] && r.look.scheme === at[r.mood][1];
    check(is(first), JSON.stringify([first.mood, first.look]));
    await page.locator("#music-moment").getByText(`, to ${first.mood}.`).waitFor();
    const second = await until("the other", (r) => r.mood !== first.mood);
    check(is(second), JSON.stringify([second.mood, second.look]));
    check((await shared()).music_influence === 1, "the music's settings went along");
    return page.locator("main > .panel").first();
  });

  await step("with Come back the lines glide back, and Freeze holds them", async () => {
    await pick("moments-after", "returns");
    await settled("coming back", (one) => one.music_moments_return);
    const start = (await colors()).look;
    const report = await until("a mood", (r) => r.moment !== null && r.moment < 3 && r.shown !== null);
    check(JSON.stringify(report.look) === JSON.stringify(start), "the dots moved");
    await page.getByRole("button", { name: "Freeze", exact: true }).click();
    const held = await until("the freeze", (r) => r.frozen);
    await page.waitForTimeout(700);
    check(JSON.stringify((await colors()).shown) === JSON.stringify(held.shown), "it went on");
    await page.getByRole("button", { name: "Frozen", exact: true }).click();
    await until("moving again", (r) => !r.frozen && JSON.stringify(r.shown) !== JSON.stringify(held.shown));
    return page.locator("main > .panel").first();
  });

  await step("the moods that a mood goes to are saved with it, and come with it", async () => {
    await pick("moments-after", "stays");
    await settled("staying", (one) => !one.music_moments_return);
    await until("a mood", (r) => r.mood !== null && JSON.stringify(r.look) !== JSON.stringify(r.picked)); // the music moved the dots
    await state("New mood", "Only in this scene");
    await page.locator("#mood-buttons").getByRole("button", { name: "Save to Library" }).click();
    const dialog = page.locator("dialog.ask");
    await dialog.getByRole("textbox", { name: "Name" }).fill("Party");
    await dialog.getByRole("button", { name: "Save", exact: true }).click();
    await state("Party", "Linked");
    const { moods } = (await api("/api/v1/library")).json;
    const id = (name) => moods.find((one) => one.name === name).id;
    check(moods.find((one) => one.name === "Party").moods.sort().join() === [id("Warm"), id("Cold")].sort().join(), JSON.stringify(moods.map(({ name, moods: to }) => [name, to])));
    const first = await until("a mood", (r) => r.mood !== null);
    await until("the other", (r) => r.mood !== null && r.mood !== first.mood);
    await state("Party", "Linked"); // the music is no edit
    await page.locator("#mood-buttons").getByRole("button", { name: "Save as new" }).waitFor(); // for where it is now
    await load("Warm"); // it goes to none
    check((await shared()).music_moods.length === 0, "the list of the one before is still there");
    await load("Party");
    check((await shared()).music_moods.length === 2, "its list didn't come along");
    return page.locator("main > .panel").first();
  });

  await step("the marked moods follow the saved ones", async () => {
    await change("PATCH", "Warm", { name: "Ember" });
    await page.locator('#music-mood-tiles [aria-pressed="true"]').filter({ hasText: "Ember" }).waitFor(); // known by its look
    await state("Party", "Linked");
    await mark("Cold").click();
    await settled("one mood", (one) => one.music_moods.length === 1);
    await state("Party", "Edited");
    await note.getByText("With only one and Stay").waitFor();
    await mark("Ember").click();
    await settled("no mood", (one) => one.music_moods.length === 0);
    await note.getByText("Mark at least one").waitFor();
    return page.locator("#music");
  });

  await step("a mood brings its scheme, also one with a theme on the way back to the wheel", async () => {
    await pick("moments-to", "turn");
    await page.locator("#music-moments").uncheck({ force: true });
    const now = await settled("no big moments", (one) => !one.music_moments);
    await saveMood("Wheel", now, { source: "map", scheme: "opposite" });
    await saveMood("Theme", now, { source: "theme", scheme: "opposite" });
    await page.goto(base + "/color-driver");
    const scheme = async (want) => {
      await page.locator(`input[name="scheme"][value="${want}"]:checked`).waitFor();
      await until(want, (r) => r.look.scheme === want, 4);
      await settled(want, (one) => one.scheme === want);
    };
    await load("Wheel");
    await scheme("opposite");
    await page.locator('input[name="scheme"][value="tetrad"]').check({ force: true });
    await page.locator("#go").click();
    await until("the tetrad", (r) => r.look.scheme === "tetrad");
    await load("Theme");
    await scheme("opposite");
    await page.locator('input[name="source"][value="map"]').check({ force: true });
    await until("the wheel", (r) => r.source === "map");
    await scheme("opposite");
    return page.locator("main > .panel").first();
  });

  await step("a small phone shows all of it", async () => {
    await page.setViewportSize({ width: 340, height: 700 });
    check((await page.evaluate(() => document.documentElement.scrollWidth)) <= 340, "the page is too wide");
    const buttons = await page.locator(".wheel-buttons button:visible").evaluateAll((all) => all.map((one) => [one.scrollWidth <= one.clientWidth, one.offsetTop]));
    check(buttons.length >= 3 && buttons.every(([fits, top]) => fits && top === buttons[0][1]), JSON.stringify(buttons));
    return page.locator("main");
  });
}
