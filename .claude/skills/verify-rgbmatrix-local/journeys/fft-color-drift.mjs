// fft-color-drift: the colors wander or jump by themselves, without the music. It needs a running
// FFT. See features/fft-color-driver.md.
//
//   bin/rgbm-fft-standin journeys/fft-color-drift.mjs --name fft-color-drift

export default async function (ctx) {
  const { page, step, check, api, base } = ctx;
  const button = (name) => page.getByRole("button", { name, exact: true });
  const colors = async () => (await api("/api/v1/runtime/colors")).json;
  const shared = async () => (await api("/api/v1/runtime")).json.structure.colors;
  async function until(what, read, holds, seconds = 10) {
    for (let tries = 0; tries < seconds * 10; tries += 1) {
      const value = await read();
      if (holds(value)) return value;
      await page.waitForTimeout(100);
    }
    return check(false, `${what}: ${JSON.stringify(await read())}`);
  }
  const settled = (what, holds) => until(what, shared, holds);
  const choose = (kind) => page.locator(`input[name="drift"][value="${kind}"]`).check({ force: true });
  const box = page.locator("#wheel-controls");

  await step("off at first", async () => {
    const { run_id, revision, structure: { output_backend, layers, colors: now } } = (await api("/api/v1/runtime")).json;
    layers[0] = { ...layers[0], settings: { ...layers[0].settings, theme: "display_color_1" } };
    const reply = await api("/api/v1/runtime/actions", { method: "POST", body: { run_id, expected_revision: revision, action: "structure.set",
      args: { output_backend, layers, colors: { ...now, source: "map", scheme: "triad", points: [{ hue: 177, strength: 0.9, light: 1 }] } } } });
    check(reply.status === 200, JSON.stringify(reply.json));
    await page.goto(base + "/color-driver", { waitUntil: "domcontentloaded" });
    await box.waitFor();
    check(await page.locator('input[name="drift"][value="off"]').isChecked(), "it is on");
    check(!(await page.locator("#drift-wander").isVisible()) && !(await page.locator("#drift-jump").isVisible()), "its settings show");
    check(!(await button("Freeze").isVisible()), "there is something to freeze");
    return box;
  });

  await step("Wander glides at the speed that is set, and the dots stay", async () => {
    await choose("wander");
    await settled("wandering", (one) => one.drift === "wander");
    await page.getByText("6° a second, once round in 60 s").waitFor();
    await page.getByLabel("Speed", { exact: true }).fill("8");
    await settled("the speed", (one) => one.drift_speed === 24);
    await page.getByText("24° a second, once round in 15 s").waitFor();
    await page.waitForTimeout(1500);
    const hues = [];
    for (let count = 0; count < 20; count += 1) {
      hues.push([Date.now() / 1000, (await colors()).shift.hue]);
      await page.waitForTimeout(150);
    }
    const paces = hues.slice(1).map(([at, hue], index) => Math.abs(hue - hues[index][1]) / (at - hues[index][0]));
    check(Math.max(...paces) < 40 && Math.max(...paces) > 15, `degrees a second: ${paces.map(Math.round)}`);
    const report = await colors();
    check(report.look.points[0].hue === 177 && report.look.scheme === "triad" && report.shift.strength === 0, "the dot or the scheme changed");
    check((await page.locator("#marks .trail-line").count()) === 1 && (await page.locator(".mark-running").count()) >= 4, "the wheel doesn't show it");
    return page.locator(".driver-page > .panel").first();
  });

  await step("Freeze holds them, and Reset starts from the dots again", async () => {
    await button("Freeze").click();
    const held = await until("the freeze", colors, (one) => one.frozen);
    await page.waitForTimeout(1000);
    check((await colors()).shift.hue === held.shift.hue, "they went on");
    await button("Frozen").click();
    await until("far away", colors, (one) => !one.frozen && Math.abs(one.shift.hue) > 40, 25);
    // So slow that only Reset can bring it back in this time.
    await page.getByLabel("Speed", { exact: true }).fill("0");
    await settled("slow", (one) => one.drift_speed === 1);
    check(Math.abs((await colors()).shift.hue) > 25, "it came back before Reset");
    await button("Reset").click();
    await until("back", colors, (one) => Math.abs(one.shift.hue) < 10, 3);
    return box;
  });

  await step("Jump does it every few seconds, or at random times", async () => {
    await choose("jump");
    await page.locator("#drift-jump").waitFor();
    check(!(await page.locator("#drift-wander").isVisible()), "the speed shows");
    await page.getByLabel("Jump every", { exact: true }).fill("1");
    await settled("the time", (one) => one.drift === "jump" && one.drift_jump_seconds === 2);
    await until("another place", colors, (one) => one.shift.hue !== 0);
    const places = new Set();
    for (const end = Date.now() + 7000; Date.now() < end; await page.waitForTimeout(100)) places.add((await colors()).shift.hue);
    check(places.size >= 4 && places.size <= 5, `places in 7 s: ${[...places]}`);
    await page.getByLabel("At random times", { exact: true }).check();
    await settled("random", (one) => one.drift_jump_random);
    check((await page.locator("#drift-wait-value").textContent()) === "up to 2 s", "it doesn't say up to");
    return box;
  });

  await step("a small phone shows all of it", async () => {
    await page.setViewportSize({ width: 340, height: 700 });
    check((await page.evaluate(() => document.documentElement.scrollWidth)) <= 340, "the page is too wide");
    return box;
  });

  await step("off, they go back", async () => {
    await choose("off");
    await until("the way back", colors, (one) => one.shift.hue === 0 && one.shown === null);
    check(!(await button("Freeze").isVisible()), "Freeze stays");
    return box;
  });
}
