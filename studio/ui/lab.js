// The Lab: one clip, two analyzer pipelines, and one position in the clip for everything.

import {decode, record} from './audio.js';
import {BANDS, Results, clock, matchHits, unpack} from './lab_data.js';
import {
  GUTTER, ROWS, SERIES, drawBars, drawBuffer, drawOverview, drawSignals, drawSpectrum, drawTimeline, drawTimelineTop,
  legendItems, rowAt,
} from './lab_draw.js';

const $ = id => document.getElementById(id);
const KEYS = ['a', 'b'];
const MAX_SECONDS = 30 * 60;
const NAMES = {
  analysis_method: ['Analysis', {overlapping: 'Overlapping windows', separate: 'Separate windows', per_frequency: 'Window per frequency'}],
  analysis_window: ['Window (samples)', {}],
  analysis_step: ['Step (samples)', {}],
  window_cycles: ['Detail against speed', {8: 'Faster (8 cycles)', 16: 'Balanced (16)', 32: 'More detail (32)'}],
};
// Settings that change nothing with the chosen method.
const NEEDS_METHOD = {
  analysis_window: method => method !== 'per_frequency',
  analysis_step: method => method !== 'separate',
  window_cycles: method => method === 'per_frequency',
};
const START = {
  a: {version: 'here', analyzer: {}, layer: {}, structure: null},
  b: {version: 'here', analyzer: {analysis_method: 'per_frequency'}, layer: {}, structure: null},
};

const inflate = async buffer => new Uint8Array(
  await new Response(new Blob([buffer]).stream().pipeThrough(new DecompressionStream('deflate'))).arrayBuffer(),
);

// A field's `shown_when`, as the phone's page reads it (programs/fft.js, conditionHolds).
function holds(condition, values) {
  const is = value => values[condition.field] === value;
  return (condition.except ? !condition.except.some(is) : (condition.values || []).some(is))
    || Boolean(condition.or && holds(condition.or, values));
}

class Pipeline {
  constructor(key, lab) {
    this.key = key;
    this.lab = lab;
    this.config = {...structuredClone(START[key]), ...lab.saved[key]};
    this.connection = null;
    this.about = null; // what `describe` said
    this.results = null;
    this.run = 0;
    this.error = null;
    this.contents = null;
    this.asked = null; // the point the last contents request was for
    this.waiting = false;
    this.pictures = new Map(); // inflated chunks, newest last
    this.root = $(`pipeline-${key}`);
    this.root.append($('pipeline-template').content.cloneNode(true));
    this.find('.badge').textContent = key.toUpperCase();
    this.find('.copy').textContent = key === 'a' ? 'Copy to B' : 'Copy to A';
    this.find('.version').onchange = event => { this.config.version = event.target.value; this.open(); };
    this.find('.again').onclick = () => this.open();
    this.find('.copy').onclick = () => lab.copy(this);
    this.find('.reset').onclick = () => { this.config = {...structuredClone(START.a), version: this.config.version}; this.changed(); };
    this.find('.take').onclick = () => this.takeLayers();
  }

  find(selector) { return this.root.querySelector(selector); }

  // A new process or worker, so the code is read again.
  open() {
    this.connection?.close();
    this.about = this.results = this.contents = null;
    this.waiting = false;
    this.error = null;
    this.lab.save();
    this.connection = this.lab.backend.lab.open(this.config.version, (header, payload) => this.receive(header, payload));
    this.connection.send({type: 'describe'});
    this.showState();
    this.lab.dataChanged();
  }

