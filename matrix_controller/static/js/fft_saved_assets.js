// Saved-asset announcements between Evolvi Music tabs (fft-authoring-workflow D-036,
// D-037). After a preset or the custom-themes file changes on the Pi, the page that
// changed it posts {kind} on one same-origin BroadcastChannel. Each listener
// decides what to refresh: the Library re-reads either kind, while the main FFT
// page re-reads presets and leaves themes to its existing file poll. No record
// data travels. Without BroadcastChannel nothing is sent, and the pages still
// re-read when they are shown again.

export const CHANNEL_NAME = 'rgbmatrix.music-fft.saved-assets';
export const KINDS = ['presets', 'themes'];

// The kind a message announces, or null for anything else.
export const savedKind = data => (data && typeof data === 'object' && KINDS.includes(data.kind) ? data.kind : null);

// One channel per page, opened on first use. A channel never hears its own
// messages, so the page that announces doesn't re-read for itself.
let channel;
function opened() {
  if (channel === undefined) {
    try {
      channel = typeof BroadcastChannel === 'function' ? new BroadcastChannel(CHANNEL_NAME) : null;
    } catch (_error) {
      channel = null;
    }
  }
  return channel;
}

export function announceSaved(kind) {
  if (!KINDS.includes(kind)) return;
  try {
    opened()?.postMessage({kind});
  } catch (_error) {
    // Another tab simply refreshes later, when it is shown again.
  }
}

// `listener(kind)` for each announcement from another tab.
export function onSaved(listener) {
  opened()?.addEventListener('message', event => {
    const kind = savedKind(event.data);
    if (kind) listener(kind);
  });
}

// `listener()` when the page comes back: restored from the back/forward cache, or
// its tab shown again (D-036).
export function onShownAgain(listener) {
  window.addEventListener('pageshow', event => {
    if (event.persisted) listener();
  });
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible') listener();
  });
}
