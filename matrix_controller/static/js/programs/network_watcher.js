// Network Watcher's Live panel (network-watcher D-007, D-010): whether an iPhone is
// here and how long it was away, details of each device, devices that have left, and
// recent changes. The run's snapshot carries everything; this module reads it on the
// page's poll while the program runs. The view functions are pure, for node --test.

export const id = 'network_watcher';

const KIND_LABEL = {self: 'this Pi', router: 'router'};

// "5 min", "3 h", "2 d": for "away for" and, with " ago", for past moments.
export function duration(seconds) {
  const s = Math.max(0, Math.floor(seconds));
  if (s < 60) return `${s}s`;
  if (s < 3600) return `${Math.floor(s / 60)} min`;
  if (s < 86400) return `${Math.floor(s / 3600)} h`;
  return `${Math.floor(s / 86400)} d`;
}

export const ago = seconds => `${duration(seconds)} ago`;

// The phone's own time zone; the date only when it isn't today.
export function clockTime(at, now) {
  const date = new Date(at * 1000);
  const time = date.toLocaleTimeString([], {hour: 'numeric', minute: '2-digit'});
  if (date.toDateString() === new Date(now * 1000).toDateString()) return time;
  return `${date.toLocaleDateString([], {month: 'short', day: 'numeric'})}, ${time}`;
}

function runningHere(status) {
  return status?.visualization_id === id && status?.state === 'running';
}

function stateFor(status, snapshot) {
  if (!runningHere(status) || !snapshot || String(snapshot.run_id) !== String(status.run_id)) return null;
  const state = snapshot.state;
  return state && Array.isArray(state.devices) ? state : null;
}

const nameOf = device => device.name || (device.type && device.type !== 'Unknown' ? device.type : 'Unknown device');

function hereSince(device, now) {
  if (!device.arrival_seen) return `before ${clockTime(device.arrived, now)}, when watching began`;
  return `${clockTime(device.arrived, now)} (${ago(now - device.arrived)})`;
}

function awayBefore(device) {
  if (!device.arrival_seen) return 'not known; it was already here';
  return device.away_before === null ? 'first visit' : duration(device.away_before);
}

// "HP" + "HP ENVY" is "HP ENVY".
function modelText({maker, model}) {
  if (maker && model && !model.toLowerCase().startsWith(maker.toLowerCase())) return `${maker} ${model}`;
  return model || maker || '';
}

// One device as its summary line and its details.
export function deviceRow(device, now, {away = false} = {}) {
  const tags = [];
  if (KIND_LABEL[device.kind]) tags.push(KIND_LABEL[device.kind]);
  else if (device.type !== 'Unknown' && device.type !== nameOf(device)) tags.push(device.type);
  if (away) tags.push(`away ${duration(now - device.last_seen)}`);
  else if (!device.present) tags.push(`quiet ${duration(now - device.last_seen)}`);
  const details = [
    ['Type', device.type === 'Unknown' ? 'Not recognized' : `${device.type}: ${device.type_reason}`],
    ['Model', modelText(device)],
    ['IP address', device.ip],
    ['MAC address', `${device.mac}${device.private ? ' (private)' : ''}`],
    ['Offers', device.services.join(', ')],
    ['Here since', away ? '' : hereSince(device, now)],
    ['Away before that', away ? '' : awayBefore(device)],
    ['Last answered', `${clockTime(device.last_seen, now)} (${ago(now - device.last_seen)})`],
    ['First ever seen', clockTime(device.first_seen, now)],
    ['Visits', String(device.visits)],
  ].filter(([, value]) => value);
  return {
    mac: device.mac,
    name: nameOf(device),
    tags,
    details,
    faded: away || !device.present,
    iphone: device.iphone,
    // Only where the watcher can't tell, or to undo it.
    mark: device.marked_iphone ? false : device.kind === 'device' && !device.iphone ? true : null,
  };
}

export function eventLine(event, now) {
  const who = event.name || (event.type && event.type !== 'Unknown' ? event.type : event.ip);
  const when = clockTime(event.at, now);
  if (event.kind !== 'joined') return `${when}: ${who} left`;
  return `${when}: ${who} arrived, ${event.away === null ? 'first visit' : `away ${duration(event.away)}`}`;
}

// The answer to "is an iPhone here, and since when?", one line per iPhone.
export function iphoneLines(state) {
  const now = state.now;
  const here = state.devices.filter(device => device.iphone).map(device => {
    if (!device.arrival_seen) return `${nameOf(device)} is here, since before watching began`;
    const gone = device.away_before === null ? 'on its first visit' : `after ${duration(device.away_before)} away`;
    return `${nameOf(device)} arrived ${clockTime(device.arrived, now)}, ${gone}`;
  });
  const away = (state.away || []).filter(device => device.iphone).map(device =>
    `${nameOf(device)} is away, last here ${clockTime(device.last_seen, now)} (${ago(now - device.last_seen)})`);
  return here.length + away.length ? [...here, ...away] : ['No iPhone seen yet'];
}

