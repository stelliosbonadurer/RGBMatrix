// Quick Change: a line for each visible layer with a theme, whose picker changes it. The Music
// FFT page draws it over its draft, the Color Driver page over the running layers. What it
// lists is programs/fft_colors.js layerThemes.

import {createThemePicker} from './fft_theme_picker.js';
import {h} from './ui.js';

// `choices(layerType)` and `metadata(layerType)` describe the themes; `pick(item, theme)` is
// a choice made here.
export function createQuickChange({choices, metadata, pick}) {
  const element = h('div', {className: 'fields quick-colors'});
  const pickers = new Map(); // `${uid} ${field}` -> its picker
  let shown = new Map(); // the same keys -> the item it shows

  return {
    element,

    // `items`: layerThemes', each maybe with `changed` and `disabled`.
    draw(items) {
      shown = new Map(items.map(item => [`${item.uid} ${item.layerType} ${item.field}`, item]));
      for (const key of [...pickers.keys()]) if (!shown.has(key)) pickers.delete(key);
      for (const [key, item] of shown) {
        if (!pickers.has(key)) {
          pickers.set(key, createThemePicker(
            {name: `quick_${item.field}`, label: item.label, type: 'enum', choices: choices(item.layerType)},
            item.theme, {
              onInput: () => pick(shown.get(key), pickers.get(key).input.value),
              metadata: () => metadata(item.layerType),
            }));
        }
        const picker = pickers.get(key);
        picker.element.querySelector('.field-label').textContent = item.label;
        picker.write(item.theme);
        picker.setChanged(Boolean(item.changed));
        picker.setHelp(item.note);
        picker.setDisabled(Boolean(item.disabled));
      }
      // Moved only when the list changed, so an open picker keeps its focus.
      const lines = [...shown.keys()].map(key => pickers.get(key).element);
      if (lines.length !== element.children.length || lines.some((line, index) => line !== element.children[index])) {
        element.replaceChildren(...lines);
      }
    },

    // After a change of the metadata, such as the shared colors'.
    redraw() {
      for (const picker of pickers.values()) picker.redraw();
    },

    // After a change of the choices; the next draw makes the pickers again.
    clear() {
      pickers.clear();
    },
  };
}
