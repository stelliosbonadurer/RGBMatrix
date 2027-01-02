// DOM helpers shared by the home and program pages: an element builder, the
// labelled field with its help text, messages, and status polling.

import {displayTokens, fieldLabel, humanize, numberInputMode, parseValue, rangeText} from './model.js';

export function h(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === undefined || value === null || value === false) continue;
    if (key === 'className') node.className = value;
    else if (key === 'text') node.textContent = value;
    else if (key.startsWith('on') && typeof value === 'function') {
      node.addEventListener(key.slice(2).toLowerCase(), value);
    } else if (value === true) node.setAttribute(key, '');
    else node.setAttribute(key, String(value));
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

// ---- Tips: longer help behind a button with an i in a circle ------------------------------

const ONE_LINE = 52; // characters of help that fit about one line on a phone
let foldsHelp = false;
let allOpen = false; // how help starts, also in a layer that is added or drawn again later
const tipSetters = new WeakMap(); // tip button -> opens or closes its help
let tipCounter = 0;

// Evolvi Music's pages call it once, before they build their fields; other programs' help stays open.
export function foldLongHelp() {
  foldsHelp = true;
  wireAllTips(document.getElementById('all-tips'));
}

// `button` opens and closes `parts`, which start closed. It uses a class, as some of them are
// also hidden and shown for reasons of their own. A hidden button's help is a rule, which stays.
export function wireTip(button, parts) {
  for (const part of parts) part.id ||= `tip-${++tipCounter}`;
  button.setAttribute('aria-controls', parts.map(part => part.id).join(' '));
  const setOpen = open => {
    button.setAttribute('aria-expanded', String(open));
    for (const part of parts) part.classList.toggle('tip-closed', !open && !button.hidden);
  };
  tipSetters.set(button, setOpen);
  button.addEventListener('click', () => setOpen(button.getAttribute('aria-expanded') !== 'true'));
  setOpen(allOpen);
}

// The button at the top right opens or closes all the help on the page, and what is in view stays where it is.
function wireAllTips(button) {
  button.addEventListener('click', () => {
    const tips = [...document.querySelectorAll('.tip-button')].filter(tip => tipSetters.has(tip));
    const middle = tip => Math.abs(tip.getBoundingClientRect().top - innerHeight / 2);
    const inView = tips.filter(tip => tip.checkVisibility()).sort((a, b) => middle(a) - middle(b))[0];
    const top = inView?.getBoundingClientRect().top;
    allOpen = !allOpen;
    button.setAttribute('aria-expanded', String(allOpen));
    for (const tip of tips) tipSetters.get(tip)(allOpen);
    if (inView) scrollBy({top: inView.getBoundingClientRect().top - top, behavior: 'instant'});
  });
}

// The buttons that a page's HTML has, each with the IDs of its help in aria-controls.
export function wireTips() {
  for (const button of document.querySelectorAll('.tip-button[aria-controls]')) {
    wireTip(button, button.getAttribute('aria-controls').split(' ').map(id => document.getElementById(id)));
  }
}

// The button for help that is longer than a line, or null, and then the help just stays.
export function foldTip(name, ...help) {
  const parts = help.filter(Boolean);
  if (!foldsHelp || parts.reduce((length, part) => length + part.textContent.length, 0) <= ONE_LINE) return null;
  const button = h('button', {type: 'button', className: 'tip-button', 'aria-label': `About ${name}`});
  wireTip(button, parts);
  return button;
}

// A heading with its tip beside it. The row takes the heading's class, and so its lines and space.
export function withTip(title, tip) {
  if (!tip) return title;
  const row = h('div', {className: `${title.className} tip-head`}, title, tip);
  title.className = '';
  return row;
}

let fieldCounter = 0;

// A choice's name on the page; most are shown as they are sent.
const choiceName = (parameter, choice) => parameter.choiceLabels?.[choice] ?? choice;

function writeInput(parameter, input, value) {
  if (parameter.type === 'bool') input.checked = Boolean(value);
  else input.value = value === null || value === undefined ? '' : String(value);
}