  receive(header, payload) {
    if (header.type === 'status') { this.note = header.text; this.showState(); return; }
    if (header.type === 'describe') {
      this.about = header;
      this.note = null;
      this.title();
      this.drawFields();
      if (this.key === 'a' && !this.lab.clip) this.connection.send({type: 'test-clip'});
      this.start();
      return;
    }
    if (header.type === 'test-clip') { this.lab.testClip(new Float32Array(payload), header); return; }
    if (header.type === 'error') {
      if (header.run && header.run !== this.run) return;
      this.error = header.message;
      this.waiting = false;
      this.showState();
      this.lab.dataChanged();
      return;
    }
    if (header.run !== this.run) return; // from a run that has been replaced
    if (header.type === 'started') this.results = new Results(header, this.lab.clip.samples.length);
    else if (header.type === 'steps') this.results.addSteps(payload, header.count);
    else if (header.type === 'frames') {
      this.results.chunks.set(header.first / this.results.info.frames_per_chunk, payload);
      this.results.frames = header.first + header.count;
    } else if (header.type === 'contents') {
      this.waiting = false;
      this.contents = {
        ...header, samples: unpack(header.samples), shape: unpack(header.shape), floor: unpack(header.floor_db),
        level: header.level_db && unpack(header.level_db), spectrum: header.spectrum_db && unpack(header.spectrum_db),
      };
      this.lab.viewChanged();
      return;
    } else {
      this.results.until = header.until;
      this.results.done = header.type === 'done';
      this.results.renderMs = header.render_ms;
    }
    this.showState();
    this.lab.dataChanged();
  }

  start() {
    const {clip} = this.lab;
    if (!clip || !this.about || !clip.sent) return;
    this.run += 1;
    this.results = this.contents = this.error = null;
    this.waiting = false;
    this.asked = null;
    this.pictures.clear();
    const {analyzer, layer, structure} = this.config;
    this.connection.send({type: 'run', job: {id: this.run, sample_rate: clip.rate, analyzer, layer, structure}});
    this.showState();
    this.lab.dataChanged();
  }

  changed() {
    this.lab.save();
    this.title();
    this.drawFields();
    this.start();
  }

  value(name) {
    return this.config.analyzer[name] ?? this.about?.analyzer.find(each => each.name === name)?.default;
  }

  title() {
    const method = this.value('analysis_method');
    const label = NAMES.analysis_method[1][method] || method || '';
    this.find('.title').textContent = method === 'per_frequency'
      ? `${label}, ${this.value('window_cycles')} cycles` : `${label}, ${this.value('analysis_window')} samples`;
  }

  showState() {
    const state = this.find('.state');
    const {results} = this;
    state.classList.toggle('error', Boolean(this.error));
    if (this.error) state.textContent = this.error;
    else if (!this.about) state.textContent = this.note || 'Starting…';
    else if (!results) state.textContent = this.lab.clip ? 'Starting…' : 'No clip yet';
    else if (!results.done) state.textContent = `Analyzed ${clock(results.until, 0)} of ${clock(this.lab.clip.seconds, 0)}`;
    else state.textContent = `${results.count.toLocaleString()} analyses`;
  }

  // -- settings ------------------------------------------------------------------
  drawFields() {
    const order = Object.keys(NAMES);
    const analyzer = [...this.about.analyzer].sort((x, y) => order.indexOf(x.name) - order.indexOf(y.name)).map(each => {
      const [label, names] = NAMES[each.name] || [each.name, {}];
      return this.field(
        {name: each.name, label, type: 'choice', choices: each.choices, choice_labels: names, help: each.help},
        this.value(each.name), value => { this.config.analyzer[each.name] = value; },
        !(NEEDS_METHOD[each.name]?.(this.value('analysis_method')) ?? true),
      );
    });
    this.find('.analyzer').replaceChildren(...analyzer);

    const base = this.config.structure?.layers.find(each => each.layer_type === 'current-bars')?.settings;
    const values = {...this.about.defaults, ...base, ...this.config.layer};
    const shown = (this.about.layer.fields || []).filter(each =>
      ['choice', 'number', 'integer', 'boolean'].includes(each.type)
      && (!each.shown_when || holds(each.shown_when, values)));
    const make = each => this.field(each, values[each.name], value => { this.config.layer[each.name] = value; });
    this.find('.range').replaceChildren(...shown.filter(each => each.group === 'range').map(make));
    const more = [];
    for (const group of this.about.layer.groups || []) {
      const fields = shown.filter(each => each.group === group.id && group.id !== 'range');
      if (!fields.length) continue;
      const heading = document.createElement('h3');
      heading.textContent = group.id === 'analysis' ? "This layer's own analysis" : group.label;
      more.push(heading, ...fields.map(make));
    }
    this.find('.more-fields').replaceChildren(...more);
    const layers = this.config.structure?.layers.length;
    this.find('.structure').textContent = layers ? `Showing the Screen's ${layers} layer${layers > 1 ? 's' : ''}` : '';
  }

