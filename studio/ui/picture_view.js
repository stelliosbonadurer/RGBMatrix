// Draws the panel's picture as large as fits on one canvas, in this window or another.

export class PictureView {
  constructor(canvas) {
    this.canvas = canvas;
    this.window = canvas.ownerDocument.defaultView;
    this.context = canvas.getContext('2d', {alpha: false});
    this.small = document.createElement('canvas'); // one pixel for each mixel
    this.mask = null; // the dark between round or spaced mixels
    this.observer = new this.window.ResizeObserver(([entry]) => {
      const pixels = entry.devicePixelContentBoxSize?.[0];
      const ratio = this.window.devicePixelRatio;
      canvas.width = pixels?.inlineSize || Math.round(entry.contentRect.width * ratio);
      canvas.height = pixels?.blockSize || Math.round(entry.contentRect.height * ratio);
      this.redraw?.();
    });
    this.observer.observe(canvas);
  }

  maskFor(shape, cell) {
    const key = `${shape} ${cell}`;
    if (this.mask?.key === key) return this.mask.pattern;
    const tile = document.createElement('canvas');
    tile.width = tile.height = cell;
    const ink = tile.getContext('2d');
    ink.fillStyle = '#000';
    ink.fillRect(0, 0, cell, cell);
    ink.globalCompositeOperation = 'destination-out';
    if (shape === 'round') {
      ink.beginPath();
      ink.arc(cell / 2, cell / 2, cell * 0.44, 0, Math.PI * 2);
      ink.fill();
    } else {
      const gap = Math.max(1, Math.round(cell * 0.1));
      ink.fillRect(0, 0, cell - gap, cell - gap);
    }
    this.mask = {key, pattern: this.context.createPattern(tile, 'repeat')};
    return this.mask.pattern;
  }

  draw(picture, shape) {
    const {canvas, context, small} = this;
    context.fillStyle = '#000';
    context.fillRect(0, 0, canvas.width, canvas.height);
    if (!picture) return;
    if (small.width !== picture.width || small.height !== picture.height) {
      small.width = picture.width;
      small.height = picture.height;
    }
    small.getContext('2d').putImageData(picture, 0, 0);
    const cell = Math.max(1, Math.floor(Math.min(canvas.width / small.width, canvas.height / small.height)));
    const width = cell * small.width, height = cell * small.height;
    context.imageSmoothingEnabled = false;
    context.save();
    context.translate((canvas.width - width) >> 1, (canvas.height - height) >> 1);
    context.drawImage(small, 0, 0, width, height);
    if (shape !== 'solid' && cell >= 4) {
      context.fillStyle = this.maskFor(shape, cell);
      context.fillRect(0, 0, width, height);
    }
    context.restore();
  }
}

export function toggleFullscreen(element) {
  const page = element.ownerDocument;
  return page.fullscreenElement ? page.exitFullscreen() : element.requestFullscreen();
}

// A window with only the picture. It has no page of its own: this page draws in it, so
// the program, the sound, and the controls go on as they are. Null if it was blocked.
export function openPictureWindow(onClose) {
  const popup = window.open('', '', 'popup,width=720,height=720');
  if (!popup) return null;
  const page = popup.document;
  page.title = 'Evolvi Studio: picture';
  Object.assign(page.body.style, {margin: 0, background: '#000', overflow: 'hidden'});
  const canvas = page.createElement('canvas');
  canvas.setAttribute('role', 'img');
  canvas.setAttribute('aria-label', 'What the panel shows');
  Object.assign(canvas.style, {display: 'block', width: '100vw', height: '100vh'});
  page.body.append(canvas);
  canvas.ondblclick = () => toggleFullscreen(canvas);
  page.onkeydown = event => { if (event.key === 'f' && !event.metaKey && !event.ctrlKey) toggleFullscreen(canvas); };
  page.onfullscreenchange = () => { canvas.style.cursor = page.fullscreenElement ? 'none' : ''; };
  const view = new PictureView(canvas);
  popup.addEventListener('pagehide', () => { view.observer.disconnect(); popup.close(); onClose(); }, {once: true});
  return view;
}
