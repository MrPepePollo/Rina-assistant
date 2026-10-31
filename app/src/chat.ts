// Conexión con el backend, subtítulos y voz sincronizada con la boca.
import type { RinaBoard, ServerUpdate, Widget } from "./boardUi";
import { dotIcon, paintDots } from "./dotFont";
import { Mic } from "./mic";

const SOCKET_URL = "ws://127.0.0.1:8765/ws";
const RECONNECT_MS = 2000;
const EXPRESSION_HOLD_MS = 2500;
const SUBTITLE_HOLD_MS = 7000;
const SILENT_READING_MS = 3500;
const PTT_KEY = "F8";
const MIN_RECORDING_SAMPLES = 16000 * 0.3;
// Con `rina escucha` no hay nada que soltar: termina tras un silencio.
const SPEECH_LEVEL = 0.04;
const END_SILENCE_MS = 1300;
const NO_SPEECH_GIVE_UP_MS = 8000;
const METER_COLUMNS = 22;
const OUTFIT_DELAY_MS = 2600;
const CUE_START_HZ: [number, number] = [660, 990];
const CUE_END_HZ: [number, number] = [990, 660];
const CUE_NOTE_S = 0.07;
const METER_ROWS = 5;
const INPUT_PLACEHOLDER = "Escríbele a Rina…";

export type RinaState = "idle" | "thinking" | "speaking";

export interface Stage {
  setState(state: RinaState): void;
  setExpression(name: string): void;
  setSpeechMouth(name: string | null): void;
  setPresent(present: boolean, focus?: boolean): void;
  setOutfit(outfit: string): void;
}

interface Reply {
  type: "reply";
  notice: boolean;
  widget: Widget | null;
  boardAction: "open" | "close" | null;
  outfit: string | null;
  expression: string;
  ja: string;
  es: string;
  call: string | null;
  timeline: [number, string | null][];
  duration: number | null;
  hasAudio: boolean;
  error: string | null;
  llmMs: number;
  ttsMs: number;
}

export interface TurnReport {
  firstAudioMs: number | null;
  llmMs: number;
  ttsMs: number;
  expression: string;
  ja: string;
  es: string;
  call: string | null;
  error: string | null;
  mouthChanges: number;
  duration: number | null;
  ended: boolean;
}

export class Chat {
  private readonly audio = new AudioContext();
  private socket: WebSocket | null = null;
  private source: AudioBufferSourceNode | null = null;
  private timeline: [number, string | null][] = [];
  private timelineIndex = 0;
  private startedAt = 0;
  private pending: Reply | null = null;
  private decoding = false;
  private awaitingReply = false;
  // Los avisos esperan su turno: nunca cortan lo que Rina está diciendo.
  private notices: ({ reply: Reply; audio: ArrayBuffer | null } | { present: boolean })[] = [];
  private noticeWaitingAudio: Reply | null = null;
  private sentAt = 0;
  private readonly mic = new Mic((level) => this.onMicLevel(level));
  private listening = false;
  private handsFree = false;
  private heardSpeech = false;
  private lastSpeechAt = 0;
  private listenStartedAt = 0;
  private userHidden = false;
  private quiet = false;
  // Se mantiene hasta conectar: el backend debe saberlo antes de decidir si Rina se oculta.
  private showOnConnect = window.rinaWindow.takeShow();
  private readonly meter = Array.from({ length: METER_COLUMNS }, () => 0);
  private expressionTimer = 0;
  private subtitleTimer = 0;
  connected = false;
  lastTurn: TurnReport | null = null;
  get audioState(): AudioContextState {
    return this.audio.state;
  }

  constructor(
    private readonly stage: Stage,
    private readonly elements: { es: HTMLElement; ja: HTMLElement; panel: HTMLElement; input: HTMLInputElement },
    private readonly board: RinaBoard,
  ) {
    this.connect();
    window.rinaWindow.onShowRequested(() => this.showWindow());
    const micButton = document.getElementById("mic") as HTMLButtonElement;
    micButton.append(dotIcon("mic", 2));
    this.holdToTalk(micButton);
    window.addEventListener("keydown", (event) => {
      // Escribir con Rina enfocada va al cuadro de texto, sin tener que pulsarlo antes. El espacio sigue activando botones.
      if (event.key.length === 1 && event.key !== " " && !event.ctrlKey && !event.altKey && !event.metaKey && !(event.target instanceof HTMLInputElement)) elements.input.focus();
      if (event.key === PTT_KEY && !event.repeat) {
        event.preventDefault();
        void this.startListening(false);
      }
    });
    window.addEventListener("keyup", (event) => {
      if (event.key === PTT_KEY) this.stopListening();
    });
    // Soltar la tecla en otra ventana no llegaría aquí: el micrófono no debe quedar abierto.
    window.addEventListener("blur", () => {
      if (!this.handsFree) this.stopListening();
    });
    // El cuadro aparece al enfocarlo aunque el cursor esté en otra parte.
    window.addEventListener("focus", () => document.body.classList.add("typing"));
    window.addEventListener("blur", () => document.body.classList.remove("typing"));
    if (document.hasFocus()) document.body.classList.add("typing");
    elements.input.addEventListener("keydown", (event) => {
      if (event.key === "Enter" && elements.input.value.trim()) {
        this.send(elements.input.value);
        elements.input.value = "";
      } else if (event.key === "Escape") {
        // Con el tablero abierto y Rina callada, Esc lo cierra; si no, corta lo que esté haciendo.
        if (this.board.isOpen && !this.source && !this.pending && !this.awaitingReply && !elements.input.value) void this.board.close();
        else this.cancel();
      }
    });
  }

