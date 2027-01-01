// The picker that shares the 12 notes out among a layer's factions: choose a faction, then tap
// its notes. They are laid out as their places on the panel, four across and three down. The
// rules are in programs/fft_notes.js.

import * as rules from './programs/fft_notes.js';
import {createField, h} from './ui.js';

// It has the shared field's interface; `read` and `write` take the list. `setFactions` says how
// many there are and their colors, at each refresh.
export function createNotePicker(parameter, value, {onInput, notes}) {
  // The shared field gives the label, marker, help, and error; its input stays hidden.
  const base = createField({...parameter, type: 'string'}, '');
  base.element.classList.add('note-field');
  base.input.hidden = true;
  const label = base.element.querySelector('label.field-label');
  label.removeAttribute('for');
  const factions = h('div', {className: 'note-factions', role: 'group', 'aria-label': 'Faction that gets the notes'});
  const grid = h('div', {className: 'note-grid', role: 'group', 'aria-label': parameter.label || parameter.name});
  const even = h('button', {type: 'button', className: 'button secondary small'}, 'Spread evenly');
  base.input.after(factions, grid, even);

  let shares = [];
  let count = 1;
  let colors = [];
  let chosen = 1;
  let disabled = false;

  const paint = (element, faction) => {
    const color = faction ? colors[faction - 1] : null;
    // CSSOM, not a style attribute: the page policy forbids inline styles.
    element.style.setProperty('--faction', color || 'transparent');
  };
  const keys = notes.map((name, note) => {
    const number = h('span', {className: 'note-faction'});
    const key = h('button', {type: 'button', className: 'note-key'}, h('span', {className: 'note-name'}, name), number);
    key.addEventListener('click', () => change(rules.tapped(shares, note, chosen)));
    grid.append(key);
    return {key, number, name};
  });
  even.addEventListener('click', () => change(rules.evenNotes(count, notes.length)));

  function change(next) {
    shares = next;
    draw();
    onInput?.(parameter.name);
  }

  function drawFactions() {
    if (factions.children.length !== count) {
      factions.replaceChildren(...Array.from({length: count}, (_, index) => {
        const button = h('button', {type: 'button', className: 'note-faction-choice'},
          h('span', {className: 'note-dot', 'aria-hidden': 'true'}), `Faction ${index + 1}`);
        button.addEventListener('click', () => {
          chosen = index + 1;
          draw();
        });
        return button;
      }));
    }
    [...factions.children].forEach((button, index) => {
      paint(button, index + 1);
      button.setAttribute('aria-pressed', String(index + 1 === chosen));
      button.disabled = disabled;
    });
  }

  function draw() {
    chosen = Math.min(chosen, count);
    drawFactions();
    keys.forEach(({key, number, name}, note) => {
      const faction = rules.factionOf(shares[note], count);
      number.textContent = faction || '–';
      paint(key, faction);
      key.classList.toggle('nobody', !faction);
      key.setAttribute('aria-label', `${name}: ${faction ? `faction ${faction}` : 'nobody'}`);
      key.setAttribute('aria-pressed', String(faction === chosen));
      key.disabled = disabled;
    });
    even.disabled = disabled || rules.isEven(shares, count);
  }

  const take = next => {
    shares = notes.map((_name, note) => (Array.isArray(next) && Number.isInteger(next[note]) ? next[note] : rules.NOBODY));
  };
  take(value);
  draw();

  return {
    ...base,
    read: () => ({value: [...shares]}),
    write(next) {
      take(next);
      draw();
    },
    // `next` may be out of range while it is being typed: then the last one stays.
    setFactions(next, nextColors) {
      if (Number.isInteger(next) && next >= 1 && next <= rules.MAX_FACTIONS) count = next;
      colors = nextColors;
      draw();
    },
    // The count is being changed, and the last refresh still had the one before.
    followCount(next) {
      if (!Number.isInteger(next) || next < 1 || next > rules.MAX_FACTIONS) return;
      shares = rules.afterCount(shares, count, next);
    },
    setDisabled(next) {
      if (disabled === Boolean(next)) return;
      disabled = Boolean(next);
      draw();
    },
    focus(options) {
      keys[0].key.focus(options);
    },
  };
}
