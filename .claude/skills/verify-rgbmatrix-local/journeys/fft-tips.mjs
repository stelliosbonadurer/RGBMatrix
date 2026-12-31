// fft-tips: help longer than about a line is behind a circled i on Evolvi Music's three pages, and
// stays open for other programs. The Colors page needs a running FFT, so it has its own runner.
//
//   bin/rgbm-fft-standin journeys/fft-tips.mjs --name fft-tips

export default async function (ctx) {
  const { page, step, check, api, base } = ctx;
  ctx.allowConsole = [/50[13]/]; // the stand-in has no Bluetooth or song service
  await page.setViewportSize({ width: 390, height: 840 });
  const tip = (name) => page.getByRole("button", { name: `About ${name}`, exact: true });
  // Help that shows and takes more than a line. Status lines, notes, and errors may.
  const long = () => page.evaluate(() => [...document.querySelectorAll(".field-help, .help-list li, .graph-caption, .lede")]
    .filter((one) => one.checkVisibility() && !one.id.endsWith("-note") && !one.closest("[role=status], .maker-actions, .meter-note"))
    .filter((one) => !one.textContent.startsWith("Bluetooth is off")) // says what is wrong
    .filter((one) => one.textContent.length > 60 && one.getBoundingClientRect().height > 30).map((one) => one.textContent));
  async function openAll() {
    await page.evaluate(() => document.querySelectorAll("details:not(.preset-menu)").forEach((one) => { one.open = true; }));
    await page.waitForTimeout(400);
  }
  async function toggles(name, text) {
    const help = page.getByText(text).first();
    check(!(await help.isVisible()), `${name} is open at first`);
    await tip(name).click();
    await help.waitFor();
    check((await tip(name).getAttribute("aria-expanded")) === "true", `${name} doesn't say that it is open`);
    await tip(name).focus();
    await page.keyboard.press("Enter");
    await help.waitFor({ state: "hidden" });
  }

  await step("Colors: no long help shows until its button is tapped", async () => {
    const { run_id, revision, structure: { output_backend, layers, colors } } = (await api("/api/v1/runtime")).json;
    layers[0].settings.theme = "display_color_1";
    const reply = await api("/api/v1/runtime/actions", { method: "POST", body: { run_id, expected_revision: revision, action: "structure.set",
      args: { output_backend, layers, colors: { ...colors, source: "map", music_influence: 1, music_moments: true } } } });
    check(reply.status === 200, JSON.stringify(reply.json));
    await page.goto(base + "/color-driver");
    await page.locator("#music-parts").waitFor();
    await openAll();
    check(!(await long()).length, (await long()).join(" | "));
    await toggles("Music influence", "they return to the colors you picked");
    await toggles("Follow the music", "The white line on the ring");
    await toggles("Mood Colors", "Each line runs from the bottom");
    await toggles("Big moments", "At most every 8 seconds");
    check(await page.locator("#music-moments").isChecked(), "the tip switched Big moments off");
    check(await page.locator("#music").evaluate((one) => one.open), "the tip closed its section");
    await tip("Music influence").click();
    return page.locator("#music");
  });

  await step("Colors: the Theme creator has them too", async () => {
    await page.locator('input[name="mode"][value="theme"]').check({ force: true });
    await openAll();
    check(!(await long()).length, (await long()).join(" | "));
    await toggles("the colors", "The numbers say where a color");
    return page.locator("#theme");
  });

  await step("Layers: a setting keeps its range, and a fixed one says so at once", async () => {
    await page.goto(base + "/programs/fft");
    await page.locator(".layer-chevron").first().click();
    await openAll();
    check(!(await long()).length, (await long()).join(" | "));
    const gain = page.locator('.field[data-name="gain"]');
    check((await gain.locator(".field-help").innerText()).trim() === "0.1–10", await gain.locator(".field-help").innerText());
    await toggles("Gain", "Multiplies bar height after auto level");
    await toggles("Analysis method", "a new analysis after every step");
    await toggles("Level", "Overall bar height, the same for every frequency");
    await toggles("the floor graph", "is the base floor (dashed)");
    await toggles("Quick Change", "waits for the button at the bottom");
    // No layer has a setting that the output fixes now, so this asks the field itself.
    const fixed = await page.evaluate(async (from) => {
      const { createField } = await import(from);
      const field = createField({ name: "x", type: "int", minimum: 0, maximum: 9, description: "Long help. ".repeat(9) }, 1);
      document.querySelector("main").append(field.element);
      const now = () => [field.element.innerText.replace(/\s+/g, " ").trim(), field.element.querySelector(".tip-button").checkVisibility()].join("|");
      const seen = [now()];
      field.setHelp("Fixed by the output.");
      seen.push(now());
      field.setHelp(null);
      seen.push(now());
      field.element.remove();
      return seen;
    }, await page.evaluate(() => performance.getEntriesByType("resource").find((one) => one.name.includes("/ui.js")).name));
    check(fixed[0].endsWith("0–9|true") && !fixed[0].includes("Long") && fixed[1].endsWith("Fixed by the output.|false") && fixed[2] === fixed[0], fixed.join(" / "));
    return page.locator(".layers-panel");
  });

  await step("Library, and a program that keeps its help open", async () => {
    await page.goto(base + "/fft-library");
    await toggles("the library", "built-ins are read-only");
    await page.goto(base + "/programs/cellular_automata");
    await page.locator(".field-help").first().waitFor();
    check((await page.locator(".tip-button").count()) === 0 && (await long()).length > 0, "other programs fold their help");
    return page.locator("main");
  });
}
