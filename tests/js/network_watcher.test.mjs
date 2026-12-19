// Network Watcher's Live panel view (network-watcher D-007).
import test from 'node:test';
import assert from 'node:assert/strict';

import {ago, deviceRow, eventLine, liveView} from '../../matrix_controller/static/js/programs/network_watcher.js';

const status = {visualization_id: 'network_watcher', state: 'running', run_id: 'r1'};
const device = (extra = {}) => ({
  ip: '192.168.40.197', mac: 'e0:85:4d:08:c9:0e', name: 'LGwebOSTV', kind: 'device',
  private: false, present: true, first_seen: 900, last_seen: 990, ...extra,
});
const snapshot = (state = {}) => ({
  run_id: 'r1',
  revision: 0,
  state: {
    network: '192.168.40.0/24', count: 2, scans: 3, warming_up: false, now: 1000, last_scan_at: 995,
    devices: [device(), device({ip: '192.168.40.1', name: null, kind: 'router', private: true})],
    events: [{kind: 'joined', ip: '192.168.40.197', mac: 'e0', name: 'LGwebOSTV', at: 880, count: 2}],
    alert: null,
    ...state,
  },
});

test('ago', () => {
  assert.equal(ago(5), '5s ago');
  assert.equal(ago(125), '2 min ago');
  assert.equal(ago(7300), '2 h ago');
  assert.equal(ago(-3), '0s ago');
});

test('hidden unless this program runs', () => {
  assert.deepEqual(liveView({visualization_id: 'fft', state: 'running'}, snapshot()), {visible: false});
  assert.deepEqual(liveView({...status, state: 'idle'}, snapshot()), {visible: false});
});

test('connecting until the snapshot belongs to this run', () => {
  const view = liveView(status, {...snapshot(), run_id: 'old'});
  assert.equal(view.line, 'Connecting to the run…');
  assert.equal(view.canTest, false);
});

test('lists the devices and changes', () => {
  const view = liveView(status, snapshot());
  assert.equal(view.line, '2 devices on 192.168.40.0/24, scanned 5s ago');
  assert.deepEqual(view.devices.map(row => row.name), ['LGwebOSTV', 'Router']);
  assert.deepEqual(view.devices[1].tags, ['router', 'private MAC']);
  assert.deepEqual(view.events, ['LGwebOSTV (192.168.40.197) joined 2 min ago; 2 devices']);
  assert.equal(view.canTest, true);
});

test('first scan, learning, and no network', () => {
  assert.equal(liveView(status, snapshot({scans: 0, devices: []})).line, 'Scanning the network for the first time…');
  assert.match(liveView(status, snapshot({warming_up: true})).line, /no alerts yet$/);
  assert.equal(liveView(status, snapshot({error: 'no network', devices: []})).line, 'No network: no network');
});

test('absent devices say when they were last seen', () => {
  const row = deviceRow(device({present: false, last_seen: 700, kind: 'self'}), 1000);
  assert.deepEqual(row.tags, ['this Pi', 'not seen 5 min ago']);
  assert.equal(eventLine({kind: 'left', ip: '1.2.3.4', mac: 'aa', name: null, at: 990, count: 1}, 1000),
    '1.2.3.4 (aa) left 10s ago; 1 device');
});
