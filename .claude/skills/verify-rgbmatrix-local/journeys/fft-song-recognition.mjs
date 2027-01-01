// fft-song-recognition: the switch starts off, a feature that needs it asks, and it
// stays as set after a reload. See features/fft-layer-editor.md.
//
//   bin/rgbm-browser journey journeys/fft-song-recognition.mjs --name fft-song-recognition

import { revertScene, saveScene } from "./shared/scenes.mjs";

export default async function (ctx) {
  const { page, step, check, api, base, run } = ctx;
  ctx.answerDialogs = "dismiss";
  const sceneName = `Song scene ${run.run_id}`;
  const layers = page.getByRole("region", { name: "Layers" });
  const analyzer = page.locator("details.analyzer-row:not(.colors-row)");
  const toggle = analyzer.getByRole("checkbox", { name: "Song recognition" });
  const saved = async () => (await api("/api/v1/song-recognition")).json;
  const questions = () => ctx.dialogs.filter((d) => d.message.startsWith("This needs song recognition")).length;
  const until = async (test, what) => {
    for (let i = 0; i < 40; i += 1) {
      if (await test()) return;
      await page.waitForTimeout(100);
    }
    check(false, what);
  };
  const openAnalyzer = async () => {
    if (!(await toggle.isVisible())) await analyzer.locator("> summary").click();
  };
  const addArt = async () => {
    await layers.locator("select").filter({ hasText: "album-art" }).first().selectOption("album-art");
    await layers.getByRole("button", { name: "+ Add layer" }).click();
  };

  await step("it starts off", async () => {
    await page.goto(base + "/programs/fft", { waitUntil: "networkidle" });
    await openAnalyzer();
    check(!(await toggle.isChecked()), "the switch should start off");
    check(!(await saved()).enabled, "the Pi should have it off");
    return analyzer;
  });

  await step("album art asks, and No leaves it off with a warning", async () => {
    await addArt();
    await until(() => questions() === 1, "no question for album art");
    await analyzer.locator(".field-warning").filter({ hasText: "Layers here use it" }).waitFor();
    check((await analyzer.locator("> summary").innerText()).includes("song recognition off"), "summary says nothing");
    check(!(await saved()).enabled, "No must not turn it on");
    return analyzer;
  });

  await step("other edits don't ask again; an album theme does, and Yes turns it on", async () => {
    await layers.getByRole("checkbox", { name: "Show art 2" }).uncheck();
    await layers.getByRole("button", { name: "current-bars", exact: true }).click();
    await layers.locator("summary").filter({ hasText: "Appearance" }).last().click();
    await page.waitForTimeout(300);
    check(questions() === 1, "an unrelated edit asked");
    await layers.getByRole("button", { name: /^Theme ocean/ }).click();
    const album = layers.locator('input[value="album"]').first();
    if (!(await album.isVisible())) await layers.getByText("Album Cover", { exact: true }).first().click();
    ctx.answerDialogs = "accept";
    await album.check();
    await until(() => questions() === 2, "no question for an album theme");
    await until(async () => (await saved()).enabled, "Yes should turn it on");
    await until(() => toggle.isChecked(), "the switch should show on");
    await layers.locator('input[value="album_vivid"]').first().check();
    await page.waitForTimeout(300);
    check(questions() === 2, "it is on: nothing to ask");
    return analyzer;
  });

  await step("the switch turns it off and a reload keeps that", async () => {
    await toggle.uncheck();
    await until(async () => !(await saved()).enabled, "the Pi should have it off");
    await page.reload({ waitUntil: "networkidle" });
    await openAnalyzer();
    check(!(await toggle.isChecked()), "a reload should keep it off");
    check(questions() === 2, "loading the page must not ask");
    return analyzer;
  });

  await step("a scene that uses it asks when loaded", async () => {
    await layers.getByRole("button", { name: "Open current-bars" }).click();
    const theme = layers.locator('[data-name="theme"]').first();
    await page.waitForTimeout(300); // it may open as it was
    if (!(await theme.isVisible())) await layers.locator("summary").filter({ hasText: "Appearance" }).last().click();
    await theme.locator(".theme-picker-button").click();
    const choose = async (name) => {
      const choice = theme.locator(`input[value="${name}"]`);
      await until(async () => { // in its group, which may be closed
        if (await choice.isVisible()) return true;
        for (const group of await theme.locator("details:not([open]) > summary").all()) if (await group.isVisible()) await group.click();
        return false;
      }, `no theme ${name}`);
      await choice.check();
    };
    await choose("album_vivid");
    await until(() => questions() === 3, "no question for the theme");
    await until(() => toggle.isChecked(), "the switch should show on");
    await saveScene(ctx, sceneName);
    await choose("ocean");
    await toggle.uncheck();
    await until(async () => !(await saved()).enabled, "the Pi should have it off");
    await revertScene(ctx, sceneName);
    await until(() => questions() === 4, "no question for the scene");
    await until(async () => (await saved()).enabled, "Yes should turn it on");
    await until(() => toggle.isChecked(), "the switch should show on");
    return analyzer;
  });
}
