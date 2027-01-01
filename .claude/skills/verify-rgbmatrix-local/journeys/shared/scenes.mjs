// Saving the Layers page's scene and reading it back from the Library, for journeys about other things.
// What saving, Update, and Revert do is in fft-scenes.mjs.

export const sceneBox = (page) => page.getByRole("region", { name: "Scene", exact: true });

// The saved scene with its links followed: {output_backend, layers: [{name, layer_type, settings}], colors}.
export async function savedScene(api, name) {
  const library = (await api("/api/v1/library")).json;
  const { output_backend, layers, mood } = library.scenes.find((one) => one.name === name);
  const content = (kind, link) => link.own ?? library[kind].find(({ id }) => id === link.from);
  return { output_backend, layers: layers.map((link) => ({ name: link.name, ...content("layers", link) })), colors: mood && content("moods", mood).colors };
}

export async function saveScene({ page, api }, name) {
  await sceneBox(page).getByRole("button", { name: /^(Save to Library|Save as new)$/ }).click();
  const dialog = page.locator("dialog.ask");
  await dialog.getByRole("textbox", { name: "Name" }).fill(name);
  await dialog.getByRole("button", { name: "Save", exact: true }).click();
  await page.locator(".toast").getByText(`Saved ${name}.`).waitFor();
  return savedScene(api, name);
}

// Back to the saved scene, as loading it does.
export async function revertScene({ page }, name) {
  await sceneBox(page).getByRole("button", { name: "Revert", exact: true }).click();
  await page.locator(".toast").getByText(`Back to ${name}.`).waitFor();
}
