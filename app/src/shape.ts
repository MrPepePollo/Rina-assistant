// Silueta de la ventana: fuera de ella, los clics llegan a lo que haya detrás.
// Se calcula leyendo el alfa de lo dibujado. Leer la GPU es caro, así que solo se hace unas pocas veces por segundo.
const UPDATE_MS = 300;
const STEP_CSS = 6;
// Debe cubrir lo que se mueve entre dos lecturas: con menos, la mirada al saltar cortaba la cabeza en escalones.
const MARGIN_CSS = 32;

export interface ShapeRect {
  x: number;
  y: number;
  width: number;
  height: number;
}

/** Filas de píxeles opacos, unidas en rectángulos con un margen para que el pelo no se recorte al moverse. */
export function silhouette(alpha: Uint8Array, width: number, height: number, ratio: number, viewWidth: number, viewHeight: number): ShapeRect[] {
  const stride = Math.max(1, Math.round(STEP_CSS * ratio));
  const rects: ShapeRect[] = [];
  let open: ShapeRect[] = [];
  for (let row = 0; row < height; row += stride) {
    const spans: [number, number][] = [];
    // readPixels entrega las filas de abajo arriba.
    const source = height - 1 - row;
    let start = -1;
    for (let column = 0; column < width; column += stride) {
      const solid = alpha[(source * width + column) * 4 + 3] > 8;
      if (solid && start < 0) start = column;
      if (!solid && start >= 0) {
        spans.push([start, column]);
        start = -1;
      }
    }
    if (start >= 0) spans.push([start, width]);
    const merged: [number, number][] = [];
    for (const [from, to] of spans) {
      const x = Math.max(0, Math.floor(from / ratio) - MARGIN_CSS);
      const end = Math.min(viewWidth, Math.ceil(to / ratio) + MARGIN_CSS);
      const last = merged[merged.length - 1];
      if (last && x <= last[1]) last[1] = end;
      else merged.push([x, end]);
    }
    const y = Math.floor(row / ratio);
    const next: ShapeRect[] = [];
    for (const [x, end] of merged) {
      const match = open.find((rect) => rect.x === x && rect.width === end - x);
      if (match) {
        match.height = y + STEP_CSS - match.y;
        next.push(match);
      } else {
        const rect = { x, y, width: end - x, height: STEP_CSS };
        rects.push(rect);
        next.push(rect);
      }
    }
    open = next;
  }
  // El margen también va hacia arriba y abajo.
  return rects.map((rect) => {
    const y = Math.max(0, rect.y - MARGIN_CSS);
    return { x: rect.x, y, width: rect.width, height: Math.min(viewHeight - y, rect.height + rect.y - y + MARGIN_CSS) };
  });
}

function visibleRect(element: HTMLElement | null): ShapeRect | null {
  if (!element || element.hidden) return null;
  const style = getComputedStyle(element);
  if (style.visibility === "hidden" || style.display === "none" || style.opacity === "0") return null;
  const box = element.getBoundingClientRect();
  return { x: box.x, y: box.y, width: box.width, height: box.height };
}

export class WindowShape {
  private hovered = false;
  private lastSent = "";
  private lastUpdate = 0;
  private leaveTimer = 0;
  private buffer: Uint8Array | null = null;

  constructor(
    private readonly gl: WebGL2RenderingContext,
    private readonly apply: (rects: ShapeRect[]) => void,
    /** Con el tablero abierto, en partida o con el cuerpo en pleno gesto, la ventana entera vale. */
    private readonly active: () => boolean,
  ) {
    // Al entrar en la silueta se abre toda la ventana para poder llegar a los botones.
    document.documentElement.addEventListener("mouseenter", () => {
      clearTimeout(this.leaveTimer);
      this.hovered = true;
      this.sendWhole();
    });
    document.documentElement.addEventListener("mouseleave", () => {
      clearTimeout(this.leaveTimer);
      this.leaveTimer = window.setTimeout(() => (this.hovered = false), 250);
    });
  }

  /** En X11 una lista vacía deja la ventana sin forma, es decir, invisible: el rectángulo completo debe ser explícito. */
  private sendWhole(): void {
    this.send([{ x: 0, y: 0, width: window.innerWidth, height: window.innerHeight }]);
  }

  private send(rects: ShapeRect[]): void {
    const key = JSON.stringify(rects);
    if (key !== this.lastSent) {
      this.lastSent = key;
      this.apply(rects);
    }
  }

  /** Se llama justo después de dibujar, mientras el lienzo conserva la imagen. */
  afterRender(now: number): void {
    // Sin esperar: un gesto no puede empezar con la silueta vieja, porque la máscara lo cortaría.
    // `:hover` cubre el cursor que ya estaba encima al recargar: ahí nunca llega `mouseenter` y la máscara cortaría la barra.
    if (!this.active() || this.hovered || document.documentElement.matches(":hover")) {
      this.sendWhole();
      return;
    }
    if (now - this.lastUpdate < UPDATE_MS) return;
    this.lastUpdate = now;
    const { drawingBufferWidth: width, drawingBufferHeight: height } = this.gl;
    if (this.buffer?.length !== width * height * 4) this.buffer = new Uint8Array(width * height * 4);
    this.gl.readPixels(0, 0, width, height, this.gl.RGBA, this.gl.UNSIGNED_BYTE, this.buffer);
    const rects = silhouette(this.buffer, width, height, width / window.innerWidth, window.innerWidth, window.innerHeight);
    for (const id of ["subtitle", "composer", "toolbar"]) {
      const rect = visibleRect(document.getElementById(id));
      if (rect) rects.push(rect);
    }
    if (rects.length) this.send(rects);
  }
}
