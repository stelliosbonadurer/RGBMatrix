// fft-color-driver: steer a running FFT's color map from its own page. It needs a running
// FFT, so it has its own runner. See features/fft-color-driver.md.
//
//   bin/rgbm-fft-standin journeys/fft-color-driver.mjs --name fft-color-driver

export default async function (ctx) {
  const { page, step, check, api, base } = ctx;
  const main = page.getByRole("main");
  const button = (name) => page.getByRole("button", { name, exact: true });
  const colors = async () => (await api("/api/v1/runtime/colors")).json;
  const running = async () => (await api("/api/v1/runtime")).json.structure;
  const now = page.locator("#now");
  const legend = (text) => page.locator("#legend li").filter({ hasText: text }).waitFor();
  const near = (a, b, by) => Math.abs(((a - b + 540) % 360) - 180) <= by;
  // The panel's side says when it's done, not the page.
  async function until(what, holds) {
    for (let tries = 0; tries < 50; tries += 1) {
      const report = await colors();
      if (holds(report)) return report;
      await page.waitForTimeout(100);
    }
    check(false, `${what}: ${JSON.stringify(await colors())}`);
  }
  // Where a hue is on the ring, or a shade on the disc, in the page's pixels.
  async function placeOf(hue, track) {
    const box = await page.locator("#wheel").boundingBox();
    const angle = ((hue - 119) * Math.PI) / 180;
    const radius = (track / 320) * box.width;
    return [box.x + box.width / 2 + radius * Math.cos(angle), box.y + box.height / 2 + radius * Math.sin(angle)];
  }
  const show = () => page.locator("#wheel").scrollIntoViewIfNeeded();
  async function tap(hue, track = 140) {
    await show();
    await page.mouse.click(...(await placeOf(hue, track)));
  }
  async function drag(from, to, track) {
    await show();
    await page.mouse.move(...(await placeOf(from, track)));
    await page.mouse.down();
    for (let part = 1; part <= 5; part += 1) {
      await page.mouse.move(...(await placeOf(from + ((to - from) * part) / 5, track)));
      await page.waitForTimeout(40);
    }
    await page.mouse.up();
  }
  const [BARS, PARTS] = [136, 108]; // the ring's two tracks
  const go = page.locator("#go");
  const radio = (name, value) => page.locator(`input[name="${name}"][value="${value}"]`);
  const hues = (r) => r.look.points.map((point) => point.hue);

  // The layer's line in Quick change, and picking a theme there.
  const line = page.locator('#layers [data-name="quick_theme"]').first();
  async function give(theme) {
    await line.locator(".theme-picker-button").click();
    const radio = line.locator(`input[value="${theme}"]`);
    if (!(await radio.isVisible())) await line.locator("details", { has: page.locator(`input[value="${theme}"]`) }).locator("summary").click();
    await radio.check();
    for (let tries = 0; tries < 40 && (await running()).layers[0].settings.theme !== theme; tries += 1) await page.waitForTimeout(100);
    check((await running()).layers[0].settings.theme === theme, `the layer hasn't got ${theme}`);
  }

  await step("the colors come from a theme until the map is switched on", async () => {
    await page.goto(base + "/color-driver", { waitUntil: "networkidle" });
    await button("Use the color map").waitFor();
    check(await page.locator("#wheel-box.idle").isVisible() && !(await page.locator("#legend li").count()), "the wheel works without the map");
    await button("Use the color map").click();
    await page.locator("#wheel-box:not(.idle)").waitFor();
    check((await running()).colors.source === "map", "the map is off");
    check(await page.locator("#unused").isVisible(), "no hint that no layer shows the colors");
    return main;
  });

  await step("Quick change gives the layer a shared color, with the colors it has now", async () => {
    check((await line.locator(".theme-picker-name").textContent()) === (await running()).layers[0].settings.theme, "another theme shows");
    await give("display_color_1");
    await page.locator("#unused").waitFor({ state: "hidden" });
    check((await line.locator(".theme-picker-name").textContent()) === "display_color_1", "the line kept its theme");
    const { preview } = await colors();
    const swatch = await line.locator(".theme-picker-button .theme-swatch").evaluate((one) => getComputedStyle(one).backgroundImage);
    check(swatch.includes(`rgb(${preview.color1[0].color.join(", ")})`), `the swatch is ${swatch}`);
    return page.locator("#match");
  });

  await step("Gradient turns on for the layers with these colors, and the colors stay", async () => {
    const gradient = page.getByLabel("Gradient", { exact: true });
    const { look } = await colors();
    check(!(await gradient.isChecked()), "it is on from the start");
    for (const on of [true, false]) {
      await gradient.setChecked(on);
      await page.waitForFunction(() => !document.querySelector("#gradient").disabled);
      const { settings } = (await running()).layers[0];
      check(settings.gradient === on && settings.theme === "display_color_1", JSON.stringify(settings));
      check((await gradient.isChecked()) === on, `the switch shows ${!on}`);
    }
    check(JSON.stringify((await colors()).look) === JSON.stringify(look), "the colors moved");
    return page.locator("#driver");
  });

  await step("tap a hue and a shade, and transition to them", async () => {
    check(!(await go.isVisible()), "nothing is picked, but the button shows");
    await tap(70);
    await show();
    const box = await page.locator("#wheel").boundingBox();
    await page.mouse.click(box.x + box.width * 0.62, box.y + box.height * 0.5); // the disc's right half
    check((await colors()).look.points[0].hue === 250, "it moved before the button");
    await go.filter({ hasText: "Transition: orange · Adjacent" }).click();
    const report = await until("moving", (r) => r.bottom.seconds === 3);
    const [picked] = report.look.points;
    check(near(picked.hue, 70, 2) && picked.strength > 0.6 && picked.strength < 0.9 && near(picked.light * 100, 70, 4), JSON.stringify(picked));
    await now.filter({ hasText: "Going to orange" }).waitFor();
    return main;
  });

  await step("it arrives, on the panel's side and on the page", async () => {
    await until("arrived", (r) => r.bottom.elapsed >= 3);
    await now.filter({ hasText: /^orange · Adjacent$/ }).waitFor();
    return page.locator("#driver");
  });

  await step("the buttons act at once, with the way and time chosen", async () => {
    await page.getByLabel("Way", { exact: true }).selectOption("cut");
    check(await page.getByLabel("Time", { exact: true }).isDisabled(), "a cut has a time");
    const before = (await colors()).look.points[0];
    await button("Cooler").click();
    let after = (await until("cooler", (r) => hues(r)[0] !== before.hue)).look.points[0];
    check(near(after.hue, before.hue + 25, 1) || near(after.hue, before.hue - 25, 1), `${before.hue} to ${after.hue}`);
    await button("Softer").click();
    after = (await until("softer", (r) => r.look.points[0].strength < before.strength)).look.points[0];
    await button("Surprise me").click();
    const jump = (await until("surprise", (r) => !near(hues(r)[0], after.hue, 5))).look.points[0];
    check(!near(jump.hue, after.hue, 89), `${after.hue} to ${jump.hue}`);
    await button("Start color").click();
    await until("home", (r) => hues(r)[0] === 250);
    return page.locator("#driver");
  });

  await step("a scheme shows its dots, and dragging one sets the distance", async () => {
    await radio("scheme", "triad").check();
    check((await page.locator("#marks .mark-part").count()) === 2, "not two parts on the wheel");
    await page.getByLabel("Add the opposite").check();
    check((await page.locator("#marks .mark-part").count()) === 3, "the opposite has no dot");
    await page.locator("#preview-color4").waitFor();
    await drag(250 + 130, 250 + 155, PARTS); // Accent, from 50 to 25 degrees off the opposite
    check((await colors()).look.scheme === "neighbors", "it moved before the button");
    await go.click();
    const { look } = await until("the triad", (r) => r.look.scheme === "triad");
    check(near(look.distance, 25, 2) && look.complement === true && look.points[0].hue === 250, JSON.stringify(look));
    return main;
  });

  await step("the opposite's dot turns the whole wheel, and Undo drops a pick", async () => {
    await drag(250 + 180, 250 + 220, PARTS);
    await go.filter({ hasText: "Transition: violet · Triad" }).waitFor();
    await button("Undo").click();
    check(!(await go.isVisible()), "the pick is still there");
    check(hues(await colors())[0] === 250, "it was sent");
    return page.locator("#driver");
  });

  await step("the top of the bars follows in a scheme of its own", async () => {
    await radio("top", "neighbors").check();
    await go.filter({ hasText: "sky blue to violet · Triad" }).or(go.filter({ hasText: "blue to violet · Triad" })).first().click();
    let report = await until("the top", (r) => r.look.top === "neighbors");
    check(report.top.to.hue - report.bottom.to.hue === 50, JSON.stringify(report.top));
    await tap(100);
    await go.click();
    report = await until("both", (r) => near(hues(r)[0], 100, 2));
    check(report.top.to.hue - report.bottom.to.hue === 50, "the top stayed behind");
    return main;
  });

  await step("every color has the shade of the first, and only the slider darkens the bottom", async () => {
    const shades = async () => Object.values((await colors()).preview).map((strip) => Math.max(...strip[0].color));
    const [first, ...others] = await shades();
    check(others.length === 3 && [first, ...others].every((most) => most > 150), `${[first, ...others]}`);
    await page.getByLabel("Darker at the bottom").fill("40");
    await go.click();
    await until("the bottom", (r) => r.look.bottom_dim === 0.4 && Math.max(...r.preview.color1[0].color) < first * 0.7);
    await page.getByLabel("Darker at the bottom").fill("0");
    await go.click();
    await until("no more", (r) => r.look.bottom_dim === 0);
    return page.locator("#driver");
  });

  await step("a white top, and a long name on a small phone", async () => {
    await radio("top", "white").check();
    await go.filter({ hasText: / to white · Triad/ }).click();
    await until("the white top", (r) => r.look.top === "white" && r.top.to.strength === 0);
    await legend("Color 1, top of the bars");
    const white = page.getByLabel("White at the top");
    check((await white.inputValue()) === "100", "it isn't all white at first");
    await white.fill("60");
    check(await go.filter({ hasText: / to soft /}).isVisible(), await go.textContent());
    await go.click();
    const { preview, look: { points: [bottom] } } = await until("a top that is partly white", (r) =>
      r.look.top_white === 0.6 && Math.abs(r.top.to.strength - r.look.points[0].strength * 0.4) < 0.001);
    check(Math.min(...preview.color1.at(-1).color) < 250 && bottom.strength > 0.5, JSON.stringify(preview.color1.at(-1)));
    await white.fill("100");
    await go.click();
    await until("all white again", (r) => r.look.top_white === 1);
    await page.setViewportSize({ width: 340, height: 700 });
    await radio("top", "opposite").check();
    check(!(await white.isVisible()), "its slider shows without a white top");
    await radio("scheme", "neighbors").check();
    const bar = await page.locator("#go-bar").boundingBox();
    const [wide, high, seen] = await page.evaluate(() => [document.documentElement.scrollWidth, innerHeight, innerWidth]);
    check(wide <= 340 && seen === 340, `the page is ${wide} wide`);
    check(bar.x >= 0 && bar.x + bar.width <= 340 && bar.y + bar.height <= high, JSON.stringify(bar));
    const text = await go.evaluate((button) => button.scrollWidth <= button.clientWidth);
    check(text, "the button's text is cut off");
    await page.screenshot({ path: `${process.env.TMPDIR || "/tmp"}/driver_small.png` });
    await button("Undo").click();
    await page.setViewportSize({ width: 390, height: 844 });
    return main;
  });

  await step("a free top has a color of its own", async () => {
    await radio("top", "free").check();
    await page.getByLabel("Top", { exact: true }).check();
    await page.locator("#driver .driver-fine summary").click();
    await page.getByRole("slider", { name: "Hue" }).fill("30");
    await page.getByRole("slider", { name: "Light" }).fill("60");
    await go.click();
    const { look } = await until("the free top", (r) => r.look.top === "free");
    check(near(look.points[0].hue, 100, 2) && look.points[0].light === 1, `the bottom moved: ${JSON.stringify(look.points)}`);
    check(look.points[1].hue === 30 && look.points[1].light === 0.6, JSON.stringify(look.points));
    return main;
  });

  await step("with Live on the panel follows the finger", async () => {
    const [wheel, live] = [await page.locator("#wheel-box").boundingBox(), await page.locator("#live-row").boundingBox()];
    check(live.y - wheel.y - wheel.height < 20, "Live is not right below the wheel");
    await page.getByLabel("Live").check();
    await drag(100, 150, BARS);
    const report = await until("the drag", (r) => near(hues(r)[0], 150, 2));
    check(report.look.points[1].hue === 30, "the top moved");
    check(!(await go.isVisible()), "Live has a button to press");
    await radio("scheme", "free").check();
    await until("free parts", (r) => r.look.scheme === "free");
    await page.getByLabel("Live").uncheck();
    return main;
  });

  await step("an edit elsewhere keeps the steered colors", async () => {
    const before = await colors();
    const snapshot = (await api("/api/v1/runtime")).json;
    const { output_backend, layers, colors: shared } = snapshot.structure;
    check(shared.scheme === "neighbors" && shared.points[0].hue === 250, "steering changed the document");
    layers[0].settings.gradient = !layers[0].settings.gradient;
    const reply = await api("/api/v1/runtime/actions", { method: "POST", body: { run_id: snapshot.run_id,
      expected_revision: snapshot.revision, action: "structure.set", args: { output_backend, layers, colors: shared } } });
    check(reply.status === 200, JSON.stringify(reply.json));
    const after = await colors();
    check(JSON.stringify(after.look) === JSON.stringify(before.look), "another page's edit moved the colors");
    await page.waitForResponse((response) => response.url().endsWith("/api/v1/runtime")); // it noticed
    await give("display_color_4");
    await page.waitForFunction(() => !document.querySelector("#save").disabled);
    check((await running()).layers[0].settings.theme === "display_color_4", "the change after it is lost");
    return page.locator("#match");
  });

  await step("save a scene with the steered colors", async () => {
    await page.getByLabel("Save as a scene").fill("Steered");
    await button("Save").click();
    await page.locator("#message").filter({ hasText: "Saved Steered" }).waitFor();
    const entry = (await api("/api/v1/presets")).json.presets.find((preset) => preset.name === "Steered");
    const { structure } = (await api(`/api/v1/presets/${encodeURIComponent(entry.preset_id)}`)).json;
    const { look } = await colors();
    check(structure.colors.source === "map" && Object.keys(look).every((name) =>
      JSON.stringify(structure.colors[name]) === JSON.stringify(look[name])), JSON.stringify(structure.colors));
    return page.locator("#match");
  });

  await step("three handles on each line say where the colors are solid and cross over", async () => {
    await radio("scheme", "neighbors").check();
    await radio("top", "white").check();
    await go.click();
    await until("the white top", (r) => r.look.top === "white");
    const places = async () => [await page.getByLabel("Solid up to").inputValue(), await page.getByLabel("Crossover at").inputValue(),
      await page.getByLabel("Solid from").inputValue()].map(Number);
    check(String(await places()) === "0,50,100" && !(await button("Even blend").isVisible()), `${await places()}`);
    check((await page.locator(".line b:visible").count()) === 12, "not three handles on each of the four lines");
    async function slide(row, from, to) {
      await page.locator(`#${row}`).evaluate((element) => element.scrollIntoView({ block: "center" }));
      const line = await page.locator(`#${row} .line`).boundingBox();
      const x = (place) => line.x + line.width * place;
      const y = line.y + line.height / 2;
      await page.mouse.move(x(from), y);
      await page.mouse.down();
      await page.mouse.move(x(to), y, { steps: 5 });
      await page.mouse.up();
    }
    const close = (now, wanted) => now.every((place, index) => Math.abs(place - wanted[index]) < 1.5);
    await slide("color1-row", 0, 0.2);
    check(close(await places(), [20, 60, 100]), `the left one: ${await places()}`);
    await slide("color2-row", 1, 0.8); // any line moves them all
    check(close(await places(), [20, 50, 80]), `the right one: ${await places()}`);
    await slide("color1-row", 0.5, 0.7);
    check(close(await places(), [20, 70, 80]), `the middle one: ${await places()}`);
    await page.getByLabel("Solid up to").fill("40");
    await page.getByLabel("Solid up to").press("Enter");
    await page.getByLabel("Crossover at").fill("50");
    await page.getByLabel("Crossover at").press("Enter");
    await go.click();
    const { preview, look } = await until("the blend", (r) => r.look.blend[1] === 0.5 && r.look.blend[0] === 0.4);
    const [foot, solid, half] = preview.color1;
    check(solid.position === 0.4 && String(foot.color) === String(solid.color) && half.position === 0.5, JSON.stringify(preview.color1));
    check(preview.color1.at(-2).position === look.blend[2] && preview.color1.at(-2).color.every((channel) => channel > 250), JSON.stringify(preview.color1));
    return main;
  });

  await step("a pick that isn't sent is still there after leaving the page, or losing the network", async () => {
    const before = (await colors()).look;
    const left = page.getByLabel("Solid up to");
    await left.fill("10");
    await left.press("Enter");
    const picked = await go.innerText();
    ctx.allowConsole.push(/ERR_FAILED/); // the lost network
    await page.route("**/api/v1/runtime/colors", (route) => route.abort());
    await page.locator("#stopped").waitFor();
    await page.unroute("**/api/v1/runtime/colors");
    await go.waitFor();
    check((await left.inputValue()) === "10", "a lost connection dropped it");
    await page.goto(base + "/fft-library", { waitUntil: "networkidle" });
    await page.goto(base + "/color-driver", { waitUntil: "networkidle" });
    await go.waitFor();
    check((await left.inputValue()) === "10" && (await go.innerText()) === picked, await left.inputValue());
    check(JSON.stringify((await colors()).look) === JSON.stringify(before), "leaving sent it");
    await button("Undo").click();
    await page.reload({ waitUntil: "networkidle" });
    await page.locator("#driver").waitFor();
    check(!(await go.isVisible()) && (await left.inputValue()) === "40", "Undo didn't last");
    return page.locator("#driver");
  });

  await step("a relaunch from Music FFT's page sends the steered colors", async () => {
    const { look, preview } = await colors();
    let sent = null;
    await page.route("**/api/v1/run", async (route) => {
      sent = route.request().postDataJSON();
      await route.fulfill({ status: 409, json: { error: "caught by the journey" } });
    });
    ctx.allowConsole.push(/status of 409/, /status of 503/); // that refusal, and what the stand-in hasn't got
    await page.goto(base + "/programs/fft", { waitUntil: "networkidle" });
    // Each card's swatch is the steered color, not the one from the launch.
    const cards = await page.locator("li.layer-row").evaluateAll((rows) => rows.map((row) =>
      [row.querySelector(".layer-summary").textContent.match(/display_color_(\d)/)?.[1],
        getComputedStyle(row.querySelector(".theme-swatch")).backgroundImage]).filter(([part]) => part));
    check(cards.length > 0, "no card has a shared color");
    for (const [part, shown] of cards) {
      const stops = [...shown.matchAll(/rgb\((\d+), (\d+), (\d+)\)/g)].map((found) => found.slice(1).map(Number));
      const expected = preview[`color${part}`];
      check(stops.length === expected.length && stops.every((color, index) =>
        color.every((channel, at) => Math.abs(channel - expected[index].color[at]) <= 1)),
      `Color ${part} shows ${shown} for ${JSON.stringify(expected)}`);
    }
    const analyzer = page.locator("details.analyzer-row:not(.colors-row)");
    await analyzer.locator("> summary").click();
    await analyzer.getByRole("radio", { name: "Separate windows" }).check();
    await page.getByRole("button", { name: "Relaunch with changes" }).last().click();
    for (let tries = 0; tries < 40 && !sent; tries += 1) await page.waitForTimeout(100);
    const kept = sent?.structure?.colors;
    check(sent?.parameters?.analysis_method === "separate" && kept?.source === "map", JSON.stringify(sent?.parameters));
    check(Object.keys(look).every((name) => JSON.stringify(kept[name]) === JSON.stringify(look[name])), JSON.stringify(kept));
    await page.unroute("**/api/v1/run");
    ctx.answerDialogs = "accept";
    await page.goto(base + "/color-driver", { waitUntil: "networkidle" });
    await page.locator("#driver").waitFor();
    return main;
  });

  await step("a color is saved as a theme from its line, and opens", async () => {
    const themes = async () => (await api("/api/v1/programs/fft/files/themes")).json.document?.themes || [];
    const { preview, look } = await colors();
    await button("Save Color 2 as a theme").click();
    await page.locator("#saved-color").filter({ hasText: "Saved Color 2 as " }).waitFor();
    const [theme] = await themes();
    const known = preview.color2.map((stop) => JSON.stringify([stop.position, stop.color]));
    check(theme.stops.every((stop) => known.includes(JSON.stringify([stop.position, stop.color]))), JSON.stringify(theme.stops));
    check(look.blend.every((place) => theme.stops.some((stop) => stop.position === place)) && theme.overflow.length === 2, JSON.stringify(theme));
    await button("Save Color 1 as a theme").click();
    await page.locator("#saved-color").filter({ hasText: "Saved Color 1 as " }).waitFor();
    check((await themes()).length === 2, "not two themes");
    await button("Open it").click();
    await page.locator("#theme").waitFor();
    check((await page.locator("#theme-name").inputValue()) === (await themes())[1].display_name, "another theme opened");
    const wheelAt = () => page.locator("#wheel").evaluate((wheel) => wheel.getBoundingClientRect().top + scrollY);
    const place = await wheelAt();
    await page.getByLabel("On the display").evaluate((input) => input.click());
    check((await wheelAt()) === place, `the wheel moved from ${place} to ${await wheelAt()}`);
    await legend("Color 1, bottom of the bars");
    await button("Even blend").click();
    await go.click();
    await until("an even blend", (r) => String(r.look.blend) === "0,0.5,1");
    return main;
  });

  await step("every letter on the wheel is in the legend, whatever the top", async () => {
    const letters = (where) => page.locator(where).evaluateAll((all) => [...new Set(all.map((one) => one.textContent).filter(Boolean))].sort().join(""));
    for (const top of ["same", "white", "neighbors", "free"]) {
      await radio("top", top).check();
      const [marks, legends] = [await letters("#marks text"), await letters("#legend i")];
      check(marks === legends && marks.length >= 3, `${top}: ${marks} on the wheel, ${legends} in the legend`);
    }
    return page.getByRole("main");
  });

  await step("back to one color, and to the theme, which keeps the scheme", async () => {
    await radio("top", "same").check();
    await radio("scheme", "tetrad").check();
    await go.click();
    await until("one color", (r) => r.look.top === "same" && r.look.scheme === "tetrad");
    await button("Back to the theme").click();
    await button("Use the color map").waitFor();
    const shared = (await running()).colors;
    check(shared.source === "theme" && shared.scheme === "tetrad", JSON.stringify(shared));
    return main;
  });
}