  field(spec, value, set, disabled = false) {
    const box = document.createElement('div');
    const label = document.createElement('label');
    const id = `${this.key}-${spec.name}-${spec.group || 'launch'}`;
    label.htmlFor = id;
    label.textContent = spec.label;
    box.className = 'field';
    box.title = spec.help || '';
    let input;
    if (spec.type === 'choice') {
      input = document.createElement('select');
      input.append(...spec.choices.map(each => new Option(spec.choice_labels?.[each] || String(each).replaceAll('_', ' '), each)));
      input.value = value;
      input.onchange = () => { set(spec.choices[input.selectedIndex]); this.changed(); };
    } else {
      input = document.createElement('input');
      if (spec.type === 'boolean') {
        input.type = 'checkbox';
        input.checked = value;
        box.classList.add('check');
        input.onchange = () => { set(input.checked); this.changed(); };
      } else {
        input.type = 'number';
        Object.assign(input, {min: spec.min, max: spec.max, step: spec.type === 'integer' ? 1 : 'any', value});
        input.onchange = () => {
          const number = Number(input.value);
          if (input.value === '' || !input.checkValidity()) { input.reportValidity(); return; }
          set(number);
          this.changed();
        };
      }
    }
    input.id = id;
    input.disabled = disabled;
    box.append(...(spec.type === 'boolean' ? [input, label] : [label, input]));
    return box;
  }

  async takeLayers() {
    const reply = await fetch('/api/v1/runtime').then(each => each.json()).catch(() => null);
    const structure = reply?.structure;
    if (!structure?.layers) { this.lab.say('Start Evolvi Music on the Screen first.', true); return; }
    this.config.structure = {layers: structure.layers, colors: structure.colors};
    this.config.layer = {};
    this.lab.say('');
    this.changed();
  }

  // -- pictures --------------------------------------------------------------------
  async picture(frame) {
    const {results} = this;
    const size = results.info.frames_per_chunk;
    const number = Math.floor(frame / size);
    let chunk = this.pictures.get(number);
    if (!chunk) {
      const packed = results.chunks.get(number);
      if (!packed) return null;
      chunk = inflate(packed);
      this.pictures.set(number, chunk);
      if (this.pictures.size > 24) this.pictures.delete(this.pictures.keys().next().value);
    }
    const {columns, rows} = results.info;
    const bytes = columns * rows * 3;
    const start = (frame - number * size) * bytes;
    return (await chunk).subarray(start, start + bytes);
  }

  async drawPanel(at) {
    const {results} = this;
    const canvas = this.find('.panel');
    const ink = canvas.getContext('2d');
    if (!results?.frames) { ink.clearRect(0, 0, canvas.width, canvas.height); this.frame = null; return; }
    const frame = results.frameAt(at);
    const token = `${this.run} ${frame}`;
    if (this.frame === token) return;
    this.frame = token;
    const rgb = await this.picture(frame);
    if (!rgb) { this.frame = null; return; }
    if (this.frame !== token) return; // a later one was asked for meanwhile
    const {columns, rows} = results.info;
    if (canvas.width !== columns || canvas.height !== rows) { canvas.width = columns; canvas.height = rows; }
    const image = ink.createImageData(columns, rows);
    for (let from = 0, to = 0; from < rgb.length; from += 3, to += 4) {
      image.data[to] = rgb[from];
      image.data[to + 1] = rgb[from + 1];
      image.data[to + 2] = rgb[from + 2];
      image.data[to + 3] = 255;
    }
    ink.putImageData(image, 0, 0);
    // The next second, so that playing doesn't wait for it.
    this.picture(Math.min(results.frames - 1, frame + results.info.frames_per_chunk));
  }

  askContents(at) {
    const {results} = this;
    if (this.waiting || !results?.count) return;
    const step = Math.max(0, results.stepAt(Math.min(at, results.until)));
    const heard = results.heard[step * results.stride];
    if (this.asked === heard) return;
    this.asked = heard;
    this.waiting = true;
    this.connection.send({type: 'contents', heard});
  }

