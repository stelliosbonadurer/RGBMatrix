import {api} from './api.js';
import {h, poll, showMessage, stamp} from './ui.js';
import {panelView, watcherOnPanel, watcherView} from './network_watch_model.js';

const $ = id => document.getElementById(id);
let state = null;
let status = null;
let unavailable = '';
let busy = false;
let fetching = false;
let generation = 0;
let drawn = '';
const open = new Set();

function deviceItem(row, canMark) {
  const details = h('details', {className: row.faded ? 'nw-device nw-absent' : 'nw-device', open: open.has(row.mac)},
    h('summary', {className: 'nw-name', 'data-device': row.mac}, row.name,
      ...row.tags.map(tag => h('span', {className: row.iphone ? 'nw-tag nw-iphone' : 'nw-tag'}, tag))),
    h('dl', {className: 'value-table nw-details'},
      ...row.details.flatMap(([label, value]) => [h('dt', {}, label), h('dd', {}, value)])),
    row.mark === null ? null : h('button', {type: 'button', className: 'button small secondary',
      'data-device': row.mac, disabled: busy || !canMark,
      onclick: () => act(async () => {
        state = await api.networkWatcherAction('mark_iphone', {mac: row.mac, iphone: row.mark});
        unavailable = '';
      }, row.mark ? `${row.name} now counts as an iPhone.` : `${row.name} is no longer marked as an iPhone.`),
    }, row.mark ? 'This is an iPhone' : 'Not an iPhone'),
  );
  details.addEventListener('toggle', () => {
    if (details.isConnected) details.open ? open.add(row.mac) : open.delete(row.mac);
  });
  return details;
}

function draw() {
  const view = watcherView(state, unavailable);
  $('watcher-status').textContent = view.line;
  $('watcher-timing').textContent = view.timing;
  $('watcher-warning').textContent = view.warning;
  $('watcher-warning').hidden = !view.warning;
  $('watcher-devices').setAttribute('aria-busy', String(!state && !unavailable));
  const key = JSON.stringify([view.iphones, view.devices, view.away, view.events, view.canMark, busy]);
  if (key !== drawn) {
    drawn = key;
    const focused = document.activeElement;
    const focusMac = focused?.dataset?.device;
    const section = (title, children) => children.length ? [h('h3', {className: 'nw-subtitle'}, title), ...children] : [];
    const texts = lines => lines.length ? [h('ul', {className: 'nw-events'}, ...lines.map(line => h('li', {}, line)))] : [];
    $('watcher-devices').replaceChildren(
      ...section('iPhones', texts(view.iphones)),
      ...section('Here now', view.devices.map(row => deviceItem(row, view.canMark))),
      ...section('Away', view.away.map(row => deviceItem(row, view.canMark))),
      ...section('Recent changes', texts(view.events)),
      ...(view.devices.length || view.away.length ? [] : [h('p', {className: 'meta'}, 'No devices to show yet.')]),
    );
    if (focusMac) {
      const replacement = [...$('watcher-devices').querySelectorAll('[data-device]')]
        .find(node => node.dataset.device === focusMac && node.tagName === focused.tagName);
      replacement?.focus({preventScroll: true});
    }
  }
  $('alert-on-join').textContent = `Alert on Pi when a device joins network: ${view.alertOnJoin ? 'On' : 'Off'}`;
  $('alert-on-join').disabled = busy || !view.canMark;
  const panel = panelView(status);
  $('panel-status').textContent = panel.line;
  $('panel-show').hidden = panel.active;
  $('panel-show').disabled = busy || !panel.canShow;
  for (const id of ['panel-stop', 'panel-test']) {
    $(id).hidden = !panel.active;
    $(id).disabled = busy;
  }
}

async function refresh() {
  if (busy || fetching || document.hidden) return;
  fetching = true;
  const started = generation;
  try {
    const [watcher, panel] = await Promise.allSettled([api.networkWatcher(), api.status()]);
    if (busy || started !== generation) return;
    if (watcher.status === 'fulfilled') {
      state = watcher.value;
      unavailable = '';
      stamp($('last-updated'));
    } else {
      unavailable = watcher.reason.message;
      $('last-updated').textContent = 'Watcher unreachable · retrying';
    }
    status = panel.status === 'fulfilled' ? panel.value : null;
    draw();
  } finally {
    fetching = false;
  }
}

async function act(task, message) {
  if (busy) return;
  busy = true;
  generation += 1;
  draw();
  try {
    await task();
    showMessage($('message'), message, 'success');
  } catch (error) {
    showMessage($('message'), `Could not do that: ${error.message}`, 'error');
  } finally {
    busy = false;
    draw();
    await refresh();
  }
}

$('alert-on-join').addEventListener('click', () => {
  const enabled = !state.alert_on_join;
  act(async () => {
    state = await api.networkWatcherAction('alert_on_join', {enabled});
    unavailable = '';
  }, enabled ? 'The Pi will show each device that joins.' : 'Join alerts are off.');
});

$('panel-show').addEventListener('click', () => act(async () => {
  status = await api.run('network_watcher', {});
}, 'Network Watcher display requested.'));

$('panel-stop').addEventListener('click', () => act(async () => {
  status = await api.status();
  if (!watcherOnPanel(status)) throw new Error('Network Watcher is no longer on the panel.');
  status = await api.stopNetworkWatcher(status.run_id);
}, 'Panel display stopped. Background watching continues.'));

$('panel-test').addEventListener('click', () => act(async () => {
  status = await api.status();
  if (!watcherOnPanel(status)) throw new Error('Network Watcher is no longer on the panel.');
  await api.runtimeAction(status.run_id, null, 'test_alert', {});
}, 'Test alert requested on the panel.'));

poll(5000, refresh)();
