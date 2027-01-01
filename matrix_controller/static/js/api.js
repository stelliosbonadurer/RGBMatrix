// Requests to the controller. Every call reports failure as ApiError with the
// server's message, so pages can show it next to the action that failed.

export class ApiError extends Error {
  constructor(message, {status = 0, code = '', body = {}} = {}) {
    super(message);
    this.status = status;
    this.code = code;
    this.body = body;
  }
}

async function request(method, path, body) {
  const init = {method, credentials: 'same-origin', cache: 'no-store', headers: {}};
  if (body !== undefined) {
    init.headers['Content-Type'] = 'application/json';
    init.body = JSON.stringify(body);
  }
  let response;
  try {
    response = await fetch(path, init);
  } catch (_error) {
    throw new ApiError("Can't reach the controller. Check that this phone is on the same network.");
  }
  let data;
  try {
    data = await response.json();
  } catch (_error) {
    throw new ApiError(`The controller sent an unreadable reply (${response.status}).`, {status: response.status});
  }
  if (!response.ok) {
    let message = data.error || `Request failed (${response.status}).`;
    if (response.status === 401) {
      // D-036: the pages have no pairing UI; only a controller with pairing
      // switched back on answers 401.
      message = "This controller requires pairing, which these pages don't support yet.";
    }
    throw new ApiError(message, {status: response.status, code: data.code || '', body: data});
  }
  return data;
}

const filePath = (visualizationId, name) =>
  `/api/v1/programs/${encodeURIComponent(visualizationId)}/files/${encodeURIComponent(name)}`;
const presetPath = presetId => `/api/v1/presets/${encodeURIComponent(presetId)}`;

