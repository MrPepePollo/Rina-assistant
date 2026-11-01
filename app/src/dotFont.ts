// Matriz de puntos del tablero: la tipografía de sus titulares y cifras, dibujada punto a punto.
const GLYPHS: Record<string, string> = {
  A: ".###.|#...#|#...#|#####|#...#|#...#|#...#", B: "####.|#...#|#...#|####.|#...#|#...#|####.", C: ".###.|#...#|#....|#....|#....|#...#|.###.",
  D: "####.|#...#|#...#|#...#|#...#|#...#|####.", E: "#####|#....|#....|####.|#....|#....|#####", F: "#####|#....|#....|####.|#....|#....|#....",
  G: ".###.|#...#|#....|#.###|#...#|#...#|.###.", H: "#...#|#...#|#...#|#####|#...#|#...#|#...#", I: "#####|..#..|..#..|..#..|..#..|..#..|#####",
  J: "..###|...#.|...#.|...#.|...#.|#..#.|.##..", K: "#...#|#..#.|#.#..|##...|#.#..|#..#.|#...#", L: "#....|#....|#....|#....|#....|#....|#####",
  M: "#...#|##.##|#.#.#|#.#.#|#...#|#...#|#...#", N: "#...#|##..#|#.#.#|#..##|#...#|#...#|#...#", O: ".###.|#...#|#...#|#...#|#...#|#...#|.###.",
  P: "####.|#...#|#...#|####.|#....|#....|#....", Q: ".###.|#...#|#...#|#...#|#.#.#|#..#.|.##.#", R: "####.|#...#|#...#|####.|#.#..|#..#.|#...#",
  S: ".####|#....|#....|.###.|....#|....#|####.", T: "#####|..#..|..#..|..#..|..#..|..#..|..#..", U: "#...#|#...#|#...#|#...#|#...#|#...#|.###.",
  V: "#...#|#...#|#...#|#...#|#...#|.#.#.|..#..", W: "#...#|#...#|#...#|#.#.#|#.#.#|##.##|#...#", X: "#...#|#...#|.#.#.|..#..|.#.#.|#...#|#...#",
  Y: "#...#|#...#|.#.#.|..#..|..#..|..#..|..#..", Z: "#####|....#|...#.|..#..|.#...|#....|#####",
  "0": ".###.|#...#|#..##|#.#.#|##..#|#...#|.###.", "1": "..#..|.##..|..#..|..#..|..#..|..#..|.###.", "2": ".###.|#...#|....#|...#.|..#..|.#...|#####",
  "3": "####.|....#|....#|.###.|....#|....#|####.", "4": "...#.|..##.|.#.#.|#..#.|#####|...#.|...#.", "5": "#####|#....|####.|....#|....#|#...#|.###.",
  "6": ".###.|#....|#....|####.|#...#|#...#|.###.", "7": "#####|....#|...#.|..#..|.#...|.#...|.#...", "8": ".###.|#...#|#...#|.###.|#...#|#...#|.###.",
  "9": ".###.|#...#|#...#|.####|....#|....#|.###.",
  "%": "##..#|##..#|...#.|..#..|.#...|#..##|#..##", "-": ".....|.....|.....|#####|.....|.....|.....", ":": ".....|..#..|..#..|.....|..#..|..#..|.....", ".": ".....|.....|.....|.....|.....|.##..|.##..",
  ",": ".....|.....|.....|.....|.##..|..#..|.#...", "/": "....#|....#|...#.|..#..|.#...|#....|#....", "'": "..#..|..#..|.#...|.....|.....|.....|.....",
  "!": "..#..|..#..|..#..|..#..|..#..|.....|..#..", "?": ".###.|#...#|....#|...#.|..#..|.....|..#..", "+": ".....|..#..|..#..|#####|..#..|..#..|.....",
  "&": ".##..|#..#.|#..#.|.##..|#.#.#|#..#.|.##.#", " ": ".....|.....|.....|.....|.....|.....|.....",
};
const CELL_WIDTH = 6;
export const CELL_HEIGHT = 7;

/** Sin acentos y en mayúsculas: lo que el panel sabe escribir. Lo desconocido queda como espacio. */
export function dotPlain(text: string): string {
  return text.normalize("NFKD").replace(/[̀-ͯ]/g, "").toUpperCase().split("").map((c) => (GLYPHS[c] ? c : " ")).join("");
}

export function dotWidth(text: string): number {
  return Math.max(0, dotPlain(text).length * CELL_WIDTH - 1);
}

