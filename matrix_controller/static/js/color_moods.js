// The Color Driver page's moods (ADR-0019): the saved ones as tiles, and saving what the page
// shows now. color_driver.js loads one into the running FFT. The logic is in programs/fft_moods.js.

import {api} from './api.js';
import {onShownAgain} from './fft_saved_assets.js';
import * as list from './programs/fft_moods.js';
import {h, showBanner} from './ui.js';

const $ = id => document.getElementById(id);

// `host`: now() the colors on the page, run() the FFT's run, fit(colors) them as the running FFT takes them,
// stopsOf and nameOf(theme), load(mood), say(text, tone), and busy().
export function createMoods(host) {
  let moods = []; // {name, colors}
  let revision = null; // of the file on the Pi; null until it is read
  let selected = '';
  let sending = false;
  let drawn = '';
  let fitted = {}; // {of, run, all}: the colors of each as the running FFT takes them

  const chosen = () => moods.find(({name}) => name === selected);

  function took(next) {
    ({moods, revision} = next);
    if (!chosen()) selected = '';
    showBanner($('mood-trouble'), '');
    draw();
  }

  async function read() {
    try {
      took(await api.moods());
    } catch (error) {
      revision = null;
      if (error.status) showBanner($('mood-trouble'), `The saved moods can't be used: ${error.message}.`);
      draw();
    }
  }

  // The list as it is changed here, saved whole. `after` runs once it is.
  async function save(next, after) {
    if (sending || revision === null) return;
    sending = true;
    draw();
    try {
      took(await api.saveMoods(revision, next));
      after();
    } catch (error) {
      if (error.code === 'revision_conflict') {
        host.say('The moods were changed elsewhere meanwhile. This page shows them now; try again.', 'error');
        await read();
      } else host.say(`Could not save the moods. ${error.message}`, 'error');
    } finally {
      sending = false;
      draw();
    }
  }

  function keep(name) {
    save(list.withMood(moods, name, host.now()), () => {
      selected = name;
      $('mood-name').value = '';
      host.say(`Saved the mood ${name}.`);
    });
  }

  function rename() {
    const mood = chosen();
    const name = window.prompt('New name', mood.name)?.trim();
    if (!name || name === mood.name) return;
    const trouble = list.nameTrouble(moods, name, mood.name);
    if (trouble) host.say(trouble, 'error');
    else save(list.withName(moods, mood.name, name), () => { selected = name; });
  }

  function remove() {
    const {name} = chosen();
    if (window.confirm(`Delete the mood ${name}? The panel stays as it is.`)) save(list.without(moods, name), () => {});
  }

  function draw() {
    if ($('moods').hidden) return;
    const off = sending || host.busy();
    $('mood-save').disabled = off || revision === null;
    if (fitted.of !== moods || fitted.run !== host.run()) {
      fitted = {of: moods, run: host.run(), all: moods.map(({colors}) => host.fit(colors))};
      drawn = '';
    }
    const now = host.now();
    const states = fitted.all.map(colors => list.alike(colors, now));
    const key = JSON.stringify([revision, selected, states, off, moods.map(({name}) => name)]);
    if (key === drawn) return;
    drawn = key;
    const held = document.activeElement?.dataset?.mood;
    const button = (text, onClick, more = '') => h('button', {type: 'button', className: `button secondary small${more}`, disabled: off, onClick}, text);
    $('mood-tiles').replaceChildren(...moods.flatMap(({name}, index) => {
      const swatch = h('i', {'aria-hidden': 'true'});
      const colors = fitted.all[index];
      swatch.style.background = list.stripes(colors, host.stopsOf(colors.theme));
      const tile = h('button', {type: 'button', className: 'maker-tile', 'data-mood': name, disabled: off,
        'aria-pressed': String(name === selected)}, swatch, h('span', {}, name));
      if (name !== selected) return [tile];
      return [tile, h('div', {className: 'maker-actions', role: 'group', 'aria-label': name},
        h('p', {className: 'field-help'}, `${list.describe(colors, host.nameOf(colors.theme))}. ${states[index] ? 'It is what the page shows.' : 'The colors were changed since. Tap it again to go back to it.'}`),
        h('div', {className: 'maker-row'},
          states[index] ? null : button('Update to the colors now', () => keep(name)),
          button('Rename', rename), button('Delete', remove, ' danger-text')))];
    }));
    $('mood-none').hidden = moods.length > 0 || revision === null;
    if (held) $('mood-tiles').querySelector(`[data-mood="${CSS.escape(held)}"]`)?.focus({preventScroll: true});
  }

  $('mood-tiles').addEventListener('click', async event => {
    const name = event.target.closest('.maker-tile')?.dataset.mood;
    const mood = moods.find(one => one.name === name);
    if (!mood || sending || host.busy()) return;
    selected = name;
    await host.load(mood);
    draw();
  });
  $('mood-form').addEventListener('submit', event => {
    event.preventDefault();
    const name = $('mood-name').value.trim();
    const trouble = list.nameTrouble(moods, name);
    const same = trouble ? null : list.find(moods, name);
    if (trouble) host.say(trouble, 'error');
    else if (!same && moods.length >= list.MAX_MOODS) host.say(`There can be at most ${list.MAX_MOODS} moods. Delete one first.`, 'error');
    else if (!same || window.confirm(`Replace the mood ${same.name} with the colors now?`)) keep(name);
  });
  onShownAgain(read);

  return {draw, read};
}