export const api = {
  visualizations: () => request('GET', '/api/v1/visualizations'),
  status: () => request('GET', '/api/v1/status'),
  networkWatcher: () => request('GET', '/api/v1/network-watcher'),
  networkWatcherAction: (action, args) =>
    request('POST', '/api/v1/network-watcher/actions', {action, args}),
  stopNetworkWatcher: runId =>
    request('POST', '/api/v1/network-watcher/panel/stop', {run_id: runId}),
  frameRatePeriods: (limit = 50) =>
    request('GET', `/api/v1/telemetry/frame-rate-periods?limit=${encodeURIComponent(limit)}`),
  matrixSettings: () => request('GET', '/api/v1/matrix-settings'),
  saveMatrixSettings: (expectedRevision, values) =>
    request('PUT', '/api/v1/matrix-settings', {expected_revision: expectedRevision, values}),
  programFile: (visualizationId, name) => request('GET', filePath(visualizationId, name)),
  saveProgramFile: (visualizationId, name, expectedRevision, document) =>
    request('PUT', filePath(visualizationId, name), {expected_revision: expectedRevision, document}),
  // Only clears a saved file the program can't use (D-047).
  removeProgramFile: (visualizationId, name) => request('DELETE', filePath(visualizationId, name)),
  // `structure` (Evolvi Music only) is the layer structure to launch with (D-016).
  run: (visualizationId, parameters, structure) =>
    request('POST', '/api/v1/run', structure === undefined
      ? {visualization_id: visualizationId, parameters}
      : {visualization_id: visualizationId, parameters, structure}),
  // Evolvi Music (M5): the layer catalog while stopped (D-049), the running
  // snapshot, and structure.set.
  fftCatalog: () => request('GET', '/static/fft_catalog.json'),
  // Cellular automata's library patterns as RLE (cellular-automata D-025).
  caPatterns: () => request('GET', '/static/ca_patterns.json'),
  runtime: () => request('GET', '/api/v1/runtime'),
  // One running layer's levels before the floor, in dBFS (fft-frequency-projection
  // D-016). Each call starts a new window; the floor graph polls it at about 4 Hz.
  runtimeLevels: (runId, layerId) =>
    request('GET', `/api/v1/runtime/levels?run_id=${encodeURIComponent(runId)}&layer_id=${encodeURIComponent(layerId)}`),
  // What the room and every running layer hear now, each since the last call (ADR-0030).
  runtimeNoise: runId => request('GET', `/api/v1/runtime/noise?run_id=${encodeURIComponent(runId)}`),
  // The room's noise saved on the Pi, for each audio source; `bands` null forgets one.
  roomNoise: () => request('GET', '/api/v1/room-noise'),
  saveRoomNoise: (source, bands) => request('PUT', '/api/v1/room-noise', {source, bands}),
  runtimeAction: (runId, expectedRevision, action, args) =>
    request('POST', '/api/v1/runtime/actions', {run_id: runId, expected_revision: expectedRevision, action, args}),
  // The color map's points (ADR-0016): read them, or move them with one command.
  runtimeColors: () => request('GET', '/api/v1/runtime/colors'),
  steerColors: (runId, command) => request('POST', '/api/v1/runtime/colors', {run_id: runId, command}),
  // The library: every saved scene, layer, and mood, and which of them the panel shows. `kind` is
  // scenes, layers, or moods. Each change carries the library's revision; 409 means that it changed.
  library: () => request('GET', '/api/v1/library'),
  createItem: (kind, expectedRevision, item) =>
    request('POST', `/api/v1/library/${kind}`, {...item, expected_revision: expectedRevision}),
  changeItem: (kind, id, expectedRevision, changes) =>
    request('PATCH', `/api/v1/library/${kind}/${id}`, {...changes, expected_revision: expectedRevision}),
  deleteItem: (kind, id, expectedRevision) =>
    request('DELETE', `/api/v1/library/${kind}/${id}`, {expected_revision: expectedRevision}),
  // Puts back what the last delete took, while nothing was saved since.
  restoreLibrary: expectedRevision => request('POST', '/api/v1/library/restore', {expected_revision: expectedRevision}),
  panelLinks: () => request('GET', '/api/v1/library/panel'),
  savePanelLinks: links => request('PUT', '/api/v1/library/panel', links),
  // Evolvi Music presets saved on the Pi (D-063, D-071). Each change carries the
  // revision the page last saw; a newer one answers 409.
  presets: () => request('GET', '/api/v1/presets'),
  preset: presetId => request('GET', presetPath(presetId)),
  createPreset: body => request('POST', '/api/v1/presets', body),
  replacePreset: (presetId, expectedRevision, body) =>
    request('PUT', presetPath(presetId), {...body, expected_revision: expectedRevision}),
  deletePreset: (presetId, expectedRevision) =>
    request('DELETE', presetPath(presetId), {expected_revision: expectedRevision}),
  // Changes only a preset's category (fft-authoring-workflow D-029).
  patchPreset: (presetId, expectedRevision, category) =>
    request('PATCH', presetPath(presetId), {expected_revision: expectedRevision, category}),
  // The Library's one read (D-031): every preset with its structure and the
  // custom-themes snapshot, each section possibly {error, code}. Paired only.
  fftLibrary: () => request('GET', '/api/v1/fft-library'),
  // Bluetooth phones and the audio sources (M3 D-026–D-030, M5 slice 4 D-065).
  // Actions act on the Pi at once and return the new status.
  bluetooth: () => request('GET', '/api/v1/bluetooth'),
  bluetoothAction: body => request('POST', '/api/v1/bluetooth/actions', body),
  audioSources: () => request('GET', '/api/v1/audio/sources'),
  // The moods (ADR-0019): the Mood Colors saved without layers, always the whole list.
  moods: () => request('GET', '/api/v1/moods'),
  saveMoods: (expectedRevision, moods) => request('PUT', '/api/v1/moods', {expected_revision: expectedRevision, moods}),
  // The Song recognition switch (ADR-0011): saved on the Pi, off by default.
  songRecognition: () => request('GET', '/api/v1/song-recognition'),
  setSongRecognition: enabled => request('PUT', '/api/v1/song-recognition', {enabled}),
  stop: () => request('POST', '/api/v1/stop', {}),
};
