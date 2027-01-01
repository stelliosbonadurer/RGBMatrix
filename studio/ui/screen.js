// The Screen: the panel's picture at any size, and the phone's own pages beside it.

import {SoundInput, microphone} from './audio.js';
import {PictureView, openPictureWindow, toggleFullscreen} from './picture_view.js';

const $ = id => document.getElementById(id);
const MIN = 16, MAX = 512;
const saved = JSON.parse(localStorage.getItem('studio-screen') || '{}');

export function startScreen(backend, say) {
  const settings = {grid: '64', square: 96, fill: 20, shape: 'round', phone: true, ...saved};
  const save = () => localStorage.setItem('studio-screen', JSON.stringify(settings));
  const stage = $('stage');
  const here = new PictureView($('picture'));
  let view = here; // or the picture's own window
  let picture = null;
  let dirty = false;
  let active = false;

  // -- drawing -----------------------------------------------------------------
  here.redraw = () => { dirty = true; };
  let drawing = 0;
  function draw(turn) {
    if (!shown() || turn !== drawing) return;
    // The window that shows the picture sets the pace: this one may be covered.
    view.window.requestAnimationFrame(() => draw(turn));
    if (!dirty) return;
    dirty = false;
    view.draw(picture, settings.shape);
  }
  const shown = () => active || view !== here;
  const startDrawing = () => { dirty = true; draw(++drawing); };

  backend.screen.onPicture((width, height, rgba) => {
    picture = new ImageData(rgba, width, height);
    dirty = true;
  });

  let tried = false;
  let silent = false; // the program that runs doesn't listen to anything
  backend.screen.onStats(stats => {
    silent = stats.running && stats.program !== 'fft';
    showPrompt();
    const parts = [];
    if (stats.running) {
      parts.push(`${stats.columns} × ${stats.rows} mixels`, `${stats.fps.toFixed(0)} pictures a second`);
      if (stats.render_ms) parts.push(`${stats.render_ms.toFixed(1)} ms to draw each`);
    } else {
      parts.push(stats.error ? `Stopped: ${stats.error}` : 'Nothing is running. Start a program in the controls.');
      picture = null;
      dirty = true;
    }
    $('screen-stats').textContent = parts.join(' · ');
    const slow = stats.running && stats.program === 'fft' && stats.fps < 40 && stats.render_ms > 16;
    $('grid-note').textContent = slow ? 'This many mixels is too much for this computer. Choose fewer, or larger ones.' : gridNote();
  });

  // -- mixels --------------------------------------------------------------------
  // The size of a whole screen, in real pixels: what "fill" divides into mixels.
  const screenPixels = () => {
    const {screen, devicePixelRatio: ratio} = view.window;
    return [Math.round(screen.width * ratio), Math.round(screen.height * ratio)];
  };

  function size() {
    if (settings.grid === 'fill') return screenPixels().map(each => Math.floor(each / settings.fill));
    const side = settings.grid === 'square' ? settings.square : Number(settings.grid);
    return [side, side];
  }

  function gridNote() {
    if (settings.grid !== 'fill') return '';
    const [across, down] = screenPixels();
    const [columns, rows] = size();
    return `Each mixel is ${settings.fill} × ${settings.fill} of this screen's ${across} × ${down} pixels, so ${columns} × ${rows} mixels in full screen.`;
  }

  let fitted = '';
  async function applySize() {
    save();
    fitted = String(screenPixels());
    $('square-field').hidden = settings.grid !== 'square';
    $('fill-field').hidden = settings.grid !== 'fill';
    $('grid-note').textContent = gridNote();
    const [columns, rows] = size();
    if (Math.min(columns, rows) < MIN || Math.max(columns, rows) > MAX) {
      say(`${columns} × ${rows} mixels won't work: each side must be ${MIN} to ${MAX}.`, true);
      return;
    }
    try {
      await backend.screen.resize(columns, rows);
      say('');
    } catch (error) {
      say(error.message, true);
    }
  }

  // "Fill" follows the picture to a display of another size.
  setInterval(() => {
    if (fitted && settings.grid === 'fill' && shown() && fitted !== String(screenPixels())) applySize();
  }, 1000);

  for (const id of ['grid', 'shape']) {
    $(id).value = settings[id];
    $(id).onchange = () => {
      settings[id] = $(id).value;
      dirty = true;
      if (id === 'grid') applySize();
      else save();
    };
  }
  for (const id of ['square', 'fill']) {
    $(id).value = settings[id];
    $(id).onchange = () => {
      const {min, max} = $(id);
      settings[id] = Math.min(max, Math.max(min, Math.round(Number($(id).value)) || settings[id]));
      $(id).value = settings[id];
      applySize();
    };
  }

  // -- sound -----------------------------------------------------------------------
  let sound = null;
  let source = 'off';
  // Choosing a sound is in the way of a picture that doesn't need one.
  function showPrompt() { $('stage-start').hidden = silent || source !== 'off'; }

  async function listInputs() {
    const inputs = (await navigator.mediaDevices.enumerateDevices()).filter(each => each.kind === 'audioinput');
    $('input').replaceChildren(...inputs.map((each, i) => new Option(each.label || `Input ${i + 1}`, each.deviceId)));
  }

  async function use(name, file = null) {
    try {
      sound ||= new SoundInput(samples => backend.screen.sound(samples));
      if (name === 'demo') await sound.demo();
      else if (name === 'mic') {
        await sound.stream(() => microphone($('input').value));
        if (!$('input').value) await listInputs();
      } else if (name === 'computer') {
        await sound.stream(() => navigator.mediaDevices.getDisplayMedia({video: true, audio: {
          echoCancellation: false, noiseSuppression: false, autoGainControl: false, suppressLocalAudioPlayback: false,
        }}));
      } else if (name === 'file') await sound.file(file);
      else await sound.off();
      source = name;
      say('');
    } catch (error) {
      say(error.name === 'NotAllowedError' ? 'The browser was not allowed to use that sound.' : error.message, true);
    }
    $('source').value = source;
    $('input-field').hidden = source !== 'mic';
    showPrompt();
  }

  const choose = name => { if (name === 'file') $('file').click(); else use(name); };
  $('source').onchange = () => choose($('source').value);
  $('input').onchange = () => use('mic');
  $('file').oncancel = () => { $('source').value = source; };
  $('file').onchange = () => { const [file] = $('file').files; $('file').value = ''; if (file) use('file', file); };
  for (const button of document.querySelectorAll('[data-source]')) button.onclick = () => use(button.dataset.source);
  $('source-computer').hidden = $('source-computer').disabled = !navigator.mediaDevices?.getDisplayMedia;

  // -- full screen and the phone's pages ----------------------------------------------
  $('fullscreen').onclick = () => toggleFullscreen(stage);
  stage.ondblclick = () => { if (view === here) toggleFullscreen(stage); };

  // The picture in a window of its own, for another display.
  function showIn(next) {
    view = next;
    view.redraw = here.redraw;
    const detached = view !== here;
    $('picture').hidden = detached;
    $('stage-away').hidden = !detached;
    $('fullscreen').hidden = detached;
    $('detach').textContent = detached ? 'Bring picture back' : 'Detach picture';
    backend.screen.setActive(shown());
    if (!shown() && source !== 'off') use('off');
    if (settings.grid === 'fill' && fitted !== String(screenPixels())) applySize();
    startDrawing();
  }
  $('detach').onclick = () => {
    if (view !== here) { view.window.close(); return; }
    const next = openPictureWindow(() => showIn(here));
    if (next) showIn(next);
    else say('The browser blocked the window. Allow pop-ups for this page.', true);
  };
  window.addEventListener('pagehide', () => { if (view !== here) view.window.close(); });

  const showPhone = () => {
    $('phone').hidden = !settings.phone;
    document.querySelector('.screen-layout').classList.toggle('alone', !settings.phone);
    $('phone-toggle').textContent = settings.phone ? 'Hide controls' : 'Show controls';
    $('phone-toggle').setAttribute('aria-expanded', String(settings.phone));
  };
  $('phone-toggle').onclick = () => { settings.phone = !settings.phone; save(); showPhone(); };
  showPhone();

  backend.screen.ready.then(async () => {
    await applySize();
    const status = await (await fetch('/api/v1/status')).json();
    if (status.state === 'idle' && !tried) {
      tried = true;
      await fetch('/api/v1/run', {
        method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({visualization_id: 'fft', parameters: {}}),
      });
    }
    $('phone').src = backend.phoneUrl;
  }).catch(error => {
    // Below the picture, where the next message at the top doesn't replace it.
    $('screen-stats').textContent = `The screen could not start. ${error.message.trim().split('\n').at(-1)}`;
  });

  return {
    setActive(value) {
      if (value === active) return;
      active = value;
      if (view !== here) return; // its own window goes on, with its sound
      backend.screen.setActive(value);
      if (value) startDrawing();
      else if (source !== 'off') use('off');
    },
  };
}