  draw(at) {
    this.drawPanel(at);
    this.askContents(at);
    const {contents, results} = this;
    const color = SERIES[this.key];
    drawSignals(this.find('.signals'), results, at, color);
    if (!results) return;
    const {info} = results;
    drawBuffer(this.find('.buffer'), contents, info, color);
    drawSpectrum(this.find('.spectrum'), contents, info, color);
    drawBars(this.find('.bars'), contents, info, color);
    if (!contents) return;
    const ms = samples => `${(samples / info.sample_rate * 1000).toFixed(1)} ms`;
    this.find('.buffer-note').textContent = contents.cycles
      ? `${contents.window} samples; treble uses only the newest 512`
      : `${contents.window} samples, ${ms(contents.window)}; color is what the FFT gets`;
    this.find('.spectrum-note').textContent = `dBFS, ${contents.fft_size}-point FFT`;
    this.find('.bars-note').textContent = 'dBFS; the line is the floor';
  }
}

export function startLab(backend, say) {
  const lab = new Lab(backend, say);
  return {setActive: value => lab.setActive(value)};
}

class Lab {
  constructor(backend, say) {
    this.backend = backend;
    this.say = say;
    try { this.saved = JSON.parse(localStorage.getItem('studio-lab')) || {}; } catch { this.saved = {}; }
    this.clip = null;
    this.at = 0;
    this.view = {from: 0, to: 1};
    this.loop = null;
    this.looping = false;
    this.hover = null;
    this.player = null;
    this.resumeAt = null; // where playing goes on once the analysis is there
    this.stale = {timeline: true, view: true, compare: true};
    this.pipelines = Object.fromEntries(KEYS.map(key => [key, new Pipeline(key, this)]));
    for (const button of document.querySelectorAll('.again')) button.hidden = !backend.lab.canReload;
    this.bind();
    this.listVersions();
  }

  save() {
    const all = Object.fromEntries(KEYS.map(key => [key, this.pipelines[key].config]));
    localStorage.setItem('studio-lab', JSON.stringify(all));
  }

  async listVersions() {
    let versions;
    try { versions = await this.backend.lab.versions(); } catch (error) { this.say(error.message, true); return; }
    for (const pipeline of Object.values(this.pipelines)) {
      const select = pipeline.find('.version');
      select.replaceChildren(...versions.map(each => new Option(each.label, each.id)));
      if (!versions.some(each => each.id === pipeline.config.version)) pipeline.config.version = 'here';
      select.value = pipeline.config.version;
      pipeline.open();
    }
  }

  copy(from) {
    const to = this.pipelines[from.key === 'a' ? 'b' : 'a'];
    const sameCode = to.config.version === from.config.version;
    to.config = structuredClone(from.config);
    to.find('.version').value = to.config.version;
    if (sameCode) to.changed();
    else to.open();
  }

  results() { return Object.fromEntries(KEYS.map(key => [key, this.pipelines[key].results])); }

  // -- the clip ----------------------------------------------------------------------
  async setClip(name, samples, rate, truth = null) {
    if (!samples.length) throw new Error('That has no sound in it.');
    if (samples.length / rate > MAX_SECONDS) throw new Error('A clip can be at most 30 minutes long.');
    this.pause();
    const clip = {name, samples, rate, truth, seconds: samples.length / rate, sent: false};
    this.clip = clip;
    this.at = 0;
    this.loop = null;
    this.setLooping(false);
    this.view = {from: 0, to: Math.min(clip.seconds, 20)};
    $('clip-name').textContent = `${name}, ${clock(clip.seconds, 1)}, ${rate} Hz mono`;
    $('timeline-legend').replaceChildren(...legendItems(truth).map(({color, ramp, text}) => {
      const item = document.createElement('span');
      const swatch = document.createElement('i');
      swatch.style.background = color || ramp;
      if (ramp) swatch.className = 'ramp';
      item.append(swatch, text);
      return item;
    }));
    this.dataChanged();
    await this.backend.lab.setClip(samples);
    if (this.clip !== clip) return;
    clip.sent = true;
    for (const pipeline of Object.values(this.pipelines)) pipeline.start();
  }

