// fft-color-music: the music moves the colors of a running FFT, as far as the Color Driver page
// says. It needs a running FFT, so it has its own runner, whose sound is quiet and dull for five
// seconds, then loud and bright for five. See features/fft-color-driver.md.
//
//   bin/rgbm-fft-standin journeys/fft-color-music.mjs --name fft-color-music

export default async function (ctx) {
  const { page, step, check, api, base } = ctx;
  const button = (name) => page.getByRole("button", { name, exact: true });
  const colors = async () => (await api("/api/v1/runtime/colors")).json;
  const running = async () => (await api("/api/v1/runtime")).json;
  const slider = page.locator("#music-influence");
  const lineOf = (part) => page.locator(`#preview-${part}`).evaluate((one) => getComputedStyle(one).backgroundImage);
  const wide = (name) => page.locator(`#music-${name}-meter i`).evaluate((one) => [parseFloat(one.style.left), parseFloat(one.style.width)]);
  async function until(what, holds, seconds = 14) {
    for (let tries = 0; tries < seconds * 10; tries += 1) {
      const report = await colors();
      if (holds(report)) return report;
      await page.waitForTimeout(100);
    }
    return check(false, `${what}: ${JSON.stringify(await colors())}`);
  }
  // Settings of the colors and of the first layer, as another page would send them.
  async function give(change, settings = {}, visible = true) {
    const { run_id, revision, structure: { output_backend, layers, colors: shared } } = await running();
    layers[0] = { ...layers[0], visible, settings: { ...layers[0].settings, ...settings } };
    const reply = await api("/api/v1/runtime/actions", { method: "POST", body: { run_id, expected_revision: revision,
      action: "structure.set", args: { output_backend, layers, colors: { ...shared, ...change } } } });
    check(reply.status === 200, JSON.stringify(reply.json));
  }

  await step("with a theme it says what it needs", async () => {
    await page.goto(base + "/color-driver", { waitUntil: "networkidle" });
    await page.locator("#music").waitFor();
    await page.getByText("The music can move the colors when Color 1 comes from the wheel.").waitFor();
    check(await slider.isDisabled() && !(await page.locator("#freeze").isVisible()), "it can be set with a theme");
    return page.locator("#music");
  });

  await step("on the wheel it is off at first", async () => {
    await give({ source: "map", points: [{ hue: 177, strength: 0.6, light: 1 }] }, { theme: "display_color_1" });
    await page.waitForFunction(() => !document.querySelector("#music-influence").disabled);
    check((await page.locator("#music-influence-value").textContent()) === "off", "it isn't off");
    check(!(await page.locator("#music-parts").isVisible()) && !(await page.locator("#freeze").isVisible()), "its parts show");
    const report = await colors();
    check(report.heard === null && report.shown === null && report.shift.hue === 0, JSON.stringify(report.shift));
    return page.locator("#music");
  });

  await step("the slider lets the music move the colors, the lines, and the meters", async () => {
    await slider.fill("100");
    await page.locator("#music-parts").waitFor();
    check(await page.locator("#music-loudness").isChecked() && await page.locator("#music-tone").isChecked(), "a switch is off");
    let report = await until("the influence", (r) => r.heard !== null);
    check((await running()).structure.colors.music_influence === 1, "it isn't in the structure");
    await until("the quiet", (r) => r.heard.loudness < -1 && r.shift.strength < -0.05);
    report = await until("loud and bright", (r) => r.heard.loudness > 3 && r.shift.strength > 0.15 && r.shift.hue < -15);
    check(report.look.points[0].hue === 177 && report.look.points[0].strength === 0.6, "the center moved");
    await page.waitForTimeout(600);
    const [left, width] = await wide("loudness");
    check(left === 50 && width > 10, `the meter is at ${left}, ${width}`);
    check((await page.locator(".mark-running").count()) >= 4, "the wheel hasn't the dots of the panel");
    return page.locator("#music");
  });

  await step("a line on the ring shows where Color 1 has been", async () => {
    const line = page.locator("#marks .trail-line");
    check((await line.count()) === 1, "not one line");
    const now = () => line.first().getAttribute("d");
    const before = await now();
    await page.waitForTimeout(1200);
    check((await now()) !== before, "the line stands still");
    await page.getByText("Where Color 1 was in the last 30 seconds").waitFor();
    return page.locator(".driver-page > .panel").first();
  });

  await step("Freeze holds the colors, so that one can be saved as it shows", async () => {
    await until("loud and bright", (r) => r.shift.strength > 0.15 && r.shift.hue < -15);
    const [wheel, freeze] = [await page.locator("#wheel-box").boundingBox(), await page.locator("#freeze").boundingBox()];
    check(freeze.y - wheel.y - wheel.height < 80, "Freeze isn't right below the wheel");
    await button("Freeze the colors here").click();
    const held = await until("the freeze", (r) => r.frozen);
    await button("Frozen. Let the music move them").waitFor();
    await page.waitForTimeout(700);
    const line = await lineOf("color1");
    await page.waitForTimeout(6000); // the quiet comes
    const later = await colors();
    check(JSON.stringify(later.shift) === JSON.stringify(held.shift), "the colors went on");
    check((await lineOf("color1")) === line, "the line went on");
    await page.getByRole("button", { name: "Save Color 1 as a theme" }).click();
    await page.locator("#saved-color").waitFor();
    const [theme] = (await api("/api/v1/programs/fft/files/themes")).json.document.themes;
    const [shown] = held.shown.color1;
    check(JSON.stringify(theme.stops[0].color) === JSON.stringify(shown.color), `saved ${JSON.stringify(theme.stops)}, shows ${JSON.stringify(shown)}`);
    return page.locator("#driver");
  });

  await step("a move by hand goes where it is put, and the frozen shift stays on top", async () => {
    const before = await colors();
    await button("Warmer").click();
    const report = await until("the nudge", (r) => r.look.points[0].hue !== before.look.points[0].hue);
    check(report.frozen && JSON.stringify(report.shift) === JSON.stringify(before.shift), "the shift changed");
    await button("Frozen. Let the music move them").click();
    await until("moving again", (r) => !r.frozen && JSON.stringify(r.shift) !== JSON.stringify(before.shift));
    return page.locator("#wheel-box");
  });

  await step("each of the two can be turned off, and both off reads nothing", async () => {
    await page.locator("#music-tone").uncheck();
    await until("no turn", (r) => r.shift.hue === 0 || Math.abs(r.shift.hue) < 1);
    await page.locator("#music-loudness").uncheck();
    await page.getByText("Turn on Loudness, Hue, or Big moments").waitFor();
    await until("nothing", (r) => r.heard === null && r.shift.strength === 0);
    await page.locator("#music-loudness").check();
    await page.locator("#music-tone").check();
    await until("both again", (r) => r.heard !== null);
    return page.locator("#music");
  });

  const set = async (name, value) => page.locator(`#music input[name="${name}"][value="${value}"]`).check({ force: true });
  const shared = async () => (await running()).structure.colors;

  await step("loudness and hue can stay where the music took them", async () => {
    const time = page.locator("#music-return");
    check((await page.locator("#music-return-value").textContent()) === "15 s", "coming back doesn't take 15 s at first");
    await time.fill("5");
    await page.waitForFunction(async () => (await (await fetch("/api/v1/runtime")).json()).structure.colors.music_return_seconds === 5);
    await page.waitForTimeout(400); // the page's own change is done
    await set("loudness-after", "stays");
    await set("tone-after", "stays");
    await page.waitForFunction(() => document.querySelector("#music-return").disabled); // nothing comes back
    await until("both stay", (r) => r.heard !== null);
    await page.waitForTimeout(400);
    const colors = await shared();
    check(colors.music_loudness_returns === false && colors.music_tone_returns === false, JSON.stringify(colors));
    await set("hue-by", "notes");
    await page.locator("#music-by-notes").waitFor();
    check(!(await page.locator("#music-tone-meter").isVisible()), "the tone's meter shows");
    await page.waitForTimeout(400);
    check((await shared()).music_hue === "notes", "it isn't in the structure");
    return page.locator("#music");
  });

  await step("a big moment jumps and comes back, or moves the dots", async () => {
    await page.locator("#music-loudness").uncheck();
    await page.locator("#music-tone").uncheck();
    await page.locator("#music-moments").check();
    const start = (await colors()).look.points[0].hue;
    let report = await until("a jump", (r) => Math.abs(r.shift.hue) > 60, 24);
    check(report.moment !== null && report.moment < 8, `the last moment: ${report.moment}`);
    check(report.look.points[0].hue === start, "the dot moved");
    await page.getByText(/The last one: \d+ s ago/).waitFor();
    await set("moments-after", "stays");
    report = await until("the dot", (r) => Math.abs(r.look.points[0].hue - start) > 60, 24);
    check(report.home.points[0].hue !== report.look.points[0].hue, "the start color went along");
    await button("Start color").click();
    await until("home", (r) => r.look.points[0].hue === r.home.points[0].hue);
    await set("moments-after", "returns");
    await page.locator("#music-moments").uncheck();
    for (const name of ["loudness", "tone"]) await page.locator(`#music-${name}`).check();
    for (const name of ["loudness", "tone"]) await set(`${name}-after`, "returns");
    await set("hue-by", "tone");
    return page.locator("#music");
  });

  await step("it says why nothing moves, and that a strong color can't get bolder", async () => {
    await give({}, {}, false);
    await page.getByText("No layer that shows has one of the display colors").waitFor();
    await give({ points: [{ hue: 177, strength: 1, light: 0.74 }] });
    await page.getByText("Color 1 is about as strong as it can be").waitFor();
    return page.locator("#music");
  });

  await step("a scene keeps the influence, and a small phone shows all of it", async () => {
    await page.getByLabel("Save as a scene").fill("Moving");
    await button("Save").click();
    await page.locator("#message").filter({ hasText: "Saved Moving" }).waitFor();
    const entry = (await api("/api/v1/presets")).json.presets.find((preset) => preset.name === "Moving");
    const { structure } = (await api(`/api/v1/presets/${encodeURIComponent(entry.preset_id)}`)).json;
    check(structure.colors.music_influence === 1 && structure.colors.music_tone === true, JSON.stringify(structure.colors));
    check(!("frozen" in structure.colors), "it keeps Freeze");
    await page.setViewportSize({ width: 340, height: 700 });
    check((await page.evaluate(() => document.documentElement.scrollWidth)) <= 340, "the page is too wide");
    return page.locator("#music");
  });

  await step("off again, the colors go back", async () => {
    await page.setViewportSize({ width: 390, height: 844 });
    await slider.fill("0");
    await until("the way back", (r) => r.shift.hue === 0 && r.shift.strength === 0 && r.shown === null);
    check(!(await page.locator("#freeze").isVisible()), "Freeze stays");
    return page.locator("main");
  });
}
