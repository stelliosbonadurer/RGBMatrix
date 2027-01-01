// The Noise floor box of the Evolvi Music page (ADR-0030): one button that listens to the
// room for ten seconds, gives every running layer its floor on the Pi at once, and saves the
// room there, so that new layers start with it. The rules are programs/fft_room.js.

import {api} from './api.js';
import {sourceLabel} from './programs/fft.js';
import {METER_POLL_MS, NOISE_CALIBRATION_MARGIN_DB, NOISE_CALIBRATION_SECONDS} from './programs/fft_layout.js';
import * as rules from './programs/fft_room.js';
import {foldTip, h, withTip} from './ui.js';

const sleep = milliseconds => new Promise(resolve => setTimeout(resolve, milliseconds));

// `run()` is the running FFT's {runId, source}, or null. `apply(readings)` sets the
// layers' floors on the Pi and resolves to {changed, own, missed, unstable, undo}: how many, how many
// keep their own, the names of those it couldn't read, whether the background changed, and what puts
// the old floors back.
export function createNoiseFloor({run, apply, changed}) {
  let rooms = {}; // audio source -> {bands, measured_at}
  let busy = false;
  let task = null; // the calibration that listens now: {remaining, sending}
  let undo = null;
  let result = {text: '', tone: ''};

  const button = h('button', {type: 'button', className: 'button', onClick: listen}, 'Calibrate noise floor');
  const undoButton = h('button', {type: 'button', className: 'button secondary', hidden: true, onClick: takeBack}, 'Undo');
  const note = h('p', {className: 'field-help', role: 'status'});
  const help = h('ul', {className: 'field-help help-list'},
    h('li', {}, 'Stop the music and keep the room quiet. It listens for ten seconds.'),
    h('li', {}, `Every layer with its floor "From the room", hidden ones too, gets the floor that fits its own range, ${NOISE_CALIBRATION_MARGIN_DB} dB above the noise. ` +
      'This goes to the panel at once, without Send update. Your other unsent changes stay unsent.'),
    h('li', {}, 'Frequency Bars get a curve. Notes and Music Automata have one number for everything they hear, so their loudest noise sets it.'),
    h('li', {}, 'The room is saved on the Pi for each audio source. Layers and scenes you load get a floor made from it, ' +
      'and so does a layer whose range or window you change.'),
    h('li', {}, 'A layer with "My own" floor keeps it.'));
  const element = h('section', {className: 'panel noise-floor'},
    withTip(h('h2', {className: 'section-title'}, 'Noise floor'), foldTip('Noise floor', help)), help,
    h('div', {className: 'calibration-buttons'}, button, undoButton), note);

  function say(text, tone = '') {
    result = {text, tone};
  }

  function refresh() {
    const running = run();
    button.disabled = busy || Boolean(task) || !running;
    button.textContent = task ? (task.sending ? 'Setting the floors…' : `${task.remaining} s left`) : 'Calibrate noise floor';
    undoButton.hidden = Boolean(task) || !undo;
    undoButton.disabled = busy || !running;
    const room = running && rooms[running.source];
    note.textContent = task ? (task.sending ? '' : 'Listening. Keep the room quiet.')
      : result.text ? result.text
        : !running ? 'Launch Evolvi Music to calibrate.'
          : room ? `${sourceLabel(running.source)} last calibrated ${rules.measuredAt(room.measured_at)}.`
            : 'Not calibrated yet. Keep the room quiet: it listens for ten seconds.';
    note.classList.toggle('field-error', !task && result.tone === 'error');
    note.classList.toggle('field-warning', !task && result.tone === 'warning');
  }

  async function listen() {
    const running = run();
    if (task || !running) return;
    const mine = {remaining: NOISE_CALIBRATION_SECONDS, sending: false};
    task = mine;
    undo = null;
    say('');
    changed();
    const readings = [];
    try {
      await api.runtimeNoise(running.runId); // starts the meters; what it answers is from before
      const deadline = Date.now() + NOISE_CALIBRATION_SECONDS * 1000;
      while (task === mine && Date.now() < deadline) {
        await sleep(Math.min(METER_POLL_MS, Math.max(0, deadline - Date.now())));
        if (task !== mine) return;
        const reading = await api.runtimeNoise(running.runId);
        if (reading?.room?.length) readings.push(reading);
        mine.remaining = Math.max(0, Math.ceil((deadline - Date.now()) / 1000));
        refresh();
      }
      if (task !== mine) return;
      if (!readings.length) throw new Error('no audio level readings were received.');
      await use(running.source, readings, mine);
      return;
    } catch (error) {
      if (task !== mine) return;
      say(`Nothing was changed: ${error?.message || 'no answer'}`, 'error');
    }
    task = null;
    changed();
  }

  async function use(source, readings, mine) {
    mine.sending = true;
    changed();
    const before = rooms[source];
    const bands = rules.roomFrom(readings);
    try {
      const done = await apply(readings);
      const saved = await save(source, bands);
      say([
        `Done. ${done.changed} ${done.changed === 1 ? 'layer has' : 'layers have'} a new floor on the panel.`,
        done.own ? `${done.own} ${done.own === 1 ? 'keeps its' : 'keep their'} own.` : '',
        done.unstable ? 'The background changed significantly meanwhile. Try again while the room is quiet.' : '',
        done.missed.length ? `No sound was read for ${done.missed.join(', ')}, which kept the old one.` : '',
        saved ? 'Layers and scenes you load get floors for this room.'
          : 'The room couldn\'t be saved on the Pi, so layers and scenes get floors for it only until you leave this page.',
      ].filter(Boolean).join(' '), saved && !done.missed.length && !done.unstable ? '' : 'warning');
      undo = async () => {
        await done.undo();
        await save(source, before?.bands ?? null);
      };
    } catch (error) {
      say(`Nothing was changed: ${error?.message || 'no answer'}`, 'error');
    }
    task = null;
    changed();
  }

  async function takeBack() {
    const back = undo;
    undo = null;
    task = {sending: true};
    changed();
    try {
      await back();
      say('The floors are as they were.');
    } catch (error) {
      say(`The floors stayed: ${error?.message || 'no answer'}`, 'error');
    }
    task = null;
    changed();
  }

  // Whether the Pi has it; this page does in any case.
  async function save(source, bands) {
    try {
      rooms = (await api.saveRoomNoise(source, bands)).rooms;
      return true;
    } catch (_error) {
      rooms = {...rooms, [source]: bands ? {bands, measured_at: Date.now() / 1000} : undefined};
      return false;
    }
  }

  return {
    element,
    refresh,
    // Never throws: without the saved room, layers keep the floor they come with.
    async load() {
      rooms = (await api.roomNoise().catch(() => null))?.rooms || {};
      refresh();
    },
    setBusy(next) {
      busy = next;
      // Sending something else, or a launch, ends the listening.
      if (busy && task && !task.sending) {
        task = null;
        say('Nothing was changed: it stopped listening because something else was sent.');
      }
    },
    listening: () => Boolean(task),
    // Other layers run now, or others' floors: what there was to put back is gone.
    forget() {
      if (undo) say('');
      undo = null;
    },
    room: source => rooms[source] || null,
  };
}
