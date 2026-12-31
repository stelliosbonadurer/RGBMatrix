// fft-scenes: save the FFT page as a scene, read it back from the store, and load it
// in a second, fresh browser. See features/fft-scenes.md.
//
//   bin/rgbm-browser journey journeys/fft-scenes.mjs --name fft-scenes
//
// Needs a fresh run: it expects no saved scenes yet. The scene lives in the run's
// throwaway store and disappears with `bin/rgbm-local stop`.

export default async function ({ page, step, check, api, freshPage, base, run }) {
  const sceneName = `Verify scene ${run.run_id}`;
  const scenes = (p) => p.getByRole("region", { name: "Scenes" });
  const layers = (p) => p.getByRole("region", { name: "Layers" });
  let savedId = null;

  await step("baseline: empty store, default scene", async () => {
    const listed = await api("/api/v1/presets");
    check(listed.status === 200, `GET /api/v1/presets -> ${listed.status}`);
    check(!listed.json.presets.some((p) => p.name === sceneName), "scene already exists; use a fresh run");
    await page.goto(base + "/programs/fft", { waitUntil: "networkidle" });
    await scenes(page).getByRole("button", { name: "Scene Default Built-in" }).waitFor();
    return scenes(page);
  });

  await step("edit draft: layer brightness 100 -> 40", async () => {
    await layers(page).getByRole("button", { name: "Open current-bars" }).click();
    await layers(page).locator("summary").filter({ hasText: "Appearance" }).click();
    const brightness = layers(page).getByRole("textbox", { name: "Layer brightness (%)" });
    await brightness.fill("40");
    await brightness.press("Tab");
    check((await brightness.inputValue()) === "40", "brightness field did not keep 40");
    return layers(page);
  });

  await step("save as new scene", async () => {
    await scenes(page).getByRole("button", { name: "Save as new…" }).click();
    await scenes(page).getByRole("textbox", { name: "Name" }).fill(sceneName);
    await scenes(page).getByRole("textbox", { name: "Description" }).fill("Made by verify-rgbmatrix-local");
    await scenes(page).getByRole("button", { name: "Save", exact: true }).click();
    await scenes(page).getByRole("status").filter({ hasText: `Saved ${sceneName} on the Pi.` }).waitFor();
    return scenes(page);
  });

  await step("read back from the store (API)", async () => {
    const listed = await api("/api/v1/presets");
    const entry = listed.json.presets.find((p) => p.name === sceneName);
    check(entry, `${sceneName} missing from GET /api/v1/presets`);
    savedId = entry.preset_id;
    const full = await api(`/api/v1/presets/${encodeURIComponent(savedId)}`);
    check(full.status === 200, `GET preset -> ${full.status}`);
    // The page shows percent; the store keeps a 0-1 fraction.
    const layer = full.json.structure?.layers?.find((l) => l.layer_id === "current-bars");
    check(layer, "stored scene has no current-bars layer");
    check(layer.settings.brightness === 0.4, `stored brightness ${layer.settings.brightness}, expected 0.4`);
  });

  await step("second view: fresh browser loads the scene", async () => {
    const other = await freshPage();
    await other.goto(base + "/programs/fft", { waitUntil: "networkidle" });
    await scenes(other).getByRole("button", { name: /^Scene / }).click();
    const choice = scenes(other).getByRole("radio", { name: new RegExp(sceneName) });
    if (!(await choice.isVisible())) {
      // Saved scenes sit in a collapsed <details> per category (open state is
      // remembered per browser, so a fresh one starts collapsed).
      await scenes(other).locator("summary", { hasText: "Uncategorized" }).click();
    }
    await choice.check();
    await scenes(other).getByRole("button", { name: "Load" }).click();
    await scenes(other).getByRole("status").filter({ hasText: `Loaded ${sceneName}.` }).waitFor();
    await layers(other).getByRole("button", { name: "Open current-bars" }).click();
    await layers(other).locator("summary").filter({ hasText: "Appearance" }).click();
    const value = await layers(other).getByRole("textbox", { name: "Layer brightness (%)" }).inputValue();
    check(value === "40", `loaded scene shows layer brightness ${value}, expected 40`);
    return layers(other);
  });

  await step("library lists the scene", async () => {
    // The bar at the top stays while the page scrolls. Leaving the edited FFT page asks
    // first; the runner accepts it and logs it in journey.log.
    const nav = page.getByRole("navigation", { name: "Evolvi Music" });
    const current = () => nav.locator("[aria-current=page]").textContent();
    check((await current()) === "Layers", `Evolvi Music is ${await current()}`);
    await page.evaluate(() => scrollTo(0, document.body.scrollHeight));
    check((await nav.boundingBox()).y === 0, `the bar is at ${(await nav.boundingBox()).y}`);
    check((await page.locator('a[href="/fft-library"]').count()) === 1, "another link to the library");
    await nav.getByRole("link", { name: "Colors" }).click();
    await page.waitForURL("**/color-driver");
    check((await current()) === "Colors", `the Color Driver is ${await current()}`);
    await nav.getByRole("link", { name: "Library" }).click();
    await page.waitForURL("**/fft-library");
    await page.waitForLoadState("networkidle");
    check((await current()) === "Library", `the library is ${await current()}`);
    const region = page.getByRole("region", { name: "Scenes" });
    const group = region.getByRole("group", { name: "Saved scenes" });
    // Category level only: each scene card inside is also a <details>.
    const summary = group.locator(":scope > details > summary", { hasText: "Uncategorized" });
    const label = (await summary.innerText()).replace(/\s+/g, " ").trim();
    check(label === "Uncategorized · 1", `library category reads '${label}', expected 'Uncategorized · 1'`);
    await summary.click(); // collapsed by default
    await region.getByText(sceneName).first().waitFor();
    return region;
  });
}
