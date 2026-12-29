import test from 'node:test';
import assert from 'node:assert/strict';
import {panelView, watcherOnPanel, watcherView} from '../../matrix_controller/static/js/network_watch_model.js';
import {api} from '../../matrix_controller/static/js/api.js';

const state = extra => ({enabled: true, running: true, stale: false, now: 1000,
  scans: 3, count: 0, devices: [], away: [], events: [], network: '192.0.2.0/24',
  last_scan_at: 990, scan_interval: 60, ...extra});

test('observation can be read with no visualization running', () => {
  const view = watcherView(state());
  assert.equal(view.line, '0 devices on 192.0.2.0/24');
  assert.equal(view.timing, 'Scans every 60 seconds. Last scan 10s ago.');
  assert.equal(view.canMark, true);
  assert.equal(panelView({state: 'idle'}).active, false);
  assert.equal(panelView({state: 'idle'}).canShow, true);
});

test('the join alert shows as on only when the Pi says so', () => {
  assert.equal(watcherView(state()).alertOnJoin, false);
  assert.equal(watcherView(state({alert_on_join: true})).alertOnJoin, true);
  assert.equal(watcherView(null).alertOnJoin, false);
});

test('panel controls require the actual watcher program, independently of observation', () => {
  assert.equal(watcherOnPanel({state: 'running', visualization_id: 'fft'}), false);
  assert.equal(watcherOnPanel({state: 'idle', visualization_id: 'network_watcher'}), false);
  assert.equal(panelView({state: 'running', visualization_id: 'network_watcher'}).active, true);
  assert.equal(panelView({state: 'running', visualization_id: 'network_watcher'}).canShow, false);
  assert.equal(panelView(null).canShow, false);
  assert.equal(panelView({state: 'stopping'}).canShow, false);
});

test('disabled, first scan, scanning, errors, stale and connection loss are explicit', () => {
  assert.match(watcherView(state({enabled: false})).line, /disabled/);
  assert.match(watcherView(state({running: false})).line, /not running/);
  assert.match(watcherView(state({scans: 0})).line, /first scan/);
  assert.match(watcherView(state({scanning: true})).line, /scanning now/);
  const view = watcherView(state({error: 'No interface', stale: true,
    publication_error: 'Snapshot write failed', persistence_error: 'History write failed'}), 'Offline');
  assert.match(view.warning, /No interface/);
  assert.match(view.warning, /stale/);
  assert.match(view.warning, /last received data/);
  assert.match(view.warning, /Snapshot write failed/);
  assert.match(view.warning, /History write failed/);
  assert.equal(view.canMark, false);
  assert.equal(watcherView(null, 'Offline').canMark, false);
  assert.match(watcherView(null, 'Offline').line, /unavailable/);
});

test('background actions use the service API without a runtime run ID', async () => {
  const original = globalThis.fetch;
  const requests = [];
  globalThis.fetch = async (url, init) => {
    requests.push([url, init]);
    return {ok: true, json: async () => state()};
  };
  try {
    await api.networkWatcher();
    await api.networkWatcherAction('mark_iphone', {mac: '02:00:00:00:00:01', iphone: true});
    await api.stopNetworkWatcher('watcher-run');
    assert.equal(requests[0][0], '/api/v1/network-watcher');
    assert.equal(requests[0][1].method, 'GET');
    assert.equal(requests[1][0], '/api/v1/network-watcher/actions');
    assert.deepEqual(JSON.parse(requests[1][1].body), {
      action: 'mark_iphone', args: {mac: '02:00:00:00:00:01', iphone: true},
    });
    assert.equal(requests[2][0], '/api/v1/network-watcher/panel/stop');
    assert.deepEqual(JSON.parse(requests[2][1].body), {run_id: 'watcher-run'});
  } finally { globalThis.fetch = original; }
});
