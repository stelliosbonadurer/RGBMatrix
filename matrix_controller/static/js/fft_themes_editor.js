// The FFT page's custom themes section (fft-themes M3, D-014–D-016). program.js
// keeps the saved snapshot, its polling, and Remove for an unusable file, and
// draws this in place of the generic file editor. Unlike that editor it saves on
// its own (Save themes), so Launch and Send update never send it. The rules are
// in programs/fft_themes.js. fft-authoring-workflow M4 adds each theme's Category
// (D-024) and the New theme panel that starts blank or from a copy (D-023).

import {badgeTile, categoryDisclosures} from './fft_theme_picker.js';
import * as themes from './programs/fft_themes.js';
import {h} from './ui.js';

let editorCounter = 0;

// `onSave` and `onDiscard` are the section's own buttons; `onInput` fires on
// every edit so program.js can redraw; `onRemove` removes an unusable saved file.
// `builtinThemes()` returns the page's built-in Theme metadata, for copies (D-023);
// `pickerThemes()` every theme the Theme picker shows, for category suggestions.
export function createThemesEditor(snapshot, {onInput, onRemove, onSave, onDiscard, builtinThemes, pickerThemes}) {
  const number = ++editorCounter;
  const titleId = `themes-title-${number}`;
  const categoryListId = `themes-categories-${number}`;
  const startId = `themes-start-${number}`;
  let draft = themes.editable(snapshot.document);
  let saved = snapshot.document;
  let open = new Set(); // theme objects whose body is shown
  let locked = false; // an unusable saved file: nothing can be saved over it
  let busy = false;
  let errors = {};

  const banner = h('div', {className: 'banner', hidden: true});
  const note = h('p', {className: 'note', hidden: true});
  const intro = h('p', {className: 'field-help'},
    'Color themes for the layers\' Theme setting. Saved themes can be picked right away; ' +
    'Music FFT loads them when it launches.');
  const list = h('ol', {className: 'layer-list theme-list'});
  const empty = h('p', {className: 'meta empty-themes', hidden: true}, 'No custom themes yet.');
  const documentError = h('p', {className: 'field-error', role: 'alert', hidden: true});
  const status = h('span', {className: 'meta'});
  const add = h('button', {type: 'button', className: 'button secondary small', 'aria-expanded': 'false',
    'aria-controls': startId, onClick: () => setStartOpen(startPanel.hidden)}, '+ New theme');
  const startPanel = h('div', {className: 'theme-start', id: startId, role: 'group',
    'aria-label': 'Start a new theme', hidden: true});
  startPanel.addEventListener('keydown', event => {
    if (event.key !== 'Escape') return;
    event.preventDefault();
    setStartOpen(false);
    add.focus();
  });
  const categoryList = h('datalist', {id: categoryListId});
  let suggestionText = '';
  const save = h('button', {type: 'button', className: 'button primary small', onClick: () => onSave?.()}, 'Save themes');
  const discard = h('button', {type: 'button', className: 'button ghost small', onClick: () => onDiscard?.()},
    'Discard theme edits');
  const remove = h('button', {type: 'button', className: 'button secondary small', hidden: true, onClick: onRemove},
    'Remove the saved file');

  const element = h('section', {className: 'panel file-section themes-section', 'aria-labelledby': titleId},
    h('div', {className: 'section-head'},
      h('h2', {className: 'section-title', id: titleId}, snapshot.label),
      h('span', {className: 'section-hint'}, 'saved on the Pi')),
    banner,
    note,
    intro,
    list,
    empty,
    documentError,
    h('div', {className: 'file-actions'}, add, h('span', {className: 'spacer'}), status, discard, save, remove),
    startPanel,
    categoryList,
  );

  // Every control the lock or a request in flight disables. `data-off` holds a
  // control's own reason to be off (a full list, nothing to save).
  const controls = () => [...element.querySelectorAll('input, select, button')].filter(control => control !== remove);

  function changed() {
    update();
    // An open New theme panel copies what the draft shows now.
    if (!startPanel.hidden) renderStart();
    onInput?.();
  }

  // ---- One stop list: the main colors or an overflow layer's (D-015) --------------

  // After a redraw, focus the control that replaced the one just used.
  // A control the redraw left disabled (Copy at the stop cap) can't take focus,
  // so `fallback` gets it instead.
  const refocus = (id, fallback) => {
    const target = document.getElementById(id);
    (target && !target.disabled ? target : document.getElementById(fallback))?.focus();
  };

  // The preview runs left to right, position 0 on the left, whatever the axis.
  // fft-authoring-workflow M5: each color row has RGB text and Copy, Complement,
  // and Generate (D-025, D-026); the preview is a track of draggable stop handles
  // (D-027). `theme` is the theme the list belongs to; `idBase` keeps ids unique.
  function stopList(stops, setStops, {label, theme, idBase}) {
    const bar = h('div', {className: 'theme-preview stop-track-bar', role: 'img', 'aria-label': `${label} preview`});
    const track = h('div', {className: 'stop-track', role: 'group', 'aria-label': `${label} positions`}, bar);
    const rows = h('ol', {className: 'stop-list'});
    const error = h('p', {className: 'field-error', role: 'alert', hidden: true});
    const addStop = h('button', {type: 'button', className: 'button secondary small'}, '+ Add color');
    addStop.addEventListener('click', () => {
      setStops(themes.addStop(stops()));
      renderList();
      changed();
    });
    let drawn = []; // per stop: {handle, position, copy, complement, generate, strip, badges}
    let generating = -1; // the stop whose Generate strip is open

    // ---- Dragging (D-027) ------------------------------------------------------
    const GRAB_PX = 22;
    let drag = null; // {pointerId, candidates, index, offset, startX, startY}
    let frame = 0;
    const flush = () => {
      if (!frame) return;
      cancelAnimationFrame(frame);
      frame = 0;
      changed();
    };
    // One editor update per frame: each one redraws the page.
    const schedule = () => {
      if (!frame) frame = requestAnimationFrame(() => {
        frame = 0;
        changed();
      });
    };
    const setPosition = (index, position) => {
      stops()[index].position = position;
      drawn[index].position.value = String(position);
      placeHandle(index);
    };
    const canDrag = () => !locked && !busy && themes.positionsUsable(stops());
    const fractionAt = clientX => {
      const rect = bar.getBoundingClientRect();
      return rect.width ? (clientX - rect.left) / rect.width : NaN;
    };
    track.addEventListener('pointerdown', event => {
      if (drag || !canDrag() || (event.pointerType === 'mouse' && event.button !== 0)) return;
      const width = bar.getBoundingClientRect().width;
      if (!width) return;
      const candidates = themes.grabCandidates(stops(), fractionAt(event.clientX), GRAB_PX / width);
      // A press away from every handle does nothing, so a scroll never moves a stop.
      if (!candidates.length) return;
      // Nothing moves, and focus stays, until the gesture is a horizontal drag.
      drag = {pointerId: event.pointerId, candidates, index: null, offset: 0,
        startX: event.clientX, startY: event.clientY};
      track.setPointerCapture?.(event.pointerId);
      if (event.pointerType === 'mouse') event.preventDefault();
    });
    // The handle keeps its distance from the pointer, so a press beside it
    // doesn't make it jump; focus follows it so the keys can finish the move.
    const grab = index => {
      drag.index = index;
      drag.offset = fractionAt(drag.startX) - stops()[index].position;
      drawn[index].handle.focus({preventScroll: true});
    };
    track.addEventListener('pointermove', event => {
      if (!drag || event.pointerId !== drag.pointerId || !canDrag()) return;
      if (drag.index === null) {
        const dx = event.clientX - drag.startX;
        const intent = themes.dragIntent(dx, event.clientY - drag.startY);
        if (intent === 'scroll') {
          track.releasePointerCapture?.(drag.pointerId);
          drag = null;
          return;
        }
        if (intent === 'wait') return;
        grab(themes.pickHandle(drag.candidates, dx));
      }
      const position = themes.dragPosition(stops(), drag.index, fractionAt(event.clientX) - drag.offset);
      if (position !== stops()[drag.index].position) {
        setPosition(drag.index, position);
        schedule();
      }
    });
    // A cancelled drag (the browser took the gesture for a scroll) keeps the last
    // valid position, like a finished one.
    const endDrag = event => {
      if (!drag || event.pointerId !== drag.pointerId) return;
      drag = null;
      flush();
    };
    for (const type of ['pointerup', 'pointercancel', 'lostpointercapture']) track.addEventListener(type, endDrag);

    function placeHandle(index) {
      const {handle} = drawn[index];
      const position = stops()[index].position;
      handle.hidden = !Number.isFinite(position);
      if (Number.isFinite(position)) handle.style.left = `${Math.max(0, Math.min(1, position)) * 100}%`;
    }

    // ---- Generate (D-011, D-025) -------------------------------------------------
    // Only an open strip's badges are drawn: each is three hue rotations per color.
    function paintBadges(index) {
      const item = drawn[index];
      for (const [key, badge] of Object.entries(badges)) {
        badge.style.background = themes.gradientCss(themes.harmonyStops(item.stop.color, key));
      }
    }
    // One strip per list, built when it opens, inside the row it belongs to.
    const strip = h('div', {className: 'stop-generate', id: `${idBase}-generate`, role: 'group', hidden: true});
    let badges = {};
    strip.addEventListener('keydown', event => {
      if (event.key !== 'Escape' || generating < 0) return;
      event.preventDefault();
      const {generate} = drawn[generating];
      setGenerating(-1);
      generate.focus();
    });
    function setGenerating(index) {
      generating = index;
      drawn.forEach((item, other) => item.generate.setAttribute('aria-expanded', String(other === index)));
      badges = {};
      if (index < 0) {
        strip.hidden = true;
        strip.replaceChildren();
        return;
      }
      const item = drawn[index];
      const choices = Object.entries(themes.HARMONIES).map(([key, harmony]) => {
        badges[key] = badgeTile([]);
        const button = h('button', {type: 'button', className: 'theme-choice theme-source',
          'aria-label': `Generate a ${harmony.label.toLowerCase()} theme from ${label.toLowerCase()} color ${index + 1}`},
        badges[key],
        h('span', {className: 'theme-choice-text'},
          h('span', {className: 'theme-choice-name'}, harmony.label),
          h('span', {className: 'theme-choice-help'}, `${harmony.offsets.length} colors`)));
        button.addEventListener('click', () => {
          addTheme(themes.harmonyTheme(theme, index + 1, item.stop.color, key, draft.themes));
        });
        return button;
      });
      const cancel = h('button', {type: 'button', className: 'button ghost small'}, 'Cancel');
      cancel.addEventListener('click', () => {
        setGenerating(-1);
        item.generate.focus();
      });
      strip.setAttribute('aria-label', `Generate a theme from ${label.toLowerCase()} color ${index + 1}`);
      strip.replaceChildren(
        h('p', {className: 'field-help'}, 'A new theme from this color. This theme stays as it is.'),
        ...choices, cancel);
      item.element.append(strip);
      strip.hidden = false;
      paintBadges(index);
      for (const control of strip.querySelectorAll('button')) control.disabled = locked || busy;
      choices[0].focus();
    }

    const drawRows = () => {
      generating = -1;
      strip.hidden = true;
      strip.replaceChildren();
      const handles = [];
      drawn = stops().map((stop, index) => {
        const count = stops().length;
        const end = index === 0 || index === count - 1;
        const rowId = `${idBase}-${index}`;
        const color = h('input', {type: 'color', className: 'color-input', value: themes.colorToHex(stop.color),
          'aria-label': `${label} color ${index + 1}`});
        const textErrorId = `${rowId}-text-error`;
        const text = h('input', {type: 'text', className: 'color-text', id: `${rowId}-text`, autocomplete: 'off',
          spellcheck: 'false',
          autocapitalize: 'off', value: themes.colorText(stop.color), 'aria-label': `${label} color ${index + 1} RGB`,
          'aria-describedby': textErrorId});
        // Polite, not an alert: it can change on every keystroke.
        const textError = h('p', {className: 'field-error stop-text-error', id: textErrorId, 'aria-live': 'polite',
          hidden: true});
        const showTextError = message => {
          textError.textContent = message;
          textError.hidden = !message;
          text.setAttribute('aria-invalid', String(Boolean(message)));
        };
        color.addEventListener('input', () => {
          stop.color = themes.hexToColor(color.value) || stop.color;
          text.value = themes.colorText(stop.color);
          showTextError('');
          changed();
        });
        // D-026: valid text applies as it is typed; invalid text leaves the color.
        text.addEventListener('input', () => {
          const parsed = themes.parseColorText(text.value);
          if (!parsed) {
            showTextError(`Not a color. ${themes.COLOR_TEXT_HELP}`);
            return;
          }
          showTextError('');
          stop.color = parsed;
          color.value = themes.colorToHex(parsed);
          changed();
        });
        // Leaving or Enter shows the color in its one form, or the color kept.
        const commitText = () => {
          text.value = themes.colorText(stop.color);
          showTextError('');
        };
        text.addEventListener('change', commitText);
        text.addEventListener('keydown', event => {
          if (event.key === 'Enter') {
            event.preventDefault();
            commitText();
          }
        });
        const position = h('input', {type: 'number', className: 'stop-position', min: '0', max: '1', step: '0.01',
          inputMode: 'decimal', value: String(stop.position), 'aria-label': `${label} position ${index + 1}`});
        // The ends are fixed at 0 and 1 (themes/color_stops.py).
        position.readOnly = end;
        position.addEventListener('input', () => {
          stop.position = position.value.trim() === '' ? NaN : Number(position.value);
          changed();
        });
        const drop = h('button', {type: 'button', className: 'icon-button danger-text',
          'aria-label': `Remove ${label.toLowerCase()} color ${index + 1}`}, '✕');
        drop.dataset.off = themes.canRemoveStop(stops(), index) ? '' : '1';
        drop.addEventListener('click', () => {
          setStops(stops().filter((_stop, other) => other !== index));
          renderList();
          changed();
        });

        // D-006: the new point goes beside this one; focus stays on this color's
        // button, which moves down one place when the new point goes before it.
        const derive = (kind, next) => {
          const source = index === count - 1 ? index + 1 : index;
          setStops(themes.deriveStop(stops(), index, next()));
          renderList();
          changed();
          refocus(`${idBase}-${source}-${kind}`, `${idBase}-${source}-text`);
        };
        const copy = h('button', {type: 'button', className: 'button ghost small', id: `${rowId}-copy`,
          'aria-label': `Copy ${label.toLowerCase()} color ${index + 1}`}, 'Copy');
        copy.addEventListener('click', () => derive('copy', () => [...stop.color]));
        const complement = h('button', {type: 'button', className: 'button ghost small', id: `${rowId}-complement`,
          'aria-label': `Add the complement of ${label.toLowerCase()} color ${index + 1}`}, 'Complement');
        complement.addEventListener('click', () => derive('complement', () => themes.complementColor(stop.color)));
        const generate = h('button', {type: 'button', className: 'button ghost small', 'aria-expanded': 'false',
          'aria-controls': `${idBase}-generate`,
          'aria-label': `Generate a theme from ${label.toLowerCase()} color ${index + 1}`}, 'Generate…');
        generate.addEventListener('click', () => setGenerating(generating === index ? -1 : index));

        // D-027: the ends are inert markers; interior stops are sliders.
        const handle = end
          ? h('span', {className: 'stop-handle stop-handle-end', 'aria-hidden': 'true'})
          : h('span', {className: 'stop-handle', role: 'slider', tabindex: '0', 'aria-orientation': 'horizontal',
            'aria-label': `${label} position ${index + 1}`});
        if (!end) {
          handle.addEventListener('keydown', event => {
            if (!canDrag()) return;
            const next = themes.keyPosition(stops(), index, event.key);
            if (next === null) return;
            event.preventDefault();
            if (next !== stop.position) {
              setPosition(index, next);
              changed();
            }
          });
        }
        handles.push(handle);

        const element = h('li', {className: 'stop-row'},
          h('div', {className: 'stop-line'}, color, text, position),
          textError,
          h('div', {className: 'stop-actions'}, copy, complement, generate, drop));
        return {element, handle, position, copy, complement, generate, stop};
      });
      rows.replaceChildren(...drawn.map(item => item.element));
      track.replaceChildren(bar, ...handles);
    };
    drawRows();
    return {
      element: h('div', {className: 'stop-editor'}, track, rows, error, addStop),
      update(message) {
        const list = stops();
        bar.style.background = themes.gradientCss(list);
        error.textContent = message || '';
        error.hidden = !message;
        addStop.dataset.off = list.length >= themes.MAX_STOPS ? '1' : '';
        const usable = canDrag();
        const full = draft.themes.length >= themes.MAX_THEMES;
        drawn.forEach((item, index) => {
          placeHandle(index);
          if (themes.isDraggable(list, index)) {
            // While handles are off the neighbors may not be numbers; 0..1 then.
            const {min, max} = usable ? themes.handleBounds(list, index) : {min: 0, max: 1};
            const now = Number.isFinite(item.stop.position) ? item.stop.position : min;
            item.handle.setAttribute('aria-valuemin', String(min));
            item.handle.setAttribute('aria-valuemax', String(max));
            item.handle.setAttribute('aria-valuenow', String(now));
            item.handle.setAttribute('aria-valuetext', String(now));
            item.handle.setAttribute('aria-disabled', String(!usable));
            item.handle.tabIndex = usable ? 0 : -1;
          }
          const derivable = themes.canDeriveStop(list, index) ? '' : '1';
          item.copy.dataset.off = derivable;
          item.complement.dataset.off = derivable;
          item.generate.dataset.off = full ? '1' : '';
        });
        if (generating >= 0) paintBadges(generating);
        if (generating >= 0 && (full || locked || busy)) setGenerating(-1);
      },
    };
  }

  // ---- One theme ------------------------------------------------------------------

  function themeRow(theme, index) {
    const id = `theme-${number}-${index}`;
    const swatch = h('span', {className: 'theme-swatch', 'aria-hidden': 'true'});
    const title = h('button', {type: 'button', className: 'layer-title', 'aria-expanded': String(open.has(theme)),
      'aria-controls': id});
    const summary = h('span', {className: 'layer-summary'});
    const chevron = h('button', {type: 'button', className: 'icon-button layer-chevron',
      'aria-expanded': String(open.has(theme)), 'aria-controls': id}, open.has(theme) ? '▾' : '▸');
    const del = h('button', {type: 'button', className: 'icon-button danger-text'}, '✕');
    const toggle = () => {
      if (open.has(theme)) open.delete(theme);
      else open.add(theme);
      renderList();
      update();
    };
    title.addEventListener('click', toggle);
    chevron.addEventListener('click', toggle);
    del.addEventListener('click', () => {
      if (!window.confirm(`Delete theme ${themes.nameWithId(theme)}? Layers that use it switch to the default after you save.`)) return;
      draft.themes = draft.themes.filter(other => other !== theme);
      open.delete(theme);
      renderList();
      changed();
    });

    const nameId = `${id}-name`;
    const nameInput = h('input', {type: 'text', id: nameId, autocomplete: 'off', spellcheck: 'false',
      value: theme.display_name, 'aria-describedby': `${nameId}-help ${nameId}-fixed ${nameId}-error`});
    nameInput.addEventListener('input', () => {
      theme.display_name = themes.nameValue(nameInput.value);
      changed();
    });
    const nameError = h('p', {className: 'field-error', id: `${nameId}-error`, role: 'alert', hidden: true});
    const descriptionId = `${id}-description`;
    const descriptionInput = h('input', {type: 'text', id: descriptionId, autocomplete: 'off', value: theme.description});
    descriptionInput.addEventListener('input', () => {
      theme.description = descriptionInput.value;
      changed();
    });
    const descriptionError = h('p', {className: 'field-error', role: 'alert', hidden: true});
    const categoryId = `${id}-category`;
    const categoryInput = h('input', {type: 'text', id: categoryId, autocomplete: 'off', spellcheck: 'false',
      list: categoryListId, value: theme.category});
    categoryInput.addEventListener('input', () => {
      theme.category = categoryInput.value;
      changed();
    });
    const categoryError = h('p', {className: 'field-error', role: 'alert', hidden: true});
    const axisId = `${id}-axis`;
    const axisSelect = h('select', {id: axisId},
      ...themes.AXES.map(axis => h('option', {value: axis}, themes.AXIS_LABELS[axis])));
    axisSelect.value = theme.axis;
    axisSelect.addEventListener('change', () => {
      theme.axis = axisSelect.value;
      changed();
    });

    const main = stopList(() => theme.stops, next => {
      theme.stops = next;
    }, {label: 'Colors', theme, idBase: `${id}-stops`});
    const overflowEditors = theme.overflow.map((_stops, layer) => {
      const editor = stopList(() => theme.overflow[layer], next => {
        theme.overflow[layer] = next;
      }, {label: `Overflow ${layer + 1}`, theme, idBase: `${id}-overflow-${layer}`});
      const drop = h('button', {type: 'button', className: 'button ghost small'}, `Remove overflow ${layer + 1}`);
      drop.addEventListener('click', () => {
        theme.overflow = theme.overflow.filter((_other, other) => other !== layer);
        renderList();
        changed();
      });
      return {editor, element: h('div', {className: 'overflow-list'},
        h('h4', {className: 'field-label'}, `Overflow ${layer + 1}`), editor.element, drop)};
    });
    const addOverflow = h('button', {type: 'button', className: 'button secondary small'}, '+ Add overflow colors');
    addOverflow.addEventListener('click', () => {
      const last = theme.overflow.at(-1) || theme.stops;
      theme.overflow = [...theme.overflow, JSON.parse(JSON.stringify(last))];
      renderList();
      changed();
    });
    const overflowError = h('p', {className: 'field-error', role: 'alert', hidden: true});

    const body = h('div', {className: 'layer-body', id, hidden: !open.has(theme)},
      h('div', {className: 'fields'},
        h('div', {className: 'field'},
          h('div', {className: 'field-head'}, h('label', {className: 'field-label', for: nameId}, 'Name')),
          nameInput,
          h('p', {className: 'field-help', id: `${nameId}-help`},
            `Shown in the Theme list, at most ${themes.MAX_DISPLAY_NAME} characters. Scenes and layers that use this theme keep it when you change the name.`),
          h('p', {className: 'field-help', id: `${nameId}-fixed`}, 'ID, which never changes: ', h('code', {className: 'theme-id'}, theme.name)),
          nameError),
        h('div', {className: 'field'},
          h('div', {className: 'field-head'}, h('label', {className: 'field-label', for: descriptionId}, 'Description')),
          descriptionInput,
          h('p', {className: 'field-help'}, `Optional, at most ${themes.MAX_DESCRIPTION} characters.`),
          descriptionError),
        h('div', {className: 'field'},
          h('div', {className: 'field-head'}, h('label', {className: 'field-label', for: categoryId}, 'Category')),
          categoryInput,
          h('p', {className: 'field-help'},
            `Groups this theme in the Theme list. Pick one or type a new one, at most ${themes.MAX_CATEGORY} characters.`),
          categoryError),
        h('div', {className: 'field'},
          h('div', {className: 'field-head'}, h('label', {className: 'field-label', for: axisId}, 'Colors run')),
          axisSelect,
          h('p', {className: 'field-help'}, 'By height colors each bar from its bottom to the panel top; by column colors the bars from left to right.'))),
      h('h3', {className: 'subsection-title'}, 'Colors'),
      h('p', {className: 'field-help'}, 'Positions run from 0 (the start) to 1 (the end) and must not decrease down the list.'),
      main.element,
      h('h3', {className: 'subsection-title'}, 'Overflow colors'),
      h('p', {className: 'field-help'},
        `For bars taller than the panel. Overflow layer 1 uses the first list and later layers reuse the last; ` +
        `with none, overflow repeats the colors above. At most ${themes.MAX_OVERFLOW}.`),
      ...overflowEditors.map(item => item.element),
      overflowError,
      addOverflow);

    const element = h('li', {className: `layer-row theme-row${open.has(theme) ? ' open' : ''}`},
      h('div', {className: 'layer-line'}, swatch, title, chevron),
      h('div', {className: 'layer-line layer-line-secondary'}, summary, del),
      body);

    return {
      element,
      focusName() {
        nameInput.focus();
      },
      update() {
        const name = themes.displayName(theme);
        title.textContent = name;
        chevron.setAttribute('aria-label', `${open.has(theme) ? 'Close' : 'Open'} ${name}`);
        del.setAttribute('aria-label', `Delete ${themes.nameWithId(theme)}`);
        swatch.style.background = themes.gradientCss(theme.stops);
        const overflow = theme.overflow.length ? ` · ${theme.overflow.length} overflow` : '';
        const category = themes.categoryLabel(themes.categoryValue(theme.category) || 'custom');
        summary.textContent = `${category} · ${theme.axis === 'height' ? 'by height' : 'by column'} · ` +
          `${theme.stops.length} colors${overflow}${name === theme.name ? '' : ` · ${theme.name}`}`;
        const rowErrors = Object.keys(errors).filter(key => key === String(index) || key.startsWith(`${index}.`));
        element.classList.toggle('has-error', rowErrors.length > 0);
        nameError.textContent = errors[`${index}.name`] || '';
        nameError.hidden = !errors[`${index}.name`];
        nameInput.setAttribute('aria-invalid', String(Boolean(errors[`${index}.name`])));
        descriptionError.textContent = errors[`${index}.description`] || '';
        descriptionError.hidden = !errors[`${index}.description`];
        categoryError.textContent = errors[`${index}.category`] || '';
        categoryError.hidden = !errors[`${index}.category`];
        categoryInput.setAttribute('aria-invalid', String(Boolean(errors[`${index}.category`])));
        main.update(errors[`${index}.stops`]);
        overflowEditors.forEach((item, layer) => item.editor.update(errors[`${index}.overflow.${layer}`]));
        overflowError.textContent = errors[`${index}.overflow`] || '';
        overflowError.hidden = !errors[`${index}.overflow`];
        addOverflow.dataset.off = theme.overflow.length >= themes.MAX_OVERFLOW ? '1' : '';
      },
    };
  }

  let rows = [];

  function renderList() {
    rows = draft.themes.map(themeRow);
    list.replaceChildren(...rows.map(row => row.element));
  }

  function addTheme(theme) {
    if (draft.themes.length >= themes.MAX_THEMES) return;
    setStartOpen(false);
    draft.themes = [...draft.themes, theme];
    open.add(theme);
    renderList();
    changed();
    rows.at(-1)?.element.scrollIntoView({block: 'nearest'});
    // The panel that held focus is gone; the new theme's name is the next edit.
    rows.at(-1)?.focusName();
  }

  // ---- New theme: blank or a copy (D-009, D-023) -----------------------------------

  let startDisclosures = null;

  function renderStart() {
    const {sources, excluded} = themes.themeSources(builtinThemes?.() || [], draft.themes);
    const blank = h('button', {type: 'button', className: 'button secondary small'}, 'Blank theme');
    blank.addEventListener('click', () => addTheme(themes.newTheme(draft.themes)));
    const groups = themes.groupThemes(sources);
    const disclosures = categoryDisclosures(groups, source => {
      const button = h('button', {type: 'button', className: 'theme-choice theme-source',
        'aria-label': `Copy ${themes.nameWithId(source)}`},
      badgeTile(source.badge),
      h('span', {className: 'theme-choice-text'},
        h('span', {className: 'theme-choice-name'}, source.display_name),
        source.description ? h('span', {className: 'theme-choice-help'}, source.description) : null,
        source.display_name !== source.name ? h('span', {className: 'theme-choice-help theme-id'}, source.name) : null));
      button.addEventListener('click', () => addTheme(themes.copyTheme(source, draft.themes)));
      return button;
    }, {label: 'Themes to copy'});
    startDisclosures?.dispose();
    startDisclosures = disclosures;
    const note = themes.excludedNote(excluded);
    const cancel = h('button', {type: 'button', className: 'button ghost small'}, 'Cancel');
    cancel.addEventListener('click', () => {
      setStartOpen(false);
      add.focus();
    });
    startPanel.replaceChildren(
      h('h3', {className: 'subsection-title'}, 'Start a new theme'),
      blank,
      groups.length ? h('p', {className: 'field-help'}, 'Or copy one. The copy is a separate theme you can change.') : null,
      groups.length ? disclosures.element : null,
      note ? h('p', {className: 'field-help theme-excluded'}, note) : null,
      cancel);
    for (const control of startPanel.querySelectorAll('button')) control.disabled = locked || busy;
  }

  function setStartOpen(next) {
    const opening = Boolean(next) && draft.themes.length < themes.MAX_THEMES && !locked && !busy;
    if (opening) renderStart();
    startPanel.hidden = !opening;
    add.setAttribute('aria-expanded', String(opening));
  }

  // D-024: the Category suggestions are the headings the Theme picker shows (the
  // built-ins, a run's loaded custom themes, the saved themes); a draft's own
  // typing doesn't suggest itself.
  function updateSuggestions() {
    const labels = themes.categorySuggestions([
      ...(pickerThemes?.() || builtinThemes?.() || []), ...themes.editable(saved).themes]);
    const text = JSON.stringify(labels);
    if (text === suggestionText) return;
    suggestionText = text;
    categoryList.replaceChildren(...labels.map(label => h('option', {value: label})));
  }

  function changeCount() {
    return themes.changedThemeCount(draft, saved);
  }

  function update() {
    errors = themes.themeErrors(draft);
    for (const row of rows) row.update();
    empty.hidden = draft.themes.length > 0;
    documentError.textContent = errors.document || '';
    documentError.hidden = !errors.document;
    const count = changeCount();
    const problems = Object.keys(errors).length;
    status.textContent = locked ? '' : problems ? 'Fix the marked fields to save.'
      : count ? `${count} unsaved ${count === 1 ? 'theme' : 'themes'}` : 'Saved';
    add.dataset.off = draft.themes.length >= themes.MAX_THEMES ? '1' : '';
    save.dataset.off = count === 0 || problems > 0 ? '1' : '';
    discard.dataset.off = count === 0 ? '1' : '';
    for (const control of controls()) control.disabled = locked || busy || control.dataset.off === '1';
    remove.disabled = busy;
    if (!startPanel.hidden && (locked || busy || draft.themes.length >= themes.MAX_THEMES)) setStartOpen(false);
    updateSuggestions();
  }

  renderList();
  update();

  return {
    element,
    banner,
    selfSaving: true,
    read() {
      return {document: JSON.parse(JSON.stringify(themes.savedDocument(draft))), errors: {...errors}};
    },
    write(document) {
      // Themes stay open by their place in the list (a save or a reload makes new objects).
      const openIndexes = draft.themes.map((theme, index) => (open.has(theme) ? index : -1)).filter(index => index >= 0);
      draft = themes.editable(document);
      saved = document;
      open = new Set(openIndexes.map(index => draft.themes[index]).filter(Boolean));
      renderList();
      update();
      if (!startPanel.hidden) renderStart();
    },
    // program.js passes the saved document each redraw; edits are counted against it.
    setSaved(document) {
      saved = document;
      update();
    },
    changeCount,
    setState() {
      // The generic editor's slot markers; this section marks its own state.
    },
    setDisabled({editing, busy: next}) {
      locked = editing;
      busy = next;
      update();
    },
    // A saved file the program can't use (D-047): say so and offer removal.
    setUnusable(error) {
      const sentence = error ? error.charAt(0).toUpperCase() + error.slice(1) : '';
      note.textContent = error
        ? `${sentence}. Launches use no custom themes until the saved file is removed.`
        : '';
      note.hidden = !error;
      remove.hidden = !error;
      intro.hidden = Boolean(error);
    },
  };
}