  /** Un botón que escucha mientras se mantiene pulsado. */
  holdToTalk(button: HTMLElement): void {
    button.addEventListener("pointerdown", (event) => {
      button.setPointerCapture(event.pointerId);
      void this.startListening(false);
    });
    button.addEventListener("pointerup", () => this.stopListening());
    button.addEventListener("pointercancel", () => this.stopListening());
  }

  /** Al empezar, Rina se calla y se cancela lo que estuviera pensando: esa es la interrupción. */
  async startListening(handsFree: boolean): Promise<void> {
    if (this.listening) return;
    this.listening = true;
    this.handsFree = handsFree;
    this.heardSpeech = false;
    this.listenStartedAt = performance.now();
    this.stopSpeech();
    this.pending = null;
    this.awaitingReply = false;
    this.request({ type: "voice_start" });
    document.body.classList.add("listening");
    this.stage.setState("idle");
    this.stage.setExpression("wakuwaku");
    clearTimeout(this.subtitleTimer);
    this.elements.panel.hidden = true;
    this.elements.input.placeholder = "Te escucho…";
    this.meter.fill(0);
    this.paintMeter();
    try {
      await this.mic.start();
      // Con el atajo Rina puede estar oculta: el tono suena con el micrófono ya abierto, para no perder el inicio de la frase.
      if (handsFree && this.listening) this.playCue(CUE_START_HZ);
    } catch (error) {
      console.warn(error);
      this.finishListening();
      this.mic.stop();
      this.showLine("No puedo usar el micrófono. Revisa que esté conectado y permitido.", "");
      this.finishTurn(EXPRESSION_HOLD_MS);
    }
  }

  stopListening(): void {
    if (!this.listening) return;
    this.finishListening();
    if (this.handsFree) this.playCue(CUE_END_HZ);
    const pcm = this.mic.stop();
    if (pcm.byteLength / 2 < MIN_RECORDING_SAMPLES) {
      this.showLine("Mantén pulsado mientras hablas.", "");
      this.finishTurn(EXPRESSION_HOLD_MS);
      return;
    }
    if (this.socket?.readyState !== WebSocket.OPEN) return;
    this.sentAt = performance.now();
    this.awaitingReply = true;
    this.lastTurn = null;
    void this.audio.resume();
    this.socket.send(pcm);
  }

  private playCue([first, second]: [number, number]): void {
    void this.audio.resume();
    const start = this.audio.currentTime;
    for (const [index, frequency] of [first, second].entries()) {
      const tone = this.audio.createOscillator();
      const gain = this.audio.createGain();
      tone.frequency.value = frequency;
      gain.gain.value = 0.12;
      tone.connect(gain).connect(this.audio.destination);
      tone.start(start + index * CUE_NOTE_S);
      tone.stop(start + (index + 1) * CUE_NOTE_S);
    }
  }

  private finishListening(): void {
    this.listening = false;
    document.body.classList.remove("listening");
    this.elements.input.placeholder = INPUT_PLACEHOLDER;
  }

  private onMicLevel(level: number): void {
    if (this.listening) {
      this.meter.shift();
      this.meter.push(level);
      this.paintMeter();
    }
    if (!this.handsFree || !this.listening) return;
    const now = performance.now();
    if (level > SPEECH_LEVEL) {
      this.heardSpeech = true;
      this.lastSpeechAt = now;
    } else if (this.heardSpeech ? now - this.lastSpeechAt > END_SILENCE_MS : now - this.listenStartedAt > NO_SPEECH_GIVE_UP_MS) {
      this.stopListening();
    }
  }

