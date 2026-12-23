// Audio thread: cut the input's first channel into fixed analysis blocks, the way
// PortAudio hands main.py one `analysis_window` block per callback, and post each
// block to the runtime worker over the port it sends us.

class CaptureProcessor extends AudioWorkletProcessor {
  constructor(options) {
    super();
    this.blockSize = options.processorOptions.blockSize;
    this.block = new Float32Array(this.blockSize);
    this.filled = 0;
    this.target = null;
    this.port.onmessage = event => {
      if (event.data.type === 'target') this.target = event.data.port;
    };
  }

  process(inputs) {
    const channel = inputs[0] && inputs[0][0];
    if (!channel || !this.target) return true;
    let offset = 0;
    while (offset < channel.length) {
      const count = Math.min(channel.length - offset, this.blockSize - this.filled);
      this.block.set(channel.subarray(offset, offset + count), this.filled);
      this.filled += count;
      offset += count;
      if (this.filled === this.blockSize) {
        this.target.postMessage(this.block, [this.block.buffer]);
        this.block = new Float32Array(this.blockSize);
        this.filled = 0;
      }
    }
    return true;
  }
}

registerProcessor('rgb-capture', CaptureProcessor);
