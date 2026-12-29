// Background observation is independent of the supervised panel program.
import {ago, deviceRow, eventLine, iphoneLines} from './programs/network_watcher.js';

export const watcherOnPanel = status => status?.state === 'running' && status.visualization_id === 'network_watcher';

export function panelView(status) {
  if (!status) return {line: 'Panel status unavailable. Retrying…', canShow: false, active: false};
  const active = watcherOnPanel(status);
  return {
    line: active ? 'Network Watcher is showing on the panel.'
      : status.state === 'running' ? `Another program is on the panel (${status.visualization_id}).`
        : status.state === 'starting' || status.state === 'stopping' ? 'The panel program is changing…'
          : 'Network Watcher display is off.',
    canShow: !active && !['starting', 'stopping'].includes(status.state), active,
  };
}

export function watcherView(state, unavailable = '') {
  if (!state) return {line: 'Watcher unavailable. Retrying…', timing: '', warning: unavailable,
    iphones: [], devices: [], away: [], events: [], canMark: false, alertOnJoin: false};
  const devices = state.devices || [];
  const now = state.now;
  const warnings = [unavailable ? `Connection lost: ${unavailable} Showing the last received data.` : '',
    state.stale ? 'The last scan is stale; devices shown may have changed.' : '',
    state.error ? `Scan problem: ${state.error}` : '',
    state.publication_error ? `Display data could not be updated: ${state.publication_error}` : '',
    state.persistence_error ? `Device history could not be saved: ${state.persistence_error}` : '',
    state.remembers === false ? 'Device history is not being saved.' : '',
    state.count > devices.length ? `Showing ${devices.length} of ${state.count} devices.` : ''];
  const count = `${state.count || 0} device${state.count === 1 ? '' : 's'}`;
  return {
    line: state.enabled === false ? 'Background watching is disabled.'
      : state.running === false ? 'Background watcher is not running.'
        : !state.scans ? 'Waiting for the first scan…'
          : `${count}${state.network ? ` on ${state.network}` : ''}${state.scanning ? ' · scanning now' : ''}`,
    timing: [state.scan_interval ? `Scans every ${state.scan_interval} seconds.` : '',
      state.last_scan_at ? `Last scan ${ago(now - state.last_scan_at)}.` : 'No completed scan yet.',
      state.warming_up ? 'Learning who is here.' : ''].filter(Boolean).join(' '),
    warning: warnings.filter(Boolean).join(' '),
    iphones: state.scans ? iphoneLines({...state, devices}) : [],
    devices: devices.map(device => deviceRow(device, now)),
    away: (state.away || []).map(device => deviceRow(device, now, {away: true})),
    events: [...(state.events || [])].reverse().slice(0, 10).map(event => eventLine(event, now)),
    alertOnJoin: state.alert_on_join === true,
    canMark: !unavailable && state.enabled !== false && state.running !== false,
  };
}
