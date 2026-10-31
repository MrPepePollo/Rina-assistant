// Micrófono: solo está abierto mientras se habla, y el audio se queda en memoria hasta enviarlo.
const SAMPLE_RATE = 16000;
const MAX_SECONDS = 60;

export class Mic {
  private context: AudioContext | null = null;
  private stream: MediaStream | null = null;
  private chunks: Float32Array[] = [];
  private samples = 0;
  recording = false;

  constructor(private readonly onLevel: (level: number) => void) {}

  async start(): Promise<void> {
    if (this.recording) return;
    this.recording = true;
    this.chunks = [];
    this.samples = 0;
    // La cancelación de eco evita que Rina se oiga a sí misma por los altavoces.
    const stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
    if (!this.recording) {
      for (const track of stream.getTracks()) track.stop();
      return;
    }
    this.stream = stream;
    this.context = new AudioContext({ sampleRate: SAMPLE_RATE });
    await this.context.audioWorklet.addModule("mic-worklet.js");
    const node = new AudioWorkletNode(this.context, "mic-capture");
    node.port.onmessage = (event: MessageEvent<Float32Array>) => {
      if (this.samples >= MAX_SECONDS * SAMPLE_RATE) return;
      this.chunks.push(event.data);
      this.samples += event.data.length;
      let peak = 0;
      for (const value of event.data) peak = Math.max(peak, Math.abs(value));
      this.onLevel(peak);
    };
    this.context.createMediaStreamSource(stream).connect(node);
  }

  /** Cierra el micrófono y devuelve PCM de 16 bits. */
  stop(): ArrayBuffer {
    this.recording = false;
    for (const track of this.stream?.getTracks() ?? []) track.stop();
    this.stream = null;
    void this.context?.close();
    this.context = null;
    this.onLevel(0);
    const pcm = new Int16Array(this.samples);
    let at = 0;
    for (const chunk of this.chunks) {
      for (const value of chunk) pcm[at++] = Math.max(-1, Math.min(1, value)) * 32767;
    }
    this.chunks = [];
    return pcm.buffer;
  }
}
