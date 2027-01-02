// Custom themes between this browser's tabs (fft-authoring-workflow D-036, D-037). The page that
// saved them says so on one same-origin BroadcastChannel, and the others read them again. Without
// BroadcastChannel nothing is sent, and the pages still re-read when they are shown again.

// One channel per page, opened on first use. A channel never hears its own
// messages, so the page that announces doesn't re-read for itself.
let channel;
function opened() {
  if (channel === undefined) {
    try {
      channel = typeof BroadcastChannel === 'function' ? new BroadcastChannel('rgbmatrix.music-fft.themes') : null;
    } catch (_error) {
      channel = null;
    }
  }
  return channel;
}

export function announceThemes() {
  try {
    opened()?.postMessage('saved');
  } catch (_error) {
    // Another tab simply refreshes later, when it is shown again.
  }
}

// `listener()` after another tab saved them.
export function onThemesSaved(listener) {
  opened()?.addEventListener('message', () => listener());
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
