// The Color Driver page's part for the music (ADR-0017, ADR-0018): how far it moves the colors,
// by what, and whether they come back, two meters of what is heard, and Freeze. color_driver.js says what the FFT reported and
// sends the changes. No math of the wheel here.

import {musicReach} from './programs/fft_colors.js';
import {h} from './ui.js';

const $ = id => document.getElementById(id);
// The changes with the whole effect, as in core/color_motion.py: a meter is full there.
const FULL = {loudness: 6, tone: 0.5};
const GLIDE_MS = 200; // from one report's shift to the next
const NONE = {hue: 0, strength: 0};
const NEAR = {hue: 0.3, strength: 0.004};
const FULL_STRENGTH = 0.95;
// What moves the colors, by the names in the page: [its setting, whether it comes back].
const PARTS = {
  loudness: ['music_loudness', 'music_loudness_returns'],
  tone: ['music_tone', 'music_tone_returns'],
  moments: ['music_moments', 'music_moments_return'],
};
const BEAT_RATES = [0.5, 1, 2]; // how the page can correct the tempo
const BLINK_MS = 350; // the dot blinks at most this often
const DRIFT_SPEEDS = [1, 2, 3, 4, 6, 9, 12, 18, 24, 36, 60]; // degrees a second
const DRIFT_WAITS = [1, 2, 3, 4, 5, 8, 10, 15, 20, 30, 45, 60, 90, 120, 180, 300]; // seconds
const spanOf = seconds => (seconds < 90 ? `${Math.round(seconds)} s` : `${Math.round(seconds / 6) / 10} min`);
const METERS = ['loudness', 'tone'];
const radios = name => document.querySelectorAll(`#music input[name="${name}"]`);
const pick = (name, value) => radios(name).forEach(input => { input.checked = input.value === value; });
const ago = seconds => (seconds < 60 ? `${Math.round(seconds)} s` : `${Math.round(seconds / 60)} min`);

// What a big moment does, for the scheme that is set.
const MOMENTS = {
  turn: scheme => (scheme === 'free' ? 'As the scheme is Free, each color jumps to a place of its own on the wheel.'
    : 'All the colors jump round the wheel together, either way.'),
  scheme: scheme => (scheme === 'free' ? 'New colors, each from anywhere on the wheel, as the scheme is Free.' : 'New colors that fit the scheme.'),
  random: () => 'Any colors at all, each by itself. With Stay the scheme becomes Free.',
  moods: () => 'One of the moods marked here, by chance, but never the same twice in a row. It takes only their colors: Follow the music stays as you set it.',
};

const HUES = {
  tone: 'Bright sound turns the colors toward orange, dark sound toward blue.',
  notes: 'Toward the color of the strongest note, the same colors as in the theme notes. With Stay, on from note to note round the wheel.',
};

