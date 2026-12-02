class FinVoiceRecorder extends AudioWorkletProcessor {
  constructor() {
    super();
    this.chunk = new Int16Array(512);
    this.offset = 0;
  }

  process(inputs) {
    const samples = inputs[0]?.[0];
    if (!samples) return true;
    for (const sample of samples) {
      this.chunk[this.offset++] = Math.max(-1, Math.min(1, sample)) * 32767;
      if (this.offset === this.chunk.length) {
        this.port.postMessage(this.chunk.buffer, [this.chunk.buffer]);
        this.chunk = new Int16Array(512);
        this.offset = 0;
      }
    }
    return true;
  }
}

registerProcessor('finvoice-recorder', FinVoiceRecorder);
