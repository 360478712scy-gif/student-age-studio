// 收音：每 0.1 秒交出一段 16 kHz 单声道 PCM16。只用在 AudioContext({ sampleRate: 16000 }) 里，换采样率由浏览器做
registerProcessor('pcm16', class extends AudioWorkletProcessor {
  constructor() { super(); this.data = new Int16Array(1600); this.at = 0; }
  process([input]) {
    for (const v of input[0] || []) {
      this.data[this.at++] = Math.max(-1, Math.min(1, v)) * 32767;
      if (this.at === 1600) { this.port.postMessage(this.data.buffer, [this.data.buffer]); this.data = new Int16Array(1600); this.at = 0; }
    }
    return true;
  }
});