// A labelled field: label, input, help text (with the range, which also shows while the text is folded),
// a changed marker, and an error line. `onInput(name)` fires on every edit.
export function createField(parameter, value, {onInput, readOnly = false} = {}) {
  const id = `field-${parameter.name.replaceAll('_', '-')}-${++fieldCounter}`;
  const defaultHelp = parameter.description || '';
  const range = rangeText(parameter);
  const label = h('label', {className: 'field-label', for: id}, fieldLabel(parameter));
  const marker = h('span', {className: 'changed-marker', title: 'Unsent change', hidden: true}, '●');
  const helpText = h('span', {}, defaultHelp);
  const rangeNote = range ? h('span', {className: 'field-range'}, range) : null;
  const help = h('p', {className: 'field-help', id: `${id}-help`}, helpText, rangeNote ? ' ' : null, rangeNote);
  // One bullet for each choice that has its own help (a layer's Analysis).
  const choiceHelp = Object.entries(parameter.choiceHelp || {});
  const choiceList = choiceHelp.length ? h('ul', {className: 'field-help help-list'}, ...choiceHelp.map(
    ([choice, text]) => h('li', {}, h('strong', {}, `${choiceName(parameter, choice)}: `), text))) : null;
  const tip = foldTip(fieldLabel(parameter), helpText, choiceList);
  const error = h('p', {className: 'field-error', id: `${id}-error`, role: 'alert', hidden: true});
  // A warning doesn't block sending (the FFT page's assumed Nyquist, D-069).
  const warning = h('p', {className: 'field-warning', id: `${id}-warning`, hidden: true});
  // A program's longer explanation, folded under the help (cellular automata).
  const detailsSummary = h('summary', {});
  const detailsBody = h('div', {className: 'field-more-body'});
  const details = h('details', {className: 'field-more', hidden: true}, detailsSummary, detailsBody);
  let detailsKey = '';

  let input;
  if (parameter.type === 'bool') {
    input = h('input', {type: 'checkbox', id, className: 'switch'});
  } else if (parameter.type === 'enum') {
    input = h('select', {id});
    for (const choice of parameter.choices || []) input.append(h('option', {value: choice}, choiceName(parameter, choice)));
  } else {
    input = h('input', {type: 'text', id, autocomplete: 'off', spellcheck: 'false', autocapitalize: 'off'});
    if (parameter.type === 'int' || parameter.type === 'float') input.inputMode = numberInputMode(parameter);
    if (parameter.type === 'string' && parameter.maximum_length !== undefined) {
      input.maxLength = parameter.maximum_length;
    }
  }
  input.name = parameter.name;
  input.disabled = readOnly;
  input.setAttribute('aria-describedby', `${id}-help ${id}-error ${id}-warning`);
  writeInput(parameter, input, value);

  const head = h('div', {className: 'field-head'}, label, tip, marker);
  const element = h('div', {className: `field field-${parameter.type}`, 'data-name': parameter.name});
  if (parameter.type === 'bool') {
    head.append(input);
    element.append(head, help, details, error, warning);
  } else {
    element.append(head, input, help, ...(choiceList ? [choiceList] : []), details, error, warning);
  }
  if (onInput) {
    const eventName = parameter.type === 'bool' || parameter.type === 'enum' ? 'change' : 'input';
    input.addEventListener(eventName, () => onInput(parameter.name));
  }

  return {
    parameter,
    element,
    input,
    read() {
      return parseValue(parameter, parameter.type === 'bool' ? input.checked : input.value);
    },
    write(next) {
      writeInput(parameter, input, next);
    },
    setChanged(changed) {
      marker.hidden = !changed;
      element.classList.toggle('changed', changed);
    },
    setError(message) {
      error.textContent = message || '';
      error.hidden = !message;
      input.setAttribute('aria-invalid', String(Boolean(message)));
    },
    setWarning(message) {
      warning.textContent = message || '';
      warning.hidden = !message;
    },
    setHidden(hidden) {
      element.hidden = hidden;
    },
    setDisabled(disabled) {
      input.disabled = readOnly || disabled;
    },
    setHelp(text) {
      // A program's rule text (Graph Traversal's edge limits) replaces the
      // description and states its own range.
      helpText.textContent = text || defaultHelp;
      if (rangeNote) rangeNote.hidden = Boolean(text);
      if (tip) { // a rule shows at once
        tip.hidden = Boolean(text);
        helpText.classList.toggle('tip-closed', !text && tip.getAttribute('aria-expanded') !== 'true');
      }
    },
    // `{summary, paragraphs}` or null. Stays open across rule reruns; only a
    // change of text redraws it.
    setDetails(detail) {
      details.hidden = !detail;
      const key = detail ? JSON.stringify(detail) : '';
      if (key === detailsKey) return;
      detailsKey = key;
      detailsSummary.textContent = detail?.summary || '';
      detailsBody.replaceChildren(...(detail?.paragraphs || []).map(text => h('p', {}, text)));
    },
    setDisabledChoices(disabled) {
      if (parameter.type !== 'enum') return;
      for (const option of input.options) option.disabled = disabled.includes(option.value);
    },
    // Replaces an enum's choices and keeps the value when it is still one; a
    // value that isn't reads as '' (and fails parseValue) until written.
    setChoices(choices) {
      if (parameter.type !== 'enum') return;
      const value = input.value;
      parameter.choices = [...choices];
      input.replaceChildren(...choices.map(choice => h('option', {value: choice}, choiceName(parameter, choice))));
      input.value = value;
    },
  };
}

