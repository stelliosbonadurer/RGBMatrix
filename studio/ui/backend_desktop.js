// The desktop app's back end: the local Python server (studio/desktop/server.py).

const socketUrl = path => `${location.origin.replace(/^http/, 'ws')}/studio/${path}`;

async function post(path, body) {
  const response = await fetch(`/studio/${path}`, {method: 'POST', body});
  if (!response.ok) throw new Error((await response.json()).error);
}

export function connect(say) {
  let picture = () => {};
  let stats = () => {};
  let socket = null;
  let active = false;

  // Open from the start: the app ends when no page holds this connection.
  const open = () => {
    socket = new WebSocket(socketUrl('screen'));
    socket.binaryType = 'arraybuffer';
    socket.onopen = () => { say(''); socket.send(active ? 'resume' : 'pause'); };
    socket.onmessage = ({data}) => {
      if (typeof data === 'string') stats(JSON.parse(data));
      else {
        const [width, height] = new Uint16Array(data, 0, 2);
        picture(width, height, new Uint8ClampedArray(data, 4));
      }
    };
    socket.onclose = () => { say('The app has stopped. Start it again.', true); setTimeout(open, 1500); };
  };
  open();
  const send = data => { if (socket.readyState === WebSocket.OPEN) socket.send(data); };

  return {
    kind: 'desktop',
    phoneUrl: '/programs/fft',
    screen: {
      ready: Promise.resolve(),
      onPicture(callback) { picture = callback; },
      onStats(callback) { stats = callback; },
      sound: samples => send(samples),
      resize: (columns, rows) => post('size', JSON.stringify({columns, rows})),
      setActive(value) { active = value; send(value ? 'resume' : 'pause'); },
    },
    lab: {
      canReload: true,
      versions: async () => (await (await fetch('/studio/versions')).json()).versions,
      setClip: samples => post('clip', samples),
      open(version, onMessage) {
        const pipe = new WebSocket(socketUrl(`lab?version=${encodeURIComponent(version)}`));
        pipe.binaryType = 'arraybuffer';
        const waiting = [];
        pipe.onopen = () => waiting.splice(0).forEach(text => pipe.send(text));
        pipe.onmessage = ({data}) => {
          const size = new DataView(data).getUint32(0, true);
          const header = JSON.parse(new TextDecoder().decode(new Uint8Array(data, 4, size)));
          onMessage(header, data.slice(4 + size));
        };
        return {
          send(request) {
            const text = JSON.stringify(request);
            if (pipe.readyState === WebSocket.CONNECTING) waiting.push(text);
            else if (pipe.readyState === WebSocket.OPEN) pipe.send(text);
          },
          close() { pipe.onmessage = null; pipe.close(); },
        };
      },
    },
  };
}