  /** Tu voz en puntos: confirma que el micrófono te está oyendo. */
  private paintMeter(): void {
    const rows = Array.from({ length: METER_ROWS }, (_, row) =>
      this.meter.map((level) => {
        const height = Math.ceil(Math.min(1, level * 3.5) * METER_ROWS);
        const middle = (METER_ROWS - 1) / 2;
        return Math.abs(row - middle) <= Math.max(0, height - 1) / 2;
      }),
    );
    paintDots(document.getElementById("mic-meter") as HTMLCanvasElement, rows, { dot: 2, gap: 1 });
  }

  private showLine(es: string, ja: string): void {
    clearTimeout(this.subtitleTimer);
    this.elements.es.textContent = es;
    this.elements.ja.textContent = ja;
    this.elements.panel.hidden = false;
  }

  toggleQuiet(): void {
    this.request({ type: "quiet", on: !this.quiet });
  }

  /** `rina alternar`: al volver toma el foco, porque se ha pedido expresamente. */
  private toggleWindow(): void {
    this.userHidden = !this.userHidden;
    if (this.userHidden) void this.board.closeNow();
    this.stage.setPresent(!this.userHidden, !this.userHidden);
    this.request({ type: "presence", hidden: this.userHidden });
  }

  /** Pulsaron el icono con Rina ya abierta: vuelve aunque estuviera oculta o hubiera una partida. */
  private showWindow(): void {
    this.userHidden = false;
    this.stage.setPresent(true, true);
    this.request({ type: "presence", hidden: false });
    this.request({ type: "show" });
  }

  /** Mensajes del tablero que no llevan voz: refrescar datos y controlar la música. */
  request(message: Record<string, unknown>): void {
    if (this.socket?.readyState === WebSocket.OPEN) this.socket.send(JSON.stringify(message));
  }

  /** El backend anuncia el tablero con la voz de Rina solo si sabe que está cerrado. */
  boardChanged(open: boolean): void {
    if (this.socket?.readyState === WebSocket.OPEN) this.socket.send(JSON.stringify({ type: "board", open }));
  }

  private connect(): void {
    const socket = new WebSocket(this.showOnConnect ? `${SOCKET_URL}?show=1` : SOCKET_URL);
    socket.binaryType = "arraybuffer";
    socket.onopen = () => {
      this.connected = true;
      this.showOnConnect = false;
      this.elements.input.placeholder = INPUT_PLACEHOLDER;
      this.boardChanged(this.board.isOpen);
    };
    socket.onclose = () => {
      this.connected = false;
      this.awaitingReply = false;
      this.noticeWaitingAudio = null;
      this.elements.input.placeholder = "Conectando con Rina…";
      this.stage.setState("idle");
      setTimeout(() => this.connect(), RECONNECT_MS);
    };
    socket.onmessage = (event) => {
      if (typeof event.data === "string") this.onEvent(JSON.parse(event.data));
      else if (this.noticeWaitingAudio) this.enqueueNotice(this.noticeWaitingAudio, event.data as ArrayBuffer);
      else void this.playAudio(event.data as ArrayBuffer);
    };
    this.socket = socket;
  }

  send(text: string): void {
    if (this.socket?.readyState !== WebSocket.OPEN) return;
    this.stopSpeech();
    this.sentAt = performance.now();
    this.awaitingReply = true;
    this.lastTurn = null;
    void this.audio.resume();
    this.socket.send(JSON.stringify({ type: "user", text }));
  }

  cancel(): void {
    this.stopSpeech();
    this.pending = null;
    this.awaitingReply = false;
    this.notices = this.notices.filter((item) => "present" in item);
    this.stage.setState("idle");
    this.stage.setExpression("neutral");
    if (this.socket?.readyState === WebSocket.OPEN) this.socket.send(JSON.stringify({ type: "cancel" }));
  }

  /** Mueve la boca según el reloj del audio. Se llama en cada fotograma. */
  update(): void {
    if (!this.source) return;
    const position = this.audio.currentTime - this.startedAt - (this.audio.outputLatency || 0);
    while (this.timelineIndex < this.timeline.length && this.timeline[this.timelineIndex][0] <= position) {
      this.stage.setSpeechMouth(this.timeline[this.timelineIndex][1]);
      this.timelineIndex++;
      if (this.lastTurn) this.lastTurn.mouthChanges++;
    }
  }

