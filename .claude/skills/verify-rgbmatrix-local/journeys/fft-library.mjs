// fft-library: the Library page. Its tabs, folders, and search; what each button does on the panel and in the
// Library, with its Undo; and that deleting leaves every scene as it was. See features/fft-library.md.
//
//   bin/rgbm-fft-standin journeys/fft-library.mjs --name fft-library

export default async function (ctx) {
  const { page, step, check, api, base, freshPage } = ctx;
  ctx.allowConsole.push(/status of 50[13]/); // what the stand-in hasn't got
  page.setDefaultTimeout(8000);
  const library = async () => (await api("/api/v1/library")).json;
  const running = async () => (await api("/api/v1/runtime")).json;
  const panel = async () => (await api("/api/v1/library/panel")).json;
  const find = async (kind, name) => (await library())[kind].find((one) => one.name === name);
  const tab = (name, on = page) => on.locator("#tabs").getByRole("button", { name: new RegExp(`^${name}`) }).click();
  const card = (name, on = page) => on.locator(".library-card").filter({ has: on.locator(".library-card-name", { hasText: new RegExp(`^${name}$`) }) });
  const press = (place, name) => place.getByRole("button", { name, exact: true }).click();
  const dialog = page.locator("dialog.ask");
  const toast = (text) => page.locator(".toast").getByText(text).waitFor();
  const undo = async () => {
    await page.locator(".toast").getByRole("button", { name: "Undo" }).click();
    await toast("Undone.");
  };
  async function open(name) {
    if (!(await card(name).locator(".library-card-body").isVisible())) await card(name).locator(".library-card-head").click();
    return card(name);
  }
  const more = async (name, button) => press(await open(name), button);
  async function toNewFolder(name, folder) {
    await more(name, "Folder");
    await dialog.getByRole("textbox", { name: "New folder" }).fill(folder);
    await press(dialog, "Move");
  }
  async function add(kind, item) {
    const reply = await api(`/api/v1/library/${kind}`, { method: "POST", body: { folder: "", ...item, expected_revision: (await library()).revision } });
    check(reply.status === 201, JSON.stringify(reply.json));
    return reply.json.item.id;
  }
  const inOrder = (_key, value) => (value && typeof value === "object" && !Array.isArray(value) ? Object.fromEntries(Object.entries(value).sort()) : value);
  const same = (one, other) => JSON.stringify(one, inOrder) === JSON.stringify(other, inOrder);
  // What every scene shows, with its links followed: the same before and after a delete.
  async function looks() {
    const all = await library();
    const content = (kind, { from, own }) => {
      const { id: _id, name: _name, folder: _folder, ...saved } = own ?? all[kind].find(({ id }) => id === from);
      return saved;
    };
    return JSON.stringify(all.scenes.map(({ name, layers, mood }) => [name, layers.map((one) => [one.name, one.visible, content("layers", one)]), content("moods", mood).colors]));
  }

  const { structure } = (await api("/static/fft_catalog.json")).json;
  const room = ["noise_floor_dbfs", "floor_points"]; // the room's, which isn't saved
  const settings = (type, change = {}) => ({ layer_type: type, settings: { ...Object.fromEntries(
    structure.capabilities.layer_types.find((one) => one.layer_type === type).settings.fields.filter(({ name }) => !room.includes(name)).map((field) => [field.name, field.default])), ...change } });
  const { music_moods: _moods, ...shared } = structure.colors;
  const colors = (hue) => ({ ...shared, source: "map", points: [{ hue, strength: 0.9, light: 1 }], scheme: "triad" });
  const link = (name, from, own = null, visible = true) => ({ name, visible, from, own });

  await step("with nothing saved there is the built-in scene, and each tab says where to begin", async () => {
    await page.goto(base + "/library");
    await card("Default").waitFor();
    for (const [name, text] of [["Scenes", /^None saved yet. Build one/], ["Layers", /Save to Library/], ["Moods", /Colors page/]]) {
      await tab(name);
      await page.locator("#items").getByText(text).waitFor();
    }
    await tab("Scenes");
    await open("Default");
    check((await card("Default").locator(".library-more").count()) === 0, "the built-in scene can be changed");
    return page.locator("main");
  });

  let bass;
  let desert;
  await step("what another page saves shows by itself, in folders, with what it holds", async () => {
    bass = await add("layers", { name: "Bass", folder: "Bars", ...settings("current-bars", { theme: "display_color_1" }) });
    const rain = await add("layers", { name: "Rain", folder: "Cells", ...settings("music-automata") });
    await add("layers", { name: "Time", ...settings("clock") });
    const night = await add("moods", { name: "Night", colors: colors(210), moods: [] });
    desert = await add("moods", { name: "Desert", folder: "Warm", colors: colors(20), moods: [night] });
    await add("scenes", { name: "Workspace", folder: "Home", description: "Calm, for the desk", output_backend: "direct",
      layers: [link("Main", bass), link("Rain", rain)], mood: { from: desert, own: null } });
    await add("scenes", { name: "Party", folder: "Loud", output_backend: "direct",
      layers: [link("Main", bass, settings("current-bars", { theme: "aurora" })), link("Hidden", null, settings("clock"), false)], mood: { from: night, own: null } });
    await card("Party").waitFor();
    check((await page.locator("#tabs").innerText()).replace(/\s+/g, " ").startsWith("Scenes 2 Layers 3 Moods 2 Themes"), await page.locator("#tabs").innerText());
    check(JSON.stringify(await page.locator(".library-folder .summary-title").allInnerTexts()) === '["Home","Loud","Built-in"]', "the folders");
    await open("Party");
    const text = (await card("Party").locator(".library-card-body").innerText()).replace(/\s+/g, " ");
    check(/Hidden Clock · hidden Only in this scene Main Frequency Bars Edited · Bass Mood Linked · Night/.test(text), text);
    await open("Workspace");
    await card("Workspace").getByText("Calm, for the desk").waitFor();
    check(!(await card("Party").locator(".library-card-body").isVisible()), "two cards are open");
    return page.locator("main");
  });

  await step("the search looks in names, folders, and descriptions, and a closed folder stays closed", async () => {
    await page.locator("#find").fill("desk");
    check((await page.locator(".library-card").count()) === 1 && (await card("Workspace").isVisible()), "the description isn't searched");
    await page.locator("#find").fill("loud");
    await card("Party").waitFor();
    await page.locator("#find").fill("nothing like it");
    await page.getByText("Nothing found.").waitFor();
    await page.locator("#find").fill("");
    await page.locator(".library-folder > summary").filter({ hasText: "Loud" }).click();
    await page.reload();
    await card("Workspace").waitFor();
    check(!(await card("Party").isVisible()), "the folder is open again");
    await page.locator("#find").fill("party");
    check(await card("Party").isVisible(), "a search doesn't open the folder");
    await page.locator("#find").fill("");
    await page.locator(".library-folder > summary").filter({ hasText: "Loud" }).click();
  });

  await step("Load shows the scene on the panel at once, asks first when the other isn't saved, and has an Undo", async () => {
    const before = (await running()).structure;
    await press(await open("Workspace"), "Load");
    await dialog.getByText("The scene on the panel isn't saved. You can bring it back with Undo.").waitFor();
    await press(dialog, "Cancel");
    check((await running()).structure.layers[0].layer_id === before.layers[0].layer_id, "Cancel loaded it");
    await press(await open("Workspace"), "Load");
    await press(dialog, "Load Workspace");
    await toast("Workspace is on the panel.");
    const { structure: now, run_id: run } = await running();
    check(JSON.stringify(now.layers.map(({ layer_id }) => layer_id)) === '["Main","Rain"]' && now.colors.points[0].hue === 20 && now.colors.music_moods[0].name === "Night", JSON.stringify(now.colors));
    const links = await panel();
    check(String(links.run_id) === String(run) && links.mood === desert && links.layers.Main === bass, JSON.stringify(links));
    await card("Workspace").getByText("On now").waitFor();
    await undo();
    const back = (await running()).structure;
    check(same(back.layers, before.layers) && same(back.colors, before.colors), `Undo brought something else back: ${JSON.stringify([before, back])}`);
    await card("Workspace").getByText("On now").waitFor({ state: "detached" });
    await press(await open("Workspace"), "Load");
    await press(dialog, "Load Workspace");
    await card("Workspace").getByText("On now").waitFor();
    return page.locator("main");
  });

  await step("the Layers and Colors pages have it, all linked", async () => {
    await page.goto(base + "/programs/fft");
    await page.locator(".scene-name").getByText("Workspace", { exact: true }).waitFor();
    await page.locator(".scene-box .badge").getByText("Saved", { exact: true }).waitFor();
    check((await page.locator(".layer-summary .saved-state").allInnerTexts()).every((text) => text.startsWith("Linked")), "a layer isn't linked");
    await page.getByRole("link", { name: "Load another" }).click();
    await card("Workspace").waitFor();
  });

  await step("Add to this scene puts a layer on top, and Use now changes the mood; each has an Undo", async () => {
    await tab("Layers");
    await press(await open("Bass"), "Add to this scene");
    await toast("Added Bass on top.");
    let { layers } = (await running()).structure;
    check(JSON.stringify(layers.map(({ layer_id }) => layer_id)) === '["Main","Rain","Bass"]' && (await panel()).layers.Bass === bass, JSON.stringify(await panel()));
    await press(await open("Bass"), "Add to this scene");
    await toast("Added Bass 2 on top.");
    ({ layers } = (await running()).structure);
    check(layers.at(-1).layer_id === "Bass 2", layers.at(-1).layer_id);
    await undo();
    check((await running()).structure.layers.length === 3, "Undo left it there");
    await tab("Moods");
    await card("Desert").getByText("On now").waitFor();
    await press(await open("Night"), "Use now");
    await toast("The mood is Night.");
    check((await running()).structure.colors.points[0].hue === 210, "the mood didn't change");
    await card("Night").getByText("On now").waitFor();
    await undo();
    check((await running()).structure.colors.points[0].hue === 20 && (await panel()).mood === desert, "Undo left the mood");
    // The layer that was added makes the scene an edited one.
    await tab("Scenes");
    await press(await open("Party"), "Load");
    await dialog.getByText("Leave Workspace?").waitFor();
    await press(dialog, "Load Party");
    await card("Party").getByText("On now").waitFor();
    // Loaded as it's saved, there is nothing to lose.
    await press(await open("Workspace"), "Load");
    await toast("Workspace is on the panel.");
  });

  await step("rename, folder, description, and duplicate, each with an Undo", async () => {
    await more("Party", "Rename");
    await dialog.getByRole("textbox", { name: "Name" }).fill("workspace");
    await press(dialog, "Rename");
    await dialog.getByText("There is already a scene Workspace.").waitFor();
    await dialog.getByRole("textbox", { name: "Name" }).fill("Big party");
    await press(dialog, "Rename");
    await card("Big party").waitFor();
    await undo();
    await card("Party").waitFor();
    await more("Party", "Folder"); // one tap is enough
    check((await dialog.locator(".ask-options button").allInnerTexts()).join() === "No folder,Home,Loud", await dialog.innerText());
    await press(dialog, "Move");
    await dialog.getByText("Type a name for the new folder").waitFor();
    await press(dialog, "Home");
    await toast("Moved Party to Home.");
    check((await find("scenes", "Party")).folder === "Home", "it isn't in the folder");
    await more("Party", "Folder");
    await press(dialog, "No folder");
    await toast("Party is in no folder now.");
    await more("Party", "Description");
    await dialog.getByRole("textbox", { name: "Description" }).fill("For Saturdays");
    await press(dialog, "Save");
    await card("Party").getByText("For Saturdays").waitFor();
    await more("Party", "Duplicate");
    await toast("Made Party copy.");
    const [one, copy] = [await find("scenes", "Party"), await find("scenes", "Party copy")];
    check(JSON.stringify([one.layers, one.mood, one.description]) === JSON.stringify([copy.layers, copy.mood, copy.description]), "the copy is different");
    check(await card("Party copy").locator(".library-card-body").isVisible(), "the copy isn't open");
    await undo();
    await card("Party copy").waitFor({ state: "detached" });
    return page.locator("main");
  });

  await step("deleting a layer or a mood names its scenes, and leaves each of them looking the same", async () => {
    const before = await looks();
    await tab("Layers");
    await open("Bass");
    await card("Bass").getByText("Followed by Workspace. Party has its own version.").waitFor();
    await more("Bass", "Delete");
    await dialog.getByText("These scenes keep a version of their own and look the same:").waitFor();
    check((await dialog.locator("li").allInnerTexts()).join() === "Workspace", await dialog.innerText());
    await press(dialog, "Delete");
    await card("Bass").waitFor({ state: "detached" });
    check((await looks()) === before, "a scene changed");
    check((await find("scenes", "Workspace")).layers[0].own && (await find("scenes", "Party")).layers[0].from === null, "the links");
    await undo();
    check((await looks()) === before && (await find("scenes", "Workspace")).layers[0].from === bass, "Undo didn't link it again");
    await tab("Moods");
    await more("Night", "Delete");
    await dialog.getByText("These moods don't go to it at big moments any more:").waitFor();
    await press(dialog, "Delete");
    await toast("Deleted Night.");
    check((await looks()) === before && (await find("moods", "Desert")).moods.length === 0, "a scene or a mood");
    return page.locator("main");
  });

  await step("the scene on the panel stays; another goes, and its layers and mood are kept", async () => {
    await tab("Scenes");
    await open("Workspace");
    check(await card("Workspace").getByRole("button", { name: "Delete" }).isDisabled(), "it can be deleted");
    await more("Party", "Delete");
    await dialog.getByText("Its saved layers and mood stay in the Library.").waitFor();
    await press(dialog, "Delete");
    await card("Party").waitFor({ state: "detached" });
    check((await library()).layers.length === 3, "a layer went with it");
    await undo();
    await card("Party").waitFor();
  });

  await step("themes say what uses them, and lead to the Theme creator", async () => {
    await tab("Themes");
    await page.locator("#find").fill("aurora");
    await open("aurora");
    await card("aurora").getByText("Used by Party (scene).").waitFor();
    await card("aurora").getByText("Built-in themes can't be changed.").waitFor();
    await card("aurora").getByRole("link", { name: "Make one from it" }).click();
    await page.waitForURL(/color-driver#aurora/);
    await page.locator("#theme-name").waitFor();
    check(/aurora/i.test(await page.locator("#theme-name").inputValue()), await page.locator("#theme-name").inputValue());
    await page.goBack();
    await page.locator("#find").waitFor();
  });

  await step("your themes: folder, rename, duplicate, and delete on the card, each with an Undo", async () => {
    const FILE = "/api/v1/programs/fft/files/themes";
    const saved = async () => (await api(FILE)).json.document.themes;
    const theme = (id, name, category) => ({ name: id, display_name: name, description: "", category, axis: "height", overflow: [],
      stops: [{ position: 0, color: [0, 0, 90] }, { position: 1, color: [255, 120, 0] }] });
    await api(FILE, { method: "PUT", body: { expected_revision: (await api(FILE)).json.revision,
      document: { themes: [theme("my_one", "Lagoon", "custom"), theme("my_two", "Ember", "Vice mine"), theme("my_three", "Dusk", "custom")] } } });
    // A run has the themes of its launch until it ends, also a deleted one.
    const launched = (await running()).structure;
    await api("/api/v1/run", { method: "POST", body: { visualization_id: "fft", parameters: {}, structure: { output_backend: launched.output_backend, layers: launched.layers, colors: launched.colors } } });
    for (let tries = 0; tries < 50 && !JSON.stringify((await running()).structure ?? "").includes("my_two"); tries += 1) await page.waitForTimeout(100);
    await page.reload();
    await tab("Themes");
    await card("Lagoon").waitFor();
    const folders = async () => page.locator(".library-folder .summary-title").allInnerTexts();
    check((await folders()).join() === "Custom,Vice mine,Default,Default Vice", (await folders()).join());
    await more("Lagoon", "Folder");
    check((await dialog.locator(".ask-options button").allInnerTexts()).join() === "Custom,Vice mine", await dialog.innerText());
    await press(dialog, "Vice mine");
    await toast("Moved Lagoon to Vice mine.");
    check((await saved())[0].category === "Vice mine", "it isn't in the folder");
    await undo();
    check((await saved())[0].category === "custom", "Undo left it there");
    await toNewFolder("Lagoon", "Sea");
    await toast("Moved Lagoon to Sea.");
    check((await folders()).join() === "Custom,Sea,Vice mine,Default,Default Vice", (await folders()).join());
    await more("Lagoon", "Rename");
    await dialog.getByRole("textbox", { name: "Name" }).fill("Deep lagoon");
    await press(dialog, "Rename");
    await card("Deep lagoon").waitFor();
    await more("Deep lagoon", "Duplicate");
    await toast("Made Deep lagoon copy.");
    check((await saved()).length === 4 && await card("Deep lagoon copy").locator(".library-card-body").isVisible(), "no copy");
    await undo();
    const before = JSON.stringify(await saved());
    await more("Ember", "Delete");
    await dialog.getByText("Nothing saved uses it.").waitFor();
    await press(dialog, "Delete");
    await toast("Deleted Ember.");
    await card("Ember").waitFor({ state: "detached" });
    check(!(await folders()).includes("Vice mine") && (await saved()).length === 2, (await folders()).join());
    await page.waitForTimeout(2500); // the page asks the run again meanwhile
    check((await card("Ember").count()) === 0, "it came back");
    check(JSON.stringify((await running()).structure).includes("my_two"), "the run doesn't have it any more, so this proves nothing");
    await undo();
    await card("Ember").waitFor();
    check(JSON.stringify(await saved()) === before, "Undo put it elsewhere");
    await more("Ember", "Delete");
    await press(dialog, "Delete");
    await toast("Deleted Ember.");
    const layers = await freshPage();
    for (const path of ["/programs/fft", "/color-driver"]) {
      await layers.goto(base + path, { waitUntil: "networkidle" });
      await layers.locator(".theme-picker-panel .theme-choice-name").filter({ hasText: /^Deep lagoon$/ }).first().waitFor({ state: "attached" });
      const offered = await layers.locator(".theme-picker-panel .theme-choice-name").allTextContents();
      check(!offered.some((name) => /Ember|my_two/.test(name)), `${path} still offers it`);
    }
    await layers.close();
    return page.locator("main");
  });

  await step("with nothing running a scene starts it, and layers and moods wait", async () => {
    await api("/api/v1/stop", { method: "POST", body: {} });
    await page.reload();
    await tab("Layers");
    await open("Rain");
    await card("Rain").getByText("Evolvi Music isn't running. Load a scene first.").waitFor();
    check(await card("Rain").getByRole("button", { name: "Add to this scene" }).isDisabled(), "a layer can be added to nothing");
    await tab("Scenes");
    await press(await open("Party"), "Start with it");
    await toast("Party is on the panel.");
    const { run_id: run, structure: now } = await running();
    check(now.layers[0].settings.theme === "aurora" && now.layers[1].visible === false, JSON.stringify(now.layers[1]));
    check(String((await panel()).run_id) === String(run), "the panel doesn't know what it is from");
    check((await page.locator(".toast").getByRole("button", { name: "Undo" }).count()) === 0, "there is nothing to go back to");
    await card("Party").getByText("On now").waitFor();
  });

  await step("a second phone sees it, and it fits in 320 px", async () => {
    const other = await freshPage();
    await other.setViewportSize({ width: 320, height: 640 });
    await other.goto(base + "/library");
    await card("Party", other).getByText("On now").waitFor();
    await card("Party", other).locator(".library-card-head").click();
    const wide = await other.evaluate(() => document.documentElement.scrollWidth);
    check(wide <= 320, `${wide} px wide`);
    await more("Workspace", "Rename");
    await dialog.getByRole("textbox", { name: "Name" }).fill("Desk");
    await press(dialog, "Rename");
    await card("Desk", other).waitFor();
    return other.locator("main");
  });
}
