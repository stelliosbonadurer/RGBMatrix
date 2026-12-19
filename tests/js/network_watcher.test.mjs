// Network Watcher's Live panel view (network-watcher D-007).
import test from 'node:test';
import assert from 'node:assert/strict';

import {ago, deviceRow, eventLine, iphoneLines, liveView} from '../../matrix_controller/static/js/programs/network_watcher.js';

const status = {visualization_id: 'network_watcher', state: 'running', run_id: 'r1'};
const device = (extra = {}) => ({
  ip: '192.168.40.197', mac: 'e0:85:4d:08:c9:0e', name: 'LGwebOSTV', kind: 'device',
  private: false, present: true, first_seen: 900, last_seen: 990, type: 'TV', type_reason: 'its model',
  iphone: false, marked_iphone: false, model: 'UA77', maker: 'LG', services: ['AirPlay'], arrived: 900,
  arrival_seen: true, away_before: null, visits: 1, ...extra,
});
const snapshot = (state = {}) => ({
  run_id: 'r1',
  revision: 0,
  state: {
    network: '192.168.40.0/24', count: 2, scans: 3, warming_up: false, now: 1000, last_scan_at: 995,
    devices: [device(), device({ip: '192.168.40.1', name: null, kind: 'router', type: 'Router', private: true})],
    events: [{kind: 'joined', ip: '192.168.40.197', mac: 'e0', name: 'LGwebOSTV', at: 880, count: 2, away: null, type: 'TV'}],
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
  assert.deepEqual(view.devices.map(row => row.tags), [['TV'], ['router']]);
  assert.match(view.events[0], /: LGwebOSTV arrived, first visit$/);
  assert.deepEqual(view.iphones, ['No iPhone seen yet']);
  assert.equal(view.canTest, true);
  assert.equal(view.note, '');
  assert.equal(liveView(status, snapshot({error: 'only 223 of 253 addresses probed'})).note,
    'Scan problem: only 223 of 253 addresses probed.');
  assert.equal(liveView(status, snapshot({count: 60})).note, 'Showing 2 of 60 devices.');
});

test('first scan, learning, and no network', () => {
  assert.equal(liveView(status, snapshot({scans: 0, devices: []})).line, 'Scanning the network for the first time…');
  assert.match(liveView(status, snapshot({warming_up: true})).line, /no alerts yet$/);
  assert.equal(liveView(status, snapshot({error: 'no network', devices: []})).line, 'No network: no network');
});

const phone = extra => device({
  name: 'Sam’s iPhone', type: 'iPhone', iphone: true, private: true, arrived: 940, away_before: 18000, visits: 4, ...extra,
});

test('a device has its details', () => {
  const row = deviceRow(phone(), 1000);
  const details = Object.fromEntries(row.details);
  assert.equal(details['Away before that'], '5 h');
  assert.equal(details['MAC address'], 'e0:85:4d:08:c9:0e (private)');
  assert.equal(details.Model, 'LG UA77');
  assert.equal(details.Visits, '4');
  const hp = deviceRow(device({maker: 'HP', model: 'HP ENVY'}), 1000).details;
  assert.equal(Object.fromEntries(hp).Model, 'HP ENVY');
  assert.match(details['Here since'], /\(1 min ago\)$/);
  assert.equal(row.mark, null);
  const early = Object.fromEntries(deviceRow(phone({arrival_seen: false}), 1000).details);
  assert.match(early['Here since'], /^before .*watching began$/);
});

test('quiet and away devices say for how long', () => {
  assert.deepEqual(deviceRow(device({present: false, last_seen: 700}), 1000).tags, ['TV', 'quiet 5 min']);
  const gone = deviceRow(device({last_seen: 700}), 1000, {away: true});
  assert.deepEqual(gone.tags, ['TV', 'away 5 min']);
  assert.ok(!gone.details.some(([label]) => label === 'Here since'));
});

test('only an unrecognized or marked device can be marked', () => {
  assert.equal(deviceRow(device({name: null, type: 'Unknown'}), 1000).name, 'Unknown device');
  assert.equal(deviceRow(device({type: 'Unknown'}), 1000).mark, true);
  assert.equal(deviceRow(phone({marked_iphone: true}), 1000).mark, false);
  assert.equal(deviceRow(device({kind: 'router'}), 1000).mark, null);
});

test('iPhones say when they came and how long they were gone', () => {
  const state = snapshot({devices: [phone(), phone({arrival_seen: false}), phone({away_before: null})],
    away: [phone({last_seen: 700})]}).state;
  const lines = iphoneLines(state);
  assert.match(lines[0], /^Sam’s iPhone arrived .*, after 5 h away$/);
  assert.equal(lines[1], 'Sam’s iPhone is here, since before watching began');
  assert.match(lines[2], /on its first visit$/);
  assert.match(lines[3], /^Sam’s iPhone is away, last here .*\(5 min ago\)$/);
});

test('events', () => {
  const event = {kind: 'joined', ip: '1.2.3.4', name: null, type: 'iPhone', at: 990, away: 7300};
  assert.match(eventLine(event, 1000), /: iPhone arrived, away 2 h$/);
  assert.match(eventLine({...event, kind: 'left', type: 'Unknown'}, 1000), /: 1\.2\.3\.4 left$/);
});