  private onEvent(event: Reply | { type: "state"; state: RinaState } | { type: "game_mode"; on: boolean } | { type: "listen_toggle" } | { type: "toggle_window" } | { type: "quiet_state"; on: boolean } | { type: "heard"; text: string } | ServerUpdate): void {
    if (event.type === "toggle_window") {
      this.toggleWindow();
    } else if (event.type === "quiet_state") {
      this.quiet = event.on;
      (document.getElementById("quiet") as HTMLElement).setAttribute("aria-pressed", String(event.on));
    } else if (event.type === "listen_toggle") {
      if (this.listening) this.stopListening();
      else void this.startListening(true);
    } else if (event.type === "heard") {
      if (event.text) this.showLine(`«${event.text}»`, "");
    } else if (event.type === "widget_update" || event.type === "player_state" || event.type === "memory_data") {
      this.board.onServer(event);
    } else if (event.type === "game_mode") {
      // Al entrar termina primero lo que estaba diciendo; al salir aparece enseguida.
      if (event.on) void this.board.closeNow();
      if (event.on) this.notices.push({ present: false });
      else this.notices.unshift({ present: true });
      this.playNextNotice();
    } else if (event.type === "reply" && event.notice) {
      if (event.hasAudio) this.noticeWaitingAudio = event;
      else this.enqueueNotice(event, null);
    } else if (event.type === "reply") {
      this.awaitingReply = false;
      this.showReply(event);
    } else {
      this.stage.setState(event.state);
      if (event.state === "thinking") this.stage.setExpression("thinking");
    }
  }

  private enqueueNotice(reply: Reply, audio: ArrayBuffer | null): void {
    this.noticeWaitingAudio = null;
    this.notices.push({ reply, audio });
    this.playNextNotice();
  }

  private playNextNotice(): void {
    // Mientras escucha no habla: sus avisos se oirían en el micrófono.
    if (this.listening || this.awaitingReply || this.pending || this.decoding || this.source) return;
    const next = this.notices.shift();
    if (!next) return;
    if ("present" in next) {
      this.stage.setPresent(next.present);
      this.playNextNotice();
      return;
    }
    this.showReply(next.reply);
    if (next.audio) void this.playAudio(next.audio);
  }

  private showReply(reply: Reply): void {
    this.lastTurn = {
      firstAudioMs: null, llmMs: reply.llmMs, ttsMs: reply.ttsMs, expression: reply.expression, ja: reply.ja, es: reply.es,
      call: reply.call, error: reply.error, mouthChanges: 0, duration: reply.duration, ended: false,
    };
    if (reply.widget) this.board.receive(reply.widget);
    if (reply.boardAction === "open") void this.board.open();
    if (reply.boardAction === "close") void this.board.close();
    // Cada traje es otro modelo y cambiarlo recarga la página: que termine la frase.
    if (reply.outfit) window.setTimeout(() => this.stage.setOutfit(reply.outfit as string), OUTFIT_DELAY_MS);
    this.stage.setExpression(reply.expression);
    this.elements.es.textContent = reply.es;
    this.elements.ja.textContent = reply.ja;
    this.elements.panel.hidden = false;
    clearTimeout(this.subtitleTimer);
    if (reply.error) console.warn(reply.error);
    if (reply.hasAudio) {
      this.pending = reply;
    } else {
      this.stage.setState("idle");
      this.finishTurn(SILENT_READING_MS);
    }
  }

  private async playAudio(data: ArrayBuffer): Promise<void> {
    const reply = this.pending;
    this.pending = null;
    if (!reply) return;
    if (this.listening) return;
    this.decoding = true;
    // Un aviso puede llegar sin que Sebas haya tocado la ventana todavía.
    await this.audio.resume();
    const buffer = await this.audio.decodeAudioData(data).finally(() => (this.decoding = false));
    this.stopSpeech();
    const source = this.audio.createBufferSource();
    source.buffer = buffer;
    source.connect(this.audio.destination);
    source.onended = () => {
      if (this.source !== source) return;
      this.stopSpeech();
      this.stage.setState("idle");
      this.finishTurn(EXPRESSION_HOLD_MS);
    };
    this.timeline = reply.timeline;
    this.timelineIndex = 0;
    this.startedAt = this.audio.currentTime;
    this.source = source;
    source.start();
    this.stage.setState("speaking");
    if (this.lastTurn) this.lastTurn.firstAudioMs = reply.notice ? 0 : Math.round(performance.now() - this.sentAt);
  }

  private finishTurn(holdMs: number): void {
    if (this.lastTurn) this.lastTurn.ended = true;
    clearTimeout(this.expressionTimer);
    this.expressionTimer = window.setTimeout(() => this.stage.setExpression("neutral"), holdMs);
    this.subtitleTimer = window.setTimeout(() => (this.elements.panel.hidden = true), SUBTITLE_HOLD_MS);
    this.playNextNotice();
  }

  private stopSpeech(): void {
    clearTimeout(this.expressionTimer);
    const source = this.source;
    this.source = null;
    if (source) {
      source.onended = null;
      source.stop();
    }
    this.stage.setSpeechMouth(null);
  }
}