  testClip(samples, {sample_rate: rate, truth}) {
    const times = Object.fromEntries(BANDS.map(band => [
      band, [...new Set(truth.filter(([, each]) => each === band).map(([at]) => at))],
    ]));
    this.setClip('Test track', samples, rate, times).catch(error => this.say(error.message, true));
  }

  async openFile(file) {
    this.say(`Reading ${file.name}…`);
    try {
      await this.setClip(file.name, await decode(file), 44100);
      this.say('');
    } catch (error) {
      this.say(error.name === 'EncodingError' ? `The browser can't read ${file.name}.` : error.message, true);
    }
  }

  async toggleRecording() {
    const button = $('clip-record');
    try {
      if (!this.recording) {
        this.recording = await record();
        button.textContent = 'Stop recording';
        const show = () => {
          if (!this.recording) return;
          this.say(`Recording ${clock(this.recording.seconds(), 0)}`);
          setTimeout(show, 250);
        };
        show();
        return;
      }
      const {recording} = this;
      this.recording = null;
      button.textContent = 'Record';
      this.say('');
      await this.setClip('Recording', await recording.stop(), 44100);
    } catch (error) {
      this.recording = null;
      button.textContent = 'Record';
      this.say(error.name === 'NotAllowedError' ? 'The browser was not allowed to use the microphone.' : error.message, true);
    }
  }

  // -- the position --------------------------------------------------------------------
  position() {
    if (!this.player) return this.at;
    const {context, startedAt, from, speed} = this.player;
    // What is heard now left the clock a little earlier.
    const heard = context.currentTime - (context.outputLatency || context.baseLatency || 0) - startedAt;
    let at = from + Math.max(0, heard) * speed;
    const loop = this.looping && this.loop;
    if (loop && at >= loop[1]) at = loop[0] + (at - loop[0]) % (loop[1] - loop[0]);
    return Math.min(at, this.clip.seconds);
  }

  analyzed() {
    const {a, b} = this.results();
    return Math.min(a?.until ?? (this.pipelines.a.error ? Infinity : 0), b?.until ?? (this.pipelines.b.error ? Infinity : 0));
  }

  async play() {
    if (!this.clip || this.player) return;
    this.context ||= new AudioContext();
    await this.context.resume();
    if (this.player) return;
    const {clip, context} = this;
    if (!clip.buffer) {
      clip.buffer = context.createBuffer(1, clip.samples.length, clip.rate);
      clip.buffer.copyToChannel(clip.samples, 0);
    }
    if (this.at >= clip.seconds - 0.01) this.at = 0;
    const loop = this.looping && this.loop;
    if (loop && (this.at < loop[0] || this.at >= loop[1])) [this.at] = loop;
    const source = context.createBufferSource();
    source.buffer = clip.buffer;
    const speed = Number($('speed').value);
    source.playbackRate.value = speed;
    if (loop) { source.loop = true; [source.loopStart, source.loopEnd] = loop; }
    source.connect(context.destination);
    source.start(0, this.at);
    const player = {source, context, startedAt: context.currentTime, from: this.at, speed};
    this.player = player;
    source.onended = () => { if (this.player === player) { this.at = clip.seconds; this.stop(); this.viewChanged(); } };
    $('play').textContent = 'Pause';
  }

  stop() {
    const {player} = this;
    this.player = null;
    if (player) { player.source.onended = null; player.source.stop(); player.source.disconnect(); }
    $('play').textContent = 'Play';
  }

  pause() {
    if (this.player) this.at = this.position();
    this.stop();
    this.resumeAt = null;
  }

  seek(seconds) {
    if (!this.clip) return;
    const playing = Boolean(this.player);
    this.stop();
    this.resumeAt = null;
    this.at = Math.min(this.clip.seconds, Math.max(0, seconds));
    this.keepInView();
    this.viewChanged();
    if (playing) this.play();
  }

