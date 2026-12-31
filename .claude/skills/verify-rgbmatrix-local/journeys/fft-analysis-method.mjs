// fft-analysis-method: the window's step and method are draft choices, sent with the launch.
// The launch request is caught, so nothing starts. See features/fft-layer-editor.md.
//
//   bin/rgbm-browser journey journeys/fft-analysis-method.mjs --name fft-analysis-method

export default async function (ctx) {
  const { page, step, check, api, base } = ctx;
  const a = page.locator("details.analyzer-row:not(.colors-row)");
  const radio = name => a.getByRole("radio", { name });
  await step("starts overlapping", async () => {
    await page.goto(base + "/programs/fft", { waitUntil: "networkidle" });
    await a.locator("> summary").click();
    check(await radio("Overlapping windows").isChecked(), "default");
    const spec = (await api("/api/v1/visualizations")).json.visualizations.find(v => v.id === "fft").parameters.map(p => p.name);
    check(spec.includes("analysis_method"), "spec");
    check((await a.locator(".help-list li:visible").count()) === 0, "a help list is open");
    for (const tip of await a.getByRole("button", { name: /^About Analysis/ }).all()) await tip.click();
    const bullets = await a.locator(".help-list li:visible").allInnerTexts();
    for (const name of ["Overlapping windows", "Separate windows", "Window per frequency", "512", "8192", "256"])
      check(bullets.some(text => text.startsWith(name + ": ")), name + ": " + bullets.join(" | "));
    return a;
  });
  await step("separate at 2048", async () => {
    await a.getByText(/^2048/).first().click();
    check((await a.innerText()).includes("172 analyses per second"), "overlap rate");
    await radio("Separate windows").check();
    const t = await a.innerText();
    check(t.includes("21.5 analyses per second"), t);
    check(t.includes("separate windows") && t.includes("Separate windows (until launch)"), t);
    check((await page.locator("body").innerText()).includes("2 unsent"), "unsent: " + (await page.locator("body").innerText()).slice(-500));
    return a;
  });
  await step("a 512 step halves the overlapping rate", async () => {
    await radio("Overlapping windows").check();
    await a.getByRole("radiogroup", { name: "Analysis step" }).getByText(/^512/).click();
    const t = await a.innerText();
    check(t.includes("86.1 analyses per second") && t.includes("512-sample step"), t);
    await radio("Separate windows").check();
    check((await a.innerText()).includes("21.5 analyses per second"), "separate ignores the step");
    return a;
  });
  await step("a window per frequency swaps the window for its own setting", async () => {
    const group = name => a.getByRole("radiogroup", { name });
    check(await group("Analysis window").isVisible() && !(await group("Detail against speed").isVisible()), "before");
    await radio("Window per frequency").check();
    check(!(await group("Analysis window").isVisible()) && await group("Detail against speed").isVisible(), "after");
    await group("Detail against speed").getByText("More detail · 32 cycles").click();
    const t = await a.innerText();
    check(t.includes("8192 samples up to 172 Hz") && t.includes("512–8192 samples, 32 cycles (until launch)"), t);
    return a;
  });
  await step("a changed mind", async () => {
    await radio("Separate windows").check();
    return a;
  });
  await step("Launch sends it", async () => {
    let sent = null;
    await page.route("**/api/v1/run", async route => {
      sent = route.request().postDataJSON();
      await route.fulfill({ status: 409, json: { error: "caught by the journey" } });
    });
    ctx.allowConsole.push(/status of 409/); // the faked refusal
    await page.getByRole("button", { name: /Launch/ }).last().click();
    for (let i = 0; i < 40 && !sent; i += 1) await page.waitForTimeout(100);
    check(sent?.parameters?.analysis_method === "separate" && sent.parameters.analysis_window === 2048 && sent.parameters.analysis_step === 512, JSON.stringify(sent?.parameters));
    return a;
  });
  await step("restore defaults", async () => {
    await a.getByRole("button", { name: "Restore defaults" }).click();
    check(await radio("Overlapping windows").isChecked(), "restored");
    check(await a.getByRole("button", { name: "Restore defaults" }).isDisabled(), "nothing left");
    return a;
  });
}
