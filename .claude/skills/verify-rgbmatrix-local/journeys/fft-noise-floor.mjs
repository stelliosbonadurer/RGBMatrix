// fft-noise-floor: one button measures the room, sets every running layer's floor at once, and
// saves the room, so that a new layer starts with a floor for it. Undo puts the old ones back.
// A layer's floor is from the room, and follows its range, or it's the layer's own once changed by hand.
// A scene that is loaded in another room gets that room's floors.
// It needs a running Evolvi Music, here in a quiet room (sound: room):
//
//   bin/rgbm-fft-standin journeys/fft-noise-floor.mjs --name fft-noise-floor

export default async function (ctx) {
  const { page, step, check, api, base } = ctx;
  ctx.allowConsole.push(/status of 50[13]/); // what the stand-in hasn't got
  page.setDefaultTimeout(8000);
  const box = page.locator(".noise-floor");
  const layers = page.getByRole("region", { name: "Layers" });
  const calibrate = box.getByRole("button", { name: /Calibrate noise floor|s left|Setting/ });
  const note = box.getByRole("status");
  const read = async (path) => (await api(path)).json;
  const floors = async () => Object.fromEntries((await read("/api/v1/runtime")).structure.layers.map(
    (layer) => [layer.layer_id, { base: layer.settings.noise_floor_dbfs, points: layer.settings.floor_points, max: layer.settings.max_freq }]));
  const revision = async () => (await read("/api/v1/runtime")).revision;
  const at = ({ base: floor, points = [{ position: 0, offset_db: 0 }] }, position) => {
    const before = [...points].reverse().find((point) => point.position <= position) || points[0];
    const after = points.find((point) => point.position >= position) || points.at(-1);
    const part = after.position === before.position ? 0 : (position - before.position) / (after.position - before.position);
    return floor + before.offset_db + part * (after.offset_db - before.offset_db);
  };
  const add = async (type) => {
    await layers.locator("select").filter({ hasText: "music-automata" }).first().selectOption(type);
    await layers.getByRole("button", { name: "+ Add layer" }).click();
  };
  const send = async () => {
    const before = await revision();
    await page.getByRole("button", { name: "Send update" }).click();
    await page.getByText("Sent. The panel shows your layers.").first().waitFor();
    // That message can be the last one's.
    for (let tries = 0; tries < 50 && (await revision()) === before; tries += 1) await page.waitForTimeout(100);
    check((await revision()) > before, "sent");
  };
  const listened = async (text) => {
    await calibrate.click();
    await page.waitForFunction(() => /\d s left/.test(document.querySelector(".noise-floor button.button").textContent));
    await note.filter({ hasText: text }).waitFor({ timeout: 20000 });
  };
  const unsent = async () => (await page.locator("#dirty-count").textContent()).trim();
  let old, measured;

  await step("before: the box says it isn't calibrated", async () => {
    await page.goto(base + "/programs/fft", { waitUntil: "networkidle" });
    await note.filter({ hasText: "Not calibrated yet" }).waitFor();
    check(!(await box.getByRole("button", { name: "Undo" }).isVisible()), "nothing to undo");
    await add("music-automata"); // without a room, with the usual floor
    await send();
    old = await floors();
    check(Object.values(old).every((floor) => floor.base === -65), JSON.stringify(old));
    return box;
  });

  await step("calibrating sets the floors on the Pi, and an unsent change stays unsent", async () => {
    const before = await revision();
    // The layer just sent is still open.
    await layers.getByRole("textbox", { name: "Name", exact: true }).filter({ visible: true }).fill("cells");
    check(/1 unsent/.test(await unsent()), await unsent());
    await listened("Done.");
    measured = await floors();
    check((await note.textContent()).startsWith("Done. 2 layers have"), `${await note.textContent()} ${JSON.stringify(measured)}`);
    check((await revision()) === before + 1, "one update");
    for (const name of Object.keys(old)) check(measured[name].base !== -65, `${name}: ${measured[name].base}`);
    const bars = Object.values(measured).find((floor) => floor.points);
    check(bars.points.length > 1 && at(bars, 0.1) > at(bars, 0.95) + 5, `more bass than treble: ${JSON.stringify(bars)}`);
    check(/1 unsent/.test(await unsent()), await unsent());
    check("automata 2" in measured && !("cells" in measured), "the new name isn't sent");
    return box;
  });

  await step("the room is saved for the microphone only", async () => {
    const { rooms } = await read("/api/v1/room-noise");
    check(Object.keys(rooms).join() === "usb-mic", Object.keys(rooms).join());
    check(rooms["usb-mic"].bands.length > 40, `${rooms["usb-mic"].bands.length} bands`);
    return box;
  });

  await step("new layers start with this room's floor, close to what they then measure", async () => {
    await page.reload({ waitUntil: "networkidle" });
    await note.filter({ hasText: "USB mic last calibrated today" }).waitFor();
    // Each hears something that no layer on the panel does, so its floor is made from the room.
    await add("current-bars");
    await page.getByRole("textbox", { name: "Max Hz" }).filter({ visible: true }).or(page.locator('[data-name="max_freq"] input')).first().evaluate((input) => {
      input.value = "5000";
      input.dispatchEvent(new Event("input", { bubbles: true }));
    });
    await add("music-automata");
    await page.locator('[data-name="note_window"] select').first().evaluate((select) => {
      select.value = "2048";
      select.dispatchEvent(new Event("input", { bubbles: true }));
      select.dispatchEvent(new Event("change", { bubbles: true }));
    });
    await send();
    const made = await floors();
    const names = Object.keys(made).filter((name) => !(name in measured));
    check(names.length === 2, names.join());
    check(names.every((name) => made[name].base !== -65), JSON.stringify(names.map((name) => made[name].base)));
    await listened("Done. 4 layers");
    const now = await floors();
    for (const name of names) {
      const places = made[name].points ? [0.1, 0.3, 0.5, 0.7, 0.9] : [0];
      const off = places.map((place) => Math.round((at(made[name], place) - at(now[name], place)) * 10) / 10);
      console.log(`${name}: the room's floor against its own, in dB: ${off.join(" ")}`);
      check(off.every((each) => Math.abs(each) <= 3), `${name}: ${off.join(" ")}`);
    }
    measured = made;
    return box;
  });

  await step("undo puts the old floors back", async () => {
    await box.getByRole("button", { name: "Undo" }).click();
    await note.filter({ hasText: "The floors are as they were." }).waitFor();
    check(JSON.stringify(await floors()) === JSON.stringify(measured), "the same as before");
    return box;
  });

  await step("an unsent layer stays unsent", async () => {
    await add("current-bars");
    const count = Object.keys(await floors()).length;
    await listened("Done. 4 layers");
    check(Object.keys(await floors()).length === count, "the new layer isn't on the Pi");
    return layers;
  });

  await step("sending ends the listening", async () => {
    const before = await revision();
    await calibrate.click();
    await page.waitForFunction(() => /\d s left/.test(document.querySelector(".noise-floor button.button").textContent));
    await send();
    await note.filter({ hasText: "it stopped listening" }).waitFor();
    await page.waitForTimeout(11000);
    check((await revision()) === before + 1, "only what was sent");
    return box;
  });

  const open = async (name) => {
    const row = layers.locator("li.layer-row", { has: page.locator("button.layer-title", { hasText: new RegExp(`^${name}$`) }) });
    const title = row.locator("button.layer-title");
    if ((await title.getAttribute("aria-expanded")) !== "true") await title.click();
    const section = row.locator("details.layer-section").filter({ has: page.locator("summary .summary-title", { hasText: /^(Range & weighting|Listening)$/ }) });
    if (!(await section.evaluate((details) => details.open))) await section.locator("> summary").click();
    return row;
  };
  const from = (row) => row.getByLabel("Floor", { exact: true });
  const base_ = (row) => row.getByLabel(/^(Base floor|Noise floor) \(dBFS\)$/).first();
  const names = async () => Object.keys(await floors());

  await step("a floor from the room follows the range, and changing it by hand makes it the layer's own", async () => {
    await page.reload({ waitUntil: "networkidle" });
    const bars = (await names()).find((name) => name.startsWith("bars"));
    const row = await open(bars);
    check((await from(row).inputValue()) === "room", "from the room at first");
    await row.getByText(/The room as measured today/).waitFor();
    check(!(await row.getByRole("button", { name: /Calibrate this layer/ }).isVisible()), "no Calibrate layer");
    check(!(await row.getByRole("button", { name: "Restore default" }).isVisible()), "no points to edit");
    const before = await base_(row).inputValue();
    await row.getByRole("textbox", { name: "Min Hz" }).fill("3000");
    const treble = await base_(row).inputValue();
    check(Number(treble) < Number(before) - 3, `treble has less noise: ${before} to ${treble}`);
    await row.getByRole("textbox", { name: "Min Hz" }).fill("100");
    check((await base_(row).inputValue()) === before, "back to the floor that runs");
    check(/No unsent/i.test(await unsent()) || !/[1-9]/.test(await unsent()), await unsent());
    await base_(row).fill("-50");
    check((await from(row).inputValue()) === "own", "my own after typing");
    await row.getByRole("textbox", { name: "Min Hz" }).fill("3000");
    check((await base_(row).inputValue()) === "-50", "its own floor stays");
    await row.getByRole("button", { name: /Calibrate this layer/ }).waitFor();
    return row.locator('[data-part="floor"]');
  });

  await step("dragging the curve makes it the layer's own too", async () => {
    await page.getByRole("button", { name: /Discard/ }).click();
    const row = await open((await names()).find((name) => name.startsWith("bars")));
    check((await from(row).inputValue()) === "room", "discarded");
    const handle = row.getByLabel("Noise floor curve over the layer's bars").locator("[role=slider]").first();
    await handle.focus();
    await page.keyboard.press("ArrowUp");
    await page.waitForFunction((select) => select.value === "own", await from(row).elementHandle());
    await from(row).selectOption("room");
    await page.waitForFunction((text) => !/[1-9]/.test(document.querySelector("#dirty-count").textContent), null);
    return row.locator('[data-part="floor"]');
  });

  await step("the button leaves a layer with its own floor alone", async () => {
    const cells = (await names()).find((name) => name.startsWith("automata"));
    const row = await open(cells);
    await base_(row).fill("-44");
    await send();
    await listened("Done. 4 layers have a new floor on the panel. 1 keeps its own.");
    check((await floors())[cells].base === -44, `${(await floors())[cells].base}`);
    return box;
  });

  await step("a scene loaded in another room gets that room's floors, but for the layer's own", async () => {
    const scenes = page.getByRole("region", { name: "Scenes" });
    await scenes.getByRole("button", { name: "Save as new…" }).click();
    await scenes.getByRole("textbox", { name: "Name" }).fill("Two rooms");
    await scenes.getByRole("button", { name: "Save", exact: true }).click();
    await scenes.getByRole("status").filter({ hasText: "Saved Two rooms" }).waitFor();
    const here = await floors();
    // The other room is 20 dB louder.
    await page.evaluate(async () => {
      const { api } = await import("/static/js/api.js");
      const { bands } = (await api.roomNoise()).rooms["usb-mic"];
      await api.saveRoomNoise("usb-mic", bands.map(([hz, level]) => [hz, level + 20]));
    });
    await page.reload({ waitUntil: "networkidle" });
    // Something else runs there: the same layers would keep the floors they run with.
    await add("clock");
    for (const name of Object.keys(here)) await layers.getByRole("button", { name: `Remove ${name}`, exact: true }).click();
    await send();
    await scenes.getByRole("button", { name: /^Scene / }).click();
    const choice = scenes.getByRole("radio", { name: /Two rooms/ });
    if (!(await choice.isVisible())) await scenes.locator("summary", { hasText: "Uncategorized" }).click();
    await choice.check();
    await scenes.getByRole("button", { name: "Load" }).click();
    await scenes.getByRole("status").filter({ hasText: "Loaded Two rooms." }).waitFor();
    await send();
    const there = await floors();
    for (const [name, floor] of Object.entries(here)) {
      const louder = at(there[name], 0.5) - at(floor, 0.5);
      check(floor.base === -44 ? louder === 0 : Math.abs(louder - 20) <= 3, `${name}: ${louder} dB`);
    }
    return scenes;
  });
}
