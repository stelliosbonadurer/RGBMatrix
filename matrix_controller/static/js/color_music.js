// The Color Driver page's part for the music (ADR-0017): how far it moves the colors and by
// what, two meters of what is heard, and Freeze. color_driver.js says what the FFT reported and
// sends the changes. No math of the wheel here.

const $ = id => document.getElementById(id);
// The changes with the whole effect, as in core/color_motion.py: a meter is full there.
const FULL = {loudness: 6, tone: 0.5};
const GLIDE_MS = 200; // from one report's shift to the next
const NONE = {hue: 0, strength: 0};
const NEAR = {hue: 0.3, strength: 0.004};
const FULL_STRENGTH = 0.95;

// `change(colors, wait)` sends the settings, `freeze(on)` the command.
export function createMusic({change, freeze}) {
  const slider = $('music-influence');
  const wait = 200; // the slider may still be moving
  let colors = null;
  let report = null;
  let from = 0; // the slider before a touch
  let shift = NONE; // on its way to the report's
  let glidedAt = 0;

  slider.addEventListener('input', () => change({music_influence: Number(slider.value) / 100}, wait));
  slider.addEventListener('pointerdown', () => { from = colors?.music_influence ?? 0; });
  // A swipe that scrolls the page may have moved it first: then it goes back.
  slider.addEventListener('pointercancel', () => {
    if (colors && colors.music_influence !== from) change({music_influence: from}, wait);
  });
  for (const name of ['loudness', 'tone']) {
    $(`music-${name}`).addEventListener('change', ({target}) => change({[`music_${name}`]: target.checked}, 0));
  }
  $('freeze').addEventListener('click', () => freeze(!report.frozen));

  const isOn = () => report?.source === 'map' && (colors.music_influence > 0 || report.frozen);
  const target = () => (isOn() ? report.shift : NONE);
  const far = name => Math.abs(target()[name] - shift[name]) > NEAR[name];
  const gliding = () => far('hue') || far('strength');

  function drawMeter(name, heard) {
    const part = heard ? Math.max(-1, Math.min(1, heard[name] / FULL[name])) : 0;
    const {style} = $(`music-${name}-meter`).firstElementChild;
    style.left = `${50 + Math.min(0, part) * 50}%`;
    style.width = `${Math.abs(part) * 50}%`;
  }

  // What to know about it now, or nothing.
  function note() {
    if (report.source !== 'map') return 'The music can move the colors when Color 1 comes from the wheel.';
    if (!colors.music_influence) return '';
    if (!colors.music_loudness && !colors.music_tone) return 'Turn on Loudness or Tone, or the music moves nothing.';
    if (!report.heard) return 'No layer that shows has one of the display colors, so there is nothing to move.';
    return '';
  }

  return {
    isOn,
    isListening: () => Boolean(report?.heard),
    gliding,
    // Where the shift is now, between two reports.
    shiftNow() {
      const now = performance.now();
      const part = 1 - Math.exp((glidedAt - now) / GLIDE_MS);
      glidedAt = now;
      const to = target();
      shift = gliding() ? {hue: shift.hue + (to.hue - shift.hue) * part,
        strength: shift.strength + (to.strength - shift.strength) * part} : to;
      return shift;
    },
    // `strength` is Color 1's, as it was set.
    draw(nextColors, nextReport, strength) {
      [colors, report] = [nextColors, nextReport];
      const usable = report.source === 'map';
      slider.disabled = !usable;
      slider.value = String(Math.round(colors.music_influence * 100));
      $('music-influence-value').textContent = Number(slider.value) ? `${slider.value} %` : 'off';
      const isUsed = usable && colors.music_influence > 0;
      $('music-parts').hidden = !isUsed;
      for (const name of ['loudness', 'tone']) {
        $(`music-${name}`).checked = colors[`music_${name}`];
        $(`music-${name}-meter`).classList.toggle('idle', !colors[`music_${name}`]);
        drawMeter(name, report.heard);
      }
      $('music-full').hidden = strength < FULL_STRENGTH;
      $('music-note').textContent = note();
      $('music-note').hidden = !note();
      $('freeze').hidden = !isOn();
      $('freeze').setAttribute('aria-pressed', String(report.frozen));
      $('freeze').textContent = report.frozen ? 'Frozen. Let the music move them' : 'Freeze the colors here';
    },
  };
}
