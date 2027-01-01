// fft-noise-floor: one button measures the room, sets every running layer's floor at once, and
// saves the room, so that a new layer starts with a floor for it. Undo puts the old ones back.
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
    await page.getByRole("button", { name: "Send update" }).click();
    await page.getByText("Sent. The panel shows your layers.").first().waitFor();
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
    await add("current-bars");
    await add("music-automata");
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
}
