// The Color Driver page's moods (ADR-0019): the saved ones as tiles, and saving what the page
// shows now. color_driver.js loads one into the running FFT. The logic is in programs/fft_moods.js.

import {api} from './api.js';
import {onShownAgain} from './fft_saved_assets.js';
import * as list from './programs/fft_moods.js';
import {h, showBanner} from './ui.js';

const $ = id => document.getElementById(id);

// `host`: now() the colors on the page, run() the FFT's run, fit(colors) them as the running FFT takes them,
// stopsOf and nameOf(theme), load(mood), say(text, tone), and busy(). For the moods that big moments go to:
// entries() the ones there are, lookNames() what they consist of, most(), and change(colors).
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
  async function save(next, after, renamed) {
    if (sending || revision === null) return;
    sending = true;
    draw();
    const known = moods.map(({name}) => name);
    try {
      took(await api.saveMoods(revision, next));
      after();
      const entries = host.entries();
      const following = list.followed(entries, forMusic(), known, renamed);
      if (!list.alike(following, entries)) host.change({music_moods: following});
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
    save(list.withMood(moods, name, list.bare(host.now())), () => {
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
    else save(list.withName(moods, mood.name, name), () => { selected = name; }, [mood.name, name]);
  }

  function remove() {
    const {name} = chosen();
    if (window.confirm(`Delete the mood ${name}? The panel stays as it is.`)) save(list.without(moods, name), () => {});
  }

  function fit() {
    if (fitted.of === moods && fitted.run === host.run()) return;
    fitted = {of: moods, run: host.run(), all: moods.map(({colors}) => list.bare(host.fit(colors)))};
    drawn = marked = '';
  }
  function forMusic() {
    fit();
    return list.forMusic(moods.map(({name}, index) => ({name, colors: fitted.all[index]})), host.lookNames());
  }

  // The moods that big moments go to: a tap puts one in or takes it out.
  let marked = '';
  function drawMarks() {
    const entries = host.entries();
    const available = forMusic();
    const off = host.busy() || !$('music-moments').checked;
    const key = JSON.stringify([revision, entries, off]);
    if (key === marked) return;
    marked = key;
    const held = document.activeElement?.dataset?.goes;
    const has = name => entries.some(entry => entry.name === name);
    const lost = entries.filter(({name}) => !available.some(one => one.name === name)); // from a scene
    const full = entries.length >= host.most();
    $('music-mood-tiles').replaceChildren(...[...available, ...lost].map(entry => {
      const swatch = h('i', {'aria-hidden': 'true'});
      swatch.style.background = list.stripes({...entry, source: 'map'});
      return h('button', {type: 'button', className: 'maker-tile', 'data-goes': entry.name, 'aria-pressed': String(has(entry.name)),
        disabled: off || (full && !has(entry.name)),
        onClick: () => host.change({music_moods: has(entry.name) ? entries.filter(({name}) => name !== entry.name) : [...entries, entry]})},
      swatch, h('span', {}, entry.name));
    }));
    if (held) $('music-mood-tiles').querySelector(`[data-goes="${CSS.escape(held)}"]`)?.focus({preventScroll: true});
    $('music-moods-note').textContent = [
      !available.length && !lost.length ? 'There is no mood from the wheel yet. Save some under Moods; until then the colors turn.'
        : !entries.length ? 'Mark at least one; until then the colors turn.' : '',
      entries.length === 1 ? 'With only one and Stay, they go there and back to the start colors.' : '',
      full ? `At most ${host.most()}.` : '',
      moods.length > available.length ? "Moods from a theme aren't here: they have no place on the wheel." : '',
      lost.length ? `Not saved here, only in this scene: ${lost.map(({name}) => name).join(', ')}.` : '',
    ].filter(Boolean).join(' ');
  }

  function draw() {
    if ($('moods').hidden) return;
    const off = sending || host.busy();
    $('mood-save').disabled = off || revision === null;
    fit();
    drawMarks();
    const now = list.bare(host.now());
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

  return {draw, read, forMusic: () => forMusic().slice(0, host.most())};
}
