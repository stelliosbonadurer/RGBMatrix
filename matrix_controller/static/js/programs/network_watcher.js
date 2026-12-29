// How the Network page words devices and changes (network-watcher D-007, D-010).
// Pure, for node --test.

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
