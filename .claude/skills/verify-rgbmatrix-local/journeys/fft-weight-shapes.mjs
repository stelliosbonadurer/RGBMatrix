// fft-weight-shapes: the three buttons and the arrows over the weighting graph, and what each puts in the points.
// See features/fft-layer-editor.md.
//
//   bin/rgbm-browser journey journeys/fft-weight-shapes.mjs --name fft-weight-shapes

export default async function (ctx) {
  const { page, step, check, base } = ctx;
  const layers = page.getByRole("region", { name: "Layers" });
  const part = layers.locator('.layer-part[data-part="weighting"]');
  const button = (name) => part.getByRole("button", { name, exact: true });
  const weights = () => part.locator('input[aria-label$=" Weight"]').evaluateAll((all) => all.map((one) => Number(one.value)));
  const lit = () => part.locator('.weight-shapes [aria-pressed="true"]').allTextContents();

  await step("a new layer has the default shape", async () => {
    await page.goto(base + "/programs/fft", { waitUntil: "networkidle" });
    await layers.getByRole("button", { name: "current-bars", exact: true }).click();
    const range = layers.locator("summary").filter({ hasText: "Range & weighting" });
    if (!(await part.isVisible())) await range.click();
    await part.waitFor();
    check(String(await lit()) === "Default", `lit: ${await lit()}`);
    check((await part.getByRole("button", { name: "Restore default" }).count()) === 0, "Restore default is there too");
    await part.getByRole("button", { name: "About Weighting", exact: true }).click();
    await part.getByText("by as much as music usually has less of it").waitFor();
    return part;
  });

  await step("Flat puts every bar at 1", async () => {
    await button("Flat").click();
    check((await weights()).every((weight) => weight === 1), `weights: ${await weights()}`);
    check(String(await lit()) === "Flat", `lit: ${await lit()}`);
    return part;
  });

  await step("Balanced goes by the aggregation, and is no longer lit when that changes", async () => {
    await button("Balanced").click();
    const mean = await weights();
    check(String(await lit()) === "Balanced" && mean[2] === 1 && mean[4] > 4, `weights: ${mean}`);
    await layers.getByLabel("Bar aggregation", { exact: true }).selectOption("band_energy");
    check((await lit()).length === 0, `lit: ${await lit()}`);
    await button("Balanced").click();
    const energy = await weights();
    check(String(await lit()) === "Balanced" && energy[4] < mean[4] / 2, `weights: ${energy}`);
    return part;
  });

  await step("the arrows move the curve, and the way back is exact", async () => {
    const before = await weights();
    const up = button("Move the curve up and left"), down = button("Move the curve down and right");
    for (let press = 0; press < 8; press += 1) await up.click();
    const moved = await weights();
    check(moved[0] > before[0] * 2 && (await lit()).length === 0, `weights: ${moved}`);
    for (let press = 0; press < 8; press += 1) await down.click();
    check(String(await weights()) === String(before) && String(await lit()) === "Balanced", `back: ${await weights()}`);
    await button("Flat").click();
    for (let press = 0; press < 14; press += 1) if (await up.isEnabled()) await up.click();
    check((await weights()).every((weight) => weight === 100) && (await up.isDisabled()), `top: ${await weights()}`);
    return part;
  });

  await step("a small phone shows all three, and Default is one tap back", async () => {
    await page.setViewportSize({ width: 340, height: 700 });
    for (const one of await part.locator(".weight-shapes .button").all()) {
      check(await one.evaluate((node) => node.scrollWidth <= node.clientWidth), `${await one.textContent()} is cut off`);
    }
    await button("Default").click();
    check(String(await lit()) === "Default", `lit: ${await lit()}`);
    return part;
  });
}
