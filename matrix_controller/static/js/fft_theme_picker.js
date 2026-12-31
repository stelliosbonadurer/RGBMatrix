// The categorized Theme picker (fft-authoring-workflow M4, D-020–D-022), the list of
// themes a rotation goes through, and the
// category disclosures it shares with the Theme Maker's copies (D-023). The grouping, labels, and memory rules are in programs/fft_themes.js.
//
// The picker wraps the shared field (ui.js createField): its native <select> stays
// in the field, hidden, and holds the value, so read, write, setChoices, the
// changed marker, errors, and the backend lock behave exactly as before. The
// visible part is a button showing the current theme and an inline panel of
// native radios that set the select and fire its `change` event.

import * as themes from './programs/fft_themes.js';
import {createField, h} from './ui.js';

// ---- Category memory (D-021) ------------------------------------------------------

function createCategoryMemory(storage, options) {
  let open = themes.readOpenCategories(storage, options);
  const listeners = new Set();
  return {
    isOpen: key => open.includes(key),
    setOpen(key, isOpen) {
      if (open.includes(key) === Boolean(isOpen)) return;
      open = themes.withCategoryOpen(open, key, Boolean(isOpen), options);
      themes.writeOpenCategories(storage, open, options);
      // A listener that returns false is gone (its element left the page).
      for (const listener of [...listeners]) {
        if (listener() === false) listeners.delete(listener);
      }
    },
    // Returns the unsubscribe call; a redraw drops the listener it replaces.
    subscribe(listener) {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
  };
}

const sharedMemories = new Map();

// One memory per page and record, so every picker and the New theme panel stay
// in step. `options` ({memoryKey, keyMax}) name another record, such as the
// preset categories (D-032); omitted, it is the theme categories.
export function categoryMemory(options = {}) {
  const id = options.memoryKey || themes.CATEGORY_STORAGE_KEY;
  if (!sharedMemories.has(id)) {
    let storage = null;
    try {
      storage = window.localStorage;
    } catch (_error) {
      // Category memory is optional when browser storage is blocked.
    }
    sharedMemories.set(id, createCategoryMemory(storage, options));
  }
  return sharedMemories.get(id);
}

// ---- Shared drawing ----------------------------------------------------------------

export function badgeTile(badge) {
  const tile = h('span', {className: 'theme-swatch', 'aria-hidden': 'true'});
  // CSSOM, not a style attribute: the page policy forbids inline styles.
  tile.style.background = themes.gradientCss(badge || []);
  return tile;
}

// One independent disclosure per group: its label, its count, and a `current`
// mark. `item(theme)` draws one entry; `itemsOf(group)` lists a group's entries
// (a theme group's `themes` by default). Returns {element, groups: [{group,
// details, mark}], sync(), dispose()}; sync() reapplies the shared open state and
// dispose() stops following it (call it before drawing a replacement).
export function categoryDisclosures(groups, item, {memory = categoryMemory(), label = 'Themes', itemsOf = group => group.themes} = {}) {
  const drawn = groups.map(group => {
    const mark = h('span', {className: 'badge theme-current', hidden: true}, 'current');
    const items = itemsOf(group);
    const list = h('div', {className: 'theme-choices', role: 'group', 'aria-label': group.label},
      ...items.map(item));
    const details = h('details', {className: 'theme-category'},
      h('summary', {},
        h('span', {className: 'summary-title'}, group.label),
        h('span', {className: 'summary-hint'}, `· ${items.length}`),
        mark),
      list);
    details.open = memory.isOpen(group.key);
    details.addEventListener('toggle', () => memory.setOpen(group.key, details.open));
    return {group, details, mark};
  });
  const element = h('div', {className: 'theme-categories', role: 'group', 'aria-label': label},
    ...drawn.map(entry => entry.details));
  const sync = () => {
    for (const entry of drawn) {
      const open = memory.isOpen(entry.group.key);
      if (entry.details.open !== open) entry.details.open = open;
    }
  };
  const dispose = memory.subscribe(() => {
    if (!element.isConnected) return false;
    sync();
    return true;
  });
  return {element, groups: drawn, sync, dispose};
}

// ---- The picker (D-020) ------------------------------------------------------------

let pickerCounter = 0;

// A Theme field. `metadata()` returns the field's current choice_metadata, read
// at each redraw so saved custom themes show their badge and category.
export function createThemePicker(parameter, value, {onInput, metadata, memory = categoryMemory()} = {}) {
  const base = createField(parameter, value, {onInput});
  const number = ++pickerCounter;
  const buttonId = `${base.input.id}-picker`;
  const panelId = `${buttonId}-panel`;
  const radioName = `theme-choice-${number}`;

  base.element.classList.add('theme-field');
  base.input.hidden = true;
  // A <label for> would replace the button's own text as its accessible name, so
  // the button is named by the label, the current theme, and its category.
  const label = base.element.querySelector('label.field-label');
  label.removeAttribute('for');
  label.id = `${buttonId}-label`;

  const tile = badgeTile([]);
  const name = h('span', {className: 'theme-picker-name', id: `${buttonId}-name`});
  const category = h('span', {className: 'theme-picker-category', id: `${buttonId}-category`});
  const button = h('button', {type: 'button', id: buttonId, className: 'theme-picker-button',
    'aria-expanded': 'false', 'aria-controls': panelId,
    'aria-labelledby': `${label.id} ${name.id} ${category.id}`,
    'aria-describedby': base.input.getAttribute('aria-describedby')},
  tile, h('span', {className: 'theme-picker-text'}, name, category),
  h('span', {className: 'theme-picker-chevron', 'aria-hidden': 'true'}, '▾'));
  const panel = h('div', {className: 'theme-picker-panel', id: panelId, hidden: true});
  base.input.after(button, panel);

  let groups = [];
  let disclosures = null;
  let radios = [];
  const tiles = new Map(); // theme name -> its swatch in the panel

  const setOpen = open => {
    panel.hidden = !open;
    button.setAttribute('aria-expanded', String(open));
    if (open) disclosures?.sync();
  };
  button.addEventListener('click', () => setOpen(panel.hidden));
  panel.addEventListener('keydown', event => {
    if (event.key !== 'Escape') return;
    event.preventDefault();
    setOpen(false);
    button.focus();
  });

  function choose(next) {
    if (base.input.value === next) return;
    base.input.value = next;
    base.input.dispatchEvent(new Event('change'));
    sync();
  }

  function sync() {
    const current = base.input.value;
    const disabled = base.input.disabled;
    for (const radio of radios) {
      radio.checked = radio.value === current;
      radio.disabled = disabled;
    }
    const holder = themes.groupOf(groups, current);
    for (const entry of disclosures?.groups || []) entry.mark.hidden = entry.group.key !== holder?.key;
    const item = holder?.themes.find(theme => theme.name === current);
    tile.style.background = themes.gradientCss(item?.badge || []);
    name.textContent = item ? item.display_name : current || 'No theme';
    category.textContent = holder ? holder.label : '';
    button.disabled = disabled;
    // A disabled button can't close its panel, so a lock or a send closes it.
    if (disabled && !panel.hidden) setOpen(false);
  }

  // Redraws only when more than the colors changed, so an open panel keeps its focus.
  const shapeOf = list => JSON.stringify(list, (key, item) => (key === 'badge' ? undefined : item));
  function render() {
    const next = themes.themeGroups(parameter.choices, metadata?.() || []);
    const alike = disclosures && shapeOf(next) === shapeOf(groups);
    groups = next;
    if (alike) {
      for (const item of groups.flatMap(group => group.themes)) {
        tiles.get(item.name).style.background = themes.gradientCss(item.badge);
      }
      sync();
      return;
    }
    radios = [];
    tiles.clear();
    disclosures?.dispose();
    disclosures = categoryDisclosures(groups, item => {
      const radio = h('input', {type: 'radio', name: radioName, value: item.name});
      radio.addEventListener('change', () => {
        if (radio.checked) choose(item.name);
      });
      radios.push(radio);
      tiles.set(item.name, badgeTile(item.badge));
      return h('label', {className: 'theme-choice'}, radio, tiles.get(item.name),
        h('span', {className: 'theme-choice-text'},
          h('span', {className: 'theme-choice-name'}, item.display_name),
          item.description ? h('span', {className: 'theme-choice-help'}, item.description) : null));
    }, {memory, label: `${parameter.label || parameter.name} choices`});
    panel.replaceChildren(disclosures.element);
    sync();
  }

  render();

  return {
    ...base,
    write(next) {
      base.write(next);
      sync();
    },
    setChoices(choices) {
      base.setChoices(choices);
      render();
    },
    redraw: render, // after a change of the metadata, such as a badge
    setDisabled(disabled) {
      base.setDisabled(disabled);
      sync();
    },
    setError(message) {
      base.setError(message);
      // aria-invalid isn't a button state; the error line (described-by) says it.
      button.classList.toggle('invalid', Boolean(message));
    },
    // The hidden select can't take focus; a server error on Theme lands here.
    focus(options) {
      button.focus(options);
    },
  };
}

// ---- The theme list (a layer's rotation) ---------------------------------------------

// A setting that lists themes in order: a row for each, with buttons to move and remove
// it, and one picker that adds. It has the shared field's interface; `read` and `write`
// take the list. `parameter.choices` are the Theme field's.
export function createThemeList(parameter, value, {onInput, metadata, memory = categoryMemory()} = {}) {
  // The shared field gives the label, marker, help, and error; its input stays hidden.
  const base = createField({...parameter, type: 'string'}, '');
  base.element.classList.add('theme-field');
  base.input.hidden = true;
  const label = base.element.querySelector('label.field-label');
  label.removeAttribute('for');
  const title = parameter.label || parameter.name;
  const maxItems = parameter.maxItems ?? Infinity;
  const rows = h('ol', {className: 'theme-list-rows', 'aria-label': title});
  const add = h('button', {type: 'button', className: 'button secondary small', 'aria-expanded': 'false'}, '+ Add themes');
  const panel = h('div', {className: 'theme-picker-panel', hidden: true});
  add.setAttribute('aria-controls', panel.id = `${base.input.id}-panel`);
  base.input.after(rows, add, panel);

  let names = [];
  let groups = [];
  let choices = [...(parameter.choices || [])];
  let boxes = [];
  let disclosures = null;
  let disabled = false;

  const setOpen = open => {
    panel.hidden = !open;
    add.setAttribute('aria-expanded', String(open));
    add.textContent = open ? 'Done' : '+ Add themes';
    if (open) disclosures?.sync();
  };
  add.addEventListener('click', () => setOpen(panel.hidden));
  panel.addEventListener('keydown', event => {
    if (event.key !== 'Escape') return;
    event.preventDefault();
    setOpen(false);
    add.focus();
  });

  function change(next, focusAt = null) {
    names = next;
    drawRows();
    if (focusAt) rows.children[focusAt.index]?.querySelector(`[data-act="${focusAt.act}"]:not(:disabled)`)?.focus();
    onInput?.(parameter.name);
  }

  function drawRows() {
    const known = new Map(groups.flatMap(group => group.themes).map(item => [item.name, item]));
    rows.replaceChildren(...names.map((name, index) => {
      const shown = known.get(name)?.display_name || name;
      const button = (act, text, said, off, run) => {
        const control = h('button', {type: 'button', className: `icon-button${act === 'remove' ? ' danger-text' : ''}`,
          'data-act': act, 'aria-label': `${said} ${shown}`}, text);
        control.disabled = disabled || off;
        control.addEventListener('click', run);
        return control;
      };
      return h('li', {className: 'theme-list-row', 'data-theme-name': name},
        badgeTile(known.get(name)?.badge), h('span', {className: 'theme-choice-name'}, shown),
        button('up', '▲', 'Earlier:', index === 0,
          () => change(themes.moveTheme(names, index, -1), {index: index - 1, act: 'up'})),
        button('down', '▼', 'Later:', index === names.length - 1,
          () => change(themes.moveTheme(names, index, 1), {index: index + 1, act: 'down'})),
        button('remove', '✕', 'Remove', false, () => {
          change(names.filter(other => other !== name), {index: Math.min(index, names.length - 2), act: 'remove'});
          if (!names.length) add.focus();
        }));
    }));
    rows.hidden = !names.length;
    for (const box of boxes) {
      box.checked = names.includes(box.value);
      box.disabled = disabled || (!box.checked && names.length >= maxItems);
    }
    for (const entry of disclosures?.groups || []) {
      const count = entry.group.themes.filter(item => names.includes(item.name)).length;
      entry.mark.hidden = !count;
      entry.mark.textContent = `${count} chosen`;
    }
    add.disabled = disabled;
    if (disabled && !panel.hidden) setOpen(false);
  }

  // Redraws the picker only when the groups changed, so an open panel keeps its focus.
  function render() {
    const next = themes.themeGroups(choices, metadata?.() || []);
    if (!disclosures || JSON.stringify(next) !== JSON.stringify(groups)) {
      groups = next;
      boxes = [];
      disclosures?.dispose();
      disclosures = categoryDisclosures(groups, item => {
        const box = h('input', {type: 'checkbox', value: item.name});
        box.addEventListener('change', () => {
          change(box.checked ? [...names, item.name] : names.filter(name => name !== item.name));
        });
        boxes.push(box);
        return h('label', {className: 'theme-choice'}, box, badgeTile(item.badge),
          h('span', {className: 'theme-choice-text'},
            h('span', {className: 'theme-choice-name'}, item.display_name),
            item.description ? h('span', {className: 'theme-choice-help'}, item.description) : null));
      }, {memory, label: `${title} choices`});
      panel.replaceChildren(disclosures.element);
    }
    drawRows();
  }

  names = Array.isArray(value) ? [...value] : [];
  render();

  return {
    ...base,
    read: () => ({value: [...names]}),
    write(next) {
      names = Array.isArray(next) ? [...next] : [];
      drawRows();
    },
    setChoices(next) {
      choices = [...next];
      render();
    },
    setDisabled(next) {
      if (disabled === Boolean(next)) return;
      disabled = Boolean(next);
      drawRows();
    },
    focus(options) {
      add.focus(options);
    },
  };
}
