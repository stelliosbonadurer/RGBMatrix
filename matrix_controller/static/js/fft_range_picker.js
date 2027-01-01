// Each faction's frequency range (ADR-0026): two numbers in Hz, and a strip that shows where they
// are in the whole sound. The rules are in programs/fft_notes.js.

import * as rules from './programs/fft_notes.js';
import {createField, h} from './ui.js';

// It has the shared field's interface, and the note picker's `setFactions` and `followCount`.
// `read` and `write` take the list, with one range for each faction there can be.
export function createRangePicker(parameter, value, {onInput, edges}) {
  // The shared field gives the label, marker, help, and error; its input stays hidden.
  const base = createField({...parameter, type: 'string', minimum: undefined, maximum: undefined}, '');
  base.element.classList.add('range-field');
  base.input.hidden = true;
  base.element.querySelector('label.field-label').removeAttribute('for');
  const {minimum: lowest, maximum: highest} = parameter;

  let count = 1;
  const rows = edges.map((_edges, index) => {
    const number = end => {
      const input = h('input', {type: 'text', inputmode: 'decimal', autocomplete: 'off',
        'aria-label': `Faction ${index + 1}: ${end} (Hz)`});
      input.addEventListener('input', () => {
        draw();
        onInput?.(parameter.name);
      });
      return input;
    };
    const low = number('lowest');
    const high = number('highest');
    const name = h('small');
    const mark = h('span');
    const element = h('div', {className: 'faction-range', role: 'group', 'aria-label': `Range of faction ${index + 1}`},
      h('span', {className: 'faction-range-name'}, h('span', {className: 'note-dot', 'aria-hidden': 'true'}),
        `Faction ${index + 1}`, name),
      low, 'to', high,
      h('div', {className: 'faction-range-strip', 'aria-hidden': 'true'}, mark));
    return {element, low, high, name, mark};
  });
  const spread = h('button', {type: 'button', className: 'button secondary small'});
  spread.addEventListener('click', () => {
    write(rules.evenRanges(count, edges));
    onInput?.(parameter.name);
  });
  base.input.after(...rows.map(row => row.element), spread);

  const typed = input => (input.value.trim() === '' ? NaN : Number(input.value));
  const shown = () => rows.map(({low, high}) => ({low: typed(low), high: typed(high)}));
  let disabled = false;

  function draw() {
    const ranges = shown();
    rows.forEach(({element, low, high, name, mark}, index) => {
      element.hidden = index >= count;
      low.disabled = high.disabled = disabled;
      name.textContent = rules.rangeName(ranges[index]);
      const place = rules.rangePlace(ranges[index], lowest, highest);
      mark.hidden = !place;
      if (!place) return;
      // CSSOM, not a style attribute: the page policy forbids inline styles.
      mark.style.left = `${100 * place.from}%`;
      mark.style.right = `${100 - 100 * place.to}%`;
    });
    spread.textContent = count === 3 ? 'Bass, mid, high' : 'Spread evenly';
    spread.disabled = disabled || rules.isEvenRanges(ranges, edges, count);
  }

  function write(next) {
    rows.forEach(({low, high}, index) => {
      low.value = next?.[index]?.low ?? '';
      high.value = next?.[index]?.high ?? '';
    });
    draw();
  }
  write(value);

  return {
    ...base,
    read() {
      const ranges = rules.soundRanges(shown(), count, edges, lowest, highest);
      const error = rules.rangesError(ranges, count, lowest, highest);
      return error ? {value: ranges, error} : {value: ranges};
    },
    write,
    // `next` may be out of range while it is being typed: then the last one stays.
    setFactions(next, colors) {
      if (Number.isInteger(next) && next >= 1 && next <= rules.MAX_FACTIONS) count = next;
      rows.forEach(({element}, index) => element.style.setProperty('--faction', colors[index] || 'transparent'));
      draw();
    },
    // The count is being changed, and the last refresh still had the one before.
    followCount(next) {
      if (!Number.isInteger(next) || next < 1 || next > rules.MAX_FACTIONS) return;
      write(rules.rangesAfterCount(shown(), edges, count, next));
    },
    setDisabled(next) {
      if (disabled === Boolean(next)) return;
      disabled = Boolean(next);
      draw();
    },
    focus(options) {
      rows[0].low.focus(options);
    },
  };
}