  // By whole analyses of A (or B), so each one can be looked at.
  stepBy(count) {
    this.pause();
    const {a, b} = this.results();
    const results = a || b;
    if (!results?.count) return;
    const step = Math.min(results.count - 1, Math.max(0, results.stepAt(this.at) + count));
    this.seek(results.time(step));
  }

  keepInView() {
    const {from, to} = this.view;
    if (this.at >= from && this.at <= to) return;
    this.setView(this.at - (to - from) * 0.1, to - from);
  }

  setView(from, span) {
    if (!this.clip) return;
    const wide = Math.min(this.clip.seconds, Math.max(0.05, span));
    const start = Math.min(this.clip.seconds - wide, Math.max(0, from));
    this.view = {from: start, to: start + wide};
    this.stale.timeline = this.stale.view = true;
  }

  zoom(factor, around = this.at) {
    const {from, to} = this.view;
    const center = around >= from && around <= to ? around : (from + to) / 2;
    this.setView(center - (center - from) * factor, (to - from) * factor);
  }

  setLooping(value) {
    if (value && !this.loop) this.loop = [this.view.from, this.view.to];
    if (!value) this.loop = null;
    this.looping = value;
    $('loop').setAttribute('aria-pressed', String(value));
    this.viewChanged();
    if (this.player) { this.at = this.position(); this.stop(); this.play(); }
  }

  // -- controls --------------------------------------------------------------------------
  bind() {
    const toggle = () => {
      if (this.player || this.resumeAt !== null) this.pause();
      else this.play();
    };
    $('play').onclick = toggle;
    $('back').onclick = () => this.stepBy(-1);
    $('forward').onclick = () => this.stepBy(1);
    $('speed').onchange = () => { if (this.player) { this.at = this.position(); this.stop(); this.play(); } };
    $('loop').onclick = () => this.setLooping(!this.looping);
    $('zoom-in').onclick = () => this.zoom(0.5);
    $('zoom-out').onclick = () => this.zoom(2);
    $('zoom-all').onclick = () => this.setView(0, Infinity);
    $('clip-test').onclick = () => this.pipelines.a.connection?.send({type: 'test-clip'});
    $('clip-open').onclick = () => $('clip-file').click();
    $('clip-file').onchange = () => { const [file] = $('clip-file').files; $('clip-file').value = ''; if (file) this.openFile(file); };
    $('clip-record').onclick = () => this.toggleRecording();
    const page = $('lab');
    page.ondragover = event => event.preventDefault();
    page.ondrop = event => { event.preventDefault(); const [file] = event.dataTransfer.files; if (file) this.openFile(file); };

    const overview = $('overview');
    const across = event => (event.clientX - overview.getBoundingClientRect().left) / overview.clientWidth * (this.clip?.seconds || 0);
    overview.onpointerdown = event => { overview.setPointerCapture(event.pointerId); this.seek(across(event)); };
    overview.onpointermove = event => { if (event.buttons) this.seek(across(event)); };

    const top = $('timeline-top');
    const drag = {mark: null}; // where a loop's first end is
    const seconds = event => {
      const box = top.getBoundingClientRect();
      const part = (event.clientX - box.left - GUTTER) / (box.width - GUTTER);
      return this.view.from + Math.min(1, Math.max(0, part)) * (this.view.to - this.view.from);
    };
    top.onpointerdown = event => {
      if (!this.clip) return;
      top.setPointerCapture(event.pointerId);
      drag.mark = event.shiftKey ? seconds(event) : null;
      if (drag.mark === null) this.seek(seconds(event));
    };
    top.onpointermove = event => {
      this.hover = this.clip ? seconds(event) : null;
      if (event.buttons && drag.mark !== null) {
        const ends = [drag.mark, seconds(event)].sort((a, b) => a - b);
        if (ends[1] - ends[0] > 0.02) { this.loop = ends; this.looping = true; $('loop').setAttribute('aria-pressed', 'true'); }
      } else if (event.buttons) this.seek(this.hover);
      this.showTip(event);
      this.viewChanged();
    };
    top.onpointerup = () => {
      if (drag.mark !== null && this.loop) this.seek(this.loop[0]);
      drag.mark = null;
    };
    top.onpointerleave = () => { this.hover = null; $('tip').hidden = true; this.viewChanged(); };
    top.addEventListener('wheel', event => {
      const sideways = event.shiftKey ? event.deltaY : event.deltaX;
      if (event.ctrlKey || event.metaKey) this.zoom(Math.exp(event.deltaY * 0.01), seconds(event));
      else if (Math.abs(sideways) > Math.abs(event.shiftKey ? 0 : event.deltaY)) {
        this.setView(this.view.from + sideways / top.clientWidth * (this.view.to - this.view.from), this.view.to - this.view.from);
      } else return; // up and down scrolls the page
      event.preventDefault();
    }, {passive: false});

    window.addEventListener('keydown', event => {
      if (!this.active || event.metaKey || event.ctrlKey || event.altKey) return;
      if (event.target.closest('input, select, textarea') || event.key === ' ' && event.target.closest('button, summary, a')) return;
      const action = {
        ' ': toggle,
        ArrowLeft: () => (event.shiftKey ? this.seek(this.position() - 1) : this.stepBy(-1)),
        ArrowRight: () => (event.shiftKey ? this.seek(this.position() + 1) : this.stepBy(1)),
        Home: () => this.seek(0),
        l: () => this.setLooping(!this.looping),
        '+': () => this.zoom(0.5), '=': () => this.zoom(0.5), '-': () => this.zoom(2),
      }[event.key];
      if (action) { event.preventDefault(); action(); }
    });
    new ResizeObserver(() => { this.stale.timeline = this.stale.view = true; }).observe($('lab'));
  }