// The read-only matrix table on program pages.
export function renderValueTable(list, parameters, values) {
  list.replaceChildren();
  for (const parameter of parameters) {
    const value = values?.[parameter.name];
    let text;
    if (parameter.type === 'bool') text = value ? 'on' : 'off';
    else if (value === '' || value === undefined || value === null) text = '—';
    else text = String(value);
    list.append(h('dt', {}, humanize(parameter.name)), h('dd', {}, text));
  }
}

const messageTimers = new WeakMap();

// Errors stay until the next message; confirmations fade after a few seconds.
export function showMessage(element, text, tone = 'info') {
  clearTimeout(messageTimers.get(element));
  element.textContent = text || '';
  element.dataset.tone = tone;
  element.hidden = !text;
  if (text && tone !== 'error') {
    messageTimers.set(element, setTimeout(() => {
      element.hidden = true;
    }, 6000));
  }
}

// What just happened, over the bottom of the page, with an Undo when there is one. It goes after
// some seconds, and with dismissToast(), as when an Undo would take back more than this.
const TOAST_MS = 10000;
let toasted = null; // {element, timer}
export function dismissToast() {
  clearTimeout(toasted?.timer);
  toasted?.element.remove();
  toasted = null;
}
export function toast(text, undo = null) {
  dismissToast();
  const words = h('span', {}, text);
  const element = h('div', {className: 'toast', role: 'status'}, words);
  if (undo) {
    element.append(h('button', {type: 'button', className: 'button secondary small', onClick: async event => {
      event.target.disabled = true;
      try {
        await undo();
        toast('Undone.');
      } catch (error) {
        toast(`Could not undo it: ${error.message}`);
      }
    }}, 'Undo'));
  }
  document.body.append(element);
  toasted = {element, timer: setTimeout(dismissToast, TOAST_MS)};
}