function textRows(text: string): boolean[][] {
  const rows: boolean[][] = Array.from({ length: CELL_HEIGHT }, () => []);
  for (const char of dotPlain(text)) {
    GLYPHS[char].split("|").forEach((row, y) => {
      for (const cell of row) rows[y].push(cell === "#");
      rows[y].push(false);
    });
  }
  return rows;
}

export interface DotStyle {
  dot: number;
  gap?: number;
  color?: string;
}

/** Pinta una matriz en un lienzo nítido a cualquier escala. `reveal` enciende columnas de izquierda a derecha. */
export function paintDots(canvas: HTMLCanvasElement, rows: boolean[][], style: DotStyle, reveal = 1): void {
  const gap = style.gap ?? Math.max(1, Math.round(style.dot / 3));
  const pitch = style.dot + gap;
  const columns = Math.max(...rows.map((row) => row.length), 1);
  const ratio = window.devicePixelRatio || 1;
  const width = columns * pitch - gap;
  const height = rows.length * pitch - gap;
  canvas.width = Math.round(width * ratio);
  canvas.height = Math.round(height * ratio);
  canvas.style.width = `${width}px`;
  canvas.style.height = `${height}px`;
  const context = canvas.getContext("2d") as CanvasRenderingContext2D;
  context.scale(ratio, ratio);
  context.fillStyle = style.color ?? getComputedStyle(canvas).color;
  const lit = columns * reveal;
  rows.forEach((row, y) => row.forEach((on, x) => {
    if (on && x < lit) context.fillRect(x * pitch, y * pitch, style.dot, style.dot);
  }));
}

/** Texto como imagen accesible: el lector de pantalla recibe el texto original. */
export function dotText(text: string, style: DotStyle): HTMLCanvasElement {
  const canvas = document.createElement("canvas");
  canvas.className = "dots";
  canvas.setAttribute("role", "img");
  canvas.setAttribute("aria-label", text);
  // El color sale del CSS: hay que pintar cuando el lienzo ya está en el documento.
  queueMicrotask(() => paintDots(canvas, textRows(text), style));
  return canvas;
}

export function paintText(canvas: HTMLCanvasElement, text: string, style: DotStyle, reveal = 1): void {
  paintDots(canvas, textRows(text), style, reveal);
}

const EYES: Record<string, string[]> = {
  dot: ["....", ".##.", ".##.", "...."], happy: ["....", ".##.", "#..#", "...."], wide: [".##.", "#..#", "#..#", ".##."], sad: ["#...", ".#..", "..##", "...."],
  angry: ["...#", "..#.", "##..", "...."], shy: ["....", "#.#.", ".#.#", "...."], shock: ["#..#", ".##.", ".##.", "#..#"], line: ["....", "....", "####", "...."],
  star: [".##.", "####", ".##.", "#..#"], sleepy: ["....", "....", "####", ".##."],
};
const MOUTHS: Record<string, string[]> = {
  flat: [".......", ".#####.", ".......", "......."], smile: ["#.....#", ".#...#.", "..###..", "......."], open: ["..###..", ".#...#.", ".#...#.", "..###.."],
  sad: [".......", "..###..", ".#...#.", "#.....#"], grit: [".#####.", "#.#.#.#", ".#####.", "......."], wave: [".......", ".#.#.#.", "#.#.#..", "......."],
};
const FACE_PARTS: Record<string, [string, string, string?]> = {
  wink: ["dot", "smile", "line"], curious: ["star", "wave"], sleepy: ["sleepy", "flat"],
  neutral: ["dot", "flat"], nikkorin: ["happy", "smile"], teretere: ["shy", "wave"], mun: ["angry", "grit"], shun: ["sad", "sad"],
  wakuwaku: ["wide", "smile"], bikkuri: ["wide", "open"], gaan: ["shock", "open"], thinking: ["dot", "wave"], blink: ["line", "flat"],
};

/** La cara de Rina en el tablero: mientras el modelo está oculto, sigue presente aquí. */
export function faceRows(expression: string, talking: boolean): boolean[][] {
  const [eye, mouth, rightEye] = FACE_PARTS[expression] ?? FACE_PARTS.neutral;
  const left = EYES[eye];
  const right = (rightEye ? EYES[rightEye] : left).map((row) => row.split("").reverse().join(""));
  const shape = talking ? MOUTHS.open : MOUTHS[mouth];
  const rows: string[] = [];
  left.forEach((row, y) => rows.push(`..${row}.......${right[y]}..`));
  rows.push("." .repeat(19));
  shape.forEach((row) => rows.push(`......${row}......`));
  return rows.map((row) => row.split("").map((cell) => cell === "#"));
}