  showTip(event) {
    const tip = $('tip');
    const box = $('timeline-top').getBoundingClientRect();
    const row = rowAt(event.clientY - box.top);
    const {a, b} = this.results();
    if (this.hover === null || !row) { tip.hidden = true; return; }
    const lines = [clock(this.hover)];
    const near = times => {
      const best = times?.reduce((left, right) => (Math.abs(right - this.hover) < Math.abs(left - this.hover) ? right : left), Infinity);
      return best === undefined || best === Infinity ? 'none' : clock(best);
    };
    if (BANDS.includes(row)) {
      lines.push(`Nearest hit: A ${near(a?.hits[row])}, B ${near(b?.hits[row])}`);
      if (this.clip.truth) lines.push(`Really: ${near(this.clip.truth[row])}`);
    } else if (['a', 'b', 'difference'].includes(row)) {
      const top = event.clientY - box.top;
      const [start, tall] = ROWS[row];
      const say = results => {
        const step = results ? results.stepAt(this.hover) : -1;
        if (step < 0 || this.hover > results.until) return '–';
        const bar = Math.min(results.info.bars - 1, Math.max(0, Math.floor((1 - (top - start) / tall) * results.info.bars)));
        const value = results.bars(step)[bar];
        const hz = results.info.bar_hz[bar];
        return `bar ${bar + 1}${hz ? ` (${Math.round(hz)} Hz)` : ''}: ${value > 0 ? `${(20 * Math.log10(value)).toFixed(1)} dB` : 'under the floor'}`;
      };
      if (row !== 'b') lines.push(`A ${say(a)}`);
      if (row !== 'a') lines.push(`B ${say(b)}`);
    }
    tip.textContent = lines.join('\n');
    tip.hidden = false;
    const x = event.clientX - box.left, y = event.clientY - box.top;
    tip.style.left = `${Math.min(x + 14, box.width - tip.offsetWidth - 4)}px`;
    tip.style.top = `${Math.min(y + 14, box.height - tip.offsetHeight - 4)}px`;
  }

  // -- drawing -----------------------------------------------------------------------------
  dataChanged() { this.stale.timeline = this.stale.view = this.stale.compare = true; }

  viewChanged() { this.stale.view = true; }

  setActive(value) {
    if (value === this.active) return;
    this.active = value;
    if (!value) this.pause();
    else { this.dataChanged(); this.frame(); }
  }