// What the panel shows.
export function liveView(status, snapshot) {
  if (!runningHere(status)) return {visible: false};
  const state = stateFor(status, snapshot);
  if (!state) return {visible: true, line: 'Connecting to the run…', iphones: [], devices: [], away: [], events: [], canTest: false};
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
    iphones: state.scans ? iphoneLines(state) : [],
    devices: state.devices.map(device => deviceRow(device, now)),
    away: (state.away || []).map(device => deviceRow(device, now, {away: true})),
    events: [...state.events].reverse().slice(0, 10).map(event => eventLine(event, now)),
    canTest: true,
    alert: state.alert ? `Alert on the panel: ${state.alert}` : '',
    note: [
      state.error && state.devices.length ? `Scan problem: ${state.error}.` : '',
      state.remembers === false ? 'Devices are not being remembered between runs.' : '',
      state.count > state.devices.length ? `Showing ${state.devices.length} of ${state.count} devices.` : '',
    ].filter(Boolean).join(' '),
  };
}

export function createLivePanel({api, h, onMessage}) {
  let status = null;
  let snapshot = null;
  let fetching = false;
  let busy = false;
  let drawn = '';
  const open = new Set(); // MACs whose details are unfolded, kept across redraws

  const line = h('p', {className: 'meta'});
  const alertLine = h('p', {className: 'meta', 'aria-live': 'polite'});
  const note = h('p', {className: 'meta'});
  const lists = h('div');
  const test = h('button', {type: 'button', className: 'button small secondary'}, 'Test alert');
  const element = h('section', {className: 'panel live-controls', 'aria-labelledby': 'nw-live-title', hidden: true},
    h('h2', {className: 'section-title', id: 'nw-live-title'}, 'Devices'),
    line,
    alertLine,
    note,
    lists,
    h('div', {className: 'live-buttons'}, test),
  );

  async function act(action, args, done) {
    if (busy || !runningHere(status)) return;
    busy = true;
    draw();
    try {
      // These change nothing a stale page could overwrite, so no revision.
      snapshot = await api.runtimeAction(status.run_id, null, action, args);
      onMessage(done, 'success');
    } catch (error) {
      onMessage(`Could not do that: ${error.message}`, 'error');
    } finally {
      busy = false;
      draw();
    }
  }

  function deviceItem(row) {
    const details = h('details', {className: row.faded ? 'nw-device nw-absent' : 'nw-device', open: open.has(row.mac)},
      h('summary', {className: 'nw-name'}, row.name,
        ...row.tags.map(tag => h('span', {className: row.iphone ? 'nw-tag nw-iphone' : 'nw-tag'}, tag))),
      h('dl', {className: 'value-table nw-details'},
        ...row.details.flatMap(([label, value]) => [h('dt', {}, label), h('dd', {}, value)])),
      row.mark === null ? null : h('button', {
        type: 'button',
        className: 'button small secondary',
        onclick: () => act('mark_iphone', {mac: row.mac, iphone: row.mark},
          row.mark ? `${row.name} now counts as an iPhone.` : `${row.name} is no longer marked as an iPhone.`),
      }, row.mark ? 'This is an iPhone' : 'Not an iPhone'),
    );
    details.addEventListener('toggle', () => (details.open ? open.add(row.mac) : open.delete(row.mac)));
    return details;
  }

  function draw() {
    const view = liveView(status, snapshot);
    element.hidden = !view.visible;
    if (!view.visible) return;
    line.textContent = view.line;
    alertLine.textContent = view.alert || '';
    alertLine.hidden = !view.alert;
    note.textContent = view.note || '';
    note.hidden = !view.note;
    test.disabled = busy || !view.canTest;
    // Rebuilt only when something shown changed, so a poll doesn't steal focus.
    const key = JSON.stringify([view.iphones, view.devices, view.away, view.events]);
    if (key === drawn) return;
    drawn = key;
    const section = (title, items) => (items.length ? [h('h3', {className: 'nw-subtitle'}, title), ...items] : []);
    const texts = rows => (rows.length ? [h('ul', {className: 'nw-events'}, ...rows.map(text => h('li', {}, text)))] : []);
    lists.replaceChildren(
      ...section('iPhones', texts(view.iphones)),
      ...section('Here now', view.devices.map(deviceItem)),
      ...section('Away', view.away.map(deviceItem)),
      ...section('Recent changes', texts(view.events)),
    );
  }

  async function fetchSnapshot() {
    if (fetching || busy) return;
    fetching = true;
    try {
      const reply = await api.runtime();
      if (!busy) snapshot = reply;
    } catch (_error) {
      // Not connected yet, or the run ended; the next poll asks again.
    } finally {
      fetching = false;
      draw();
    }
  }

  test.addEventListener('click', () => act('test_alert', {}, 'The panel is flashing a test alert.'));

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