const ICONS: Record<string, string> = {
  previous: "#.....#|#...###|#.#####|#######|#.#####|#...###|#.....#",
  play: "#......|###....|#####..|#######|#####..|###....|#......",
  pause: "##...##|##...##|##...##|##...##|##...##|##...##|##...##",
  next: "#.....#|###...#|#####.#|#######|#####.#|###...#|#.....#",
  matches: "..###..|.#.#.#.|#..#..#|#######|#..#..#|.#.#.#.|..###..",
  release: "#.#.#.#|#######|#.....#|#.##..#|#.....#|#..##.#|#######",
  news: "#######|#.....#|#.###.#|#.....#|#.###.#|#.....#|#######",
  answer: ".#####.|#.....#|....##.|...#...|...#...|.......|...#...",
  song: "..####.|..#..#.|..#..#.|..#..#.|###.###|###.###|.......",
  session: ".......|.#####.|#.#.#.#|#######|#.#.#.#|##...##|.......",
  command: "#######|#.....#|#.#...#|#..#..#|#.#.###|#.....#|#######",
  quiet: "#..#...|.#.##..|..#.#..|##.#.#.|####.#.|...##.#|....#..",
  outfit: ".##.##.|#######|#.###.#|..###..|..###..|..###..|.......",
  board: "#######|#.....#|#.#.#.#|#.....#|#.#.#.#|#..#..#|#######",
  bust: "..###..|..###..|..###..|...#...|.#####.|#######|#######",
  body: "...#...|..###..|.#.#.#.|...#...|...#...|..#.#..|.#...#.",
  plus: ".......|...#...|...#...|.#####.|...#...|...#...|.......",
  minus: ".......|.......|.......|.#####.|.......|.......|.......",
  pin: "..###..|..###..|..###..|.#####.|...#...|...#...|...#...",
  close: ".......|.#...#.|..#.#..|...#...|..#.#..|.#...#.|.......",
  practice: "#######|#.....#|#..#..#|#.###.#|#..#..#|#.#.#.#|#######",
  mic: "..###..|..###..|..###..|#.###.#|#..#..#|.#####.|...#...",
  today: "#.#.#.#|#######|#.....#|#.#.#.#|#.....#|#.#.#.#|#######",
  games: ".......|.#####.|#.#.#.#|#######|#.#.#.#|##...##|.......",
  anime: "..#.#..|...#...|#######|#.....#|#.#.#.#|#.....#|#######",
  star: "...#...|...#...|#######|.#####.|..###..|.##.##.|.#...#.",
  starOff: "...#...|..#.#..|##...##|#.....#|.#...#.|.#.#.#.|.##.##.",
  chevron: ".......|.......|#.....#|.#...#.|..#.#..|...#...|.......",
  restart: "#.###..|##...#.|###...#|......#|#.....#|.#...#.|..###..",
  aoe2: "#######|#..#..#|#..#..#|#######|.#.#.#.|..#.#..|...#...",
  sports: "..###..|.#.#.#.|#..#..#|#######|#..#..#|.#.#.#.|..###..",
  history: ".#####.|#.....#|#.#.#.#|#.....#|.####.#|.....##|.......",
  captures: ".......|.##....|#######|#..#..#|#.###.#|#..#..#|#######",
  memory: "..###..|.#...#.|#.#.#.#|#..#..#|.#.#.#.|..###..|...#...",
  trash: "..###..|#######|.#.#.#.|.#.#.#.|.#.#.#.|.#.#.#.|.#####.",
  ok: ".......|......#|.....#.|#...#..|.#.#...|..#....|.......",
  bad: ".......|#.....#|.#...#.|..#.#..|...#...|..#.#..|.#...#.",
};

export function iconRows(name: string): boolean[][] {
  return (ICONS[name] ?? ICONS.answer).split("|").map((row) => row.split("").map((cell) => cell === "#"));
}

export function dotIcon(name: string, dot = 2): HTMLCanvasElement {
  const canvas = document.createElement("canvas");
  canvas.className = "dots";
  canvas.setAttribute("aria-hidden", "true");
  queueMicrotask(() => paintDots(canvas, iconRows(name), { dot, gap: dot > 2 ? 1 : 0 }));
  return canvas;
}

interface DotPixels {
  columns: number;
  rows: number;
  pixels: Uint8ClampedArray;
}

const imageCache = new Map<string, Promise<DotPixels>>();