  frame() {
    if (!this.active) return;
    requestAnimationFrame(() => this.frame());
    const now = performance.now();
    if (this.player) {
      this.at = this.position();
      if (this.at > this.analyzed()) { // like a video that has to load
        const {at} = this;
        this.stop();
        this.resumeAt = at;
        $('play').textContent = 'Pause';
        this.say('Waiting for the analysis…');
      } else if (this.at > this.view.to || this.at < this.view.from) {
        this.setView(this.at, this.view.to - this.view.from);
      }
      this.stale.view = true;
    } else if (this.resumeAt !== null
      && (this.analyzed() > this.resumeAt + 1 || this.analyzed() >= this.clip.seconds)) {
      this.resumeAt = null;
      this.say('');
      this.play();
    }
    const state = {clip: this.clip, results: this.results(), view: this.view, loop: this.loop, at: this.at, hover: this.hover};
    if (this.stale.timeline && now - (this.timelineAt || 0) > 120) { // while results come in, 8 a second
      this.stale.timeline = false;
      this.timelineAt = now;
      drawTimeline($('timeline'), state);
    }
    if (this.stale.compare && now - (this.compareAt || 0) > 500) {
      this.stale.compare = false;
      this.compareAt = now;
      this.drawCompare();
    }
    if (!this.stale.view) return;
    this.stale.view = false;
    drawOverview($('overview'), state);
    drawTimelineTop($('timeline-top'), state);
    for (const pipeline of Object.values(this.pipelines)) pipeline.draw(this.at);
    $('time').textContent = clock(this.at);
    $('overview').setAttribute('aria-valuemax', (this.clip?.seconds || 0).toFixed(1));
    $('overview').setAttribute('aria-valuenow', this.at.toFixed(1));
    $('overview').setAttribute('aria-valuetext', clock(this.at));
  }

  drawCompare() {
    const {a, b} = this.results();
    const rows = [['', 'A', 'B']];
    const pair = (name, value) => rows.push([name, value(a) ?? '–', value(b) ?? '–']);
    const ms = seconds => `${seconds >= 0 ? '+' : '−'}${Math.abs(seconds * 1000).toFixed(0)} ms`;
    const costs = {a: a?.cost(), b: b?.cost()};
    const cost = (results, part) => { const own = costs[results === a ? 'a' : 'b']; return results && own ? `${own[part].toFixed(0)} µs` : null; };
    pair('Window', each => each && `${each.info.window} samples`);
    pair('Time between analyses', each => each?.stepMs() && `${each.stepMs().toFixed(1)} ms`);
    pair('Cost of one analysis, mean', each => cost(each, 'mean'));
    pair('Cost of one analysis, 95% are below', each => cost(each, 'high'));
    const truth = this.clip?.truth;
    const notes = [];
    for (const band of BANDS) {
      const label = `${band[0].toUpperCase()}${band.slice(1)} hits`;
      if (truth) {
        pair(`${label}, of ${truth[band].length}`, each => {
          if (!each) return null;
          const known = truth[band].filter(at => at <= each.until);
          const match = matchHits(known, each.hits[band]);
          const late = match.lag === null ? '' : `, ${ms(match.lag)}`;
          return `${match.pairs.length} found, ${match.onlySecond.length} extra${late}`;
        });
      } else pair(label, each => each?.hits[band].length);
      if (a && b) {
        const match = matchHits(a.hits[band], b.hits[band]);
        const lag = match.lag === null ? '' : `, B ${ms(match.lag)}`;
        notes.push(`${band}: ${match.pairs.length} in both${lag}, ${match.onlyFirst.length} only in A, ${match.onlySecond.length} only in B`);
      }
    }
    $('compare').replaceChildren(...rows.map((cells, row) => {
      const line = document.createElement('tr');
      line.append(...cells.map((text, column) => {
        const cell = document.createElement(row === 0 || column === 0 ? 'th' : 'td');
        cell.textContent = text;
        return cell;
      }));
      return line;
    }));
    $('compare-note').textContent = [
      notes.length ? `Hits of A and B within 50 ms of each other are the same one. ${notes.map(each => each[0].toUpperCase() + each.slice(1)).join('. ')}.` : '',
      'Costs include the hit detector, and are for this computer, not the Pi.',
    ].filter(Boolean).join(' ');
  }
}
