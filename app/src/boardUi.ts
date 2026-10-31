// Rina-chan Board: ocupa toda la ventana mientras el modelo descansa. Los datos llegan como texto y se dibujan aquí.
import "@fontsource/dotgothic16/400.css";
import "./board.css";
import { dotIcon, dotImage, dotText, dotWidth, faceRows, forgetImage, paintDots, paintStar, paintText } from "./dotFont";

const MEDIA_BASE = "http://127.0.0.1:8765";

export interface Source {
  title: string;
  url: string;
}

export interface MatchEvent {
  minute: string;
  player: string;
  side: "home" | "away";
  kind: "goal" | "penalty" | "own" | "red";
}

export interface Match {
  league: string;
  home: string;
  away: string;
  homeScore: string | null;
  awayScore: string | null;
  homeShort: string;
  awayShort: string;
  homeLogo: string | null;
  awayLogo: string | null;
  homeForm: string;
  awayForm: string;
  events: MatchEvent[];
  state: "pre" | "in" | "post";
  label: string;
  day: string;
  time: string;
}

export interface SongState {
  title: string;
  artist: string;
  album: string | null;
  image: string | null;
  duration: number;
  elapsed: number;
  paused: boolean;
  next: string | null;
}

export type Widget = { open: boolean; title: string } & (
  | { type: "matches"; subtitle: string; source: string; matches: Match[]; logo: string | null; refresh: Record<string, unknown> | null }
  | { type: "release"; days: number | null; iso: string | null; released: boolean; date: string; note: string; sources: Source[]; image: string | null }
  | { type: "news"; headlines: { title: string; source: string; date: string; url: string | null; image: string | null }[]; note: string }
  | { type: "answer"; text: string; sources: Source[] }
  | ({ type: "song" } & SongState)
  | { type: "session"; duration: string; seconds: number; today: string; days: { day: string; seconds: number }[]; image: string | null }
  | { type: "command"; ok: boolean; code: number; duration: string; lines: string[] }
  | { type: "practice"; ja: string; reading: string; romaji: string; es: string; level: number; heard: string | null; score: number | null;
      parts: { text: string; ok: boolean }[]; streak: number; mastered: number; total: number }
  | { type: "history"; query?: string; day?: string | null }
  | { type: "captures" }
  | { type: "memory" }
);

interface TalkLine {
  id: number;
  role: "user" | "assistant";
  es: string;
  ja: string | null;
  day: string;
  at: string;
  private: boolean;
  capture: string | null;
}

type MemoryView = "history" | "captures" | "memory";

interface HistoryData {
  days: { day: string; messages: number }[];
  day: string | null;
  query: string;
  messages?: TalkLine[];
  results?: TalkLine[];
}

interface CapturesData {
  captures: { token: string; game: string | null; ja: string; es: string; detail: string; at: string; day: string }[];
  keepDays: number | null;
  private: boolean;
}

interface MemoryData {
  private: boolean;
  preferences: { key: string; value: string; origin: string }[];
  summaries: { id: number; day: string; text: string; stale: number }[];
  musicLog: boolean;
  musicDays: number;
  artists: { artist: string; seconds: number }[];
  games: { name: string; seconds: number }[];
}

export type ServerUpdate =
  | { type: "widget_update"; id: number; widget: Widget | null }
  | { type: "player_state"; song: SongState | null }
  | { type: "memory_data"; view: MemoryView; seq: number; data: unknown };

const SUGGESTIONS = ["¿Qué partidos hay hoy de la Premier?", "¿Cuándo sale GTA 6?", "¿Qué noticias hay de Age of Empires?", "¿Qué suena?"];
const MAX_HISTORY = 30;
const OPEN_MS = 460;
const CLOSE_MS = 220;
const REFRESH_MS = 30000;
const MEMORY_WIDGETS: { type: MemoryView; title: string }[] = [
  { type: "history", title: "Historial" },
  { type: "captures", title: "Lo que vi" },
  { type: "memory", title: "Memoria" },
];
const MEMORY_TIMEOUT_MS = 4000;
const SEARCH_DELAY_MS = 250;
const ARM_MS = 4000;
const BACKUP_NOTE = "Lo que borres sigue en las copias de seguridad hasta que caduquen, como máximo 7 días.";
const PLAYER_POLL_MS = 3000;
const NEWS_CYCLE_MS = 7000;
const BLINK_EVERY_MS = 4200;
// En reposo el tablero va cambiando de cara. Al responder manda la expresión de esa respuesta.
const IDLE_FACES = ["neutral", "nikkorin", "wakuwaku", "wink", "teretere", "curious", "mun", "sleepy", "bikkuri", "thinking"];
const IDLE_FACE_MS = 2600;
const WEEKDAYS = ["domingo", "lunes", "martes", "miércoles", "jueves", "viernes", "sábado"];
const WEEK_LETTERS = ["D", "L", "M", "X", "J", "V", "S"];
const FORM_LETTERS: Record<string, string> = { W: "G", D: "E", L: "P" };
const EVENT_MARKS: Record<MatchEvent["kind"], string> = { goal: "", penalty: " (pen.)", own: " (p.p.)", red: " · roja" };