// `change(colors, wait)` sends the settings, `freeze(on)` and `countBeat(rate)` the commands. `allMoods()` are the ones that
// big moments can go to.
export function createMusic({change, freeze, countBeat, allMoods}) {
  const slider = $('music-influence');
  const time = $('music-return');
  const wait = 200; // a slider may still be moving
  let colors = null;
  let report = null;
  let shift = NONE; // on its way to the report's
  let glidedAt = 0;

  for (const [input, setting, scale] of [[slider, 'music_influence', 100], [time, 'music_return_seconds', 1],
    [$('music-beat-amount'), 'music_beat_amount', 100], [$('music-beat-delay'), 'music_beat_delay_ms', 1]]) {
    let from = 0; // before a touch
    input.addEventListener('input', () => change({[setting]: Number(input.value) / scale}, wait));
    input.addEventListener('pointerdown', () => { from = colors?.[setting] ?? 0; });
    // A swipe that scrolls the page may have moved it first: then it goes back.
    input.addEventListener('pointercancel', () => {
      if (colors && colors[setting] !== from) change({[setting]: from}, wait);
    });
  }
  for (const [name, [setting, returns]] of Object.entries(PARTS)) {
    $(`music-${name}`).addEventListener('change', ({target}) => change({[setting]: target.checked}, 0));
    for (const input of radios(`${name}-after`)) {
      input.addEventListener('change', () => change({[returns]: input.value === 'returns'}, 0));
    }
  }
  for (const input of radios('hue-by')) input.addEventListener('change', () => change({music_hue: input.value}, 0));
  for (const input of radios('moments-to')) {
    input.addEventListener('change', () => change({music_moments_to: input.value,
      ...(input.value === 'moods' && !colors.music_moods.length ? {music_moods: allMoods()} : {})}, 0));
  }
  for (const [id, setting] of [['music-beat', 'music_beat'], ['music-moments-beat', 'music_moments_on_beat']]) {
    $(id).addEventListener('change', ({target}) => change({[setting]: target.checked}, 0));
  }
  for (const input of radios('beat-moves')) input.addEventListener('change', () => change({music_beat_moves: input.value}, 0));
  const rateBy = step => BEAT_RATES[BEAT_RATES.indexOf(report?.beat?.rate) + step];
  for (const [id, step] of [['music-beat-half', -1], ['music-beat-double', 1]]) {
    $(id).addEventListener('click', () => countBeat(rateBy(step)));
  }
  $('freeze').addEventListener('click', () => freeze(!report.frozen));

  // Each slider goes over its list, as a few seconds matter more among the short times.
  const DRIFT_SLIDERS = [['drift-speed', 'drift_speed', DRIFT_SPEEDS], ['drift-wait', 'drift_jump_seconds', DRIFT_WAITS]];
  for (const input of document.querySelectorAll('input[name="drift"]')) {
    input.addEventListener('change', () => change({drift: input.value}, 0));
  }
  for (const [id, setting, values] of DRIFT_SLIDERS) {
    $(id).max = String(values.length - 1);
    $(id).addEventListener('input', ({target}) => change({[setting]: values[Number(target.value)]}, wait));
  }
  $('drift-random').addEventListener('change', ({target}) => change({drift_jump_random: target.checked}, 0));

  function drawDrift() {
    for (const input of document.querySelectorAll('input[name="drift"]')) input.checked = input.value === colors.drift;
    $('drift-wander').hidden = colors.drift !== 'wander';
    $('drift-jump').hidden = colors.drift !== 'jump';
    for (const [id, setting, values] of DRIFT_SLIDERS) {
      const near = values.reduce((best, one) => (Math.abs(one - colors[setting]) < Math.abs(best - colors[setting]) ? one : best));
      $(id).value = String(values.indexOf(near));
    }
    const [speed, seconds] = [colors.drift_speed, colors.drift_jump_seconds];
    $('drift-speed-value').textContent = `${Math.round(speed * 10) / 10}° a second, once round in ${spanOf(360 / speed)}`;
    $('drift-wait-value').textContent = `${colors.drift_jump_random ? 'up to ' : ''}${spanOf(seconds)}`;
    $('drift-random').checked = colors.drift_jump_random;
  }

  const isOn = () => report?.source === 'map' && (colors.music_influence > 0 || colors.drift !== 'off' || report.frozen);
  const target = () => (isOn() ? report.shift : NONE);
  const far = name => Math.abs(target()[name] - shift[name]) > NEAR[name];
  const gliding = () => far('hue') || far('strength');

  // What the slider means, with the numbers for where it is.
  let reachShown = '';
  function drawReach(usable) {
    const lines = usable ? musicReach({...colors, scheme: report.look.scheme}) : [];
    const share = `${Math.round(colors.music_influence * 100)} %`;
    const lead = lines.length ? `How far the music may move the colors from the ones you picked. At ${share}:`
      : usable && !colors.music_influence ? 'Off: the colors stay as you picked them. Further right, the music moves them further.'
        : 'How far the music may move the colors from the ones you picked.';
    const key = JSON.stringify([lead, lines]);
    if (key === reachShown) return;
    reachShown = key;
    $('music-reach-lead').textContent = lead;
    $('music-reach').hidden = !lines.length;
    $('music-reach').replaceChildren(...lines.map(([name, text]) => h('li', {}, h('b', {}, `${name}:`), ` ${text}`)));
  }

  function drawMeter(name, heard) {
    const part = heard ? Math.max(-1, Math.min(1, heard[name] / FULL[name])) : 0;
    const {style} = $(`music-${name}-meter`).firstElementChild;
    style.left = `${50 + Math.min(0, part) * 50}%`;
    style.width = `${Math.abs(part) * 50}%`;
  }

  // The dot blinks on the beat between two reports too: each says when the next one comes.
  let blinkTimer = null;
  let blinkedAt = 0;
  function blink(period) {
    const now = performance.now();
    if (now - blinkedAt >= Math.max(BLINK_MS, period / 2)) {
      blinkedAt = now;
      $('music-beat-dot').animate([{opacity: 1}, {opacity: 0.2}], {duration: 300, easing: 'ease-out'});
    }
    blinkTimer = setTimeout(blink, period, period);
  }

  function drawBeat(isUsed) {
    const {beat} = report;
    clearTimeout(blinkTimer);
    $('music-tempo').hidden = !isUsed || !beat;
    for (const input of [...radios('beat-moves'), $('music-beat-amount')]) input.disabled = !colors.music_beat;
    $('music-beat').checked = colors.music_beat;
    pick('beat-moves', colors.music_beat_moves);
    $('music-beat-amount').value = String(Math.round(colors.music_beat_amount * 100));
    $('music-beat-amount-value').textContent = `${Math.round(colors.music_beat_amount * 100)} %`;
    const delay = Math.round(colors.music_beat_delay_ms);
    $('music-beat-delay').value = String(delay);
    $('music-beat-delay').disabled = !beat;
    $('music-beat-delay-value').textContent = delay ? `${Math.abs(delay)} ms ${delay < 0 ? 'earlier' : 'later'}` : 'on the beat';
    $('music-moments-beat').checked = colors.music_moments_on_beat;
    $('music-moments-beat').disabled = !colors.music_moments;
    if (!isUsed || !beat) return;
    $('music-bpm').textContent = beat.bpm ? `${Math.round(beat.bpm)} BPM` : report.heard ? 'Listening for a beat' : '';
    $('music-beat-half').disabled = !beat.bpm || !rateBy(-1);
    $('music-beat-double').disabled = !beat.bpm || !rateBy(1);
    if (beat.bpm && !document.hidden) blinkTimer = setTimeout(blink, beat.next * 1000, 60000 / beat.bpm);
  }

  // What to know about it now, or nothing.
  function note() {
    if (report.source !== 'map') return 'The music can move the colors when Color 1 comes from the wheel.';
    if (!colors.music_influence) return '';
    if (!colors.music_beat && !Object.values(PARTS).some(([setting]) => colors[setting])) return 'Turn on Loudness, Hue, Beat, or Big moments, or the music moves nothing.';
    if (!report.heard) return 'No layer that shows has one of the Mood Colors, so there is nothing to move.';
    return '';
  }

  return {
    isOn,
    isMoving: () => Boolean(report?.heard) || isOn(),
    gliding,
    // Where the shift is now, between two reports.
    shiftNow() {
      const now = performance.now();
      const part = 1 - Math.exp((glidedAt - now) / GLIDE_MS);
      glidedAt = now;
      const to = target();
      // The same hue a whole turn away: nothing moved.
      const turns = Math.round((to.hue - shift.hue) / 360);
      if (turns) shift = {...shift, hue: shift.hue + 360 * turns};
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
      drawReach(usable);
      time.value = String(Math.round(colors.music_return_seconds));
      $('music-return-value').textContent = `${time.value} s`;
      // Toward notes, the hue comes back when the music stops.
      time.disabled = !Object.entries(PARTS).some(([name, [setting, returns]]) =>
        colors[setting] && colors[returns] && !(name === 'tone' && colors.music_hue === 'notes'));
      $('music-hint').textContent = usable ? $('music-influence-value').textContent : '';
      const isUsed = usable && colors.music_influence > 0;
      $('music-parts').hidden = $('music-after-help').hidden = !isUsed;
      for (const [name, [setting, returns]] of Object.entries(PARTS)) {
        $(`music-${name}`).checked = colors[setting];
        pick(`${name}-after`, colors[returns] ? 'returns' : 'stays');
        for (const input of radios(`${name}-after`)) input.disabled = !colors[setting];
      }
      for (const name of METERS) {
        $(`music-${name}-meter`).classList.toggle('idle', !colors[PARTS[name][0]]);
        drawMeter(name, report.heard);
      }
      pick('hue-by', colors.music_hue);
      for (const input of radios('hue-by')) input.disabled = !colors.music_tone;
      $('music-by-tone').hidden = colors.music_hue !== 'tone';
      $('music-hue-help').textContent = HUES[colors.music_hue];
      drawBeat(isUsed);
      drawDrift();
      const to = colors.music_moments_to;
      pick('moments-to', to);
      for (const input of radios('moments-to')) input.disabled = !colors.music_moments;
      $('music-moments-help').textContent = MOMENTS[to](report.look.scheme);
      $('music-moods').hidden = to !== 'moods';
      $('music-moment').textContent = !colors.music_moments ? '' : report.moment === null ? 'None yet.'
        : `The last one: ${ago(report.moment)} ago${report.mood ? `, to ${report.mood}` : ''}.`;
      $('music-full').hidden = strength < FULL_STRENGTH;
      $('music-note').textContent = note();
      $('music-note').hidden = !note();
      $('freeze').hidden = !isOn();
      $('freeze').setAttribute('aria-pressed', String(report.frozen));
      $('freeze').textContent = report.frozen ? 'Frozen' : 'Freeze';
    },
  };
}
