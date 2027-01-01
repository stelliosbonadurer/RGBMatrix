// fft-beat: the page finds the beat of a running Evolvi Music, lets the colors move on it, and can
// correct the tempo. It needs a running FFT with a beat, sound: drums at 120 BPM. See
// features/fft-color-driver.md.
//
//   bin/rgbm-fft-standin journeys/fft-beat.mjs --name fft-beat

export default async function (ctx) {
  const { page, step, check, api, base } = ctx;
  const colors = async () => (await api("/api/v1/runtime/colors")).json;
  const shared = async () => (await api("/api/v1/runtime")).json.structure.colors;
  async function until(what, read, holds, seconds = 14) {
    for (let tries = 0; tries < seconds * 10; tries += 1) {
      const value = await read();
      if (holds(value)) return value;
      await page.waitForTimeout(100);
    }
    return check(false, `${what}: ${JSON.stringify(await read())}`);
  }
  const settled = (what, holds) => until(what, shared, holds);
  const bpm = (pattern) => page.locator("#music-bpm").getByText(pattern).waitFor({ timeout: 15000 });

  await step("off at first, and nothing listens for the beat", async () => {
    const { run_id, revision, structure: { output_backend, layers, colors: now } } = (await api("/api/v1/runtime")).json;
    layers[0] = { ...layers[0], settings: { ...layers[0].settings, theme: "display_color_1" } };
    const reply = await api("/api/v1/runtime/actions", { method: "POST", body: { run_id, expected_revision: revision, action: "structure.set",
      args: { output_backend, layers, colors: { ...now, source: "map", points: [{ hue: 177, strength: 0.9, light: 1 }], music_influence: 1, music_loudness: false, music_tone: false } } } });
    check(reply.status === 200, JSON.stringify(reply.json));
    await page.goto(base + "/color-driver", { waitUntil: "domcontentloaded" });
    await page.getByText("Turn on Loudness, Hue, Beat, or Big moments").waitFor();
    check(!(await page.locator("#music-beat").isChecked()) && !(await page.locator("#music-tempo").isVisible()), "it is on");
    check((await colors()).beat === null, "something listens");
    return page.locator("#music");
  });

  await step("turned on, it finds the tempo, and the dot blinks with it", async () => {
    await page.locator("#music-beat").check();
    await settled("the switch", (one) => one.music_beat);
    await bpm("Listening for a beat");
    await bpm(/^1(19|20|21) BPM$/);
    check((await page.locator("#music-reach li").allTextContents()).join() === "Beat: each beat turns them 30° round the wheel and back.", "it doesn't say how far");
    const blinks = await page.evaluate(async () => {
      const [dot, seen, end] = [document.querySelector("#music-beat-dot"), new Set(), performance.now() + 4000];
      while (performance.now() < end) {
        for (const { startTime } of dot.getAnimations()) if (startTime !== null) seen.add(Math.round(startTime / 50));
        await new Promise(requestAnimationFrame);
      }
      return [...seen];
    });
    check(blinks.length >= 7 && blinks.length <= 9, `it blinked at ${blinks} in 4 s`);
    const report = await colors();
    check(report.look.points[0].hue === 177 && report.shift.hue === 0, "the dot on the wheel moved");
    return page.locator("#music");
  });

  await step("half and twice as fast", async () => {
    await page.getByRole("button", { name: "Count half as fast" }).click();
    await bpm(/^(59|60|61) BPM$/);
    check(await page.locator("#music-beat-half").isDisabled(), "a quarter can be asked for");
    await page.getByRole("button", { name: "Count twice as fast" }).click();
    await bpm(/^1(19|20|21) BPM$/);
    await page.getByRole("button", { name: "Count twice as fast" }).click();
    await bpm(/^2(38|39|40|41|42) BPM$/);
    check((await colors()).beat.rate === 2, "the program doesn't know");
    await page.getByRole("button", { name: "Count half as fast" }).click();
    await until("as it is heard", colors, (one) => one.beat.rate === 1);
    return page.locator("#music-tempo");
  });

  await step("what moves, how much, and when", async () => {
    await page.locator('input[name="beat-moves"][value="strength"]').check({ force: true });
    await settled("the strength", (one) => one.music_beat_moves === "strength");
    await page.getByLabel("Amount", { exact: true }).fill("100");
    await settled("the amount", (one) => one.music_beat_amount === 1);
    await page.getByLabel("Timing", { exact: true }).fill("-50");
    await settled("the timing", (one) => one.music_beat_delay_ms === -50);
    check((await page.locator("#music-beat-delay-value").textContent()) === "50 ms earlier", "it doesn't say when");
    check((await page.locator("#music-reach li").allTextContents())[0].includes("up to 60 % softer"), "it doesn't say how much");
    return page.locator("#music");
  });

  await step("big moments wait for the beat, or not", async () => {
    const wait = page.getByLabel("Wait for the beat", { exact: true });
    check(await wait.isChecked() && await wait.isDisabled(), "it can be set without big moments");
    await page.locator("#music-moments").check();
    await settled("big moments", (one) => one.music_moments && one.music_moments_on_beat);
    await wait.uncheck();
    await settled("no waiting", (one) => !one.music_moments_on_beat);
    await page.locator("#music-beat").uncheck();
    await until("nothing listens", colors, (one) => one.beat === null);
    await page.locator("#music-tempo").waitFor({ state: "hidden" });
    await wait.check();
    await until("it listens for big moments", colors, (one) => one.beat !== null);
    return page.locator("#music");
  });

  await step("a small phone shows all of it", async () => {
    await page.setViewportSize({ width: 340, height: 700 });
    await page.locator("#music-tempo").waitFor();
    check((await page.evaluate(() => document.documentElement.scrollWidth)) <= 340, "the page is too wide");
    return page.locator("#music");
  });
}
