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
  | { type: "song" }
  | { type: "session"; duration: string; seconds: number; today: string; days: { day: string; seconds: number }[]; image: string | null;
      week: string; total: string; sessions: number; average: string; longest: string; record: boolean }
  | { type: "command"; ok: boolean; code: number; duration: string; lines: string[] }
  | { type: "practice"; ja: string; reading: string; romaji: string; es: string; level: number; heard: string | null; score: number | null;
      parts: { text: string; ok: boolean }[]; streak: number; mastered: number; total: number }
  | { type: "today" }
  | { type: "games"; tab?: string; month?: string }
  | { type: "anime"; tab?: string; day?: string; season?: string }
  | { type: "sports"; league?: string; tab?: string }
  | { type: "aoe2"; tab?: string }
  | { type: "history"; query?: string; day?: string | null; page?: number }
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

type MemoryView = "today" | "song" | "sports" | "aoe2" | "games" | "anime" | "history" | "captures" | "memory";

interface TodayData {
  today: string;
  todos: { id: number; text: string; day: string }[];
  matches: Match[];
  race: { name: string; day: string; time: string } | null;
  song: SongState | null;
  played: { name: string; seconds: number }[];
  releases: { name: string; date: string | null; days: number | null }[];
  upcoming: {
    anime: { title: string; episode: number; time: string; followed: boolean; image: string | null }[];
    games: { name: string; day: string; image: string | null }[];
    deals: { name: string; price: string; percent: number }[];
  };
}

interface AnimeRow {
  id: number;
  title: string;
  image: string | null;
  format: string | null;
  episodes: number | null;
  score: number | null;
  url: string | null;
  status: string | null;
  start: string;
  followed: boolean;
  interest: boolean;
  next: { episode: number; day: string; time: string; weekday: number; days: number } | null;
  episode?: number;
  time?: string;
  premiere?: boolean;
  finale?: boolean;
  aired?: boolean;
}

interface AnimeData {
  tab: string;
  error?: boolean;
  days?: { day: string; count: number; mine: number; premieres: number }[];
  seasons?: { key: string; name: string; months: string; current: boolean }[];
  selected?: string;
  total?: number;
  rows?: AnimeRow[];
  suggested?: AnimeRow[];
}

interface CalendarRow {
  id: string;
  name: string;
  day: string | null;
  label: string | null;
  platforms: string[];
  url: string | null;
  image: string | null;
  notable: boolean;
  following: boolean;
}

interface DealRow {
  id: string;
  name: string;
  url: string;
  image: string | null;
  percent: number;
  price: string | null;
  old: string | null;
  best?: { store: string; price: number; retail: number; lowest: number; atLowest: boolean; url: string } | null;
  appid?: number;
  wished?: boolean;
}

interface StoreData {
  tab: string;
  error?: boolean;
  months?: { key: string; label: string; count: number }[];
  selected?: string | null;
  wikipedia?: boolean;
  rows?: CalendarRow[];
  undated?: CalendarRow[];
  wish?: DealRow[];
  library?: DealRow[];
  featured?: DealRow[];
  pick?: { query: string; options: DealRow[] };
  notice?: { text: string; appid: number };
  query?: string;
  results?: DealRow[];
  searchFailed?: boolean;
  transient?: boolean;
}

interface GamesData {
  stats: { name: string; seconds: number; sessions: number; longest: number; last_day: string; days: { day: string; seconds: number }[] }[];
  releases: { id: string; name: string; note: string; sources: Source[]; searching: boolean; checked: boolean; date: string | null; days: number | null }[];
}

interface StandingRow {
  rank: number;
  id: string;
  name: string;
  short: string;
  logo: string | null;
  cells: string[];
  zone: string | null;
  color: string | null;
  favorite: boolean;
}

interface LeaderRow {
  rank: number;
  name: string;
  team: string;
  short: string;
  logo: string | null;
  value: string;
  detail: string;
}

interface RaceSession {
  kind: string;
  name: string;
  iso: string;
  day: string;
  time: string;
  state: string;
}

interface Headline {
  title: string;
  source: string;
  date: string;
  url: string | null;
  image: string | null;
}

interface MusicIdle {
  status: "idle" | "playing" | "closed" | "denied";
  played: boolean | null;
  logging: boolean;
  recent: { id: string; title: string; artist: string; album: string | null; started_at: string }[];
  artists: { artist: string; seconds: number }[];
  artistDays: number;
}

interface Aoe2Art {
  name: string;
  image: string | null;
}

interface Aoe2Group extends Aoe2Art {
  key: string | number;
  games: number;
  wins: number;
  losses: number;
  rate: number | null;
  last: number;
}

interface Aoe2Ladder {
  id: number;
  name: string;
  rating: number;
  highest: number;
  wins: number;
  losses: number;
  rate: number | null;
  streak: number;
  rank: number;
  series: { t: number; r: number }[];
}

interface Aoe2Match {
  id: number;
  day: string;
  time: string;
  mode: string;
  map: Aoe2Art;
  civ: Aoe2Art;
  won: number | null;
  delta: number | null;
  rating: number | null;
  seconds: number;
  players: { alias: string; civ: Aoe2Art; team: number; won: number | null; me: boolean }[];
}

interface Aoe2Data {
  available: boolean;
  alias: string;
  ladders: Aoe2Ladder[];
  mode: string;
  filters: { id: string; label: string }[];
  count: number;
  total: number;
  since: number | null;
  form: (number | null)[];
  top: Aoe2Group[];
  civs: Aoe2Group[];
  maps: Aoe2Group[];
  matches: Aoe2Match[];
  syncing: boolean;
  failed: boolean;
}

interface SportsTeam {
  id: string;
  name: string;
  short?: string;
  logo: string | null;
}

interface SportsData {
  leagues: { id: string; name: string; sport: string }[];
  league: string;
  tab: string;
  title?: string;
  logo?: string | null;
  error?: boolean;
  note?: string | null;
  groups?: { name: string; columns: string[]; rows: StandingRow[] }[];
  categories?: { name: string; rows: LeaderRow[] }[];
  matches?: Match[];
  next?: { name: string; circuit: string; place: string; raceIso: string; sessions: RaceSession[] } | null;
  last?: { name: string; podium: string[] } | null;
  races?: { id: string; name: string; place: string; day: string | null; done: boolean; podium: string[] }[];
  headlines?: Headline[];
  searchedAt?: number;
  stale?: boolean;
  teams?: SportsTeam[];
  selected?: string | null;
  fixtures?: { id: string; name: string; error?: boolean; next: Match[]; last: Match[] }[];
  results?: SportsTeam[];
  query?: string;
}

