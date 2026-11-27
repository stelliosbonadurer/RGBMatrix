// Read-only FPS-period history. It loads once and only refreshes on request
// (fft-live-fps M5 D-027–D-030).

import {api} from './api.js';
import {historyPresentation, periodModel} from './telemetry_model.js';
import {h, showMessage, stamp} from './ui.js';

const $ = id => document.getElementById(id);
const el = {
  message: $('message'),
  status: $('history-status'),
  refresh: $('history-refresh'),
  warning: $('history-warning'),
  empty: $('history-empty'),
  list: $('history-list'),
  updated: $('last-updated'),
};

const localTime = value => {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value || 'Unknown time';
  return new Intl.DateTimeFormat([], {dateStyle: 'medium', timeStyle: 'short'}).format(date);
};

function periodCard(period) {
  const view = periodModel(period);
  const badge = view.short
    ? h('span', {className: 'badge telemetry-short'}, 'short period')
    : null;
  const metrics = h('div', {className: 'telemetry-metrics'},
    view.primaryMetrics.map(([label, value]) => h('div', {className: 'telemetry-metric'},
      h('strong', {}, value), h('span', {}, label))));
  return h('article', {className: 'panel telemetry-card'},
    h('div', {className: 'telemetry-card-head'},
      h('strong', {}, localTime(view.endedAt)), badge),
    h('p', {className: 'telemetry-range'},
      `${localTime(view.startedAt)} – ${localTime(view.endedAt)} · ${view.duration}`),
    h('p', {className: 'telemetry-configuration'}, view.configuration),
    metrics,
    h('p', {className: 'telemetry-detail'}, view.measurement),
    h('p', {className: 'telemetry-detail'}, view.matrix),
    h('p', {className: 'telemetry-source', title: view.sourceCommit || ''},
      `Source ${view.shortCommit}`));
}

function render(history) {
  const periods = Array.isArray(history?.periods) ? history.periods : [];
  const presentation = historyPresentation(periods.length);
  el.list.replaceChildren(...periods.map(periodCard));
  el.list.setAttribute('aria-busy', 'false');
  el.empty.textContent = presentation.empty;
  el.empty.hidden = periods.length !== 0;
  el.status.textContent = presentation.status;
  const ignored = Number.isInteger(history?.ignored_records) ? history.ignored_records : 0;
  el.warning.textContent = ignored === 1
    ? '1 incomplete or invalid private record was ignored.'
    : `${ignored} incomplete or invalid private records were ignored.`;
  el.warning.hidden = ignored === 0;
}

let loading = false;
async function loadHistory() {
  if (loading) return;
  loading = true;
  el.refresh.disabled = true;
  el.refresh.textContent = 'Refreshing…';
  el.list.setAttribute('aria-busy', 'true');
  try {
    render(await api.frameRatePeriods(50));
    showMessage(el.message, '');
    stamp(el.updated);
  } catch (error) {
    showMessage(el.message, error.message || 'Frame-rate history is unavailable.', 'error');
    el.list.setAttribute('aria-busy', 'false');
    if (!el.list.children.length) {
      el.empty.hidden = false;
      el.empty.textContent = 'Frame-rate history could not be loaded.';
      el.status.textContent = 'History unavailable.';
    }
  } finally {
    loading = false;
    el.refresh.disabled = false;
    el.refresh.textContent = 'Refresh';
  }
}

el.refresh.addEventListener('click', loadHistory);
loadHistory();
