// fft-theme-maker: make, save, change, copy, and delete a theme on the Color Driver page.
// Evolvi Music need not run. See features/fft-custom-themes.md.
//
//   bin/rgbm-browser journey journeys/fft-theme-maker.mjs --name fft-theme-maker

export default async function (ctx) {
  const { page, step, check, api, base, freshPage } = ctx;
  const FILE = "/api/v1/programs/fft/files/themes";
  const part = page.locator("#theme");
  const button = (name) => page.getByRole("button", { name, exact: true });
  const radio = (name, value) => page.locator(`input[name="theme-${name}"][value="${value}"]`).evaluate((input) => input.click());
  const codes = (on = page) => on.locator("#theme-bands small").allTextContents();
  const same = (one, other) => JSON.stringify(one) === JSON.stringify(other);
  const saved = async () => (await api(FILE)).json.document?.themes || [];
  const tiles = () => page.locator("#theme-tiles .maker-tile").allInnerTexts();
  const message = (text) => page.locator("#theme-message").filter({ hasText: text }).waitFor();
  const code = page.getByLabel("Color code");
  const name = page.locator("#theme-name");
  const pick = (index) => page.locator("#theme-bands .pick").nth(index).click();
  const toWheel = () => page.locator("#wheel").evaluate((wheel) => scrollTo(0, wheel.getBoundingClientRect().top + scrollY - 80));
  async function placeOf(hue, track) {
    const box = await page.locator("#wheel").boundingBox();
    const angle = ((hue - 119) * Math.PI) / 180;
    const radius = (track / 320) * box.width;
    return [box.x + box.width / 2 + radius * Math.cos(angle), box.y + box.height / 2 + radius * Math.sin(angle)];
  }
  ctx.allowConsole.push(/409/); // the two devices below

  await step("the page opens on a new theme when nothing runs", async () => {
    await page.goto(base + "/color-driver", { waitUntil: "networkidle" });
    await part.waitFor();
    check(!(await page.locator("#display").isVisible()), "the display's part shows too");
    check(await page.locator("#wheel-box:not(.idle)").isVisible(), "the wheel is dimmed");
    check((await page.locator("#legend li").count()) === 2, "no legend");
    check((await codes()).length === 4 && (await tiles()).length === 1, (await tiles()).join());
    const [stage, bar] = [await page.locator("#theme-stage").boundingBox(), await page.locator("#theme-bar").boundingBox()];
    check(bar.y > stage.y && bar.y - stage.y - stage.height < 20, "Generate is not right below the bars");
    await page.waitForTimeout(200);
    return page.getByRole("main");
  });

  await step("Generate keeps the locked color; Undo and Redo", async () => {
    const start = await codes();
    await part.getByRole("button", { name: "Lock color 2" }).click();
    await button("Generate").click();
    const made = await codes();
    check(made[1] === start[1] && made[0] !== start[0] && made[3] !== start[3], `${start} to ${made}`);
    await button("Undo").click();
    check(same(await codes(), start), "Undo");
    await button("Redo").click();
    check(same(await codes(), made), "Redo");
    await page.locator("#theme-title").click();
    await page.keyboard.press("Space");
    check((await codes())[0] !== made[0], "the space bar");
    return page.locator("#theme-stage");
  });

  await step("drag on the wheel: the top follows the first color", async () => {
    await radio("top", "opposite");
    await pick(0);
    const start = await codes();
    await toWheel();
    const hue = Number(await page.locator("#theme-hue").inputValue());
    await page.mouse.move(...(await placeOf(hue, 122)));
    await page.mouse.down();
    for (let part = 1; part <= 5; part += 1) await page.mouse.move(...(await placeOf(hue + part * 12, 122)));
    await page.mouse.up();
    const now = Number(await page.locator("#theme-hue").inputValue());
    check(Math.abs(((now - hue - 60 + 540) % 360) - 180) <= 3, `${hue} to ${now}`);
    const moved = await codes();
    check(moved[0] !== start[0] && moved[3] !== start[3] && moved[1] === start[1] && moved[2] === start[2], `${start} to ${moved}`);
    await button("Undo").click(); // the whole drag is one step
    check(same(await codes(), start), "Undo after a drag");
    return page.getByRole("main");
  });

  await step("a finger scrolls the page over the wheel and a slider, and a tap picks", async () => {
    const touch = await page.context().newCDPSession(page);
    const send = (type, touchPoints) => touch.send("Input.dispatchTouchEvent", { type, touchPoints });
    async function swipe(selector, across, down, y) {
      await page.locator(selector).evaluate((one) => one.scrollIntoView({ block: "center" }));
      const box = await page.locator(selector).boundingBox();
      const at = { x: box.x + box.width * across, y: box.y + box.height * down };
      const before = await page.evaluate(() => scrollY);
      await send("touchStart", [at]);
      for (let part = 1; y && part <= 8; part += 1) {
        await send("touchMove", [{ x: at.x, y: at.y + (y * part) / 8 }]);
        await page.waitForTimeout(16);
      }
      await send("touchEnd", []);
      await page.waitForTimeout(200);
      return (await page.evaluate(() => scrollY)) - before;
    }
    const fine = page.locator("#theme .driver-fine summary", { hasText: "Fine tune" });
    await fine.click();
    const before = await codes();
    for (const [selector, across, down] of [["#wheel", 0.03, 0.97], ["#wheel", 0.5, 0.5], ["#theme-hue", 0.3, 0.5]]) {
      check((await swipe(selector, across, down, -120)) > 60, `${selector} holds the page`);
      check(same(await codes(), before), `a swipe over ${selector} changed ${before} to ${await codes()}`);
    }
    await swipe("#wheel", 0.5, 0.5, 0);
    check(!same(await codes(), before), "a tap on the disc picks nothing");
    await button("Undo").click();
    check(same(await codes(), before), "the tap wasn't one step of Undo");
    await fine.click();
    return page.locator("#wheel-box");
  });

  await step("a code, a white top, more and fewer colors, another order", async () => {
    await pick(1);
    await code.fill("#12zz");
    await code.press("Enter");
    await page.locator("#theme-code-error").filter({ hasText: "Not a color" }).waitFor();
    await code.fill("0, 80, 255");
    await code.press("Enter");
    check((await codes())[1] === "#0050ff", (await codes()).join());
    await radio("top", "white");
    check((await codes())[3] === "#ffffff", (await codes()).join());
    await button("Add").click();
    check((await codes()).length === 5, "Add");
    await button("Remove").click();
    check((await codes()).length === 4, "Remove");
    const before = await codes();
    const grips = page.locator("#theme-bands .grip");
    await grips.nth(1).focus();
    await page.keyboard.press("ArrowUp");
    check(same(await codes(), [before[0], before[2], before[1], before[3]]), "the arrow key");
    await page.locator("#theme-stage").evaluate((stage) => scrollTo(0, stage.getBoundingClientRect().top + scrollY - 80));
    const [from, to] = [await grips.nth(2).boundingBox(), await grips.nth(1).boundingBox()];
    await page.mouse.move(from.x + 10, from.y + 10);
    await page.mouse.down();
    await page.mouse.move(to.x + 10, to.y + 10, { steps: 5 });
    await page.mouse.up();
    check(same(await codes(), before), `the drag: ${await codes()}`);
    return page.locator("#theme-stage");
  });

  await step("places as numbers, and dragged beside the bars", async () => {
    const places = () => page.locator("#theme-bands input").evaluateAll((all) => all.map((input) => input.value));
    const start = await places();
    check(same(start, ["0", "33.3", "66.7", "100"]), start.join());
    const second = page.getByLabel("Place of color 2, 0 to 100");
    await second.fill("20");
    await second.press("Enter");
    check(same(await places(), ["0", "20", "66.7", "100"]), (await places()).join());
    await second.fill("90"); // past its neighbor
    await second.press("Enter");
    check((await places())[1] === "66.7", (await places()).join());
    // Two dots at one place: the way of the drag picks one.
    const strip = await page.locator("#theme-strip").boundingBox();
    const y = (at) => strip.y + strip.height * (1 - at);
    await page.mouse.move(strip.x + 11, y(0.667));
    await page.mouse.down();
    await page.mouse.move(strip.x + 11, y(0.4), { steps: 5 });
    await page.mouse.up();
    const [, dragged, third] = (await places()).map(Number);
    check(Math.abs(dragged - 40) < 1.5 && third === 66.7, (await places()).join());
    for (let more = 0; more < 3; more += 1) await button("Undo").click();
    check(same(await places(), start), `Undo: ${await places()}`);
    return page.locator("#theme-stage");
  });

  await step("a gray blend is pointed out and mended", async () => {
    for (const [index, value] of [[0, "#0030a0"], [2, "#ff8c00"]]) {
      await pick(index);
      await code.fill(value);
      await code.press("Enter");
    }
    await page.locator("#theme-gray").filter({ hasText: "Colors 2 and 3 turn gray" }).waitFor();
    await button("Add a color between").click();
    check((await codes()).length === 5 && !(await page.locator("#theme-gray").isVisible()), "still gray");
    return page.locator("#theme-stage");
  });

  let first;
  await step("save it with a name", async () => {
    await name.fill("Sunny Deep");
    await button("Save").click();
    await message("Saved Sunny Deep.");
    [first] = await saved();
    check(first.name === "my_sunny_deep" || first.name.startsWith("my_"), first.name);
    check(first.display_name === "Sunny Deep" && first.axis === "height" && first.stops.length === 5, JSON.stringify(first));
    check(same(first.stops[1].color, [0, 80, 255]), "the code's color is not exact");
    check(await button("Save").isDisabled(), "Save is on with nothing to save");
    return page.getByRole("main");
  });

  await step("it opens again from its link, unchanged", async () => {
    const other = await freshPage();
    await other.goto(`${base}/color-driver#${first.name}`, { waitUntil: "networkidle" });
    check((await other.locator("#theme-name").inputValue()) === "Sunny Deep", "another theme opened");
    check(same(await codes(other), await codes()), "the colors differ");
    check(await other.locator("#theme-save").isDisabled(), "opening it changed it");
    return other.locator("#theme-stage");
  });

  await step("hard steps across the panel, overflow, and a new name keep its ID", async () => {
    await radio("steps", "steps");
    await radio("axis", "column");
    await part.locator("summary", { hasText: /^Description$/ }).click();
    await page.locator("#theme-overflow").selectOption("own");
    check((await page.locator("#theme-lists label").allTextContents()).join() === "Main,Overflow 1,Overflow 2", "the lists");
    await page.locator("#theme-overflow-remove").click();
    await page.locator("#theme-description").fill("Blue to orange");
    await name.fill("Late");
    await button("Save").click();
    await message("Saved Late.");
    const [now, ...rest] = await saved();
    check(!rest.length && now.name === first.name && now.display_name === "Late" && now.axis === "column", JSON.stringify(now));
    check(now.stops.length === 10 && now.overflow.length === 1 && now.category === "custom", JSON.stringify(now));
    // A folder is for itself: at once, and what else isn't saved stays so.
    await page.locator("#theme-description").fill("Not yet");
    await page.locator("#theme-folder").click();
    await page.locator("dialog.ask").getByRole("textbox", { name: "New folder" }).fill("Evenings");
    await page.locator("dialog.ask").getByRole("button", { name: "Move", exact: true }).click();
    await message("Moved to Evenings.");
    const [moved] = await saved();
    check(moved.category === "Evenings" && moved.description === "Blue to orange", JSON.stringify(moved));
    check(await button("Save").isEnabled(), "the other change is gone");
    await page.locator("#theme-description").fill("Blue to orange");
    check(await button("Save").isDisabled(), "the folder waits to be saved");
    return page.getByRole("main");
  });

  await step("a copy of it, and a copy of a built-in", async () => {
    await button("Make a copy").click();
    await button("Save").click();
    await message("Saved ");
    check((await saved()).length === 2, "the copy");
    await page.locator("summary", { hasText: "Start from a copy" }).click();
    await page.locator("#theme-sources summary", { hasText: "Default Vice" }).click();
    await page.getByRole("button", { name: /^Copy .*vice_city/ }).click();
    await part.waitFor();
    await button("Save").click();
    await message("Saved ");
    const all = await saved();
    check(all.length === 3 && all[2].overflow.length === 2, JSON.stringify(all[2]));
    return page.getByRole("main");
  });

  await step("switching asks before it drops changes", async () => {
    await button("Generate").click();
    const before = await codes();
    ctx.answerDialogs = "dismiss";
    await page.locator(`[data-theme-name="${first.name}"]`).click();
    check(ctx.dialogs.at(-1)?.message.startsWith("Discard the changes"), "no question");
    check(same(await codes(), before), "the changes are gone");
    ctx.answerDialogs = "accept";
    await page.locator(`[data-theme-name="${first.name}"]`).click();
    check((await name.inputValue()) === "Late", await name.inputValue());
    return page.locator("#theme-tiles");
  });

  await step("your themes are in a folder for each category, which stays closed", async () => {
    const folder = (label) => page.locator("#theme-tiles details").filter({ has: page.locator("summary", { hasText: label }) });
    const labels = await page.locator("#theme-tiles .summary-title").allTextContents();
    check(labels.length === 2 && labels.includes("Evenings"), labels.join());
    check(await folder("Evenings").locator(".theme-current").isVisible(), "the open theme's folder has no mark");
    await folder("Evenings").locator("summary").click();
    check(!(await folder("Evenings").locator(".maker-tile").first().isVisible()), "it didn't close");
    const other = await freshPage();
    await other.goto(`${base}/color-driver#themes`, { waitUntil: "networkidle" });
    check((await other.locator("#theme-tiles details").count()) === 2, "no folders");
    await page.waitForFunction(() => JSON.parse(localStorage.getItem("rgbmatrix.music-fft.closed-theme-folders.v1")).open.length === 1);
    await folder("Evenings").locator("summary").click();
    return page.locator("#theme-tiles");
  });

  // Another device saves while this page has changes. Its save says so to other tabs only.
  const elsewhere = async (change) => {
    const { revision, document } = (await api(FILE)).json;
    change(document.themes);
    const reply = await api(FILE, { method: "PUT", body: { expected_revision: revision, document } });
    check(reply.status === 200, JSON.stringify(reply.json));
  };
  await step("two devices: another theme's change is kept, the same theme's asks", async () => {
    await page.locator("#theme-description").fill("Mine");
    await elsewhere((all) => { all[1].description = "Theirs"; });
    await button("Save").click();
    await message("Saved Late.");
    let all = await saved();
    check(all[0].description === "Mine" && all[1].description === "Theirs", all.map((theme) => theme.description).join());
    await page.locator("#theme-description").fill("Mine again");
    await elsewhere((all) => { all[0].description = "Theirs too"; });
    await button("Save").click();
    await message("changed on another device");
    check((await saved())[0].description === "Theirs too", "it was replaced without a word");
    await button("Save").click();
    await message("Saved Late.");
    check((await saved())[0].description === "Mine again", "the second try");
    return page.locator("#theme-message");
  });

  await step("delete one", async () => {
    await button("Delete").click();
    const question = page.locator("dialog.ask");
    await question.getByText("Delete theme Late?").waitFor();
    await question.getByText("Nothing saved uses it.").waitFor();
    await question.getByRole("button", { name: "Delete", exact: true }).click();
    await message("Deleted Late.");
    check((await saved()).length === 2 && (await tiles()).length === 3, "it's still there");
    return page.locator("#theme-tiles");
  });

  await step("a small phone: nothing is cut off or wider than the page", async () => {
    await page.setViewportSize({ width: 340, height: 700 });
    await part.locator("summary", { hasText: "Fine tune" }).click();
    const wide = await page.evaluate(() => [...document.querySelectorAll("main *")].filter((item) => item.offsetParent
      && item.getBoundingClientRect().right > innerWidth + 1).map((item) => item.id || item.className));
    check(!wide.length && (await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)), wide.join());
    await page.screenshot({ path: `${process.env.TMPDIR || "/tmp"}/maker_small.png`, fullPage: true });
    await page.setViewportSize({ width: 390, height: 844 });
    return page.getByRole("main");
  });

  await step("the wheel goes back to the display's part", async () => {
    const wheelAt = () => page.locator("#wheel").evaluate((wheel) => wheel.getBoundingClientRect().top + scrollY);
    const place = await wheelAt();
    await page.getByLabel("Live edit").check();
    check((await wheelAt()) === place, `the wheel moved from ${place} to ${await wheelAt()}`);
    check(await page.locator("#wheel-box.idle").isVisible() && !(await button("Generate").isVisible()), "the wheel works with nothing to steer");
    check(!(await part.isVisible()) && (await page.locator("#display").isVisible()), "the parts didn't change");
    await page.getByLabel("Theme creator").check();
    check((await wheelAt()) === place, "the wheel moved back elsewhere");
    return page.getByRole("main");
  });

  await step("the custom themes are listed only here", async () => {
    await page.getByLabel("Live edit").check();
    check(!(await page.locator("#theme-yours").isVisible()), "Live edit lists them too");
    await page.getByLabel("Theme creator").check();
    const tile = page.locator("#theme-tiles .theme-choices .maker-tile").first();
    const label = await tile.innerText();
    await tile.click();
    check((await name.inputValue()) === label, `${await name.inputValue()} opened, not ${label}`);
    check(await page.locator("#theme-use").isDisabled() && (await page.locator("#theme-use-why").textContent()).includes("isn't running"), "it can be set with nothing running");
    return page.locator("#theme-yours");
  });

  await step("Evolvi Music's page no longer lists them, but its layers can pick them", async () => {
    await page.goto(base + "/programs/fft", { waitUntil: "networkidle" });
    check((await page.getByText("Custom themes", { exact: true }).count()) === 0, "the section is still there");
    const [theme] = await saved();
    check((await page.locator(`li.layer-row [data-name="theme"] input[value="${theme.name}"]`).count()) > 0, "no layer can pick it");
    await page.getByRole("navigation", { name: "Evolvi Music" }).getByRole("link", { name: "Colors" }).click();
    await page.waitForURL("**/color-driver");
    return page.getByRole("main");
  });
}