function element<K extends keyof HTMLElementTagNameMap>(tag: K, className?: string, text?: string): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function clockOf(seconds: number): string {
  const total = Math.max(0, Math.floor(seconds));
  return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, "0")}`;
}

function isMemoryView(type: string): type is MemoryView {
  return MEMORY_WIDGETS.some((widget) => widget.type === type);
}

function timeOf(iso: string): string {
  const date = new Date(iso);
  return `${String(date.getHours()).padStart(2, "0")}:${String(date.getMinutes()).padStart(2, "0")}`;
}

function dayLabel(day: string): string {
  const date = new Date(`${day}T12:00:00`);
  return `${WEEKDAYS[date.getDay()]} ${date.getDate()}/${date.getMonth() + 1}`;
}

function minutesLabel(seconds: number): string {
  const minutes = Math.round(seconds / 60);
  return minutes < 60 ? `${minutes} min` : `${Math.floor(minutes / 60)} h ${minutes % 60} min`;
}

/** Marca las palabras buscadas sin pasar por HTML: el texto viene de la conversación. */
function highlighted(node: HTMLElement, text: string, query: string): HTMLElement {
  const words = query.trim().split(/\s+/).filter(Boolean).map((word) => word.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  if (!words.length) {
    node.textContent = text;
    return node;
  }
  text.split(new RegExp(`(${words.join("|")})`, "gi")).forEach((part, index) => {
    node.append(index % 2 ? element("mark", undefined, part) : part);
  });
  return node;
}

function reducedMotion(): boolean {
  return matchMedia("(prefers-reduced-motion: reduce)").matches;
}

interface Entry {
  id: number;
  widget: Widget;
  at: Date;
}

export class RinaBoard {
  private readonly history: Entry[] = [];
  private active: Entry | null = null;
  private expression = "neutral";
  private talking = false;
  private blinking = false;
  private nextId = 1;
  private clockTimer = 0;
  private blinkTimer = 0;
  private faceTimer = 0;
  private idleFace = 0;
  // Lo que un widget tiene en marcha: se detiene al cambiar de widget o cerrar.
  private running: (() => void)[] = [];
  private readonly expanded = new Set<string>();
  private songView: ((song: SongState | null) => void) | null = null;
  private memorySeq = 0;
  private memoryView: ((data: unknown) => void) | null = null;
  isOpen = false;

  constructor(
    private readonly api: {
      setBoard(open: boolean): Promise<unknown>;
      moveBy(dx: number, dy: number): void;
      openLink(url: string): void;
      send(text: string): void;
      request(message: Record<string, unknown>): void;
      holdToTalk(button: HTMLElement): void;
      changed(open: boolean): void;
      modelVisible(visible: boolean): void;
    },
  ) {
    (document.getElementById("board-close") as HTMLElement).addEventListener("click", () => void this.close());
    this.enableDrag(document.getElementById("board-head") as HTMLElement);
    this.renderEmpty();
    this.renderMemoryLinks();
    window.addEventListener("resize", () => this.layoutOrigin());
    window.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && this.isOpen && !(event.target instanceof HTMLInputElement)) void this.close();
    });
  }

  private enableDrag(handle: HTMLElement): void {
    handle.addEventListener("pointerdown", (event) => {
      if ((event.target as HTMLElement).closest("button")) return;
      handle.setPointerCapture(event.pointerId);
      let lastX = event.screenX;
      let lastY = event.screenY;
      const move = (next: PointerEvent): void => {
        this.api.moveBy(next.screenX - lastX, next.screenY - lastY);
        lastX = next.screenX;
        lastY = next.screenY;
      };
      const end = (): void => {
        handle.removeEventListener("pointermove", move);
        handle.removeEventListener("pointerup", end);
        handle.removeEventListener("pointercancel", end);
      };
      handle.addEventListener("pointermove", move);
      handle.addEventListener("pointerup", end);
      handle.addEventListener("pointercancel", end);
    });
  }

  /** Lo pedido se abre y pasa al frente. Lo que ocurrió por su cuenta solo queda en la lista. */
  receive(widget: Widget): void {
    // Un solo reproductor: una canción nueva actualiza el que ya estaba en la lista.
    const single = widget.type === "song" || widget.type === "practice" || isMemoryView(widget.type);
    const existing = single ? this.history.findIndex((entry) => entry.widget.type === widget.type) : -1;
    if (existing >= 0) this.history.splice(existing, 1);
    const entry = { id: this.nextId++, widget, at: new Date() };
    this.history.unshift(entry);
    this.history.length = Math.min(this.history.length, MAX_HISTORY);
    if (widget.open || !this.active) this.select(entry);
    else this.renderRail();
    if (!widget.open) return;
    if (this.isOpen) void this.api.setBoard(true); // Ya abierto: pasa al frente si quedó detrás.
    else void this.open();
  }

  onServer(update: ServerUpdate): void {
    if (update.type === "player_state") {
      this.songView?.(update.song);
      return;
    }
    if (update.type === "memory_data") {
      if (update.seq === this.memorySeq) this.memoryView?.(update.data);
      return;
    }
    const entry = this.history.find((candidate) => candidate.id === update.id);
    if (!entry || !update.widget || update.widget.type !== "matches" || entry.widget.type !== "matches") return;
    const before = entry.widget.matches;
    entry.widget = { ...update.widget, open: entry.widget.open };
    if (entry === this.active) this.renderMatchRows(entry.widget.matches, before);
  }

  private layoutOrigin(): void {
    // La apertura nace donde estaba la cara de Rina: la esquina inferior derecha de la ventana.
    const root = document.documentElement.style;
    root.setProperty("--open-x", `${Math.max(0, window.innerWidth - 150)}px`);
    root.setProperty("--open-y", `${Math.max(0, window.innerHeight - 310)}px`);
  }

  async open(): Promise<void> {
    if (this.isOpen) return;
    this.isOpen = true;
    this.api.changed(true);
    this.api.modelVisible(false);
    await this.api.setBoard(true);
    this.layoutOrigin();
    document.body.classList.add("board-open", "board-opening");
    (document.getElementById("board") as HTMLElement).hidden = false;
    this.paintFace();
    this.lightUpTitle();
    this.tick();
    this.clockTimer = window.setInterval(() => this.tick(), 1000);
    this.blinkTimer = window.setInterval(() => this.blink(), BLINK_EVERY_MS);
    if (!reducedMotion()) {
      this.faceTimer = window.setInterval(() => {
        this.idleFace = (this.idleFace + 1) % IDLE_FACES.length;
        this.paintFace();
      }, IDLE_FACE_MS);
    }
    paintStar(document.getElementById("board-star-1") as HTMLCanvasElement, "big");
    paintStar(document.getElementById("board-star-2") as HTMLCanvasElement, "small");
    paintStar(document.getElementById("board-star-3") as HTMLCanvasElement, "big");
    if (this.active) this.select(this.active);
    window.setTimeout(() => document.body.classList.remove("board-opening"), OPEN_MS);
    (document.getElementById("input") as HTMLInputElement).focus();
  }

  private stopTimers(): void {
    clearInterval(this.clockTimer);
    clearInterval(this.blinkTimer);
    clearInterval(this.faceTimer);
    this.stopWidget();
  }

  private stopWidget(): void {
    for (const stop of this.running) stop();
    this.running = [];
    this.songView = null;
    this.memoryView = null;
    this.memorySeq++;
  }

  async close(): Promise<void> {
    if (!this.isOpen) return;
    this.isOpen = false;
    this.api.changed(false);
    this.stopTimers();
    document.body.classList.add("board-closing");
    if (!reducedMotion()) await new Promise((done) => setTimeout(done, CLOSE_MS));
    (document.getElementById("board") as HTMLElement).hidden = true;
    document.body.classList.remove("board-open", "board-closing");
    await this.api.setBoard(false);
    this.api.modelVisible(true);
  }

  /** Antes de una partida: sin animación, porque la ventana va a ocultarse. */
  async closeNow(): Promise<void> {
    if (!this.isOpen) return;
    this.isOpen = false;
    this.api.changed(false);
    this.stopTimers();
    (document.getElementById("board") as HTMLElement).hidden = true;
    document.body.classList.remove("board-open", "board-opening", "board-closing");
    await this.api.setBoard(false);
    this.api.modelVisible(true);
  }

  setExpression(name: string): void {
    this.expression = name;
    this.paintFace();
  }

  setTalking(talking: boolean): void {
    if (talking === this.talking) return;
    this.talking = talking;
    this.paintFace();
  }

  private blink(): void {
    if (this.talking || reducedMotion()) return;
    this.blinking = true;
    this.paintFace();
    window.setTimeout(() => {
      this.blinking = false;
      this.paintFace();
    }, 130);
  }

  private paintFace(): void {
    if (!this.isOpen) return;
    const resting = this.expression === "neutral" && !this.talking;
    const face = this.blinking ? "blink" : resting ? IDLE_FACES[this.idleFace] : this.expression;
    const rows = faceRows(face, this.talking);
    paintDots(document.getElementById("board-face") as HTMLCanvasElement, rows, { dot: 2, gap: 1 });
    const large = document.getElementById("board-empty-face") as HTMLCanvasElement | null;
    if (large) paintDots(large, rows, { dot: 6, gap: 2 });
  }

  private lightUpTitle(): void {
    const canvas = document.getElementById("board-title") as HTMLCanvasElement;
    const style = { dot: 2, gap: 1 };
    const started = performance.now();
    const frame = (now: number): void => {
      const progress = reducedMotion() ? 1 : Math.min(1, (now - started) / OPEN_MS);
      paintText(canvas, "RINA-CHAN BOARD", style, 1 - (1 - progress) ** 3);
      if (progress < 1) requestAnimationFrame(frame);
    };
    requestAnimationFrame(frame);
  }

  private tick(): void {
    const now = new Date();
    const time = `${String(now.getHours()).padStart(2, "0")}:${String(now.getMinutes()).padStart(2, "0")}`;
    const clock = document.getElementById("board-clock") as HTMLCanvasElement;
    paintText(clock, time, { dot: 2, gap: 1 });
    clock.setAttribute("aria-label", `Hora: ${time}`);
    (document.getElementById("board-date") as HTMLElement).textContent = `${WEEKDAYS[now.getDay()]} ${now.getDate()}`;
  }

  private select(entry: Entry): void {
    this.stopWidget();
    this.active = entry;
    this.renderRail();
    const main = document.getElementById("board-main") as HTMLElement;
    main.replaceChildren(this.renderWidget(entry));
    main.scrollTop = 0;
  }

  /** Historial, Lo que vi y Memoria siempre están a mano; no se mezclan con lo reciente. */
  private renderMemoryLinks(): void {
    (document.getElementById("board-memory") as HTMLElement).replaceChildren(
      ...MEMORY_WIDGETS.map(({ type, title }) => {
        const button = element("button", "rail-item");
        button.type = "button";
        if (this.active?.widget.type === type) button.setAttribute("aria-current", "true");
        button.append(dotIcon(type, 2), element("span", "rail-title", title));
        button.addEventListener("click", () => this.openMemory(type));
        const item = element("li");
        item.append(button);
        return item;
      }),
    );
  }

  /** Sin voz: abrirlo con un clic no necesita que Rina lo anuncie. */
  private openMemory(type: MemoryView): void {
    const existing = this.history.find((entry) => entry.widget.type === type);
    if (existing) this.select(existing);
    else this.receive({ type, open: true, title: MEMORY_WIDGETS.find((widget) => widget.type === type)?.title ?? type } as Widget);
  }

  private renderRail(): void {
    this.renderMemoryLinks();
    (document.getElementById("board-list") as HTMLElement).replaceChildren(
      ...this.history.filter((entry) => !isMemoryView(entry.widget.type)).map((entry) => {
        const button = element("button", "rail-item");
        button.type = "button";
        button.title = entry.widget.title;
        if (entry === this.active) button.setAttribute("aria-current", "true");
        const icon = dotIcon(entry.widget.type, 2);
        button.append(icon, element("span", "rail-title", entry.widget.title));
        button.addEventListener("click", () => this.select(entry));
        const item = element("li");
        item.append(button);
        return item;
      }),
    );
  }

  private renderEmpty(): void {
    const box = element("div", "board-empty");
    const face = element("canvas", "dots");
    face.id = "board-empty-face";
    face.setAttribute("aria-hidden", "true");
    box.append(face, element("h2", undefined, "Pregúntale a Rina y aparecerá aquí."));
    const list = element("ul", "suggestions");
    for (const text of SUGGESTIONS) {
      const button = element("button", "chip", text);
      button.type = "button";
      button.addEventListener("click", () => this.api.send(text));
      const item = element("li");
      item.append(button);
      list.append(item);
    }
    box.append(list);
    (document.getElementById("board-main") as HTMLElement).replaceChildren(box);
  }

  private heading(title: string, side?: string, logo?: string | null): HTMLElement {
    const head = element("header", "widget-head");
    if (logo) head.append(dotImage(MEDIA_BASE + logo, { columns: 28, rows: 28, dot: 1, gap: 0 }));
    const heading = element("h2");
    heading.append(dotText(title.slice(0, 24), { dot: 3, gap: 1 }));
    if (title.length > 24) heading.title = title;
    head.append(heading);
    if (side) head.append(element("p", "widget-side", side));
    return head;
  }

  private plainHeading(title: string): HTMLElement {
    const head = element("header", "widget-head");
    head.append(element("h2", undefined, title));
    return head;
  }

  private sources(sources: Source[]): HTMLElement | null {
    if (!sources.length) return null;
    const list = element("ul", "sources");
    for (const source of sources) {
      const item = element("li");
      item.append(this.link(source.title, source.url));
      list.append(item);
    }
    return list;
  }

  private link(text: string, url: string): HTMLAnchorElement {
    const link = element("a", undefined, text);
    link.href = url;
    link.addEventListener("click", (event) => {
      event.preventDefault();
      this.api.openLink(url);
    });
    return link;
  }

  private every(ms: number, action: () => void): void {
    const timer = window.setInterval(action, ms);
    this.running.push(() => clearInterval(timer));
  }

  private renderWidget(entry: Entry): HTMLElement {
    const widget = entry.widget;
    const root = element("article", `widget widget-${widget.type}`);
    switch (widget.type) {
      case "matches":
        this.renderMatches(root, entry, widget);
        break;
      case "release":
        this.renderRelease(root, widget);
        break;
      case "news":
        this.renderNews(root, widget);
        break;
      case "answer": {
        root.append(this.plainHeading(widget.title), element("p", "prose", widget.text));
        const sources = this.sources(widget.sources);
        if (sources) root.append(sources);
        break;
      }
      case "song":
        this.renderPlayer(root, widget);
        break;
      case "session":
        this.renderSession(root, widget);
        break;
      case "command":
        this.renderCommand(root, widget);
        break;
      case "practice":
        this.renderPractice(root, widget);
        break;
      case "history":
        this.renderHistory(root, widget);
        break;
      case "captures":
        this.renderCaptures(root);
        break;
      case "memory":
        this.renderMemory(root);
        break;
    }
    return root;
  }

  // Partidos

  private matchList: HTMLElement | null = null;

  private renderMatches(root: HTMLElement, entry: Entry, widget: Extract<Widget, { type: "matches" }>): void {
    const head = this.heading(widget.title, widget.subtitle, widget.logo);
    const tools = element("div", "widget-tools");
    const stamp = element("span");
    const refresh = element("button", "led-button", "Actualizar");
    refresh.type = "button";
    const ask = (): void => {
      if (!widget.refresh) return;
      this.api.request({ type: "refresh", id: entry.id, spec: widget.refresh });
      const now = new Date();
      stamp.textContent = `${String(now.getHours()).padStart(2, "0")}:${String(now.getMinutes()).padStart(2, "0")}`;
    };
    refresh.addEventListener("click", ask);
    tools.append(stamp, refresh);
    head.append(tools);
    this.matchList = element("div");
    root.append(head, this.matchList, element("p", "credit", `Datos de ${widget.source}. Horas en tu zona. Pulsa un partido para ver goles y racha.`));
    this.renderMatchRows(widget.matches);
    // Solo se consulta de nuevo si aún puede cambiar algo.
    const unfinished = widget.matches.some((match) => match.state !== "post");
    if (unfinished) {
      ask();
      this.every(REFRESH_MS, () => {
        const current = entry.widget;
        if (current.type === "matches" && current.matches.some((match) => match.state !== "post")) ask();
      });
    }
  }

  private matchKey(match: Match): string {
    return `${match.home}|${match.away}|${match.day}`;
  }

  private renderMatchRows(matches: Match[], before?: Match[]): void {
    if (!this.matchList) return;
    const previous = new Map((before ?? []).map((match) => [this.matchKey(match), match]));
    const days = new Set(matches.map((match) => match.day));
    const leagues = new Set(matches.map((match) => match.league));
    const list = element("ul", "match-list");
    let lastGroup = "";
    matches.forEach((match, index) => {
      const date = new Date(`${match.day}T12:00:00`);
      const group = [days.size > 1 ? `${WEEKDAYS[date.getDay()]} ${date.getDate()}` : "", leagues.size > 1 ? match.league : ""].filter(Boolean).join(" · ");
      if (group && group !== lastGroup) {
        list.append(element("li", "group-label", group));
        lastGroup = group;
      }
      const old = previous.get(this.matchKey(match));
      const scored = old && (old.homeScore !== match.homeScore || old.awayScore !== match.awayScore) && match.state === "in";
      if (scored) this.goalAlert(match);
      const item = this.matchRow(match, Boolean(scored));
      // Al actualizar no se repite la entrada: solo debe llamar la atención lo que cambió.
      item.style.setProperty("--i", before ? "0" : String(index));
      if (before) item.style.animation = "none";
      list.append(item);
    });
    this.matchList.replaceChildren(list);
  }

  private logo(path: string | null, short: string): HTMLElement {
    const fallback = (): HTMLElement => dotText(short.slice(0, 3) || "?", { dot: 1, gap: 1 });
    if (!path) return fallback();
    return dotImage(MEDIA_BASE + path, { columns: 26, rows: 26, dot: 1, gap: 0, fallback, label: short });
  }

  private matchRow(match: Match, scored: boolean): HTMLElement {
    const item = element("li", `is-${match.state}`);
    const key = this.matchKey(match);
    const row = element("button", `match-row${scored ? " scored" : ""}`);
    row.type = "button";
    row.setAttribute("aria-expanded", String(this.expanded.has(key)));
    const state = element("span", "match-state");
    if (match.state === "in") state.append(element("span", "live-dot"));
    state.append(match.label);
    const score = element("span", "match-score");
    score.append(match.homeScore === null ? element("span", "versus", "vs") : dotText(`${match.homeScore}-${match.awayScore}`, { dot: 2, gap: 1 }));
    const homeLogo = this.logo(match.homeLogo, match.homeShort);
    const awayLogo = this.logo(match.awayLogo, match.awayShort);
    homeLogo.classList.add("match-logo");
    awayLogo.classList.add("match-logo");
    row.append(state, element("span", "team-home", match.home), homeLogo, score, awayLogo, element("span", "team-away", match.away));
    const detail = this.matchDetail(match);
    detail.hidden = !this.expanded.has(key);
    row.addEventListener("click", () => {
      const open = !this.expanded.has(key);
      if (open) this.expanded.add(key);
      else this.expanded.delete(key);
      row.setAttribute("aria-expanded", String(open));
      detail.hidden = !open;
    });
    item.append(row, detail);
    return item;
  }

  private matchDetail(match: Match): HTMLElement {
    const detail = element("div", "match-detail");
    for (const side of ["home", "away"] as const) {
      const column = element("div", `detail-col is-${side}`);
      const form = side === "home" ? match.homeForm : match.awayForm;
      if (form) {
        const cells = element("div", "form-row");
        cells.setAttribute("aria-label", `Racha: ${form}`);
        for (const letter of form.slice(-5)) cells.append(element("span", `form-cell form-${letter}`, FORM_LETTERS[letter] ?? letter));
        column.append(cells);
      }
      for (const event of match.events.filter((candidate) => candidate.side === side)) {
        column.append(element("span", undefined, `${event.minute} ${event.player}${EVENT_MARKS[event.kind]}`));
      }
      if (!form && !match.events.some((candidate) => candidate.side === side)) column.append(element("span", "meta", "Sin datos todavía"));
      detail.append(column);
    }
    return detail;
  }

  private goalAlert(match: Match): void {
    const alert = document.getElementById("board-alert") as HTMLElement;
    alert.replaceChildren(dotText("GOL!", { dot: 9, gap: 2 }), element("p", undefined, `${match.home} ${match.homeScore}-${match.awayScore} ${match.away}`));
    alert.hidden = false;
    window.setTimeout(() => (alert.hidden = true), 2400);
  }

  // Lanzamiento

  private renderRelease(root: HTMLElement, widget: Extract<Widget, { type: "release" }>): void {
    root.append(this.plainHeading(widget.title));
    const figure = element("div", "figure");
    if (widget.iso) {
      const target = new Date(`${widget.iso}T00:00:00`).getTime();
      const parts = [["días", 86400, 1e9], ["horas", 3600, 24], ["min", 60, 60], ["seg", 1, 60]] as const;
      const row = element("div", "countdown");
      const canvases = parts.map(([label], index) => {
        if (index > 0) {
          const colon = dotText(":", { dot: 5, gap: 1 });
          colon.classList.add("count-colon");
          colon.setAttribute("aria-hidden", "true");
          row.append(colon);
        }
        const part = element("div", "count-part");
        const canvas = element("canvas", "dots");
        part.append(canvas, element("span", undefined, label));
        row.append(part);
        return canvas;
      });
      const update = (): void => {
        const left = Math.max(0, Math.floor((target - Date.now()) / 1000));
        parts.forEach(([, size, modulo], index) => {
          const value = Math.floor(left / size) % modulo;
          paintText(canvases[index], String(value).padStart(index === 0 ? 1 : 2, "0"), { dot: 5, gap: 1 });
          canvases[index].setAttribute("aria-label", `${value} ${parts[index][0]}`);
        });
      };
      queueMicrotask(update);
      this.every(1000, update);
      figure.append(row);
    } else {
      figure.append(dotText(widget.released ? "YA SALIO" : "SIN FECHA", { dot: 5, gap: 1 }));
    }
    figure.append(element("p", "figure-date", widget.date));
    const body = element("div");
    body.append(figure, element("p", "prose", widget.note));
    const sources = this.sources(widget.sources);
    if (sources) body.append(sources);
    if (widget.image) {
      const split = element("div", "split");
      split.append(dotImage(MEDIA_BASE + widget.image, { columns: 140, rows: 188, dot: 1, gap: 0, cover: true, label: widget.title, fallback: () => element("span") }), body);
      root.append(split);
    } else {
      root.append(body);
    }
  }

  // Noticias

  private renderNews(root: HTMLElement, widget: Extract<Widget, { type: "news" }>): void {
    root.append(this.heading(widget.title));
    const items = widget.headlines;
    if (!items.length) {
      root.append(element("p", "prose", widget.note || "No encontré noticias recientes."));
      return;
    }
    const featured = element("div", "featured");
    const list = element("ul", "news-list");
    let current = 0;
    let paused = false;
    const buttons = items.map((item, index) => {
      const button = element("button", "news-item", item.title);
      button.type = "button";
      button.addEventListener("click", () => show(index));
      const row = element("li");
      row.append(button);
      list.append(row);
      return button;
    });
    const show = (index: number): void => {
      current = index;
      const item = items[index];
      const art = element("div", "featured-art");
      const initials = (): HTMLElement => dotIcon("news", 7);
      art.append(item.image ? dotImage(MEDIA_BASE + item.image, { columns: 210, rows: 118, dot: 1, gap: 0, cover: true, fallback: initials }) : initials());
      const text = element("div");
      const title = element("h3");
      title.append(item.url ? this.link(item.title, item.url) : item.title);
      text.append(title, element("p", "meta", [item.source, item.date].filter(Boolean).join(" · ")));
      if (!paused && !reducedMotion() && items.length > 1) text.append(element("div", "cycle"));
      featured.replaceChildren(art, text);
      buttons.forEach((button, position) => {
        if (position === index) button.setAttribute("aria-current", "true");
        else button.removeAttribute("aria-current");
      });
    };
    featured.addEventListener("mouseenter", () => (paused = true));
    featured.addEventListener("mouseleave", () => (paused = false));
    list.addEventListener("mouseenter", () => (paused = true));
    list.addEventListener("mouseleave", () => (paused = false));
    show(0);
    if (items.length > 1 && !reducedMotion()) {
      this.every(NEWS_CYCLE_MS, () => {
        if (!paused) show((current + 1) % items.length);
      });
    }
    root.append(featured);
    if (items.length > 1) root.append(list);
    if (widget.note) root.append(element("p", "prose", widget.note));
  }

  // Reproductor

  private renderPlayer(root: HTMLElement, widget: Extract<Widget, { type: "song" }>): void {
    const player = element("div", "player");
    const album = element("button", "album");
    album.type = "button";
    album.title = "Ver la foto real o en puntos";
    album.addEventListener("click", () => album.classList.toggle("show-photo"));
    const info = element("div", "player-info");
    const titleBox = element("div", "marquee");
    const artist = element("p", "song-artist");
    const albumName = element("p", "song-album");
    const progress = element("canvas", "dots progress");
    progress.setAttribute("role", "slider");
    progress.setAttribute("aria-label", "Progreso de la canción");
    progress.tabIndex = 0;
    const times = element("div", "progress-time");
    const elapsedLabel = element("span");
    const totalLabel = element("span");
    times.append(elapsedLabel, totalLabel);
    const controls = element("div", "player-controls");
    const next = element("p", "song-next");
    const equalizer = element("canvas", "dots equalizer");
    equalizer.setAttribute("aria-hidden", "true");
    let song: SongState = widget;
    let shownTitle = "";
    let lastSync = performance.now();
    const position = (): number => (song.paused ? song.elapsed : Math.min(song.duration, song.elapsed + (performance.now() - lastSync) / 1000));
    const control = (action: string, icon: string, label: string): HTMLButtonElement => {
      const button = element("button", "icon-button");
      button.type = "button";
      button.setAttribute("aria-label", label);
      button.title = label;
      button.append(dotIcon(icon, 2));
      button.addEventListener("click", () => {
        if (action === "toggle") {
          // Responde al instante; la siguiente lectura de Pear lo confirma.
          song = { ...song, elapsed: position(), paused: !song.paused };
          lastSync = performance.now();
          paintToggle();
        }
        this.api.request({ type: "player", action });
      });
      return button;
    };
    const toggle = control("toggle", "pause", "Reproducir o pausar");
    let toggleIcon = "";
    const paintToggle = (): void => {
      const icon = song.paused ? "play" : "pause";
      if (icon === toggleIcon) return; // Redibujarlo en cada lectura de Pear lo haría parpadear.
      toggleIcon = icon;
      toggle.replaceChildren(dotIcon(icon, 2));
    };
    controls.append(control("previous", "previous", "Anterior"), toggle, control("next", "next", "Siguiente"), equalizer);
    info.append(titleBox, artist, albumName, progress, times, controls, next);
    player.append(album, info);
    root.append(player);

    const SEGMENTS = 58;
    const paintProgress = (): void => {
      const share = song.duration ? position() / song.duration : 0;
      const lit = Math.round(share * SEGMENTS);
      const context = progress.getContext("2d") as CanvasRenderingContext2D;
      const ratio = window.devicePixelRatio || 1;
      const [dot, gap, height] = [4, 2, 6];
      progress.width = Math.round((SEGMENTS * (dot + gap) - gap) * ratio);
      progress.height = Math.round(height * ratio);
      progress.style.width = `${SEGMENTS * (dot + gap) - gap}px`;
      progress.style.height = `${height}px`;
      context.scale(ratio, ratio);
      for (let i = 0; i < SEGMENTS; i++) {
        context.fillStyle = i < lit ? "#c92a76" : "#f3cfe0";
        context.fillRect(i * (dot + gap), 0, dot, height);
      }
      elapsedLabel.textContent = clockOf(position());
      totalLabel.textContent = clockOf(song.duration);
      progress.setAttribute("aria-valuenow", String(Math.round(position())));
      progress.setAttribute("aria-valuemax", String(Math.round(song.duration)));
      progress.setAttribute("aria-valuetext", `${clockOf(position())} de ${clockOf(song.duration)}`);
    };
    const seek = (seconds: number): void => {
      const target = Math.max(0, Math.min(song.duration, seconds));
      song = { ...song, elapsed: target };
      lastSync = performance.now();
      paintProgress();
      this.api.request({ type: "player", action: "seek", seconds: target });
    };
    progress.addEventListener("click", (event) => {
      const box = progress.getBoundingClientRect();
      seek(((event.clientX - box.left) / box.width) * song.duration);
    });
    progress.addEventListener("keydown", (event) => {
      if (event.key === "ArrowRight") seek(position() + 10);
      if (event.key === "ArrowLeft") seek(position() - 10);
    });

    const showSong = (): void => {
      paintToggle();
      next.textContent = song.next ? `Después: ${song.next}` : "";
      albumName.textContent = song.album ?? "";
      artist.textContent = song.artist;
      if (song.title === shownTitle) return;
      shownTitle = song.title;
      const canvas = dotText(song.title, { dot: 3, gap: 1 });
      titleBox.classList.remove("is-long");
      titleBox.replaceChildren(canvas);
      requestAnimationFrame(() => {
        const excess = dotWidth(song.title) * 4 - titleBox.clientWidth;
        if (excess > 0) {
          titleBox.style.setProperty("--excess", `${-excess - 8}px`);
          titleBox.classList.add("is-long");
        }
      });
      const fallback = (): HTMLElement => dotIcon("song", 8);
      const art = song.image ? dotImage(MEDIA_BASE + song.image, { columns: 176, rows: 176, dot: 1, gap: 0, cover: true, fallback, label: `Portada de ${song.title}` }) : fallback();
      const nodes: HTMLElement[] = [art];
      if (song.image) {
        const photo = element("img");
        photo.alt = "";
        photo.crossOrigin = "anonymous";
        photo.src = MEDIA_BASE + song.image;
        nodes.push(photo);
      }
      album.replaceChildren(...nodes);
    };
    this.songView = (next_) => {
      if (!next_) return;
      song = next_;
      lastSync = performance.now();
      showSong();
      paintProgress();
    };
    showSong();
    paintProgress();
    this.every(500, paintProgress);
    this.every(PLAYER_POLL_MS, () => this.api.request({ type: "player" }));
    this.api.request({ type: "player" });

    // Ecualizador decorativo: se mueve si suena, pero no mide el audio real.
    const levels = Array.from({ length: 16 }, () => 1);
    const paintEqualizer = (): void => {
      const rows: boolean[][] = [];
      levels.forEach((level, index) => {
        const target = song.paused || reducedMotion() ? 1 : 1 + Math.floor(Math.random() * 7);
        levels[index] = Math.max(target, level - 1);
      });
      for (let y = 7; y >= 1; y--) rows.push(levels.map((level) => level >= y));
      paintDots(equalizer, rows, { dot: 2, gap: 1 });
    };
    queueMicrotask(paintEqualizer);
    this.every(150, paintEqualizer);
  }

  // Partida

  private renderSession(root: HTMLElement, widget: Extract<Widget, { type: "session" }>): void {
    root.append(this.plainHeading(widget.title));
    const body = element("div");
    const figure = element("div", "figure");
    const hours = Math.floor(widget.seconds / 3600);
    const minutes = Math.floor(widget.seconds / 60) % 60;
    const led = hours ? `${hours}H ${minutes}M` : `${minutes}M ${widget.seconds % 60}S`;
    const big = dotText(led, { dot: 5, gap: 1 });
    big.setAttribute("aria-label", widget.duration);
    figure.append(big, element("p", "figure-date", `Hoy en total: ${widget.today}`));
    body.append(figure);
    if (widget.days.length) {
      const most = Math.max(...widget.days.map((day) => day.seconds), 1);
      const bars = element("div", "bars");
      bars.setAttribute("role", "img");
      bars.setAttribute("aria-label", "Tiempo jugado en los últimos siete días");
      for (const day of widget.days) {
        const bar = element("div", "bar");
        const fill = element("i");
        fill.style.setProperty("--h", `${Math.round((day.seconds / most) * 72)}px`);
        bar.append(fill, WEEK_LETTERS[new Date(`${day.day}T12:00:00`).getDay()]);
        bars.append(bar);
      }
      body.append(bars);
    }
    if (widget.image) {
      const split = element("div", "split");
      split.append(dotImage(MEDIA_BASE + widget.image, { columns: 184, rows: 86, dot: 1, gap: 0, cover: true, label: widget.title, fallback: () => element("span") }), body);
      root.append(split);
    } else {
      root.append(body);
    }
  }

  // Práctica

  private renderPractice(root: HTMLElement, widget: Extract<Widget, { type: "practice" }>): void {
    const head = this.heading("PRACTICA");
    const tools = element("div", "widget-tools", `Dominadas: ${widget.mastered}/${widget.total}${widget.streak > 1 ? ` · Racha: ${widget.streak}` : ""}`);
    head.append(tools);
    const phrase = element("p", "practice-phrase", widget.ja);
    phrase.lang = "ja";
    const reading = element("p", "practice-reading", `${widget.reading} · ${widget.romaji}`);
    const meaning = element("p", "practice-meta", widget.es);
    const actions = element("div", "practice-actions");
    const talk = element("button", "practice-talk", "Mantén pulsado y repite");
    talk.type = "button";
    this.api.holdToTalk(talk);
    actions.append(talk);
    for (const [label, order] of [["Escuchar", "repite"], ["Más lento", "más lento"], ["Otra frase", "otra frase"], ["Salir", "salir de práctica"]]) {
      const button = element("button", "chip", label);
      button.type = "button";
      button.addEventListener("click", () => this.api.send(order));
      actions.append(button);
    }
    root.append(head, phrase, reading, meaning, actions);
    if (widget.score !== null) {
      const result = element("div", "practice-result");
      const score = element("div", "practice-score");
      score.append(dotText(`${widget.score}%`, { dot: 4, gap: 1 }));
      const parts = element("p", "practice-parts");
      parts.style.margin = "0";
      parts.setAttribute("aria-label", "Sonidos de la frase: en rosa los que coincidieron");
      for (const part of widget.parts) parts.append(element("span", part.ok ? "part-ok" : "part-miss", part.text));
      const heard = element("p", "meta", `Entendí: ${widget.heard}`);
      heard.lang = "ja";
      result.append(score, parts, heard);
      root.append(result);
    }
    root.append(element("p", "practice-note", "Mide si se te entiende, no tu acento: compara lo que el reconocimiento oyó con la frase."));
  }

  // Memoria

  /** Pide los datos de un widget; también tras borrar, porque la respuesta trae la vista ya actualizada. */
  private memoryRequest<T>(view: MemoryView, extra: Record<string, unknown>, show: (data: T) => void, box: HTMLElement): void {
    const seq = ++this.memorySeq;
    const timer = window.setTimeout(() => {
      if (seq === this.memorySeq) box.replaceChildren(element("p", "memory-empty", "No pude leer la memoria. Revisa que Rina siga conectada."));
    }, MEMORY_TIMEOUT_MS);
    this.running.push(() => clearTimeout(timer));
    this.memoryView = (data) => {
      clearTimeout(timer);
      show(data as T);
    };
    this.api.request({ type: extra.what ? "memory_delete" : "memory", view, seq, ...extra });
  }

  /** Borrar no se puede deshacer: el primer clic arma el botón y solo el segundo borra. */
  private dangerButton(label: string, armedLabel: string, action: () => void): HTMLButtonElement {
    const button = element("button", "danger-button", label);
    button.type = "button";
    let disarm = 0;
    button.addEventListener("click", () => {
      if (button.classList.contains("is-armed")) {
        clearTimeout(disarm);
        action();
        return;
      }
      button.classList.add("is-armed");
      button.textContent = armedLabel;
      disarm = window.setTimeout(() => {
        button.classList.remove("is-armed");
        button.textContent = label;
      }, ARM_MS);
    });
    return button;
  }

  private talkRow(line: TalkLine, query: string): HTMLElement {
    const rina = line.role === "assistant";
    const item = element("li", rina ? "is-rina" : "is-sebas");
    const body = element("div");
    body.append(highlighted(element("p", "talk-text"), line.es, query));
    if (line.ja) {
      const ja = highlighted(element("p", "talk-ja"), line.ja, query);
      ja.lang = "ja";
      body.append(ja);
    }
    if (line.private || line.capture) {
      const tags = element("div", "talk-tags");
      if (line.private) tags.append(element("span", "tag", "Modo privado"));
      if (line.capture) {
        const open = element("button", "tag", "Ver captura");
        open.type = "button";
        open.addEventListener("click", () => this.openMemory("captures"));
        tags.append(open);
      }
      body.append(tags);
    }
    item.append(element("span", "talk-time", timeOf(line.at)), body);
    if (rina && line.ja) {
      const play = element("button", "icon-button talk-play");
      play.type = "button";
      play.setAttribute("aria-label", "Escuchar de nuevo");
      play.title = "Escuchar de nuevo";
      play.append(dotIcon("play", 2));
      play.addEventListener("click", () => this.api.request({ type: "replay", id: line.id }));
      item.append(play);
    }
    return item;
  }

  private renderHistory(root: HTMLElement, widget: Extract<Widget, { type: "history" }>): void {
    const head = this.heading("HISTORIAL");
    const input = element("input", "memory-input");
    input.type = "search";
    input.placeholder = "Buscar en lo que hablamos…";
    input.setAttribute("aria-label", "Buscar en el historial");
    input.value = widget.query ?? "";
    const picker = element("div", "day-picker");
    const tools = element("div", "history-tools");
    tools.append(input, picker);
    const list = element("div");
    const foot = element("div");
    root.append(head, tools, list, foot);
    let day = widget.day ?? null;
    const load = (extra: Record<string, unknown> = {}): void => {
      this.memoryRequest<HistoryData>("history", { day, query: input.value, ...extra }, show, list);
    };
    const show = (data: HistoryData): void => {
      day = data.day;
      widget.day = day;
      widget.query = data.query;
      this.renderDayPicker(picker, data, (next) => {
        day = next;
        input.value = "";
        load();
      });
      const rows = element("ul", "talk-list");
      if (data.query) {
        const results = data.results ?? [];
        let shown = "";
        for (const line of results) {
          if (line.day !== shown) rows.append(element("li", "group-label", dayLabel(line.day)));
          shown = line.day;
          rows.append(this.talkRow(line, data.query));
        }
        list.replaceChildren(results.length ? rows : element("p", "memory-empty", `Nada sobre «${data.query}».`));
        foot.replaceChildren(element("p", "memory-note", results.length ? `${results.length} ${results.length === 1 ? "mensaje" : "mensajes"}, del más reciente al más antiguo.` : ""));
        return;
      }
      for (const line of data.messages ?? []) rows.append(this.talkRow(line, ""));
      list.replaceChildren((data.messages ?? []).length ? rows : element("p", "memory-empty", "Todavía no hay conversaciones."));
      const nodes: HTMLElement[] = [element("p", "memory-note", `Rina repite cada frase con voz nueva: el audio nunca se guarda. ${BACKUP_NOTE}`)];
      if (day) {
        const target = day;
        const row = element("div", "capture-foot");
        row.append(this.dangerButton("Borrar este día", "¿Conversación, resumen y capturas? Pulsa otra vez", () => load({ what: "day", target })));
        nodes.push(row);
      }
      foot.replaceChildren(...nodes);
    };
    let typing = 0;
    this.running.push(() => clearTimeout(typing));
    input.addEventListener("input", () => {
      clearTimeout(typing);
      typing = window.setTimeout(load, SEARCH_DELAY_MS);
    });
    // Aquí Esc limpia la búsqueda; cerrar el tablero queda para el resto de la ventana.
    input.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && input.value) {
        event.stopPropagation();
        input.value = "";
        load();
      }
    });
    load();
  }

  private renderDayPicker(picker: HTMLElement, data: HistoryData, go: (day: string) => void): void {
    const days = data.days.map((item) => item.day);
    const index = data.day ? days.indexOf(data.day) : -1;
    const step = (icon: string, label: string, target: string | undefined): HTMLButtonElement => {
      const button = element("button", "icon-button");
      button.type = "button";
      button.setAttribute("aria-label", label);
      button.title = label;
      button.disabled = !target;
      button.append(dotIcon(icon, 2));
      if (target) button.addEventListener("click", () => go(target));
      return button;
    };
    if (data.query) {
      picker.replaceChildren();
      return;
    }
    picker.replaceChildren(step("previous", "Día anterior", days[index + 1]), element("span", "day-label", data.day ? dayLabel(data.day) : "Sin días"), step("next", "Día siguiente", index > 0 ? days[index - 1] : undefined));
  }

  private renderCaptures(root: HTMLElement): void {
    const list = element("div");
    root.append(this.heading("LO QUE VI"), list);
    const load = (extra: Record<string, unknown> = {}): void => {
      this.memoryRequest<CapturesData>("captures", extra, show, list);
    };
    const show = (data: CapturesData): void => {
      const notes = [
        data.keepDays ? `Solo las que pediste. Se borran solas a los ${data.keepDays} días y no vuelven a salir del PC.` : "",
        data.private ? "Modo privado activo: lo que mires ahora no se guarda." : "",
      ].filter(Boolean).join(" ");
      const note = element("p", "memory-note", notes);
      if (!data.captures.length) {
        list.replaceChildren(element("p", "memory-empty", "Aún no hay capturas. Dile a Rina «mira mi pantalla»."), note);
        return;
      }
      const rows = element("ul", "capture-list");
      for (const capture of data.captures) rows.append(this.captureRow(capture, (token) => load({ what: "capture", target: token })));
      list.replaceChildren(rows, note);
    };
    load();
  }

  private captureRow(capture: CapturesData["captures"][number], remove: (token: string) => void): HTMLElement {
    const url = `${MEDIA_BASE}/captures/${capture.token}`;
    const item = element("li", "capture-item");
    const shot = element("button", "capture-shot");
    shot.type = "button";
    shot.setAttribute("aria-label", "Ver la captura a tamaño real");
    shot.setAttribute("aria-expanded", "false");
    shot.append(dotImage(url, { columns: 184, rows: 104, dot: 1, gap: 0, cover: true, fallback: () => element("span", "meta", "No disponible") }));
    // La imagen real solo se pide al ampliarla.
    shot.addEventListener("click", () => {
      if (!shot.querySelector("img")) {
        const photo = element("img");
        photo.alt = capture.detail;
        photo.crossOrigin = "anonymous";
        photo.src = url;
        shot.append(photo);
      }
      const open = item.classList.toggle("is-open");
      shot.setAttribute("aria-expanded", String(open));
    });
    const info = element("div", "capture-info");
    info.append(element("h3", undefined, capture.game ?? "Escritorio"), element("p", "talk-text", capture.es));
    const ja = element("p", "talk-ja", capture.ja);
    ja.lang = "ja";
    info.append(ja);
    if (capture.detail) info.append(element("p", "prose", capture.detail));
    const foot = element("div", "capture-foot");
    foot.append(element("span", "meta", `${dayLabel(capture.day)} · ${timeOf(capture.at)}`), this.dangerButton("Borrar", "¿Seguro? Pulsa otra vez", () => {
      forgetImage(url);
      remove(capture.token);
    }));
    info.append(foot);
    item.append(shot, info);
    return item;
  }

  private renderMemory(root: HTMLElement): void {
    const body = element("div");
    root.append(this.heading("MEMORIA"), body);
    const load = (extra: Record<string, unknown> = {}): void => {
      this.memoryRequest<MemoryData>("memory", extra, show, body);
    };
    const section = (title: string, rows: HTMLElement[], empty: string, action?: HTMLElement): HTMLElement => {
      const box = element("section", "memory-section");
      const heading = element("h3", undefined, title);
      if (action && rows.length) heading.append(action);
      const list = element("ul", "memory-rows");
      list.append(...rows);
      box.append(heading, rows.length ? list : element("p", "memory-empty", empty));
      return box;
    };
    const row = (text: string, value: string | null, action: HTMLElement | null): HTMLElement => {
      const item = element("li");
      item.append(element("p", undefined, text));
      if (value) item.append(element("span", "memory-value", value));
      if (action) item.append(action);
      return item;
    };
    const show = (data: MemoryData): void => {
      const erase = (what: string, target?: string | number): HTMLElement => this.dangerButton("Borrar", "¿Seguro?", () => load({ what, target }));
      body.replaceChildren(
        section("Lo que me pediste recordar", data.preferences.map((item) => row(item.value, item.origin === "inferred" ? "Deducido" : null, erase("preference", item.key))), "Dime «recuerda que…» y aparecerá aquí."),
        section("Resúmenes diarios", data.summaries.map((item) => row(`${dayLabel(item.day)}: ${item.text}`, item.stale ? "Incompleto: Rina ya no lo usa" : null, erase("summary", item.id))), "Rina resume cada día terminado, sin lo dicho en modo privado."),
        section(`Música, últimos ${data.musicDays} días${data.musicLog ? "" : " (registro en pausa)"}`, data.artists.map((item) => row(item.artist, minutesLabel(item.seconds), null)), "Aún no hay música registrada.", this.dangerButton("Borrar todo", "¿Seguro?", () => load({ what: "music" }))),
        section("Tiempo jugado", data.games.map((item) => row(item.name, minutesLabel(item.seconds), erase("game", item.name))), "Aún no hay partidas registradas."),
        element("p", "memory-note", `${data.private ? "Modo privado activo. " : ""}${BACKUP_NOTE}`),
      );
    };
    load();
  }

  // Comando

  private renderCommand(root: HTMLElement, widget: Extract<Widget, { type: "command" }>): void {
    root.append(this.plainHeading(widget.title));
    const figure = element("div", `figure${widget.ok ? "" : " is-bad"}`);
    const status = element("div", "split");
    status.append(dotIcon(widget.ok ? "ok" : "bad", 5), dotText(widget.ok ? "OK" : `ERROR ${widget.code}`, { dot: 5, gap: 1 }));
    figure.append(status, element("p", "figure-date", `Tardó ${widget.duration}`));
    root.append(figure);
    if (widget.lines.length) root.append(element("pre", "log", widget.lines.join("\n")));
    if (!widget.ok) {
      const review = element("button", "led-button", "Revisar con Claude");
      review.type = "button";
      review.addEventListener("click", () => this.api.send("revisa el último error"));
      root.append(review);
    }
  }
}