// A question in the page. The answer is true, or the text of its field when it has a `name` to
// start with; null when it is cancelled. `trouble(text)` says what is wrong with a name, or ''.
// `label` is the field's. `options` are [value, text] to answer with one tap instead, and `chosen`
// is the one it has now.
let askCounter = 0;
export function ask({title, body = [], yes, name = null, label = 'Name', options = [], chosen = null, trouble = () => ''}) {
  return new Promise(resolve => {
    const id = `ask-${++askCounter}`;
    const input = name === null ? null : h('input', {type: 'text', 'aria-label': label, 'aria-describedby': `${id}-trouble`, autocomplete: 'off',
      placeholder: options.length ? label : null});
    if (input) input.value = name;
    const problem = h('p', {className: 'field-error', id: `${id}-trouble`, role: 'alert', hidden: true});
    const answer = value => {
      dialog.remove();
      resolve(value);
    };
    const form = h('form', {novalidate: true, onSubmit: event => {
      event.preventDefault();
      const wrong = input ? trouble(input.value) : '';
      problem.textContent = wrong;
      problem.hidden = !wrong;
      if (wrong) input.focus();
      else answer(input ? input.value.trim() : true);
    }}, h('h2', {id}, title), ...body,
    options.length ? h('div', {className: 'ask-options'}, ...options.map(([value, text]) =>
      h('button', {type: 'button', 'aria-pressed': String(value === chosen), onClick: () => answer(value)}, text))) : null, input, problem, h('div', {className: 'form-actions'},
      h('button', {type: 'button', className: 'link-button', onClick: () => answer(null)}, 'Cancel'),
      h('button', {type: 'submit', className: 'button primary small'}, yes)));
    const dialog = h('dialog', {className: 'ask', 'aria-labelledby': id, onCancel: () => answer(null)}, form);
    document.body.append(dialog);
    dialog.showModal();
    if (!options.length) input?.select(); // with options, no keyboard until the field is tapped
  });
}

// A flag line, one non-wrapping span per argument, so lines break only between
// arguments (a hyphen inside a flag is otherwise a break point). Copying the
// text gives the same string as formatArgv.
export function renderFlags(element, argv, emptyText = '') {
  const tokens = displayTokens(argv);
  element.replaceChildren();
  if (!tokens.length) {
    element.textContent = emptyText;
    return;
  }
  tokens.forEach((token, index) => {
    if (index) element.append(' ');
    element.append(h('span', {className: 'flag-token'}, token));
  });
}

// A banner with a message and optional buttons: [{label, onClick}].
export function showBanner(element, text, actions = []) {
  element.replaceChildren();
  if (!text) {
    element.hidden = true;
    return;
  }
  element.append(h('p', {}, text));
  if (actions.length) {
    element.append(h('div', {className: 'banner-actions'},
      actions.map(action => h('button', {type: 'button', className: 'button secondary small', onClick: action.onClick}, action.label))));
  }
  element.hidden = false;
}

export function setTone(element, tone) {
  element.dataset.tone = tone;
}

export function stamp(element) {
  const time = new Intl.DateTimeFormat([], {hour: 'numeric', minute: '2-digit', second: '2-digit'}).format(new Date());
  element.textContent = `Updated ${time}`;
}

// Runs `task` every `milliseconds` while the page is visible, never overlapping,
// and once more whenever the page becomes visible again. Returns a trigger.
export function poll(milliseconds, task) {
  let busy = false;
  const tick = async () => {
    if (document.hidden || busy) return;
    busy = true;
    try {
      await task();
    } finally {
      busy = false;
    }
  };
  setInterval(tick, milliseconds);
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden) tick();
  });
  return tick;
}

// Asks before leaving with unsent edits (D-038): a confirm on any link on the
// page, and the browser's prompt on reload or close (iOS Safari ignores that one).
export function guardLeaving(unsentCount) {
  let confirmed = false;
  window.addEventListener('beforeunload', event => {
    if (!confirmed && unsentCount() > 0) {
      event.preventDefault();
      event.returnValue = '';
    }
  });
  document.addEventListener('click', event => {
    const link = event.target instanceof Element ? event.target.closest('a[href]') : null;
    if (!link || link.target === '_blank') return;
    const count = unsentCount();
    if (count === 0) return;
    if (window.confirm(`Discard ${plural(count, 'unsent change')}?`)) confirmed = true;
    else event.preventDefault();
  });
}

export function plural(count, word) {
  return `${count} ${word}${count === 1 ? '' : 's'}`;
}