interface HistoryData {
  days: { day: string; messages: number }[];
  day: string | null;
  query: string;
  page: number;
  pages: number;
  total: number;
  pageSize: number;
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

const SPORT_TABS: Record<string, [string, string][]> = {
  mine: [["fixture", "Fixture"], ["news", "Noticias"], ["teams", "Ajustar"]],
  racing: [["table", "Clasificación"], ["calendar", "Calendario"], ["news", "Noticias"]],
  league: [["table", "Tabla"], ["leaders", "Líderes"], ["matches", "Partidos"], ["news", "Noticias"]],
};
const NEWS_TIMEOUT_MS = 200000;
const UPCOMING_TIMEOUT_MS = 20000;
const SKELETON_ROWS = 6;
const WEEKDAYS_SHORT = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"];
const UNDATED = "undated";
const ANIME_TABS: [string, string][] = [["week", "Semana"], ["seasons", "Temporadas"], ["follow", "Sigo"]];
const GAME_TABS: [string, string][] = [["stats", "Mis partidas"], ["calendar", "Calendario"], ["deals", "Ofertas"], ["releases", "Vigilados"]];

const SUGGESTIONS = ["¿Qué anime sale hoy?", "¿Qué juegos salen este mes?", "Ofertas de mis juegos", "¿Qué partidos hay hoy de la Premier?"];
const MAX_HISTORY = 30;
const OPEN_MS = 460;
const CLOSE_MS = 220;
const REFRESH_MS = 30000;
const MEMORY_WIDGETS: { type: MemoryView; title: string }[] = [
  { type: "today", title: "Hoy" },
  { type: "song", title: "Música" },
  { type: "sports", title: "Deportes" },
  { type: "aoe2", title: "AoE2" },
  { type: "games", title: "Juegos" },
  { type: "anime", title: "Anime" },
  { type: "history", title: "Historial" },
  { type: "captures", title: "Lo que vi" },
  { type: "memory", title: "Memoria" },
];
const MEMORY_TIMEOUT_MS = 4000;
const NO_SONG: SongState = { title: "", artist: "", album: null, image: null, duration: 0, elapsed: 0, paused: true, next: null };
const IDLE_STATUS: Record<MusicIdle["status"], string> = {
  idle: "No suena nada. Pídeme algo o vuelve a una canción reciente.",
  playing: "Buscando la canción…",
  closed: "Pear no responde. Ábrelo para volver a poner música.",
  denied: "Pear no le dio permiso a Rina. Revísalo en sus ajustes.",
};
const AOE2_REFRESH_MS = 2000;
const PLAY_TIMEOUT_MS = 20000;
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
/** Los números que caben en el paginador: 1 … 4 5 6 … 12. `null` es un hueco. */
function pageNumbers(page: number, pages: number): (number | null)[] {
  const numbers: (number | null)[] = [];
  for (let number = 1; number <= pages; number += 1) {
    if (number === 1 || number === pages || Math.abs(number - page) <= 1) numbers.push(number);
    else if (numbers[numbers.length - 1] !== null) numbers.push(null);
  }
  return numbers;
}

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
  private readonly upcomingSeen = new Map<string, string>();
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
    // Y una sola ficha por juego: otra partida del mismo juego no debe repetirlo en la lista.
    const single = widget.type === "song" || widget.type === "practice" || isMemoryView(widget.type);
    const existing = this.history.findIndex((entry) => entry.widget.type === widget.type && (single || (widget.type === "session" && entry.widget.title === widget.title)));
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
    else this.openMemory("today");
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
        this.renderSession(root, widget, entry.at);
        break;
      case "command":
        this.renderCommand(root, widget);
        break;
      case "practice":
        this.renderPractice(root, widget);
        break;
      case "today":
        this.renderToday(root);
        break;
      case "games":
        this.renderGames(root, widget);
        break;
      case "anime":
        this.renderAnime(root, widget);
        break;
      case "sports":
        this.renderSports(root, widget);
        break;
      case "aoe2":
        this.renderAoe2(root, widget);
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
    this.matchList?.replaceChildren(this.buildMatchList(matches, before));
  }

  private buildMatchList(matches: Match[], before?: Match[]): HTMLElement {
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
    return list;
  }

  private logo(path: string | null, short: string): HTMLElement {
    const fallback = (): HTMLElement => dotText(short.slice(0, 3) || "?", { dot: 1, gap: 1 });
    if (!path) return fallback();
    return dotImage(MEDIA_BASE + path, { columns: 26, rows: 26, dot: 1, gap: 0, fallback, label: short });
  }

  /** Una imagen en un hueco de tamaño fijo: cargue, tarde o falle, lo de al lado no se mueve. */
  private artBox(image: string | null, width: number, height: number, label: string, icon: string): HTMLElement {
    const box = element("div", "art-box");
    box.style.width = `${width}px`;
    box.style.height = `${height}px`;
    const fallback = (): HTMLElement => dotIcon(icon, 6);
    box.append(image ? dotImage(MEDIA_BASE + image, { columns: width, rows: height, dot: 1, gap: 0, cover: true, label, fallback }) : fallback());
    return box;
  }

  private countdownTo(target: number): HTMLElement {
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
    return row;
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
      figure.append(this.countdownTo(new Date(`${widget.iso}T00:00:00`).getTime()));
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
      split.append(this.artBox(widget.image, 140, 188, widget.title, "release"), body);
      root.append(split);
    } else {
      root.append(body);
    }
  }

  // Noticias

  private renderNews(root: HTMLElement, widget: Extract<Widget, { type: "news" }>): void {
    root.append(this.heading(widget.title));
    this.renderHeadlines(root, widget.headlines, widget.note);
  }

  private renderHeadlines(root: HTMLElement, items: Headline[], note: string): void {
    if (!items.length) {
      root.append(element("p", "prose", note || "No encontré noticias recientes."));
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
    if (note) root.append(element("p", "prose", note));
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
    const idle = element("div", "music-idle");
    idle.append(element("p", "memory-empty", "Buscando música…"));
    let song: SongState = "artist" in widget ? widget : NO_SONG;
    let playing = "artist" in widget;
    let answered = false;
    let misses = 0;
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
        if (action === "restart") {
          song = { ...song, elapsed: 0, paused: false };
          lastSync = performance.now();
          paintToggle();
          paintProgress();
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
    controls.append(control("previous", "previous", "Canción anterior"), control("restart", "restart", "Volver al inicio de la canción"), toggle, control("next", "next", "Siguiente"), equalizer);
    info.append(titleBox, artist, albumName, progress, times, controls, next);
    player.append(album, info);
    player.hidden = !playing;
    idle.hidden = playing;
    root.append(player, idle);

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
    const loadIdle = (extra: Record<string, unknown> = {}): void => {
      this.serverRequest<MusicIdle>({ type: "music", ...extra }, (data) => {
        this.paintMusicIdle(idle, data, (id) => loadIdle({ action: "play", id }));
        if (data.status === "playing" || data.played) this.api.request({ type: "player" });
      }, idle, extra.action ? PLAY_TIMEOUT_MS : MEMORY_TIMEOUT_MS);
    };
    this.songView = (next_) => {
      if (!next_) {
        // Una lectura fallida no debe quitar lo que suena; la primera sí corrige un reproductor viejo.
        misses += 1;
        if (playing && answered && misses < 2) return;
        answered = true;
        if (playing || idle.dataset.loaded !== "true") {
          playing = false;
          player.hidden = true;
          idle.hidden = false;
          idle.dataset.loaded = "true";
          loadIdle();
        }
        return;
      }
      answered = true;
      misses = 0;
      song = next_;
      lastSync = performance.now();
      playing = true;
      player.hidden = false;
      idle.hidden = true;
      idle.dataset.loaded = "false";
      showSong();
      paintProgress();
    };
    if (playing) showSong();
    paintProgress();
    this.every(500, paintProgress);
    this.every(REFRESH_MS, () => {
      if (!playing) loadIdle();
    });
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

  private renderSession(root: HTMLElement, widget: Extract<Widget, { type: "session" }>, endedAt: Date): void {
    const hero = element("header", "session-hero");
    const main = element("div", "session-main");
    const hours = Math.floor(widget.seconds / 3600);
    const minutes = Math.floor(widget.seconds / 60) % 60;
    const led = dotText(hours ? `${hours}H ${minutes}M` : `${minutes}M ${widget.seconds % 60}S`, { dot: 4, gap: 1 });
    led.setAttribute("aria-label", widget.duration);
    const when = element("p", "meta", `Esta partida · terminó a las ${timeOf(endedAt.toISOString())}`);
    main.append(element("h2", undefined, widget.title), led, when);
    if (widget.record) main.append(element("p", "session-record", "Tu partida más larga"));
    hero.append(this.artBox(widget.image, 230, 108, widget.title, "games"), main);
    const tiles = element("dl", "session-tiles");
    for (const [label, value] of [["Hoy", widget.today], ["Esta semana", widget.week], ["Total", widget.total], ["Partidas", String(widget.sessions)], ["Media", widget.average], ["La más larga", widget.longest]]) {
      const tile = element("div");
      tile.append(element("dd", undefined, value), element("dt", undefined, label));
      tiles.append(tile);
    }
    root.append(hero, tiles);
    if (widget.days.length) {
      const most = Math.max(...widget.days.map((day) => day.seconds), 1);
      const bars = element("div", "bars is-fill");
      bars.setAttribute("role", "img");
      bars.setAttribute("aria-label", `Tiempo jugado en los últimos ${widget.days.length} días`);
      widget.days.forEach((day, index) => {
        const isToday = index === widget.days.length - 1;
        const bar = element("div", `bar${isToday ? " is-today" : ""}`);
        bar.title = `${dayLabel(day.day)}: ${minutesLabel(day.seconds)}`;
        const fill = element("i");
        fill.style.setProperty("--h", `${Math.round((day.seconds / most) * 72)}px`);
        bar.append(fill, WEEK_LETTERS[new Date(`${day.day}T12:00:00`).getDay()]);
        bars.append(bar);
      });
      const head = element("h3", "sport-group", `Últimos ${widget.days.length} días`);
      root.append(head, bars);
    }
    const all = element("button", "chip", "Ver todos mis juegos");
    all.type = "button";
    all.addEventListener("click", () => this.openMemory("games"));
    root.append(all);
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

  // Hoy

  private renderToday(root: HTMLElement): void {
    const body = element("div");
    root.append(body);
    const input = element("input", "memory-input");
    input.type = "text";
    input.placeholder = "Apuntar algo…";
    input.setAttribute("aria-label", "Nuevo pendiente");
    const load = (extra: Record<string, unknown> = {}): void => {
      this.serverRequest<TodayData>({ type: "today", view: "today", ...extra }, show, body, MEMORY_TIMEOUT_MS);
    };
    input.addEventListener("keydown", (event) => {
      if (event.key === "Enter" && input.value.trim()) {
        load({ action: "todo_add", target: input.value });
        input.value = "";
      }
    });
    const show = (data: TodayData): void => {
      const focused = document.activeElement === input;
      const date = new Date(`${data.today}T12:00:00`);
      const nodes: HTMLElement[] = [element("h2", "today-date", `${WEEKDAYS[date.getDay()]} ${date.getDate()}/${date.getMonth() + 1}`)];
      if (data.matches.length) nodes.push(element("h3", "sport-group", "Tus partidos, hoy y mañana"), this.buildMatchList(data.matches));
      const grid = element("div", "today-grid");
      const left = element("div");
      const todos = element("ul", "memory-rows");
      for (const todo of data.todos) {
        const item = element("li", "todo-row");
        const done = element("button", "icon-button talk-play");
        done.type = "button";
        done.title = "Hecho";
        done.setAttribute("aria-label", `Marcar como hecho: ${todo.text}`);
        done.append(dotIcon("ok", 2));
        done.addEventListener("click", () => load({ action: "todo_done", target: todo.id }));
        item.append(done, element("p", undefined, todo.text), this.dangerButton("Borrar", "¿Seguro?", () => load({ action: "todo_delete", target: todo.id })));
        todos.append(item);
      }
      left.append(element("h3", "sport-group", "Pendientes"), input);
      if (data.todos.length) left.append(todos);
      else left.append(element("p", "memory-empty", "Nada pendiente. Dile a Rina «apunta…»."));
      const right = element("div");
      const rows = (title: string, entries: [string, string][]): void => {
        if (!entries.length) return;
        const list = element("ul", "memory-rows");
        for (const [text, value] of entries) {
          const item = element("li");
          item.append(element("p", undefined, text), element("span", "memory-value", value));
          list.append(item);
        }
        right.append(element("h3", "sport-group", title), list);
      };
      rows("Suena", data.song ? [[`${data.song.title}`, data.song.artist]] : []);
      rows("Ayer jugaste", data.played.map((game) => [game.name, minutesLabel(game.seconds)] as [string, string]));
      rows("Próxima carrera", data.race ? [[data.race.name, `${dayLabel(data.race.day)} · ${data.race.time}`]] : []);
      rows("Lanzamientos", data.releases.map((release) => [release.name, release.days === 0 ? "Hoy" : release.days === 1 ? "Mañana" : `En ${release.days} días`] as [string, string]));
      this.todayArt(right, "Anime de hoy", data.upcoming.anime.map((row) => ({ image: row.image, text: row.title, value: `Cap. ${row.episode} · ${row.time}` })), "anime");
      this.todayArt(right, "Esta semana salen", data.upcoming.games.map((row) => ({ image: row.image, text: row.name, value: dayLabel(row.day) })), "games");
      rows("Ofertas", data.upcoming.deals.map((deal) => [deal.name, `-${deal.percent} % · ${deal.price}`] as [string, string]));
      if (!right.childElementCount) right.append(element("h3", "sport-group", "Hoy"), element("p", "memory-empty", "Sin novedades."));
      grid.append(left, right);
      nodes.push(grid);
      body.replaceChildren(...nodes);
      if (focused) input.focus();
    };
    load();
  }

  private todayArt(box: HTMLElement, title: string, entries: { image: string | null; text: string; value: string }[], icon: string): void {
    if (!entries.length) return;
    const list = element("ul", "memory-rows");
    for (const entry of entries) {
      const item = element("li", "today-art");
      item.append(this.artBox(entry.image, 26, 26, entry.text, icon), element("p", undefined, entry.text), element("span", "memory-value", entry.value));
      list.append(item);
    }
    box.append(element("h3", "sport-group", title), list);
  }

  // Lo que viene: anime, calendario de juegos y ofertas

  /** Filas vacías del mismo alto que las reales: lo que llega ocupa su sitio sin empujar nada. */
  private skeleton(width: number, height: number): HTMLElement {
    const list = element("ul", "memory-rows upcoming-skeleton");
    list.setAttribute("aria-label", "Cargando");
    for (let index = 0; index < SKELETON_ROWS; index += 1) {
      const item = element("li");
      const box = element("div", "art-box");
      box.style.width = `${width}px`;
      box.style.height = `${height}px`;
      item.append(box);
      list.append(item);
    }
    return list;
  }

  /** Una consulta con lo último visto al instante. Si lo que llega es igual no se redibuja, y nada parpadea. */
  private upcomingLoader<T extends { error?: boolean; transient?: boolean }>(message: Record<string, unknown>, key: string, body: HTMLElement, placeholder: () => HTMLElement, paint: (data: T) => void, retry: () => void): void {
    const seen = this.upcomingSeen.get(key);
    if (seen) paint(JSON.parse(seen) as T);
    else body.replaceChildren(placeholder());
    this.serverRequest<T>(message, (data) => {
      const text = JSON.stringify(data);
      if (data.error) {
        if (seen) return; // Se queda lo último conseguido: mejor que un error.
        const again = element("button", "led-button", "Reintentar");
        again.type = "button";
        again.addEventListener("click", retry);
        body.replaceChildren(element("p", "memory-empty", "No pude consultarlo ahora."), again);
        return;
      }
      if (data.transient) { // Una pregunta o un aviso solo valen ahora: al volver no deben reaparecer.
        paint(data);
        return;
      }
      this.upcomingSeen.set(key, text);
      if (text !== seen) paint(data);
    }, body, UPCOMING_TIMEOUT_MS);
  }

  private tabButtons(tabs: HTMLElement, items: [string, string][], current: string, choose: (id: string) => void): void {
    tabs.replaceChildren(...items.map(([id, label]) => {
      const button = element("button", "sport-tab", label);
      button.type = "button";
      if (id === current) button.setAttribute("aria-current", "true");
      button.addEventListener("click", () => choose(id));
      return button;
    }));
  }

  private starButton(on: boolean, name: string, toggle: () => void): HTMLButtonElement {
    const button = element("button", "icon-button upcoming-star");
    button.type = "button";
    button.title = on ? "Dejar de seguir" : "Seguir";
    button.setAttribute("aria-pressed", String(on));
    button.setAttribute("aria-label", `${on ? "Dejar de seguir" : "Seguir"}: ${name}`);
    button.append(dotIcon(on ? "star" : "starOff", 2));
    button.addEventListener("click", toggle);
    return button;
  }

  private titleOf(text: string, url: string | null): HTMLElement {
    const title = element("p", "upcoming-title");
    title.title = text;
    if (url) title.append(this.link(text, url));
    else title.textContent = text;
    return title;
  }

  private renderAnime(root: HTMLElement, widget: Extract<Widget, { type: "anime" }>): void {
    const bar = element("div", "sport-bar");
    const tabs = element("div", "sport-tabs");
    const strip = element("div", "upcoming-strip");
    const body = element("div", "sport-body");
    bar.append(tabs, strip);
    root.append(bar, body);
    let tab = widget.tab ?? "week";
    const load = (extra: Record<string, unknown> = {}): void => {
      widget.tab = tab;
      this.tabButtons(tabs, ANIME_TABS, tab, (id) => {
        tab = id;
        load();
      });
      const key = `anime|${tab}|${tab === "week" ? (widget.day ?? "") : tab === "seasons" ? (widget.season ?? "") : ""}`;
      this.upcomingLoader<AnimeData>({ type: "upcoming", view: "anime", tab, day: widget.day, season: widget.season, ...extra }, key, body, () => this.skeleton(tab === "week" ? 38 : 58, tab === "week" ? 54 : 82), show, () => load());
    };
    const toggle = (row: AnimeRow) => () => load({ action: row.followed ? "anime_unfollow" : "anime_follow", target: row.id });
    const show = (data: AnimeData): void => {
      root.style.setProperty("--sport-bar", `${bar.offsetHeight}px`);
      if (data.tab === "seasons") this.showSeasons(strip, body, widget, data, toggle, load);
      else if (data.tab === "follow") this.showFollowed(strip, body, data, toggle);
      else this.showWeek(strip, body, widget, data, toggle, load);
    };
    load();
  }

  private showWeek(strip: HTMLElement, body: HTMLElement, widget: Extract<Widget, { type: "anime" }>, data: AnimeData, toggle: (row: AnimeRow) => () => void, load: () => void): void {
    strip.replaceChildren(...(data.days ?? []).map((entry) => {
      const date = new Date(`${entry.day}T12:00:00`);
      const cell = element("button", "day-cell");
      cell.type = "button";
      if (entry.day === data.selected) cell.setAttribute("aria-current", "true");
      if (entry.mine) cell.classList.add("has-mine");
      cell.setAttribute("aria-label", `${dayLabel(entry.day)}: ${entry.count} capítulos`);
      cell.append(element("span", "day-name", WEEKDAYS[date.getDay()].slice(0, 3)), dotText(String(date.getDate()), { dot: 2, gap: 1 }), element("span", "day-count", String(entry.count)));
      cell.addEventListener("click", () => {
        widget.day = entry.day;
        load();
      });
      return cell;
    }));
    const rows = data.rows ?? [];
    const listOf = (entries: AnimeRow[]): HTMLElement => {
      const list = element("ul", "memory-rows");
      for (const row of entries) {
        const item = element("li", `air-row${row.aired ? " is-aired" : ""}${row.followed ? " is-mine" : ""}`);
        const info = element("div", "upcoming-info");
        const meta = element("p", "meta", `Cap. ${row.episode}${row.episodes ? ` de ${row.episodes}` : ""}`);
        if (row.premiere) meta.append(element("span", "upcoming-tag", "Estreno"));
        if (row.finale) meta.append(element("span", "upcoming-tag", "Final"));
        if (row.interest) meta.append(element("span", "upcoming-tag is-soft", "De tus gustos"));
        info.append(this.titleOf(row.title, row.url), meta);
        item.append(element("span", "air-time", row.time ?? ""), this.artBox(row.image, 38, 54, row.title, "anime"), info, this.starButton(row.followed, row.title, toggle(row)));
        list.append(item);
      }
      return list;
    };
    // Lo que falta va primero: lo que ya salió queda plegado al final, sin quitarle sitio.
    const coming = rows.filter((row) => !row.aired);
    const aired = rows.filter((row) => row.aired);
    const nodes: HTMLElement[] = coming.length ? [listOf(coming)] : [];
    if (aired.length) {
      const fold = element("details", "aired-fold");
      fold.append(element("summary", undefined, `Ya salieron · ${aired.length}`), listOf(aired));
      nodes.push(fold);
    }
    if (!rows.length) nodes.push(element("p", "memory-empty", "Ese día no veo capítulos."));
    nodes.push(element("p", "credit", "Datos de AniList. Es la hora de emisión en Japón, en tu zona; en streaming puede salir más tarde."));
    body.replaceChildren(...nodes);
  }

  private animeCard(row: AnimeRow, toggle: () => void): HTMLElement {
    const card = element("li", `anime-card${row.followed ? " is-mine" : ""}`);
    const info = element("div", "upcoming-info");
    const when = row.next ? `${WEEKDAYS_SHORT[row.next.weekday]} ${row.next.time} · Cap. ${row.next.episode}` : row.status === "FINISHED" ? "Completa" : row.start;
    const meta = element("p", "meta", when);
    if (row.score) meta.append(element("span", "upcoming-tag is-soft", `${row.score}%`));
    if (row.interest) meta.append(element("span", "upcoming-tag is-soft", "De tus gustos"));
    info.append(this.titleOf(row.title, row.url), meta);
    card.append(this.artBox(row.image, 58, 82, row.title, "anime"), info, this.starButton(row.followed, row.title, toggle));
    return card;
  }

  private showSeasons(strip: HTMLElement, body: HTMLElement, widget: Extract<Widget, { type: "anime" }>, data: AnimeData, toggle: (row: AnimeRow) => () => void, load: () => void): void {
    strip.replaceChildren(...(data.seasons ?? []).map((season) => {
      const chip = element("button", "season-chip");
      chip.type = "button";
      if (season.key === data.selected) chip.setAttribute("aria-current", "true");
      chip.append(element("span", undefined, season.name), element("small", undefined, season.months));
      chip.addEventListener("click", () => {
        widget.season = season.key;
        load();
      });
      return chip;
    }));
    const rows = data.rows ?? [];
    const cards = element("ul", "anime-cards");
    cards.append(...rows.map((row) => this.animeCard(row, toggle(row))));
    const note = element("p", "credit", `${rows.length < (data.total ?? 0) ? `Los ${rows.length} más esperados de ${data.total}. ` : ""}Datos de AniList. Las temporadas son las de Japón: el verano es de julio a septiembre.`);
    body.replaceChildren(rows.length ? cards : element("p", "memory-empty", "Todavía no hay nada anunciado."), note);
  }

  private showFollowed(strip: HTMLElement, body: HTMLElement, data: AnimeData, toggle: (row: AnimeRow) => () => void): void {
    strip.replaceChildren();
    const nodes: HTMLElement[] = [];
    const rows = data.rows ?? [];
    if (rows.length) {
      const cards = element("ul", "anime-cards");
      cards.append(...rows.map((row) => this.animeCard(row, toggle(row))));
      nodes.push(cards);
    } else {
      nodes.push(element("p", "memory-empty", "Aún no sigues ninguno. Dile a Rina «sigue…» o pulsa la estrella."));
    }
    if (data.suggested?.length) {
      const cards = element("ul", "anime-cards");
      cards.append(...data.suggested.map((row) => this.animeCard(row, toggle(row))));
      nodes.push(element("h3", "sport-group", "Esta temporada, por tus gustos"), cards);
    }
    nodes.push(element("p", "credit", "Rina avisa el día de cada capítulo y un rato antes, salvo en silencio o en partida."));
    body.replaceChildren(...nodes);
  }

  private showCalendar(strip: HTMLElement, body: HTMLElement, widget: Extract<Widget, { type: "games" }>, data: StoreData, load: (extra?: Record<string, unknown>) => void): void {
    const undated = data.undated ?? [];
    const months = data.months ?? [];
    const picked = widget.month === UNDATED ? UNDATED : data.selected ?? (undated.length ? UNDATED : "");
    const chip = (key: string, label: string, count: number): HTMLElement => {
      const button = element("button", "season-chip");
      button.type = "button";
      if (key === picked) button.setAttribute("aria-current", "true");
      button.append(element("span", undefined, label), element("small", undefined, String(count)));
      button.addEventListener("click", () => {
        widget.month = key;
        load();
      });
      return button;
    };
    strip.replaceChildren(...months.map((month) => chip(month.key, month.label, month.count)), ...(undated.length ? [chip(UNDATED, "Sin fecha", undated.length)] : []));
    const rows = picked === UNDATED ? undated : data.rows ?? [];
    const list = element("ul", "memory-rows");
    let lastDay = "";
    for (const row of rows) {
      const item = element("li", `calendar-row${row.following ? " is-mine" : ""}`);
      const info = element("div", "upcoming-info");
      const meta = element("p", "meta", row.platforms.join(" · "));
      if (row.notable) meta.append(element("span", "upcoming-tag is-soft", "Destacado"));
      info.append(this.titleOf(row.name, row.url), meta);
      const day = row.day ?? "";
      const stamp = element("div", "calendar-day");
      if (day && day !== lastDay) {
        const date = new Date(`${day}T12:00:00`);
        stamp.append(dotText(String(date.getDate()), { dot: 2, gap: 1 }), element("span", undefined, WEEKDAYS[date.getDay()].slice(0, 3)));
      } else if (!day && row.label) {
        stamp.append(element("span", undefined, row.label));
      }
      lastDay = day;
      item.append(stamp, this.artBox(row.image, 92, 44, row.name, "games"), info, this.starButton(row.following, row.name, () => load({ action: row.following ? "game_unfollow" : "game_follow", target: row.id })));
      list.append(item);
    }
    const sources = data.wikipedia ? "Datos de Steam y Wikipedia." : "Datos de Steam: los juegos solo de consola, como GTA VI, no salen aquí. Vigílalos con «avísame cuando salga…».";
    body.replaceChildren(rows.length ? list : element("p", "memory-empty", "No veo lanzamientos con fecha."), element("p", "credit", `${sources} La estrella avisa de la fecha y de los descuentos.`));
  }

  private dealRow(row: DealRow, remove?: () => void): HTMLElement {
    const item = element("li", `deal-row${row.percent ? " is-deal" : ""}`);
    const info = element("div", "upcoming-info");
    const other = row.best && row.best.price < row.best.retail ? `${row.best.store}: $ ${row.best.price.toFixed(2)}` : "";
    const meta = element("p", "meta", other);
    if (row.best?.atLowest && other) meta.append(element("span", "upcoming-tag", "Mínimo histórico"));
    info.append(this.titleOf(row.name, row.url), meta);
    const price = element("div", "deal-price");
    if (row.percent) price.append(dotText(`-${row.percent}%`, { dot: 2, gap: 1 }));
    if (row.old) price.append(element("s", undefined, row.old));
    price.append(element("span", undefined, row.price ?? "Sin precio"));
    item.append(this.artBox(row.image, 92, 44, row.name, "games"), info, price);
    if (remove) item.append(this.dangerButton("Quitar", "¿Seguro?", remove));
    return item;
  }

  /** Una opción para añadir: con su portada y su precio, y solo se añade al pulsar. */
  private offerRow(row: DealRow, label: string, choose: () => void): HTMLElement {
    const item = element("li", "deal-row");
    const price = element("div", "deal-price");
    if (row.percent) price.append(dotText(`-${row.percent}%`, { dot: 2, gap: 1 }));
    price.append(element("span", undefined, row.price ?? "Sin precio"));
    item.append(this.artBox(row.image, 92, 44, row.name, "games"), this.titleOf(row.name, row.url), price);
    if (row.wished) item.append(element("span", "memory-value", "Ya está"));
    else {
      const add = element("button", "led-button", label);
      add.type = "button";
      add.setAttribute("aria-label", `${label}: ${row.name}`);
      add.addEventListener("click", choose);
      item.append(add);
    }
    return item;
  }

  private showDeals(strip: HTMLElement, body: HTMLElement, data: StoreData, input: HTMLInputElement, load: (extra?: Record<string, unknown>) => void): void {
    strip.replaceChildren();
    const focused = document.activeElement === input;
    const nodes: HTMLElement[] = [input];
    const choose = (row: DealRow) => () => {
      input.value = "";
      load({ action: "wish_pick", target: row.appid });
    };
    if (data.notice) nodes.push(element("p", "deal-notice", data.notice.text));
    if (data.results) {
      const list = element("ul", "memory-rows");
      list.append(...data.results.map((row) => this.offerRow(row, "Añadir", choose(row))));
      nodes.push(data.results.length ? list : element("p", "memory-empty", data.searchFailed ? "No pude buscar en Steam ahora." : `No encontré «${data.query}» en Steam.`));
    }
    if (data.pick) {
      const panel = element("section", "pick-panel");
      const options = data.pick.options;
      panel.append(element("h3", "sport-group", options.length === 1 ? `¿Es este? Buscaste «${data.pick.query}»` : `¿Cuál querías? Buscaste «${data.pick.query}»`));
      const list = element("ul", "memory-rows");
      list.append(...options.map((row) => this.offerRow(row, options.length === 1 ? "Sí, añadir" : "Este", choose(row))));
      const none = element("button", "led-button", options.length === 1 ? "No es este" : "Ninguno");
      none.type = "button";
      none.addEventListener("click", () => load({ action: "wish_cancel" }));
      panel.append(list, none);
      nodes.push(panel);
    }
    const section = (title: string, rows: DealRow[] | undefined, removable: boolean): void => {
      if (!rows?.length) return;
      const list = element("ul", "memory-rows");
      list.append(...rows.map((row) => {
        const item = this.dealRow(row, removable ? () => load({ action: "wish_remove", target: row.id }) : undefined);
        if (removable && row.appid === data.notice?.appid) item.classList.add("is-new");
        return item;
      }));
      nodes.push(element("h3", "sport-group", title), list);
    };
    section("Lista de deseos", data.wish, true);
    section("En tu biblioteca, ya los tienes", data.library, false);
    section("Destacadas en Steam", data.featured, false);
    if (!data.wish?.length && !data.pick && !data.results) nodes.splice(1, 0, element("p", "memory-empty", "Tu lista de deseos está vacía. Busca un juego aquí o dile a Rina «añade… a mi lista de deseos»."));
    nodes.push(element("p", "credit", "Precios de Steam en tu país. Las otras tiendas son de CheapShark, en dólares y al precio de EE. UU. Solo la lista de deseos te avisa."));
    body.replaceChildren(...nodes);
    if (focused) input.focus();
  }

  // Juegos

  private renderGames(root: HTMLElement, widget: Extract<Widget, { type: "games" }>): void {
    const bar = element("div", "sport-bar");
    const tabs = element("div", "sport-tabs");
    const strip = element("div", "upcoming-strip");
    const body = element("div", "sport-body");
    bar.append(tabs, strip);
    root.append(bar, body);
    let tab = widget.tab ?? "stats";
    let refresh = 0;
    this.running.push(() => clearTimeout(refresh));
    const input = element("input", "memory-input");
    input.type = "text";
    input.placeholder = "Título que quieres vigilar…";
    input.setAttribute("aria-label", "Vigilar un lanzamiento");
    const wishInput = element("input", "memory-input");
    wishInput.type = "text";
    wishInput.type = "search";
    wishInput.placeholder = "Busca un juego para tu lista de deseos…";
    wishInput.setAttribute("aria-label", "Buscar un juego para tu lista de deseos");
    let typing = 0;
    this.running.push(() => clearTimeout(typing));
    const paintTabs = (): void => {
      this.tabButtons(tabs, GAME_TABS, tab, (id) => {
        tab = id;
        widget.tab = id;
        load();
      });
    };
    const load = (extra: Record<string, unknown> = {}): void => {
      clearTimeout(refresh);
      paintTabs();
      if (tab === "calendar" || tab === "deals") {
        const month = tab === "calendar" && widget.month !== UNDATED ? widget.month : undefined;
        this.upcomingLoader<StoreData>({ type: "upcoming", view: "games", tab, month, ...extra }, `games|${tab}|${tab === "calendar" ? (widget.month ?? "") : ""}`, body, () => this.skeleton(92, 44), showStore, () => load());
        return;
      }
      strip.replaceChildren();
      this.serverRequest<GamesData>({ type: "today", view: "games", ...extra }, show, body, MEMORY_TIMEOUT_MS);
    };
    const showStore = (data: StoreData): void => {
      if (data.tab === "deals") this.showDeals(strip, body, data, wishInput, load);
      else this.showCalendar(strip, body, widget, data, load);
      root.style.setProperty("--sport-bar", `${bar.offsetHeight}px`);
    };
    input.addEventListener("keydown", (event) => {
      if (event.key === "Enter" && input.value.trim()) {
        load({ action: "release_add", target: input.value });
        input.value = "";
      }
    });
    // Escribir solo busca. Añadir es siempre un clic sobre el juego que se ve, con su portada y su precio.
    const searchWish = (): void => {
      clearTimeout(typing);
      this.serverRequest<StoreData>({ type: "upcoming", view: "games", tab: "deals", query: wishInput.value }, showStore, body, UPCOMING_TIMEOUT_MS);
    };
    wishInput.addEventListener("input", () => {
      clearTimeout(typing);
      typing = window.setTimeout(searchWish, SEARCH_DELAY_MS);
    });
    wishInput.addEventListener("keydown", (event) => {
      if (event.key === "Enter") searchWish();
    });
    const show = (data: GamesData): void => {
      root.style.setProperty("--sport-bar", `${bar.offsetHeight}px`);
      if (tab === "stats") this.showGameStats(body, data);
      else {
        this.showReleases(body, data, input, load);
        // Claude tarda en responder: la fecha aparece sola en cuanto la encuentra.
        if (data.releases.some((release) => release.searching)) refresh = window.setTimeout(load, REFRESH_MS / 3);
      }
    };
    load();
  }

  private showGameStats(body: HTMLElement, data: GamesData): void {
    if (!data.stats.length) {
      body.replaceChildren(element("p", "memory-empty", "Aún no hay partidas registradas."));
      return;
    }
    const table = element("table", "sport-table");
    const head = element("tr");
    head.append(element("th", "sport-group-name", "Juego"));
    for (const label of ["Total", "Partidas", "Más larga", "Última"]) head.append(element("th", undefined, label));
    const thead = element("thead");
    thead.append(head);
    const tbody = element("tbody");
    for (const game of data.stats) {
      const row = element("tr", "game-row");
      row.tabIndex = 0;
      const detail = element("tr", "game-detail");
      detail.hidden = true;
      const cell = element("td");
      cell.colSpan = 5;
      const most = Math.max(...game.days.map((day) => day.seconds), 1);
      const bars = element("div", "bars is-long");
      bars.setAttribute("role", "img");
      bars.setAttribute("aria-label", "Tiempo jugado en los últimos 14 días");
      for (const day of game.days) {
        const bar = element("div", "bar");
        const fill = element("i");
        fill.style.setProperty("--h", `${Math.round((day.seconds / most) * 72)}px`);
        bar.append(fill, WEEK_LETTERS[new Date(`${day.day}T12:00:00`).getDay()]);
        bars.append(bar);
      }
      cell.append(bars);
      detail.append(cell);
      const toggle = (): void => {
        detail.hidden = !detail.hidden;
      };
      row.addEventListener("click", toggle);
      row.addEventListener("keydown", (event) => {
        if (event.key === "Enter") toggle();
      });
      row.append(element("td", "sport-name", game.name), element("td", "sport-points", minutesLabel(game.seconds)), element("td", undefined, String(game.sessions)), element("td", undefined, minutesLabel(game.longest)), element("td", undefined, dayLabel(game.last_day)));
      tbody.append(row, detail);
    }
    table.append(thead, tbody);
    body.replaceChildren(table, element("p", "credit", "Pulsa un juego para ver sus últimos 14 días. Se borra desde Memoria."));
  }

  private showReleases(body: HTMLElement, data: GamesData, input: HTMLInputElement, load: (extra?: Record<string, unknown>) => void): void {
    const focused = document.activeElement === input;
    const list = element("ul", "memory-rows");
    for (const release of data.releases) {
      const item = element("li", "release-row");
      const info = element("div");
      info.append(element("p", undefined, release.name));
      if (release.note) info.append(element("p", "meta", release.note));
      const sources = this.sources(release.sources.slice(0, 2));
      if (sources) info.append(sources);
      const when = release.searching ? "Buscando…" : release.days === null ? (release.checked ? "Sin fecha confirmada" : "Pendiente") : release.days < 0 ? "Ya salió" : release.days === 0 ? "Hoy" : `En ${release.days} días · ${release.date}`;
      item.append(info, element("span", "memory-value", when), this.dangerButton("Quitar", "¿Seguro?", () => load({ action: "release_remove", target: release.id })));
      list.append(item);
    }
    const nodes: HTMLElement[] = [input];
    if (data.releases.length) nodes.push(list);
    else nodes.push(element("p", "memory-empty", "Aún no vigilas ninguno. Prueba «avísame cuando salga GTA 6»."));
    nodes.push(element("p", "memory-note", "Rina avisa si cambia la fecha, el día antes y el mismo día. Consulta a Claude como mucho una vez al día."));
    body.replaceChildren(...nodes);
    if (focused) input.focus();
  }

  private paintMusicIdle(box: HTMLElement, data: MusicIdle, replay: (id: string) => void): void {
    const canPlay = data.status === "idle" || data.status === "playing";
    const nodes: HTMLElement[] = [this.heading("Música", data.played === false ? "No pude ponerla. Revisa Pear." : IDLE_STATUS[data.status], null)];
    const grid = element("div", "music-grid");
    const recent = element("section");
    recent.append(element("h3", "sport-group", "Escuchaste hace poco"));
    if (data.recent.length) {
      const list = element("ul", "memory-rows");
      for (const listen of data.recent) {
        const item = element("li");
        const info = element("div");
        info.append(element("p", undefined, listen.title), element("p", "meta", `${listen.artist} · ${dayLabel(new Date(listen.started_at).toLocaleDateString("sv"))}`));
        item.append(info);
        if (canPlay) {
          const button = element("button", "led-button", "Poner");
          button.type = "button";
          button.setAttribute("aria-label", `Poner ${listen.title}`);
          button.addEventListener("click", () => {
            button.disabled = true;
            button.textContent = "Poniendo…";
            replay(listen.id);
          });
          item.append(button);
        }
        list.append(item);
      }
      recent.append(list);
    } else {
      recent.append(element("p", "memory-empty", "Aún no hay canciones guardadas."));
    }
    const artists = element("section");
    artists.append(element("h3", "sport-group", `Más escuchados en ${data.artistDays} días`));
    if (data.artists.length) {
      const list = element("ul", "music-artists");
      const most = data.artists[0].seconds;
      for (const artist of data.artists) {
        const item = element("li");
        const bar = element("i");
        bar.style.width = `${Math.max(4, Math.round((artist.seconds / most) * 100))}%`;
        bar.setAttribute("aria-hidden", "true");
        const line = element("div");
        line.append(element("span", undefined, artist.artist), element("span", "meta", minutesLabel(artist.seconds)));
        item.append(line, bar);
        list.append(item);
      }
      artists.append(list);
    } else {
      artists.append(element("p", "memory-empty", "Aún no hay nada este mes."));
    }
    grid.append(recent, artists);
    nodes.push(grid);
    if (!data.logging) nodes.push(element("p", "memory-note", "El registro de lo que escuchas está en pausa: esta lista no crece."));
    box.replaceChildren(...nodes);
  }

  // Age of Empires II

  private renderAoe2(root: HTMLElement, widget: Extract<Widget, { type: "aoe2" }>): void {
    const bar = element("div", "sport-bar aoe-bar");
    const tabs = element("div", "sport-tabs");
    const filters = element("div", "sport-tabs aoe-filters");
    const body = element("div", "sport-body");
    bar.append(tabs, filters);
    root.append(bar, body);
    let tab = widget.tab ?? "summary";
    let mode: string | undefined;
    let data: Aoe2Data | null = null;
    let refresh = 0;
    this.running.push(() => clearTimeout(refresh));
    const paintBar = (): void => {
      tabs.replaceChildren(...([["summary", "Resumen"], ["civs", "Civilizaciones"], ["maps", "Mapas"], ["matches", "Partidas"]] as const).map(([id, label]) => {
        const button = element("button", "sport-tab", label);
        button.type = "button";
        if (id === tab) button.setAttribute("aria-current", "true");
        button.addEventListener("click", () => {
          tab = id;
          widget.tab = id;
          paintBar();
          if (data) paint(data);
        });
        return button;
      }));
      filters.replaceChildren(...(data?.filters ?? []).map(({ id, label }) => {
        const button = element("button", "sport-tab", label);
        button.type = "button";
        if (id === data?.mode) button.setAttribute("aria-current", "true");
        button.addEventListener("click", () => {
          mode = id;
          load();
        });
        return button;
      }));
    };
    const paint = (next: Aoe2Data): void => {
      root.style.setProperty("--sport-bar", `${bar.offsetHeight}px`);
      if (!next.available) {
        body.replaceChildren(element("p", "memory-empty", "Esta sección no está disponible ahora."));
        return;
      }
      if (!next.total) {
        body.replaceChildren(element("p", "memory-empty", next.syncing ? "Buscando tus partidas…" : next.failed ? "No pude consultar tus partidas. Lo intentaré de nuevo." : "Aún no tengo partidas tuyas."));
        return;
      }
      const nodes = tab === "summary" ? this.aoe2Summary(next) : tab === "matches" ? this.aoe2Matches(next) : [this.aoe2Table(tab === "civs" ? next.civs : next.maps, tab === "civs" ? "Civilización" : "Mapa", tab === "civs")];
      if (next.failed) nodes.unshift(element("p", "memory-note", "No pude actualizar: muestro lo último guardado."));
      const since = next.since ? new Date(next.since * 1000).toLocaleDateString("es", { day: "numeric", month: "short", year: "numeric" }) : "";
      nodes.push(element("p", "credit", `${next.count} de ${next.total} partidas guardadas, desde ${since}. Las victorias de cada clasificación vienen del juego y cubren toda tu carrera. Datos: API de Age of Empires II.`));
      body.replaceChildren(...nodes);
    };
    const load = (): void => {
      clearTimeout(refresh);
      this.serverRequest<Aoe2Data>({ type: "aoe2", mode }, (next) => {
        data = next;
        paintBar();
        paint(next);
        // Muestra lo guardado al momento: lo nuevo llega en cuanto termina la consulta.
        if (next.syncing) refresh = window.setTimeout(load, AOE2_REFRESH_MS);
      }, body, MEMORY_TIMEOUT_MS);
    };
    paintBar();
    load();
  }

  private aoe2Art(art: Aoe2Art, size: number): HTMLElement {
    const box = element("span", "aoe-art");
    box.style.width = `${size}px`;
    box.style.height = `${size}px`;
    box.append(art.image ? dotImage(MEDIA_BASE + art.image, { columns: size, rows: size, dot: 1, gap: 0, label: art.name, fallback: () => dotIcon("aoe2", 2) }) : dotIcon("aoe2", 2));
    return box;
  }

  private aoe2Named(art: Aoe2Art, size: number): HTMLElement {
    const name = element("span", "aoe-named");
    name.append(this.aoe2Art(art, size), element("span", undefined, art.name));
    return name;
  }

  private aoe2Chart(ladder: Aoe2Ladder): HTMLElement | null {
    if (ladder.series.length < 2) return null;
    const values = ladder.series.map((point) => point.r);
    const low = Math.min(...values);
    const high = Math.max(...values);
    const span = Math.max(high - low, 1);
    const namespace = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(namespace, "svg");
    svg.setAttribute("class", "aoe-chart");
    svg.setAttribute("viewBox", "0 0 100 30");
    svg.setAttribute("preserveAspectRatio", "none");
    svg.setAttribute("role", "img");
    svg.setAttribute("aria-label", `Puntuación de ${ladder.name} en las últimas ${values.length} partidas: de ${values[0]} a ${values[values.length - 1]}`);
    const line = document.createElementNS(namespace, "polyline");
    line.setAttribute("points", values.map((value, index) => `${(index / (values.length - 1)) * 100},${28 - ((value - low) / span) * 26}`).join(" "));
    svg.append(line);
    const box = element("div", "aoe-chart-box");
    box.append(svg, element("p", "meta", `Últimas ${values.length} partidas · entre ${low} y ${high}`));
    return box;
  }

  private aoe2Summary(data: Aoe2Data): HTMLElement[] {
    const cards = element("div", "aoe-cards");
    for (const ladder of data.ladders) {
      const card = element("section", "aoe-card");
      const rating = dotText(String(ladder.rating), { dot: 3, gap: 1 });
      rating.setAttribute("role", "img");
      rating.setAttribute("aria-label", `Puntuación ${ladder.rating}`);
      card.append(element("h3", "sport-group", ladder.name), rating);
      const streak = ladder.streak === 1 ? "Última: victoria" : ladder.streak === -1 ? "Última: derrota" : ladder.streak > 0 ? `${ladder.streak} victorias seguidas` : ladder.streak < 0 ? `${-ladder.streak} derrotas seguidas` : "Sin racha";
      card.append(element("p", "meta", `Máxima ${ladder.highest}${ladder.rank > 0 ? ` · Puesto ${ladder.rank.toLocaleString("es")}` : ""}`));
      card.append(element("p", "meta", `${ladder.wins} victorias · ${ladder.losses} derrotas${ladder.rate === null ? "" : ` · ${ladder.rate} %`}`));
      card.append(element("p", "meta", streak));
      const chart = this.aoe2Chart(ladder);
      if (chart) card.append(chart);
      cards.append(card);
    }
    const nodes: HTMLElement[] = [cards];
    if (data.form.length) {
      const form = element("div", "aoe-form");
      form.setAttribute("role", "img");
      const wins = data.form.filter((won) => won === 1).length;
      const losses = data.form.filter((won) => won === 0).length;
      form.setAttribute("aria-label", `${wins} victorias y ${losses} derrotas en las últimas ${data.form.length} partidas`);
      for (const won of [...data.form].reverse()) form.append(element("span", won === 1 ? "aoe-result is-win" : won === 0 ? "aoe-result is-loss" : "aoe-result", won === 1 ? "V" : won === 0 ? "D" : "–"));
      nodes.push(element("h3", "sport-group", `Últimas ${data.form.length} partidas`), form);
    }
    if (data.top.length) {
      const top = element("div", "aoe-top");
      for (const civ of data.top) {
        const item = element("div", "aoe-top-item");
        const info = element("div");
        info.append(element("p", undefined, civ.name), element("p", "meta", `${civ.games} partidas${civ.rate === null ? "" : ` · ${civ.rate} %`}`));
        item.append(this.aoe2Art(civ, 52), info);
        top.append(item);
      }
      nodes.push(element("h3", "sport-group", "Civilizaciones más jugadas"), top);
    }
    return nodes;
  }

  private aoe2Table(groups: Aoe2Group[], label: string, isCiv: boolean): HTMLElement {
    if (!groups.length) return element("p", "memory-empty", "No hay partidas con este filtro.");
    const table = element("table", "sport-table aoe-table");
    const head = element("tr");
    head.append(element("th", "sport-group-name", label));
    for (const title of ["Partidas", "V", "D", "%", "Última"]) head.append(element("th", undefined, title));
    const thead = element("thead");
    thead.append(head);
    const tbody = element("tbody");
    for (const group of groups) {
      const row = element("tr");
      const name = element("td", "sport-name");
      name.append(this.aoe2Named(group, isCiv ? 30 : 28));
      row.append(name, element("td", "sport-points", String(group.games)), element("td", undefined, String(group.wins)), element("td", undefined, String(group.losses)),
        element("td", undefined, group.rate === null ? "–" : `${group.rate} %`), element("td", undefined, dayLabel(new Date(group.last * 1000).toLocaleDateString("sv"))));
      tbody.append(row);
    }
    table.append(thead, tbody);
    return table;
  }

  private aoe2Matches(data: Aoe2Data): HTMLElement[] {
    if (!data.matches.length) return [element("p", "memory-empty", "No hay partidas con este filtro.")];
    const list = element("ul", "aoe-matches");
    for (const match of data.matches) {
      const item = element("li", "aoe-match");
      const summary = element("button", "aoe-match-row");
      summary.type = "button";
      summary.setAttribute("aria-expanded", "false");
      const when = element("div");
      when.append(element("p", undefined, match.mode), element("p", "meta", `${dayLabel(match.day)} · ${match.time} · ${clockOf(match.seconds)}`));
      const result = element("span", match.won === 1 ? "aoe-result is-win" : match.won === 0 ? "aoe-result is-loss" : "aoe-result", match.won === 1 ? "Victoria" : match.won === 0 ? "Derrota" : "Sin resultado");
      const rating = element("span", "aoe-rating", match.delta === null ? "" : `${match.rating} (${match.delta > 0 ? "+" : ""}${match.delta})`);
      summary.append(this.aoe2Named(match.civ, 30), this.aoe2Named(match.map, 28), when, rating, result);
      const detail = element("div", "aoe-teams");
      detail.hidden = true;
      summary.addEventListener("click", () => {
        // Los logos de los jugadores se dibujan al abrir: con cien partidas serían cientos de lienzos ocultos.
        if (!detail.childElementCount) detail.append(...this.aoe2Teams(match));
        detail.hidden = !detail.hidden;
        summary.setAttribute("aria-expanded", String(!detail.hidden));
      });
      item.append(summary, detail);
      list.append(item);
    }
    const nodes: HTMLElement[] = [list];
    if (data.count > data.matches.length) nodes.push(element("p", "memory-note", `Se muestran las últimas ${data.matches.length}. Civilizaciones y mapas cuentan todas.`));
    return nodes;
  }

  private aoe2Teams(match: Aoe2Match): HTMLElement[] {
    return [...new Set(match.players.map((player) => player.team))].map((team) => {
      const box = element("div", "aoe-team");
      const players = match.players.filter((player) => player.team === team);
      box.append(element("p", "meta", players[0].won === 1 ? "Ganadores" : players[0].won === 0 ? "Perdedores" : "Equipo"));
      for (const player of players) {
        const row = element("p", player.me ? "aoe-player is-me" : "aoe-player");
        row.append(this.aoe2Art(player.civ, 22), element("span", undefined, player.alias || "Jugador"), element("span", "meta", player.civ.name));
        box.append(row);
      }
      return box;
    });
  }

  // Deportes

  private renderSports(root: HTMLElement, widget: Extract<Widget, { type: "sports" }>): void {
    // La barra queda fija al hacer scroll: cambiar de liga o de pestaña no obliga a volver arriba.
    const bar = element("div", "sport-bar");
    const modes = element("div", "sport-modes");
    const tabs = element("div", "sport-tabs");
    const body = element("div", "sport-body");
    bar.append(modes, tabs);
    root.append(bar, body);
    let league = widget.league ?? "mine";
    let soccer: { id: string; name: string }[] = [];
    let closeMenu = (): void => undefined;
    this.running.push(() => closeMenu());
    const kind = (id: string): string => (id === "mine" ? "mine" : id === "f1" ? "racing" : "league");
    let tab = widget.tab ?? SPORT_TABS[kind(league)][0][0];
    let previousMatches: Match[] | undefined;
    let liveTimer = 0;
    this.running.push(() => clearTimeout(liveTimer));
    const teamInput = element("input", "memory-input");
    teamInput.type = "search";
    teamInput.placeholder = "Buscar un equipo para añadir…";
    teamInput.setAttribute("aria-label", "Buscar un equipo");
    const paintTabs = (): void => {
      tabs.replaceChildren(...SPORT_TABS[kind(league)].map(([id, label]) => {
        const button = element("button", "sport-tab", label);
        button.type = "button";
        if (id === tab) button.setAttribute("aria-current", "true");
        button.addEventListener("click", () => {
          tab = id;
          load();
        });
        return button;
      }));
    };
    const load = (extra: Record<string, unknown> = {}, quiet = false): void => {
      widget.league = league;
      widget.tab = tab;
      clearTimeout(liveTimer);
      if (!quiet) previousMatches = undefined;
      paintTabs();
      if (!quiet) body.replaceChildren(element("p", "memory-empty", tab === "news" ? "Buscando noticias con Claude. Tarda alrededor de medio minuto…" : "Cargando…"));
      this.serverRequest<SportsData>({ type: "sports", league, tab, ...extra }, show, body, tab === "news" ? NEWS_TIMEOUT_MS : MEMORY_TIMEOUT_MS);
    };
    const choose = (id: string): void => {
      closeMenu();
      if (id === league) return;
      league = id;
      tab = SPORT_TABS[kind(league)][0][0];
      paintModes();
      load();
    };
    const openMenu = (button: HTMLElement): void => {
      const menu = element("ul", "sport-menu");
      for (const item of soccer) {
        const option = element("button", "sport-menu-item", item.name);
        option.type = "button";
        if (item.id === league) option.setAttribute("aria-current", "true");
        option.addEventListener("click", () => choose(item.id));
        const row = element("li");
        row.append(option);
        menu.append(row);
      }
      const outside = (event: Event): void => {
        if (!menu.contains(event.target as Node) && !button.contains(event.target as Node)) closeMenu();
      };
      closeMenu = () => {
        menu.remove();
        button.setAttribute("aria-expanded", "false");
        document.removeEventListener("pointerdown", outside);
        closeMenu = () => undefined;
      };
      // Aquí Esc cierra la lista, no el tablero.
      menu.addEventListener("keydown", (event) => {
        if (event.key !== "Escape") return;
        event.stopPropagation();
        closeMenu();
        button.focus();
      });
      document.addEventListener("pointerdown", outside);
      button.setAttribute("aria-expanded", "true");
      button.after(menu);
      (menu.querySelector("button") as HTMLElement).focus();
    };
    const paintModes = (): void => {
      closeMenu();
      modes.replaceChildren();
      for (const item of leagues) {
        const isSoccer = item.sport === "soccer";
        if (isSoccer && item !== leagues.find((candidate) => candidate.sport === "soccer")) continue;
        const current = isSoccer ? soccer.find((candidate) => candidate.id === league) : item.id === league ? item : undefined;
        const label = isSoccer ? (current?.name ?? "Fútbol") : item.id === "f1" ? "F1" : item.name;
        const button = element("button", "sport-mode", label);
        button.type = "button";
        if (current) button.setAttribute("aria-current", "true");
        if (isSoccer) {
          button.setAttribute("aria-haspopup", "true");
          button.setAttribute("aria-expanded", "false");
          button.title = "Elegir liga de fútbol";
          button.append(dotIcon("chevron", 1));
          button.addEventListener("click", () => {
            if (button.getAttribute("aria-expanded") === "true") closeMenu();
            else openMenu(button);
          });
        } else {
          button.addEventListener("click", () => choose(item.id));
        }
        modes.append(button);
      }
    };
    let leagues: SportsData["leagues"] = [];
    const show = (data: SportsData): void => {
      if (!leagues.length) {
        leagues = data.leagues;
        soccer = leagues.filter((item) => item.sport === "soccer");
        paintModes();
      }
      root.style.setProperty("--sport-bar", `${bar.offsetHeight}px`);
      if (data.error) {
        const retry = element("button", "led-button", "Reintentar");
        retry.type = "button";
        retry.addEventListener("click", () => load());
        body.replaceChildren(element("p", "memory-empty", "No pude consultarlo ahora."), retry);
        return;
      }
      if (tab === "table") this.showStandings(body, data);
      else if (tab === "leaders") this.showLeaders(body, data);
      else if (tab === "calendar") this.showRaces(body, data);
      else if (tab === "fixture") this.showFixtures(body, data);
      else if (tab === "news") this.showSportsNews(body, data, load);
      else if (tab === "teams") this.showTeams(body, data, teamInput, load);
      else if (tab === "matches") {
        const matches = data.matches ?? [];
        this.matchList = element("div");
        body.replaceChildren(this.matchList, element("p", "credit", "Datos de ESPN. Horas en tu zona. Pulsa un partido para ver goles y racha."));
        if (matches.length) this.renderMatchRows(matches, previousMatches);
        else this.matchList.append(element("p", "memory-empty", "No hay partidos en los próximos días."));
        previousMatches = matches;
        if (matches.some((match) => match.state === "in")) liveTimer = window.setTimeout(() => load({}, true), REFRESH_MS);
      }
    };
    let typing = 0;
    this.running.push(() => clearTimeout(typing));
    teamInput.addEventListener("input", () => {
      clearTimeout(typing);
      typing = window.setTimeout(() => load({ query: teamInput.value }, true), SEARCH_DELAY_MS);
    });
    load();
  }

  private sportsLogo(path: string | null | undefined, short: string, color?: string | null): HTMLElement {
    if (path || !color) return this.logo(path ?? null, short);
    const chip = element("span", "color-chip");
    chip.style.background = color;
    return chip;
  }

  private showStandings(body: HTMLElement, data: SportsData): void {
    const groups = data.groups ?? [];
    if (!groups.length) {
      body.replaceChildren(element("p", "memory-empty", "Esta competición no tiene tabla ahora mismo."));
      return;
    }
    const nodes: HTMLElement[] = [];
    const zones = new Map<string, string>();
    for (const group of groups) {
      const table = element("table", "sport-table");
      const head = element("tr");
      head.append(element("th", undefined, "#"), element("th", "sport-group-name", group.name));
      for (const label of group.columns) head.append(element("th", undefined, label));
      const thead = element("thead");
      thead.append(head);
      const tbody = element("tbody");
      for (const row of group.rows) {
        const line = element("tr", row.favorite ? "is-favorite" : undefined);
        if (row.color && row.zone) {
          line.style.setProperty("--zone", row.color);
          zones.set(row.zone, row.color);
        } else if (row.color) {
          line.style.setProperty("--zone", row.color);
        }
        const name = element("td", "sport-name");
        const inner = element("div");
        // El color de un constructor sustituye a su logo; el de una zona ya se ve en el borde.
        inner.append(this.sportsLogo(row.logo, row.short, row.zone ? null : row.color), element("span", undefined, row.name));
        name.append(inner);
        line.append(element("td", "sport-rank", String(row.rank)), name);
        row.cells.forEach((cell, index) => line.append(element("td", index === row.cells.length - 1 && group.columns[index] === "Pts" ? "sport-points" : undefined, cell)));
        tbody.append(line);
      }
      table.append(thead, tbody);
      nodes.push(table);
    }
    if (zones.size) {
      const legend = element("ul", "sport-legend");
      for (const [zone, color] of zones) {
        const item = element("li", undefined, zone);
        item.style.setProperty("--zone", color);
        legend.append(item);
      }
      nodes.push(legend);
    }
    nodes.push(element("p", "credit", ["Datos de ESPN.", data.note].filter(Boolean).join(" ")));
    body.replaceChildren(...nodes);
  }

  private showLeaders(body: HTMLElement, data: SportsData): void {
    const categories = data.categories ?? [];
    if (!categories.length) {
      body.replaceChildren(element("p", "memory-empty", "Todavía no hay líderes de esta temporada."));
      return;
    }
    const grid = element("div", "leader-grid");
    for (const category of categories) {
      const box = element("section");
      box.append(element("h3", "sport-group", category.name));
      const list = element("ol", "leader-list");
      for (const row of category.rows) {
        const item = element("li", row.rank === 1 ? "is-top" : undefined);
        const who = element("div", "leader-who");
        who.append(element("span", undefined, row.name), element("span", "meta", [row.team, row.detail].filter(Boolean).join(" · ")));
        const value = element("span", "leader-value");
        value.append(row.rank === 1 ? dotText(row.value, { dot: 2, gap: 1 }) : row.value);
        item.append(element("span", "sport-rank", String(row.rank)), this.sportsLogo(row.logo, row.short), who, value);
        list.append(item);
      }
      box.append(list);
      grid.append(box);
    }
    body.replaceChildren(grid, element("p", "credit", "Datos de ESPN."));
  }

  private showRaces(body: HTMLElement, data: SportsData): void {
    const nodes: HTMLElement[] = [];
    if (data.next) {
      const figure = element("div", "figure");
      figure.append(element("h3", "sport-group", data.next.name), this.countdownTo(new Date(data.next.raceIso).getTime()), element("p", "figure-date", [data.next.circuit, data.next.place].filter(Boolean).join(" · ")));
      nodes.push(figure);
      const sessions = element("ul", "memory-rows");
      for (const session of data.next.sessions) {
        const item = element("li", session.state === "post" ? "is-done" : undefined);
        item.append(element("p", undefined, session.name), element("span", "memory-value", `${dayLabel(session.day)} · ${session.time}`));
        sessions.append(item);
      }
      nodes.push(sessions);
    } else {
      nodes.push(element("p", "memory-empty", "Ya terminaron las carreras de este año."));
    }
    if (data.last) nodes.push(element("h3", "sport-group", `Último podio: ${data.last.name}`), element("p", "prose", data.last.podium.map((name, index) => `${index + 1}. ${name}`).join("   ")));
    const races = element("ul", "memory-rows");
    for (const race of data.races ?? []) {
      const item = element("li", race.done ? "is-done" : undefined);
      item.append(element("p", undefined, race.name), element("span", "memory-value", race.done && race.podium[0] ? `Ganó ${race.podium[0]}` : race.day ? dayLabel(race.day) : ""));
      races.append(item);
    }
    nodes.push(element("h3", "sport-group", "Temporada"), races, element("p", "credit", "Datos de ESPN. Horas en tu zona."));
    body.replaceChildren(...nodes);
  }

  private showFixtures(body: HTMLElement, data: SportsData): void {
    const fixtures = data.fixtures ?? [];
    if (!fixtures.length) {
      body.replaceChildren(element("p", "memory-empty", "Aún no tienes equipos. Añádelos en Ajustar."));
      return;
    }
    const nodes: HTMLElement[] = [];
    for (const team of fixtures) {
      nodes.push(element("h3", "sport-group", team.name));
      if (team.error) {
        nodes.push(element("p", "memory-empty", "No pude consultar sus partidos."));
        continue;
      }
      nodes.push(team.next.length ? this.buildMatchList(team.next) : element("p", "memory-empty", "Sin partidos programados."));
      if (team.last.length) nodes.push(element("p", "sport-sub", "Últimos resultados"), this.buildMatchList(team.last));
    }
    nodes.push(element("p", "credit", "Datos de ESPN, con todas sus competiciones. Horas en tu zona."));
    body.replaceChildren(...nodes);
  }

  private showSportsNews(body: HTMLElement, data: SportsData, load: (extra?: Record<string, unknown>, quiet?: boolean) => void): void {
    const box = element("div");
    const tools = element("div", "sport-news-tools");
    for (const team of data.teams ?? []) {
      const chip = element("button", "chip", team.short ?? team.name);
      chip.type = "button";
      if (team.id === data.selected) chip.setAttribute("aria-current", "true");
      chip.addEventListener("click", () => load({ query: team.id }));
      tools.append(chip);
    }
    const when = data.searchedAt ? new Date(data.searchedAt * 1000) : null;
    if (when) tools.append(element("span", "meta", `Buscadas a las ${String(when.getHours()).padStart(2, "0")}:${String(when.getMinutes()).padStart(2, "0")}${data.stale ? ", sin poder actualizar" : ""}`));
    const refresh = element("button", "led-button", "Buscar de nuevo");
    refresh.type = "button";
    refresh.addEventListener("click", () => load({ force: true, query: data.selected ?? undefined }));
    tools.append(refresh);
    this.renderHeadlines(box, data.headlines ?? [], data.note ?? "");
    body.replaceChildren(tools, box, element("p", "credit", "Buscadas con Claude. Solo se le envía el nombre del equipo o la liga."));
  }

  private showTeams(body: HTMLElement, data: SportsData, input: HTMLInputElement, load: (extra?: Record<string, unknown>, quiet?: boolean) => void): void {
    const focused = document.activeElement === input;
    const row = (team: SportsTeam, action: HTMLElement): HTMLElement => {
      const item = element("li", "team-row");
      const who = element("div", "sport-name");
      const inner = element("div");
      inner.append(this.logo(team.logo, team.short ?? team.name.slice(0, 3)), element("span", undefined, team.name));
      who.append(inner);
      item.append(who, action);
      return item;
    };
    const mine = element("ul", "memory-rows");
    for (const team of data.teams ?? []) mine.append(row(team, this.dangerButton("Quitar", "¿Seguro?", () => load({ action: "remove", id: team.id }, true))));
    const results = element("ul", "memory-rows");
    for (const team of data.results ?? []) {
      const add = element("button", "led-button", "Añadir");
      add.type = "button";
      add.addEventListener("click", () => {
        input.value = "";
        load({ action: "add", id: team.id }, true);
      });
      results.append(row(team, add));
    }
    const nodes: HTMLElement[] = [element("h3", "sport-group", "Mis equipos"), (data.teams ?? []).length ? mine : element("p", "memory-empty", "Aún no tienes equipos."), element("h3", "sport-group", "Añadir"), input];
    if ((data.results ?? []).length) nodes.push(results);
    else if (data.query) nodes.push(element("p", "memory-empty", "No encuentro ese equipo en tus ligas."));
    nodes.push(element("p", "memory-note", "Rina te avisa si juegan hoy o mañana, y 30 minutos antes. Si falta más, no dice nada."));
    body.replaceChildren(...nodes);
    if (focused) input.focus();
  }

  // Memoria

  /** Pide los datos de un widget; también tras borrar, porque la respuesta trae la vista ya actualizada. */
  private memoryRequest<T>(view: MemoryView, extra: Record<string, unknown>, show: (data: T) => void, box: HTMLElement): void {
    this.serverRequest({ type: extra.what ? "memory_delete" : "memory", view, ...extra }, show, box, MEMORY_TIMEOUT_MS);
  }

  private serverRequest<T>(message: Record<string, unknown>, show: (data: T) => void, box: HTMLElement, timeoutMs: number): void {
    const seq = ++this.memorySeq;
    const timer = window.setTimeout(() => {
      if (seq === this.memorySeq) box.replaceChildren(element("p", "memory-empty", "No pude consultarlo. Revisa que Rina siga conectada."));
    }, timeoutMs);
    this.running.push(() => clearTimeout(timer));
    this.memoryView = (data) => {
      clearTimeout(timer);
      show(data as T);
    };
    this.api.request({ ...message, seq });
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
    let page = widget.page ?? 1;
    let toTop = false;
    const load = (extra: Record<string, unknown> = {}): void => {
      this.memoryRequest<HistoryData>("history", { day, query: input.value, page, ...extra }, show, list);
    };
    const pager = (data: HistoryData): HTMLElement[] => (data.pages > 1 ? [this.pager(data, (next) => {
      page = next;
      toTop = true;
      load();
    })] : []);
    const show = (data: HistoryData): void => {
      day = data.day;
      page = data.page;
      widget.day = day;
      widget.query = data.query;
      widget.page = page;
      if (toTop) {
        toTop = false;
        root.closest("#board-main")?.scrollTo(0, 0);
      }
      this.renderDayPicker(picker, data, (next) => {
        day = next;
        page = 1;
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
        foot.replaceChildren(...pager(data), element("p", "memory-note", results.length ? `${data.total} ${data.total === 1 ? "mensaje" : "mensajes"}, del más reciente al más antiguo.` : ""));
        return;
      }
      for (const line of data.messages ?? []) rows.append(this.talkRow(line, ""));
      list.replaceChildren((data.messages ?? []).length ? rows : element("p", "memory-empty", "Todavía no hay conversaciones."));
      const nodes: HTMLElement[] = [...pager(data), element("p", "memory-note", `Rina repite cada frase con voz nueva: el audio nunca se guarda. ${BACKUP_NOTE}`)];
      if (day) {
        const target = day;
        const row = element("div", "capture-foot");
        row.append(this.dangerButton("Borrar este día", "¿Conversación, resumen y capturas? Pulsa otra vez", () => {
          page = 1;
          load({ what: "day", target });
        }));
        nodes.push(row);
      }
      foot.replaceChildren(...nodes);
    };
    let typing = 0;
    this.running.push(() => clearTimeout(typing));
    input.addEventListener("input", () => {
      clearTimeout(typing);
      page = 1;
      typing = window.setTimeout(load, SEARCH_DELAY_MS);
    });
    // Aquí Esc limpia la búsqueda; cerrar el tablero queda para el resto de la ventana.
    input.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && input.value) {
        event.stopPropagation();
        input.value = "";
        page = 1;
        load();
      }
    });
    load();
  }

  private pager(data: HistoryData, go: (page: number) => void): HTMLElement {
    const nav = element("nav", "pager");
    nav.setAttribute("aria-label", "Páginas del historial");
    const step = (icon: string, label: string, target: number): HTMLButtonElement => {
      const button = element("button", "icon-button");
      button.type = "button";
      button.setAttribute("aria-label", label);
      button.title = label;
      button.disabled = target < 1 || target > data.pages;
      button.append(dotIcon(icon, 2));
      button.addEventListener("click", () => go(target));
      return button;
    };
    nav.append(step("previous", "Página anterior", data.page - 1));
    for (const number of pageNumbers(data.page, data.pages)) {
      if (number === null) {
        nav.append(element("span", "pager-gap", "…"));
        continue;
      }
      const button = element("button", "pager-number", String(number));
      button.type = "button";
      button.setAttribute("aria-label", `Página ${number}`);
      if (number === data.page) button.setAttribute("aria-current", "page");
      else button.addEventListener("click", () => go(number));
      nav.append(button);
    }
    nav.append(step("next", "Página siguiente", data.page + 1));
    const from = (data.page - 1) * data.pageSize + 1;
    nav.append(element("span", "pager-range", `${from}–${Math.min(from + data.pageSize - 1, data.total)} de ${data.total}`));
    return nav;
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
