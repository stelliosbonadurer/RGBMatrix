// Network Watcher's Live panel (network-watcher D-007): the devices the run has
// found, its recent joins and departures, and a Test alert button that flashes
// the panel. The run's snapshot carries everything; this module reads it on the
// page's poll while the program runs. The view functions are pure, for node --test.

export const id = 'network_watcher';

const KIND_LABEL = {self: 'this Pi', router: 'router'};

export function ago(seconds) {
  const s = Math.max(0, Math.floor(seconds));
  if (s < 60) return `${s}s ago`;
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return `${Math.floor(s / 86400)} d ago`;
}

function runningHere(status) {
  return status?.visualization_id === id && status?.state === 'running';
}

function stateFor(status, snapshot) {
  if (!runningHere(status) || !snapshot || String(snapshot.run_id) !== String(status.run_id)) return null;
  const state = snapshot.state;
  return state && Array.isArray(state.devices) ? state : null;
}

export function deviceRow(device, now) {
  const tags = [];
  if (KIND_LABEL[device.kind]) tags.push(KIND_LABEL[device.kind]);
  if (device.private) tags.push('private MAC');
  if (!device.present) tags.push(`not seen ${ago(now - device.last_seen)}`);
  return {
    name: device.name || (device.kind === 'router' ? 'Router' : 'Unknown device'),
    named: Boolean(device.name),
    address: `${device.ip} · ${device.mac}`,
    tags,
    seen: `first seen ${ago(now - device.first_seen)}`,
    present: Boolean(device.present),
  };
}

export function eventLine(event, now) {
  const who = event.name ? `${event.name} (${event.ip})` : `${event.ip} (${event.mac})`;
  const verb = event.kind === 'joined' ? 'joined' : 'left';
  return `${who} ${verb} ${ago(now - event.at)}; ${event.count} device${event.count === 1 ? '' : 's'}`;
}

// What the panel shows.
export function liveView(status, snapshot) {
  if (!runningHere(status)) return {visible: false};
  const state = stateFor(status, snapshot);
  if (!state) return {visible: true, line: 'Connecting to the run…', devices: [], events: [], canTest: false};
  const now = state.now;
  let line;
  if (state.error && !state.devices.length) line = `No network: ${state.error}`;
  else if (!state.scans) line = 'Scanning the network for the first time…';
  else {
    const count = `${state.count} device${state.count === 1 ? '' : 's'} on ${state.network}`;
    const when = state.last_scan_at ? `, scanned ${ago(now - state.last_scan_at)}` : '';
    const learning = state.warming_up ? ' · learning who is here, no alerts yet' : '';
    line = `${count}${when}${learning}`;
  }
  return {
    visible: true,
    line,
    devices: state.devices.map(device => deviceRow(device, now)),
    events: [...state.events].reverse().slice(0, 10).map(event => eventLine(event, now)),
    canTest: true,
    alert: state.alert ? `Alert on the panel: ${state.alert}` : '',
  };
}

export function createLivePanel({api, h, onMessage}) {
  let status = null;
  let snapshot = null;
  let fetching = false;
  let busy = false;

  const line = h('p', {className: 'meta', 'aria-live': 'polite'});
  const alertLine = h('p', {className: 'meta'});
  const list = h('ul', {className: 'nw-devices'});
  const eventsTitle = h('h3', {className: 'nw-subtitle'}, 'Recent changes');
  const events = h('ul', {className: 'nw-events'});
  const test = h('button', {type: 'button', className: 'button small secondary'}, 'Test alert');
  const element = h('section', {className: 'panel live-controls', 'aria-labelledby': 'nw-live-title', hidden: true},
    h('h2', {className: 'section-title', id: 'nw-live-title'}, 'Devices'),
    line,
    alertLine,
    list,
    eventsTitle,
    events,
    h('div', {className: 'live-buttons'}, test),
  );

  const draw = () => {
    const view = liveView(status, snapshot);
    element.hidden = !view.visible;
    if (!view.visible) return;
    line.textContent = view.line;
    alertLine.textContent = view.alert || '';
    alertLine.hidden = !view.alert;
    list.replaceChildren(...view.devices.map(row => h('li', {className: row.present ? 'nw-device' : 'nw-device nw-absent'},
      h('div', {className: 'nw-name'}, row.name, ...row.tags.map(tag => h('span', {className: 'nw-tag'}, tag))),
      h('div', {className: 'nw-address'}, row.address),
      h('div', {className: 'meta'}, row.seen),
    )));
    events.replaceChildren(...view.events.map(text => h('li', {}, text)));
    eventsTitle.hidden = events.hidden = !view.events.length;
    test.disabled = busy || !view.canTest;
  };

  async function fetchSnapshot() {
    if (fetching) return;
    fetching = true;
    try {
      snapshot = await api.runtime();
    } catch (_error) {
      // Not connected yet, or the run ended; the next poll asks again.
    } finally {
      fetching = false;
      draw();
    }
  }

  test.addEventListener('click', async () => {
    if (busy || !runningHere(status)) return;
    busy = true;
    draw();
    try {
      // The action changes nothing a stale page could overwrite, so no revision.
      snapshot = await api.runtimeAction(status.run_id, null, 'test_alert', {});
      onMessage('The panel is flashing a test alert.', 'success');
    } catch (error) {
      onMessage(`Could not send the test alert: ${error.message}`, 'error');
    } finally {
      busy = false;
      draw();
    }
  });

  return {
    element,
    noticeStatus(next) {
      status = next;
      if (!runningHere(status)) snapshot = null;
      else fetchSnapshot();
      draw();
    },
  };
}
