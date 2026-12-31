// The Evolvi Music page's Song recognition switch (ADR-0011), in the analyzer row. It
// acts on the Pi at once and isn't part of the draft. The rules are in
// programs/fft_song.js; fft_editor.js places this and calls noticeLayers().

import {api} from './api.js';
import * as rules from './programs/fft_song.js';
import {foldTip, h} from './ui.js';

const POLL_MS = 5000;
const SETTLE_MS = 1500; // after a change, until the running program answers for it

let controlsCounter = 0;

// `host`:
//   rowOpen()   whether the analyzer row is open
//   changed()   redraws the analyzer row's summary
export function createSongControls(host) {
  const id = `fft-song-${++controlsCounter}`;
  let status = null; // {enabled, state}; null before the first read
  let using = new Set(); // uids of the draft layers that use the song
  let pending = null; // the value being saved, shown until the Pi answers
  let changes = 0; // so a read that a change outran is dropped
  let failure = '';
  let timer = 0;

  const input = h('input', {type: 'checkbox', id, className: 'switch', 'aria-describedby': `${id}-help ${id}-state`});
  const line = h('p', {className: 'field-help', id: `${id}-state`, role: 'status', hidden: true});
  const help = h('p', {className: 'field-help', id: `${id}-help`}, `${rules.HELP} This applies right away.`);
  const element = h('div', {className: 'field field-bool'},
    h('div', {className: 'field-head'},
      h('label', {className: 'field-label', for: id}, 'Song recognition'), foldTip('Song recognition', help), input),
    help,
    line);
  input.addEventListener('change', () => set(input.checked));

  function draw() {
    input.checked = pending ?? Boolean(status?.enabled);
    input.disabled = pending !== null || !status;
    const {text, tone} = failure ? {text: failure, tone: 'warning'} : rules.statusLine(status, using.size > 0);
    if (line.textContent !== text) line.textContent = text; // a status line: say it once
    line.hidden = !text;
    line.className = tone === 'warning' ? 'field-warning' : 'field-help';
    host.changed();
  }

  async function read() {
    const before = changes;
    try {
      const reply = await api.songRecognition();
      if (before !== changes) return;
      status = reply;
      failure = '';
    } catch (error) {
      if (before !== changes) return;
      failure = `Couldn't read song recognition: ${error.message}`;
    }
    draw();
  }

  // Reads on while the row is open, or while the switch is on and layers here use it: a
  // problem then shows in the closed row, and a run that was starting gets the switch.
  function schedule(delay = POLL_MS) {
    clearTimeout(timer);
    timer = 0;
    const watching = host.rowOpen() || status?.state === 'starting' || (status?.enabled && using.size > 0);
    if (document.hidden || (!watching && delay === POLL_MS)) return;
    timer = setTimeout(() => read().then(() => schedule()), delay);
  }

  document.addEventListener('visibilitychange', () => schedule());

  async function set(enabled) {
    changes += 1;
    pending = enabled;
    draw();
    try {
      status = await api.setSongRecognition(enabled);
      failure = '';
    } catch (error) {
      failure = `Song recognition is still ${status?.enabled ? 'on' : 'off'}: ${error.message}`;
    } finally {
      changes += 1;
      pending = null;
      draw();
      schedule(SETTLE_MS);
    }
  }

  // Asks after the change that needs it has been drawn, so the page behind the
  // question already shows it.
  async function ask() {
    if (!status) await read();
    if (!status || status.enabled || pending !== null || !using.size) return;
    if (window.confirm(rules.QUESTION)) set(true);
  }

  draw();

  return {
    element,

    load: () => read().then(() => schedule()),

    setRowOpen(open) {
      if (open) read().then(() => schedule());
      else schedule();
    },

    // The uids of the layers that use the song, at each redraw. `edited`: the user
    // just changed the draft, so a layer that newly uses it asks for the switch.
    noticeLayers(uids, {edited}) {
      const next = new Set(uids);
      const added = [...next].some(uid => !using.has(uid));
      const changed = added || next.size !== using.size;
      using = next;
      if (changed) {
        draw();
        if (!timer) schedule();
      }
      if (added && edited) setTimeout(ask, 0);
    },

    summaryParts: () => rules.summaryParts(status, using.size > 0),
  };
}
