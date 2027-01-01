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
  const linkedPlace = (name) => page.getByLabel(`Linked colors: ${name}`);
  const chain = (part) => page.getByLabel(`Color ${part}: linked to the others`);
  const radio = (name, value) => page.locator(`input[name="${name}"][value="${value}"]`);
  const hues = (r) => r.look.points.map((point) => point.hue);

  // The layer's line in Quick Change, and picking a theme there.
  const line = page.locator('#layers [data-name="quick_theme"]').first();
  async function give(theme) {
    await line.locator(".theme-picker-button").click();
    const radio = line.locator(`input[value="${theme}"]`);
    if (!(await radio.isVisible())) await line.locator("details", { has: page.locator(`input[value="${theme}"]`) }).locator("summary").click();
    await radio.check();
    for (let tries = 0; tries < 40 && (await running()).layers[0].settings.theme !== theme; tries += 1) await page.waitForTimeout(100);
    check((await running()).layers[0].settings.theme === theme, `the layer hasn't got ${theme}`);
  }

  // A finger that starts at a place in an element (0 to 1 across and down) and goes so far.
  const touch = await page.context().newCDPSession(page);
  async function swipe(selector, [across, down], [x, y]) {
    const target = page.locator(selector).first();
    await target.evaluate((one) => one.scrollIntoView({ block: "center" }));
    const box = await target.boundingBox();
    const from = { x: box.x + box.width * across, y: box.y + box.height * down };
    const send = (type, touchPoints) => touch.send("Input.dispatchTouchEvent", { type, touchPoints });
    const before = await page.evaluate(() => scrollY);
    await send("touchStart", [from]);
    for (let part = 1; part <= 8; part += 1) {
      await send("touchMove", [{ x: from.x + (x * part) / 8, y: from.y + (y * part) / 8 }]);
      await page.waitForTimeout(16);
    }
    await send("touchEnd", []);
    await page.waitForTimeout(200);
    return (await page.evaluate(() => scrollY)) - before; // how far the page scrolled
  }

  const field = (name) => page.locator(`#source-fields [data-name="${name}"]`);
  // Until the running structure's colors are so.
  async function shared(what, holds) {
    for (let tries = 0; tries < 80; tries += 1) {
      const now = await running().catch(() => null); // between two runs there is none
      if (now && holds(now.colors)) return now.colors;
      await page.waitForTimeout(100);
    }
    check(false, `${what}: ${JSON.stringify((await running()).colors)}`);
  }
  const gradientOf = (part) => page.locator(`#preview-${part}`).evaluate((one) => getComputedStyle(one).backgroundImage);
  async function choose(name) { // Color 1's theme
    await field("theme").locator(".theme-picker-button").click();
    const input = field("theme").locator(`input[value="${name}"]`);
    if (!(await input.isVisible())) await field("theme").locator("details", { has: page.locator(`input[value="${name}"]`) }).locator("summary").click();
    await input.check();
    await field("theme").locator(".theme-picker-button").click();
  }

  await step("Color 1 comes from a theme, which is changed at once", async () => {
    await page.goto(base + "/color-driver", { waitUntil: "networkidle" });
    await page.locator("#driver").waitFor();
    check(await radio("source", "theme").isChecked(), "it isn't from a theme");
    check(await page.locator("#wheel-box.idle").isVisible() && !(await page.locator("#legend li").count()), "the wheel works for a theme");
    check(!(await radio("top", "white").isVisible()) && !(await page.locator(".line b").first().isVisible()), "the wheel's settings show");
    check(!(await field("rotation_themes").isVisible()), "the list shows while rotation is off");
    const names = await field("theme").locator("input[type=radio]").evaluateAll((all) => all.map((one) => one.value));
    check(names.includes("warm") && !names.some((name) => name.startsWith("display_")), `offers ${names}`);
    const [first, second] = [await gradientOf("color1"), await gradientOf("color2")];
    await choose("warm");
    await shared("the theme", (now) => now.theme === "warm");
    check((await gradientOf("color1")) !== first && (await gradientOf("color2")) !== second, "the lines stayed");
    await now.filter({ hasText: "Color 1 is warm · Adjacent" }).waitFor();
    await radio("scheme", "opposite").check();
    await shared("the scheme", (now) => now.scheme === "opposite");
    check((await page.locator("#previews .color-row:visible").count()) === 4, "not a line for each color");
    return page.locator("#driver");
  });

  await step("it rotates through a list, and a bad number is refused", async () => {
    await field("rotation_enabled").locator("input").check();
    await shared("the rotation", (now) => now.rotation_enabled === true);
    await field("rotation_themes").getByRole("button", { name: "+ Add themes" }).click();
    const box = field("rotation_themes").locator('input[value="forest"]');
    if (!(await box.isVisible())) await field("rotation_themes").locator("summary").filter({ hasText: /^Default ?·/ }).first().click();
    await box.check();
    await field("rotation_themes").getByRole("button", { name: "Done" }).click();
    await shared("the list", (now) => now.rotation_themes.join() === "forest");
    const seconds = field("rotation_seconds").locator("input");
    await seconds.fill("1");
    await seconds.press("Enter");
    check(await field("rotation_seconds").locator(".field-error").isVisible(), "no error shows");
    await seconds.fill("45");
    await seconds.press("Enter");
    const after = await shared("the time", (now) => now.rotation_seconds === 45);
    check(after.theme === "warm" && after.scheme === "opposite", JSON.stringify(after));
    check(!(await field("rotation_seconds").locator(".field-error").isVisible()), "the error stays");
    await page.locator("#driver").screenshot({ path: `${process.env.TMPDIR || "/tmp"}/driver_theme.png` });
    await field("rotation_enabled").locator("input").uncheck();
    await shared("no rotation", (now) => now.rotation_enabled === false);
    return page.locator("#driver");
  });

  await step("a cover theme asks for Song recognition once a layer shows it", async () => {
    await page.route("**/api/v1/song-recognition", (route) => route.fulfill({ json: { enabled: false } }));
    ctx.answerDialogs = "dismiss";
    await give("display_color_1");
    await choose("album");
    await shared("the cover", (now) => now.theme === "album");
    for (let tries = 0; tries < 40 && !ctx.dialogs.length; tries += 1) await page.waitForTimeout(100);
    check(ctx.dialogs.length === 1 && ctx.dialogs[0].message.startsWith("This needs song recognition"), JSON.stringify(ctx.dialogs));
    check(await page.locator("#lines-note").isVisible() && !(await page.locator(".save-color").first().isVisible()), "a cover's colors can be saved");
    await page.unroute("**/api/v1/song-recognition");
    await choose("warm");
    await shared("the theme", (now) => now.theme === "warm");
    await radio("scheme", "neighbors").check();
    await shared("the scheme", (now) => now.scheme === "neighbors");
    await give("ocean");
    return page.locator("#driver");
  });

  await step("Color 1 comes from the wheel", async () => {
    await radio("source", "map").check();
    await page.locator("#wheel-box:not(.idle)").waitFor();
    check((await running()).colors.source === "map", "the map is off");
    check(!(await field("theme").isVisible()), "the theme still shows");
    check(await page.locator("#unused").isVisible(), "no hint that no layer shows the colors");
    return main;
  });

  await step("Quick Change gives the layer a shared color, with the colors it has now", async () => {
    check((await line.locator(".theme-picker-name").textContent()) === (await running()).layers[0].settings.theme, "another theme shows");
    await give("display_color_1");
    await page.locator("#unused").waitFor({ state: "hidden" });
    check((await line.locator(".theme-picker-name").textContent()) === "Color 1", "the line kept its theme");
    const { preview } = await colors();
    const swatch = await line.locator(".theme-picker-button .theme-swatch").evaluate((one) => getComputedStyle(one).backgroundImage);
    check(swatch.includes(`rgb(${preview.color1[0].color.join(", ")})`), `the swatch is ${swatch}`);
    return page.locator("#match");
  });

  await step("Gradient turns on for the layers with these colors, and the colors stay", async () => {
    const gradient = page.getByLabel("Color 1: Gradient");
    const { look } = await colors();
    check(!(await gradient.isChecked()), "it is on from the start");
    for (const on of [true, false]) {
      await gradient.setChecked(on);
      await page.waitForFunction(() => !document.querySelector("[data-gradient]").disabled);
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

  await step("Shuffle and Reset act at once, with the way and time chosen", async () => {
    await page.locator("#fine-tune > summary").click();
    await page.getByLabel("Way", { exact: true }).selectOption("cut");
    check(await page.getByLabel("Time", { exact: true }).isDisabled(), "a cut has a time");
    await page.locator("#fine-tune > summary").click();
    const before = (await colors()).look;
    await button("Shuffle").click();
    const { look } = await until("other colors", (r) => hues(r)[0] !== before.points[0].hue);
    check(!near(look.points[0].hue, before.points[0].hue, 59) && look.scheme === before.scheme && look.distance === before.distance,
      `${JSON.stringify(before.points)} to ${JSON.stringify(look.points)}`);
    await page.waitForFunction(() => !document.querySelector("#shuffle").disabled);
    await radio("scheme", "tetrad").check(); // it waits, and Shuffle takes it along
    await button("Shuffle").click();
    await until("the tetrad", (r) => r.look.scheme === "tetrad" && r.look.points[0].hue !== look.points[0].hue);
    check(!(await go.isVisible()), "the pick still waits");
    await page.waitForFunction(() => !document.querySelector("#shuffle").disabled);
    await button("Random").click();
    const first = (await until("the free scheme", (r) => r.look.scheme === "free")).look;
    await radio("scheme", "free").and(page.locator(":checked")).waitFor();
    await page.waitForFunction(() => !document.querySelector("#shuffle").disabled);
    await button("Shuffle").click(); // with Free every color moves by itself
    const next = (await until("others", (r) => r.look.points[0].hue !== first.points[0].hue)).look;
    check(next.scheme === "free" && next.angles.every((angle, index) => angle !== first.angles[index]), `${first.angles} to ${next.angles}`);
    await button("Reset").click();
    await until("home", (r) => hues(r)[0] === 250 && r.look.scheme === "neighbors");
    return main;
  });

  await step("a scheme shows its dots, and dragging one sets the angle", async () => {
    await radio("scheme", "triad").check();
    check((await page.locator("#marks .mark-part").count()) === 2, "not two parts on the wheel");
    await page.getByLabel("Enable Color 4").check();
    check((await page.locator("#marks .mark-part").count()) === 3, "the opposite has no dot");
    await page.locator("#preview-color4").waitFor();
    check(await page.getByLabel("Angle", { exact: true }).isVisible(), "the angle isn't below the scheme"); // Fine tune is closed
    await drag(250 + 130, 250 + 155, PARTS); // Accent, from 50 to 25 degrees off the opposite
    check((await colors()).look.scheme === "neighbors", "it moved before the button");
    await go.click();
    const { look } = await until("the triad", (r) => r.look.scheme === "triad");
    await page.locator("#distance-value").getByText(`${Math.round(Math.abs(look.distance))}°`).waitFor();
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

  await step("a finger scrolls the page over the wheel, a line, and a slider, and changes nothing", async () => {
    const summary = page.locator("#fine-tune > summary");
    await summary.click();
    const hue = await page.locator("#hue").inputValue();
    for (const [what, selector, at] of [["the ring", "#wheel", [0.5, 0.06]], ["the disc", "#wheel", [0.4, 0.6]],
      ["the corner", "#wheel", [0.03, 0.97]], ["a handle", "#preview-color1", [0.01, 0.5]], ["a slider", "#hue", [0.3, 0.5]]]) {
      const far = await swipe(selector, at, [0, -120]);
      check(far > 60, `${what} let the page scroll only ${far}`);
      check(!(await go.isVisible()) && (await page.locator("#hue").inputValue()) === hue, `${what} changed something`);
    }
    return page.locator("#driver");
  });

  await step("a finger drags a dot, a handle, and a slider, and a tap picks", async () => {
    const place = (hueAt, track) => { // on the wheel, 0 to 1
      const angle = ((hueAt - 119) * Math.PI) / 180;
      return [0.5 + (track / 320) * Math.cos(angle), 0.5 + (track / 320) * Math.sin(angle)];
    };
    const undone = async (what) => {
      check(await go.isVisible(), `${what} changed nothing`);
      await button("Undo").click();
    };
    check(Math.abs(await swipe("#wheel", place(250, BARS), [40, -60])) < 2, "the page scrolled under a dot");
    await undone("the dot");
    await swipe("#preview-color1", [0.01, 0.5], [80, 0]);
    check(Number(await linkedPlace("solid up to").inputValue()) > 15, "the handle stayed");
    await undone("the handle");
    await swipe("#hue", [0.7, 0.5], [30, 0]);
    await undone("the slider");
    await swipe("#wheel", place(70, BARS), [0, 0]);
    await go.filter({ hasText: "Transition: orange" }).waitFor();
    await undone("the tap");
    await page.locator("#fine-tune > summary").click();
    return page.locator("#wheel-box");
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
    await page.getByLabel("Top of the bars", { exact: true }).check();
    await page.locator("#fine-tune > summary").click();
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
    await page.getByLabel("Live: colors follow my finger").check();
    await drag(100, 150, BARS);
    const report = await until("the drag", (r) => near(hues(r)[0], 150, 2));
    check(report.look.points[1].hue === 30, "the top moved");
    check(!(await go.isVisible()), "Live has a button to press");
    await radio("scheme", "free").check();
    await until("free parts", (r) => r.look.scheme === "free");
    await page.getByLabel("Live: colors follow my finger").uncheck();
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
    await page.waitForFunction(() => !document.querySelector("#home").disabled);
    check((await running()).layers[0].settings.theme === "display_color_4", "the change after it is lost");
    return page.locator("#match");
  });

  await step("a scene saved on the Layers page has the steered colors", async () => {
    check((await page.getByLabel("Save as a scene").count()) === 0, "this page still saves scenes");
    const { look, home } = await colors();
    check(JSON.stringify(look) !== JSON.stringify(home), "nothing is steered");
    ctx.allowConsole.push(/status of 503/); // what the stand-in hasn't got
    await page.goto(base + "/programs/fft", { waitUntil: "networkidle" });
    const scenes = page.getByRole("region", { name: "Scenes" });
    await scenes.getByRole("button", { name: "Save as new…" }).click();
    await scenes.getByRole("textbox", { name: "Name" }).fill("Steered");
    await scenes.getByRole("button", { name: "Save", exact: true }).click();
    await scenes.getByRole("status").filter({ hasText: "Saved Steered on the Pi." }).waitFor();
    const entry = (await api("/api/v1/presets")).json.presets.find((preset) => preset.name === "Steered");
    const { structure } = (await api(`/api/v1/presets/${encodeURIComponent(entry.preset_id)}`)).json;
    check(structure.colors.source === "map" && Object.keys(look).every((name) =>
      JSON.stringify(structure.colors[name]) === JSON.stringify(look[name])), JSON.stringify(structure.colors));
    check(await scenes.getByRole("button", { name: "Save to Steered" }).isDisabled(), "it counts as edited right after it was saved");
    await page.screenshot({ path: `${process.env.TMPDIR || "/tmp"}/driver_scene.png` });
    await page.goto(base + "/color-driver", { waitUntil: "networkidle" });
    await page.locator("#driver").waitFor();
    return page.locator("#match");
  });

  await step("the sections and the legend close, and stay closed after a reload", async () => {
    const folds = page.locator("details.driver-fold");
    check((await folds.evaluateAll((all) => all.map((one) => `${one.id} ${one.open}`).join())) === "legend-fold true,driver true,music true,match true", "they aren't open at first");
    check((await page.locator("#wheel-controls").locator("#schemes, #fine-tune, #shuffle, #home").count()) === 4, "the wheel's box hasn't all its controls");
    for (const name of ["Mood Colors", "Follow the music", "Quick Change"]) await page.getByRole("heading", { name, exact: true }).click();
    await page.locator("#legend-fold > summary").click();
    await page.waitForFunction(() => JSON.parse(localStorage.getItem("rgbmatrix.color-driver.closed.v1") || "[]").length === 4);
    await page.reload({ waitUntil: "networkidle" });
    await page.locator("#music").waitFor();
    check((await folds.evaluateAll((all) => all.filter((one) => one.open).length)) === 0, "one opened again");
    check(!(await page.locator("#legend").isVisible()) && !(await page.locator("#previews").isVisible()), "a closed one shows what is in it");
    check((await page.locator("#music-hint").textContent()) === "off", "the closed one doesn't say how it is set");
    await page.screenshot({ path: `${process.env.TMPDIR || "/tmp"}/driver_closed.png`, fullPage: true });
    for (const name of ["Mood Colors", "Follow the music", "Quick Change"]) await page.getByRole("heading", { name, exact: true }).click();
    await page.locator("#legend-fold > summary").click();
    check(await page.locator("#previews").isVisible() && await page.locator("#legend").isVisible(), "one stays closed");
    return main;
  });

  await step("three handles on each line say where the colors are solid and cross over", async () => {
    await radio("scheme", "neighbors").check();
    await radio("top", "white").check();
    await go.click();
    await until("the white top", (r) => r.look.top === "white");
    const places = async () => [await linkedPlace("solid up to").inputValue(), await linkedPlace("crossover at").inputValue(),
      await linkedPlace("solid from").inputValue()].map(Number);
    check(String(await places()) === "0,50,100" && !(await page.locator("#linked-places").getByRole("button", { name: "Even blend" }).isVisible()), `${await places()}`);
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
    await linkedPlace("solid up to").fill("40");
    await linkedPlace("solid up to").press("Enter");
    await linkedPlace("crossover at").fill("50");
    await linkedPlace("crossover at").press("Enter");
    await go.click();
    const { preview, look } = await until("the blend", (r) => r.look.blend[1] === 0.5 && r.look.blend[0] === 0.4);
    const [foot, solid, half] = preview.color1;
    check(solid.position === 0.4 && String(foot.color) === String(solid.color) && half.position === 0.5, JSON.stringify(preview.color1));
    check(preview.color1.at(-2).position === look.blend[2] && preview.color1.at(-2).color.every((channel) => channel > 250), JSON.stringify(preview.color1));
    return main;
  });

  await step("a color whose chain is open has handles and a Gradient of its own, until it is linked again", async () => {
    const snapshot = (await api("/api/v1/runtime")).json;
    const { output_backend, colors: shared, layers: [bars] } = snapshot.structure;
    const layer = (id, theme) => ({ ...bars, layer_id: id, settings: { ...bars.settings, theme, gradient: false } });
    const reply = await api("/api/v1/runtime/actions", { method: "POST", body: { run_id: snapshot.run_id, expected_revision: snapshot.revision,
      action: "structure.set", args: { output_backend, colors: shared, layers: [layer("one", "display_color_1"), layer("two", "display_color_2")] } } });
    check(reply.status === 200, JSON.stringify(reply.json));
    // No wait: a command right after a change elsewhere must not hide that change.
    const gradients = async () => (await running()).layers.map((one) => one.settings.gradient).join();
    const settled = () => page.waitForFunction(() => !document.querySelector("#home").disabled);
    const before = (await colors()).preview;
    check((await chain(2).getAttribute("aria-pressed")) === "true" && !(await page.getByLabel("Color 2: solid up to").isVisible()), "Color 2 starts unlinked");
    await chain(2).click();
    await until("Color 2 on its own", (r) => String(r.look.own_blends[1]) === String(r.look.blend) && !r.look.own_blends[0]);
    await settled();
    check(!(await go.isVisible()) && JSON.stringify((await colors()).preview) === JSON.stringify(before), "opening the chain changed the colors");
    check((await page.locator("#linked-names").textContent()) === "Colors 1, 3 and 4, linked", await page.locator("#linked-names").textContent());
    await page.getByLabel("Color 2: crossover at").fill("60");
    await page.getByLabel("Color 2: crossover at").press("Enter");
    await go.click();
    const { look } = await until("its crossover", (r) => r.look.own_blends[1]?.[1] === 0.6);
    check(look.blend[1] === 0.5, "the linked ones moved too");
    await settled();
    await page.locator('#layers [data-name="quick_theme"]').nth(1).waitFor();
    await page.getByLabel("Color 2: Gradient").check();
    await page.waitForFunction(() => !document.querySelector("#home").disabled);
    check((await gradients()) === "false,true", await gradients());
    await page.locator("#driver").screenshot({ path: `${process.env.TMPDIR || "/tmp"}/driver_chain.png` });
    await page.getByLabel("Color 1: Gradient").check();
    await settled();
    await page.getByLabel("Color 1: Gradient").uncheck();
    await settled();
    check((await gradients()) === "false,true", `Color 1 changed Color 2's: ${await gradients()}`);
    await chain(2).click();
    await until("linked again", (r) => r.look.own_blends.every((own) => own === null));
    for (let tries = 0; tries < 40 && (await gradients()) !== "false,false"; tries += 1) await page.waitForTimeout(100);
    check((await gradients()) === "false,false", `it kept its Gradient: ${await gradients()}`);
    await settled();
    await page.getByLabel("Color 2: Gradient").check(); // any linked one is all of them
    for (let tries = 0; tries < 40 && (await gradients()) !== "true,true"; tries += 1) await page.waitForTimeout(100);
    check((await gradients()) === "true,true", await gradients());
    await settled();
    return page.locator("#driver");
  });

  await step("a pick that isn't sent is still there after leaving the page, or losing the network", async () => {
    const before = (await colors()).look;
    const left = linkedPlace("solid up to");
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

  await step("a relaunch from Evolvi Music's page sends the steered colors", async () => {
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
      [row.querySelector(".layer-summary").textContent.match(/Color (\d)/)?.[1],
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
    await page.getByLabel("Live edit").evaluate((input) => input.click());
    check((await wheelAt()) === place, `the wheel moved from ${place} to ${await wheelAt()}`);
    await legend("Color 1, bottom of the bars");
    await page.locator("#linked-places").getByRole("button", { name: "Even blend" }).click();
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

  await step("one color, then a theme, which keeps the scheme, and back to the steered color", async () => {
    await radio("top", "same").check();
    await radio("scheme", "tetrad").check();
    await tap(100);
    await go.click();
    const { look } = await until("one color", (r) => r.look.top === "same" && r.look.scheme === "tetrad");
    await radio("source", "theme").check();
    await shared("the theme", (now) => now.source === "theme" && now.scheme === "tetrad" && now.theme === "warm");
    await radio("source", "map").check();
    await shared("the wheel", (now) => now.source === "map");
    check(JSON.stringify((await colors()).look) === JSON.stringify(look), "the steered color is lost");
    return main;
  });

  await step("a custom theme is set as Color 1 in the Theme creator, with a restart if it has to be loaded", async () => {
    check(!(await page.locator("#theme-yours").isVisible()), "Live edit lists the custom themes");
    const [first, second] = (await api("/api/v1/programs/fft/files/themes")).json.document.themes;
    const before = (await api("/api/v1/runtime")).json;
    const { look } = await colors();
    const [use, why] = [page.locator("#theme-use"), page.locator("#theme-use-why")];
    const open = (theme) => page.locator(`#theme-tiles [data-theme-name="${theme.name}"]`).click();
    await page.getByLabel("Theme creator").evaluate((input) => input.click());
    await open(second);
    check((await why.textContent()).includes("has to restart"), "it doesn't say that it restarts");
    ctx.answerDialogs = "dismiss";
    await use.click();
    check(ctx.dialogs.at(-1).message.startsWith("Restart Evolvi Music to show"), ctx.dialogs.at(-1).message);
    check((await api("/api/v1/runtime")).json.run_id === before.run_id, "it restarted without a yes");
    ctx.answerDialogs = "accept";
    await use.click();
    await use.filter({ hasText: "This is Color 1" }).waitFor();
    const after = (await api("/api/v1/runtime")).json;
    check(after.run_id !== before.run_id, "it didn't restart");
    const { source, theme, scheme, points } = after.structure.colors;
    check(source === "theme" && theme === second.name && scheme === look.scheme && JSON.stringify(points) === JSON.stringify(look.points), JSON.stringify(after.structure.colors));
    check(JSON.stringify(after.structure.layers) === JSON.stringify(before.structure.layers), "the layers changed");
    check(await radio("source", "theme").isChecked() && (await field("theme").locator(".theme-picker-name").textContent()) === second.display_name, "the fields don't show it");
    await open(first);
    check(!(await why.textContent()).includes("restart"), "a loaded theme needs a restart");
    await use.click();
    await shared("the first theme", (now) => now.theme === first.name);
    check((await api("/api/v1/runtime")).json.run_id === after.run_id, "it restarted again");
    await use.filter({ hasText: "This is Color 1" }).waitFor();
    await page.locator("#theme-generate").click();
    await why.filter({ hasText: "Save the changes" }).waitFor();
    await page.locator("#theme-save").click();
    await page.locator("#theme-use:enabled").waitFor();
    check((await why.textContent()).includes("has to restart"), "a changed theme needs no restart");
    await use.click();
    await use.filter({ hasText: "This is Color 1" }).waitFor();
    check((await api("/api/v1/runtime")).json.run_id !== after.run_id, "it didn't restart");
    return main;
  });
}