function loadPixels(url: string, columns: number, rows: number, cover: boolean): Promise<DotPixels> {
  const key = `${url}|${columns}|${rows}|${cover}`;
  const cached = imageCache.get(key);
  if (cached) return cached;
  const job = new Promise<DotPixels>((resolve, reject) => {
    const image = new Image();
    image.crossOrigin = "anonymous";
    image.onload = () => {
      const canvas = document.createElement("canvas");
      canvas.width = columns;
      canvas.height = rows;
      const context = canvas.getContext("2d", { willReadFrequently: true }) as CanvasRenderingContext2D;
      context.imageSmoothingQuality = "high";
      const scale = (cover ? Math.max : Math.min)(columns / image.naturalWidth, rows / image.naturalHeight);
      const width = image.naturalWidth * scale;
      const height = image.naturalHeight * scale;
      context.drawImage(image, (columns - width) / 2, (rows - height) / 2, width, height);
      resolve({ columns, rows, pixels: context.getImageData(0, 0, columns, rows).data });
    };
    image.onerror = () => reject(new Error("Imagen no disponible"));
    image.src = url;
  });
  imageCache.set(key, job);
  job.catch(() => imageCache.delete(key));
  return job;
}

/** Una captura borrada no debe seguir en memoria, ni siquiera reducida. */
export function forgetImage(url: string): void {
  for (const key of imageCache.keys()) {
    if (key.startsWith(`${url}|`)) imageCache.delete(key);
  }
}

/** Una imagen real convertida en LED: cada punto toma el color de su zona y se enciende al azar, una sola vez. */
export function dotImage(url: string, options: { columns: number; rows: number; dot: number; gap: number; cover?: boolean; fallback?: () => HTMLElement; label?: string }): HTMLCanvasElement {
  const { columns, rows, dot, gap } = options;
  const pitch = dot + gap;
  const canvas = document.createElement("canvas");
  canvas.className = "dots";
  const ratio = window.devicePixelRatio || 1;
  canvas.width = Math.round((columns * pitch - gap) * ratio);
  canvas.height = Math.round((rows * pitch - gap) * ratio);
  canvas.style.width = `${columns * pitch - gap}px`;
  canvas.style.height = `${rows * pitch - gap}px`;
  if (options.label) {
    canvas.setAttribute("role", "img");
    canvas.setAttribute("aria-label", options.label);
  } else {
    canvas.setAttribute("aria-hidden", "true");
  }
  void loadPixels(url, columns, rows, options.cover ?? false).then(({ pixels }) => {
    const context = canvas.getContext("2d") as CanvasRenderingContext2D;
    context.scale(ratio, ratio);
    const lit: [number, number, string][] = [];
    for (let y = 0; y < rows; y++) {
      for (let x = 0; x < columns; x++) {
        const at = (y * columns + x) * 4;
        if (pixels[at + 3] < 90) continue;
        const [r, g, b] = [pixels[at], pixels[at + 1], pixels[at + 2]];
        // El blanco del logo se perdería sobre el tablero: pasa a un gris de punto apagado.
        const near = r > 232 && g > 232 && b > 232;
        lit.push([x, y, near ? "#d5dbe8" : `rgb(${r} ${g} ${b})`]);
      }
    }
    const draw = (from: number, to: number): void => {
      for (let i = from; i < to; i++) {
        context.fillStyle = lit[i][2];
        context.fillRect(lit[i][0] * pitch, lit[i][1] * pitch, dot, dot);
      }
    };
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) {
      draw(0, lit.length);
      return;
    }
    for (let i = lit.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1));
      [lit[i], lit[j]] = [lit[j], lit[i]];
    }
    const started = performance.now();
    let done = 0;
    const frame = (now: number): void => {
      // El tiempo del fotograma puede ser anterior a `started`.
      const target = Math.max(done, Math.min(lit.length, Math.ceil((lit.length * (now - started)) / 420)));
      draw(done, target);
      done = target;
      if (done < lit.length) requestAnimationFrame(frame);
    };
    requestAnimationFrame(frame);
  }).catch(() => {
    const fallback = options.fallback?.();
    if (fallback) canvas.replaceWith(fallback);
  });
  return canvas;
}

const STARS: Record<string, string[]> = {
  big: ["...#...", "...#...", "#######", ".#####.", "..###..", ".##.##.", ".#...#."],
  small: [".......", ".......", "...#...", "..###..", ".#####.", "..#.#..", "......."],
};

/** Las estrellas del tablero, con la misma retícula que el título. */
export function paintStar(canvas: HTMLCanvasElement, size: "big" | "small"): void {
  paintDots(canvas, STARS[size].map((row) => row.split("").map((cell) => cell === "#")), { dot: 2, gap: 1, color: "#1d8fe0" });
}
