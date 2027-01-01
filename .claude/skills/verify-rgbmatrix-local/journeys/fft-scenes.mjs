// fft-scenes: scenes follow their saved layers and mood (docs/plans/library-refactor/SCOPE.md, done 2 to 6),
// on two phones and on the Layers and Colors pages. It needs a running FFT, so it has its own runner.
// See features/fft-scenes.md.
//
//   bin/rgbm-fft-standin journeys/fft-scenes.mjs --name fft-scenes

export default async function (ctx) {
  const { page, step, check, api, base, freshPage } = ctx;
  const LAYERS = base + "/programs/fft";
  const library = async () => (await api("/api/v1/library")).json;
  const panel = async () => (await api("/api/v1/library/panel")).json;
  const running = async () => (await api("/api/v1/runtime")).json;
  const named = (items, name) => items.find((one) => one.name === name);
  const box = (on = page) => on.getByRole("region", { name: "Scene", exact: true });
  const row = (name, on = page) => on.locator(".layer-row").filter({ has: on.locator(".layer-title", { hasText: new RegExp(`^${name}$`) }) });
  const state = (name, on = page) => row(name, on).locator(".layer-summary .saved-state");
  const dialog = page.locator("dialog.ask");
  const toast = (text) => page.locator(".toast").getByText(text).waitFor();
  const press = (place, name) => place.getByRole("button", { name, exact: true }).click();
  const brightness = (name) => row(name).getByRole("textbox", { name: "Layer brightness (%)" });
  async function open(name) {
    if (!(await row(name).locator(".layer-body").isVisible())) await row(name).locator(".layer-title").click();
    const section = row(name).locator("details.layer-section").filter({ has: page.locator("summary", { hasText: "Appearance" }) });
    if (!(await section.evaluate((one) => one.open))) await section.locator("summary").first().click();
  }
  async function bright(name, value) {
    await open(name);
    await brightness(name).fill(String(value));
    await brightness(name).press("Tab");
  }
  async function send() {
    const { revision } = await running();
    await page.locator("#submit, .action-bar button.primary").first().click();
    for (let tries = 0; (await running()).revision === revision; tries += 1) {
      check(tries < 50, "it wasn't sent");
      await page.waitForTimeout(100);
    }
    await page.locator("#message").getByText("Sent.").waitFor();
  }
  async function save(place, button, name) {
    await press(place, button);
    await dialog.getByRole("textbox", { name: "Name" }).fill(name);
    await press(dialog, "Save");
    await toast(`Saved ${name}.`);
  }
  const shows = async (name, badge, on = page) => {
    await box(on).locator(".scene-name").getByText(name, { exact: true }).waitFor();
    await box(on).locator(".section-head .badge").getByText(badge, { exact: true }).waitFor();
  };
  const is = (name, text, on = page) => state(name, on).getByText(text, { exact: true }).waitFor();

  async function set(change) {
    const { run_id, revision, structure: { output_backend, layers, colors } } = await running();
    const reply = await api("/api/v1/runtime/actions", { method: "POST", body: { run_id, expected_revision: revision, action: "structure.set",
      args: { output_backend, layers, colors, ...change({ layers, colors }) } } });
    check(reply.status === 200, JSON.stringify(reply.json));
  }
  ctx.allowConsole.push(/status of 50[13]/); // what the stand-in hasn't got
  page.setDefaultTimeout(6000);

  await step("the built-in scene has its name, and any other is a new one with nothing from the Library", async () => {
    const { layers: own, colors: was } = (await running()).structure;
    const { layers, colors } = (await api("/static/fft_catalog.json")).json.structure;
    await set(() => ({ layers, colors }));
    await page.goto(LAYERS);
    await shows("Default", "Built-in");
    await set(() => ({ layers: own, colors: was }));
    await page.reload();
    await shows("New scene", "Not saved");
    await is("bars", "Only in this scene");
    check((await box().getByRole("button").allTextContents()).filter(Boolean).join() === "Save to Library", "other buttons");
    return page.locator(".fft-editor");
  });

  await step("a layer is saved under a name, without the floor that the room gives it", async () => {
    await open("bars");
    await press(row("bars"), "Save to Library");
    await dialog.getByRole("textbox", { name: "Name" }).fill(" ");
    await press(dialog, "Save");
    await dialog.getByText("Give it a name.").waitFor();
    await dialog.getByRole("textbox", { name: "Name" }).fill("Bass");
    await press(dialog, "Save");
    await toast("Saved Bass. This scene follows it now.");
    await is("bars", "Linked · Bass");
    const { layers: [{ settings }] } = await library();
    check(!("noise_floor_dbfs" in settings) && !("floor_points" in settings) && settings.noise_floor_from === "room", JSON.stringify(settings));
    check((await panel()).layers.bars, JSON.stringify(await panel()));
    return page.locator(".fft-editor");
  });

  await step("the mood is saved on the Colors page, and the Layers page knows it", async () => {
    await set(({ colors }) => ({ colors: { ...colors, source: "map", scheme: "triad", points: [{ hue: 40, strength: 0.9, light: 0.9 }] } }));
    await page.goto(base + "/color-driver");
    await page.locator("#mood-state").getByText("Only in this scene").waitFor();
    await save(page.locator("#mood-buttons"), "Save to Library", "Warm");
    await page.locator("#mood-now").getByText("Warm").waitFor();
    await page.locator("#mood-state").getByText("Linked").waitFor();
    await page.goto(LAYERS);
    await box().locator(".scene-about").getByText("1 layer · Mood: Warm").waitFor();
    await is("bars", "Linked · Bass");
    return box();
  });

  await step("a scene is saved with links, and another one from it", async () => {
    await save(box(), "Save to Library", "Desk");
    await shows("Desk", "Saved");
    await save(box(), "Save as new", "Party");
    await shows("Party", "Saved");
    const { scenes, layers: [bass], moods: [warm] } = await library();
    check(scenes.length === 2 && scenes.every((one) => one.layers[0].from === bass.id && one.layers[0].own === null && one.mood.from === warm.id && one.mood.own === null), JSON.stringify(scenes));
    check((await panel()).scene === named(scenes, "Party").id, "the panel's scene is another");
    return box();
  });

  await step("an edit is only on the page, then on the panel, and never in the Library by itself", async () => {
    await bright("bars", 40);
    await is("bars", "Edited · Bass");
    await shows("Party", "Edited");
    await bright("bars", 100);
    await is("bars", "Linked · Bass"); // set back by hand
    await shows("Party", "Saved");
    await bright("bars", 40);
    await send();
    await is("bars", "Edited · Bass");
    await shows("Party", "Edited");
    check((await library()).layers[0].settings.brightness === 1, "the saved one changed");
    return page.locator(".fft-editor");
  });

  let phone;
  await step("another phone shows the same, and follows what this one saves", async () => {
    phone = await freshPage();
    phone.setDefaultTimeout(6000);
    await phone.goto(LAYERS);
    await shows("Party", "Edited", phone);
    await is("bars", "Edited · Bass", phone);
    await open("bars");
    await press(row("bars"), "Update Bass");
    await dialog.getByText("These scenes follow it and change too:").waitFor();
    check((await dialog.locator("li").allTextContents()).join() === "Desk", "other scenes");
    await press(dialog, "Cancel");
    check((await library()).layers[0].settings.brightness === 1, "it was updated without a yes");
    await press(row("bars"), "Update Bass");
    await dialog.waitFor();
    return dialog;
  });

  await step("Update changes the saved layer and every scene that follows it, and Undo takes it back", async () => {
    await press(dialog, "Update");
    await toast("Updated Bass.");
    await is("bars", "Linked · Bass");
    await is("bars", "Linked · Bass", phone);
    await shows("Party", "Saved", phone);
    const saved = await library();
    check(saved.layers[0].settings.brightness === 0.4 && saved.scenes.every((one) => one.layers[0].own === null), JSON.stringify(saved.scenes));
    await page.locator(".toast").getByRole("button", { name: "Undo" }).click();
    await toast("Undone.");
    await is("bars", "Edited · Bass");
    await is("bars", "Edited · Bass", phone);
    check((await library()).layers[0].settings.brightness === 1, "it wasn't undone");
    return page.locator(".fft-editor");
  });

  await step("a scene with a version of its own stays as it is, and the question says so", async () => {
    await press(box(), "Update Party"); // its edited layer becomes its own
    await toast("Updated Party.");
    await shows("Party", "Saved");
    await is("bars", "Edited · Bass");
    check(named((await library()).scenes, "Party").layers[0].own.settings.brightness === 0.4, "its own version isn't saved");
    await save(box(), "Save as new", "Third");
    await bright("bars", 70);
    await press(row("bars"), "Update Bass");
    await dialog.getByText("Not changed, with a version of their own: Party.").waitFor();
    check((await dialog.locator("li").allTextContents()).join() === "Desk", "other scenes");
    await press(dialog, "Update");
    await toast("Updated Bass.");
    const { layers, scenes } = await library();
    check(layers[0].settings.brightness === 0.7 && named(scenes, "Party").layers[0].own.settings.brightness === 0.4, JSON.stringify(scenes));
    return page.locator(".fft-editor");
  });

  await step("Revert goes back to the saved one, for a layer and for a scene", async () => {
    await bright("bars", 20);
    await press(row("bars"), "Revert");
    await toast("Back to Bass.");
    await open("bars");
    check((await brightness("bars").inputValue()) === "70", "the layer isn't the saved one");
    await page.locator(".toast").getByRole("button", { name: "Undo" }).click();
    await toast("Undone.");
    check((await brightness("bars").inputValue()) === "20", "the Undo isn't what it was");
    await row("bars").getByRole("checkbox", { name: "Show bars" }).uncheck();
    await shows("Third", "Edited");
    await press(box(), "Revert");
    await toast("Back to Third.");
    await shows("Third", "Saved");
    await open("bars");
    check((await brightness("bars").inputValue()) === "40" && (await row("bars").getByRole("checkbox", { name: "Show bars" }).isChecked()), "the scene isn't the saved one");
    await is("bars", "Edited · Bass"); // the scene's own version
    check(await page.locator(".action-bar button.primary").isDisabled(), "it's what runs, so nothing waits for the button");
    return page.locator(".fft-editor");
  });

  await step("the same saved layer twice: an Update changes both", async () => {
    await page.getByRole("combobox", { name: "Layer type, or a saved layer" }).selectOption({ label: "Bass" });
    await press(page, "+ Add layer");
    await is("Bass", "Linked · Bass");
    await open("bars"); // the new one closed it
    await press(row("bars"), "Revert");
    await is("bars", "Linked · Bass");
    await bright("bars", 30);
    await is("Bass", "Linked · Bass");
    await press(row("bars"), "Update Bass");
    await press(dialog, "Update");
    await toast("Updated Bass.");
    await is("Bass", "Linked · Bass");
    await open("Bass");
    check((await brightness("Bass").inputValue()) === "30", "the other one is as it was");
    await send();
    await phone.reload();
    await is("Bass", "Linked · Bass", phone);
    await is("bars", "Linked · Bass", phone);
    return page.locator(".fft-editor");
  });

  await step("the music moves the colors and the room the floor, and neither is an edit", async () => {
    await set(({ layers }) => ({ layers: layers.map((one) => ({ ...one, settings: { ...one.settings, noise_floor_dbfs: -77, floor_points: [{ position: 0, offset_db: 3 }] } })) }));
    const { run_id } = await running();
    await page.goto(LAYERS);
    await is("bars", "Linked · Bass");
    await page.goto(base + "/color-driver");
    await page.locator("#mood-state").getByText("Linked").waitFor();
    await api("/api/v1/runtime/colors", { method: "POST", body: { run_id, command: { do: "nudge", point: "both", kind: "warmer", seconds: 0, way: "cut" } } });
    await page.locator("#mood-state").getByText("Edited").waitFor(); // someone did that
    await box(phone).locator(".scene-about").getByText("Mood: Warm").waitFor();
    return page.locator("main > .panel").first();
  });

  await step("a mood edited on the Colors page is edited on the Layers page too, and a small phone shows it", async () => {
    await page.setViewportSize({ width: 320, height: 640 });
    await page.goto(LAYERS);
    await box().locator(".scene-about").getByText("Mood: Warm · Edited").waitFor();
    await shows("Third", "Edited");
    check(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), "it is wider than the phone");
    return page.locator(".fft-editor");
  });

  await step("what is saved while nothing runs goes along with the launch", async () => {
    await page.setViewportSize({ width: 390, height: 844 });
    await press(page, "Terminate");
    await page.getByText("Not running.").waitFor();
    await save(box(), "Save as new", "Later");
    await shows("Later", "Saved");
    await open("bars");
    await bright("bars", 55);
    await save(row("bars"), "Save as new", "Dim"); // a change of the library, which must not lose the scene
    await shows("Later", "Edited");
    await is("bars", "Linked · Dim");
    const before = (await running()).run_id;
    await page.getByRole("button", { name: /^Launch/ }).last().click();
    for (let tries = 0; !(await running()).run_id || (await running()).run_id === before; tries += 1) {
      check(tries < 100, "it didn't start");
      await page.waitForTimeout(100);
    }
    await phone.reload();
    await shows("Later", "Edited", phone);
    await is("bars", "Linked · Dim", phone);
    const { scene, layers } = await panel();
    const saved = await library();
    check(scene === named(saved.scenes, "Later").id && layers.bars === named(saved.layers, "Dim").id, JSON.stringify([scene, layers]));
    return page.locator(".fft-editor");
  });
}
