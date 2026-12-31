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
  // Every circle that shows ends where its box's content does, within a pixel or two.
  const crooked = (rows) => page.evaluate((selector) => [...document.querySelectorAll(selector)].filter((one) => one.checkVisibility() && one.id !== "all-tips")
    .map((one) => [one.getAttribute("aria-label"), Math.round(one.getBoundingClientRect().right - 9), one.closest(".field-pair > .field, .fields, .layer-section, .panel")])
    .map(([name, right, box]) => {
      const style = getComputedStyle(box);
      return [name, right, Math.round(box.getBoundingClientRect().right - parseFloat(style.paddingRight) - parseFloat(style.borderRightWidth))];
    }).filter(([, right, edge]) => Math.abs(right - edge) > 2), rows);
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
    check(!(await crooked(".tip-button")).length, JSON.stringify(await crooked(".tip-button")));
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
    check(!(await crooked(".tip-button")).length, JSON.stringify(await crooked(".tip-button")));
    await toggles("the colors", "The numbers say where a color");
    return page.locator("#theme");
  });

  await step("Layers: a setting keeps its range, and a fixed one says so at once", async () => {
    await page.goto(base + "/programs/fft");
    await page.locator(".layer-chevron").first().click();
    await openAll();
    check(!(await long()).length, (await long()).join(" | "));
    check(!(await crooked(".tip-button")).length, JSON.stringify(await crooked(".tip-button")));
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

  await step("Layers: the button at the top right opens and closes all of them", async () => {
    await page.goto(base + "/programs/fft");
    await page.locator(".layer-chevron").first().click();
    await openAll();
    const all = page.getByRole("button", { name: "All help on this page", exact: true });
    // A tap where it is. click() scrolls the page first, as the bar it is in sticks to the top.
    const tap = async () => {
      const at = await all.boundingBox();
      await page.mouse.click(at.x + at.width / 2, at.y + at.height / 2);
    };
    const states = () => page.evaluate(() => [...new Set([...document.querySelectorAll(".tip-button")].map((one) => one.getAttribute("aria-expanded")))].join());
    const place = async (name) => Math.round((await tip(name).boundingBox()).y);
    await tip("Gain").click(); // one that is open already stays open
    await tip("Gain").evaluate((one) => one.scrollIntoView({ block: "center" }));
    const before = await place("Gain");
    await tap();
    await page.waitForTimeout(300);
    check((await states()) === "true", `after opening: ${await states()}`);
    check(await page.getByText("Multiplies bar height after auto level").first().isVisible(), "Gain's help is closed");
    check(await page.getByText("waits for the button at the bottom").first().isVisible(), "Quick Change's help is closed");
    check(Math.abs((await place("Gain")) - before) <= 2, `Gain moved from ${before} to ${await place("Gain")}`);
    await page.getByRole("button", { name: "+ Add layer" }).click();
    await openAll();
    check((await states()) === "true", "a new layer's help is closed");
    await tip("Gain").first().evaluate((one) => one.scrollIntoView({ block: "center" }));
    const then = Math.round((await tip("Gain").first().boundingBox()).y);
    await tap();
    await page.waitForTimeout(300);
    check((await states()) === "false" && !(await long()).length, `after closing: ${await states()}`);
    check(Math.abs(Math.round((await tip("Gain").first().boundingBox()).y) - then) <= 2, "Gain moved while closing");
    // It stays at the top right, in line with the circles below, also on a small phone.
    for (const width of [390, 320]) {
      await page.setViewportSize({ width, height: 700 });
      const at = await page.evaluate(() => ({ wide: document.documentElement.scrollWidth, scrolled: scrollY, ...document.querySelector("#all-tips").getBoundingClientRect().toJSON() }));
      check(at.wide <= width && at.scrolled > 100 && at.top >= 0 && at.bottom < 50 && Math.abs(at.right - (width - 7)) < 1, `${width}: ${JSON.stringify(at)}`);
    }
    await page.setViewportSize({ width: 390, height: 840 });
    return page.locator("#music-nav");
  });

  await step("Colors and Library have that button too", async () => {
    for (const [path, name] of [["/color-driver", "the wheel"], ["/fft-library", "the library"]]) {
      await page.goto(base + path);
      const all = page.getByRole("button", { name: "All help on this page", exact: true });
      for (const open of ["true", "false"]) {
        await all.click();
        const others = await page.evaluate(() => [...new Set([...document.querySelectorAll(".tip-button")].map((one) => one.getAttribute("aria-expanded")))].join());
        check(others === open && (await tip(name).getAttribute("aria-expanded")) === open, `${path}: ${others}, not ${open}`);
      }
    }
    return page.locator(".music-nav");
  });

  await step("Library, and a program that keeps its help open", async () => {
    await page.goto(base + "/fft-library");
    await toggles("the library", "built-ins are read-only");
    await page.goto(base + "/programs/cellular_automata");
    await page.locator(".field-help").first().waitFor();
    check((await page.locator(".tip-button:visible").count()) === 0 && (await long()).length > 0, "other programs fold their help");
    return page.locator("main");
  });
}
