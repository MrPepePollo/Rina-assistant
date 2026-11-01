// Proceso principal: ventana transparente y protocolo rina:// para la app y el modelo.
const { app, BrowserWindow, ipcMain, nativeImage, net, protocol, screen, session, shell } = require("electron");
const { execFileSync, spawn } = require("node:child_process");
const fs = require("node:fs");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { watchFullscreen } = require("./fullscreen.cjs");
const { setupLogging } = require("./logs.cjs");

const ROOT = path.resolve(__dirname, "..");
const log = setupLogging(process.env.RINA_LOGS || path.join(ROOT, "..", "data", "logs"), app);
const DIST = path.join(ROOT, "dist");
const MODEL_ROOT = path.resolve(
  process.env.RINA_MODEL_ROOT ||
    path.join(ROOT, "..", "_mmd_rina_tennoji_tokimeki_runners_uniform_dl_by_schavel_ddi31vl"),
);
const VRAM_SYSFS = "/sys/class/drm/card1/device/mem_info_vram_used";
const GPU_BUSY_SYSFS = "/sys/class/drm/card1/device/gpu_busy_percent";
const MOTIONS = path.join(ROOT, "..", "assets", "motions");
const SMOKE = process.argv.includes("--smoke");
const E2E = process.argv.includes("--e2e");
const MOTION_SMOKE = process.argv.includes("--motion");
// Rectángulos de la última silueta: 1 es la ventana entera. La prueba de movimiento comprueba que se abre al gesticular.
let shapeRects = 0;
const SMOKE_DIR = process.env.RINA_SMOKE_DIR || path.join(ROOT, "smoke");
// Las pruebas usan su propio archivo para no cambiarle a Sebas la vista ni el traje.
const WINDOW_STATE = process.env.RINA_WINDOW_STATE || path.join(ROOT, "..", "data", "window.json");
// Tamaño lógico por vista, antes de aplicar la escala que elija Sebas.
const VIEW_SIZES = { busto: { width: 300, height: 400 }, cuerpo: { width: 320, height: 640 } };
const SCALE_LIMITS = [0.6, 1.8];
const SCREEN_MARGIN = 20;
const OUTFITS = new Set(["tokimeki", "uniforme"]);
const MAX_SHAPE_RECTS = 400;
// Tamaño lógico del Rina-chan Board. Se reduce si la pantalla no da para más.
const BOARD_SIZE = { width: 860, height: 580 };

protocol.registerSchemesAsPrivileged([
  { scheme: "rina", privileges: { standard: true, secure: true, supportFetchAPI: true, stream: true } },
]);

function resolveAsset(url) {
  const { hostname, pathname } = new URL(url);
  if (hostname !== "app") return null;
  const decoded = decodeURIComponent(pathname).replace(/^\/+/, "") || "index.html";
  const [base, relative] = decoded.startsWith("model/")
    ? [MODEL_ROOT, decoded.slice("model/".length)]
    : decoded.startsWith("motions/")
      ? [MOTIONS, decoded.slice("motions/".length)]
      : [DIST, decoded];
  const file = path.resolve(base, relative);
  return file === base || file.startsWith(base + path.sep) ? file : null;
}

function vramMib() {
  try {
    return Math.round(Number(fs.readFileSync(VRAM_SYSFS, "utf8")) / 1048576);
  } catch {
    return null;
  }
}

function loadWindowState() {
  const defaults = { view: "busto", scale: 1, pinned: true, outfit: "tokimeki" };
  try {
    return { ...defaults, ...JSON.parse(fs.readFileSync(WINDOW_STATE, "utf8")) };
  } catch {
    return defaults;
  }
}

function saveWindowState(state) {
  fs.mkdirSync(path.dirname(WINDOW_STATE), { recursive: true });
  fs.writeFileSync(WINDOW_STATE, JSON.stringify(state, null, 2));
}

function sizeFor(state) {
  const size = VIEW_SIZES[state.view] ?? VIEW_SIZES.busto;
  return { width: Math.round(size.width * state.scale), height: Math.round(size.height * state.scale) };
}

/** Esquina inferior derecha, o la posición guardada si sigue dentro de una pantalla. */
function initialBounds(state) {
  const size = sizeFor(state);
  if (Number.isFinite(state.x) && Number.isFinite(state.y)) {
    const area = screen.getDisplayNearestPoint({ x: state.x, y: state.y }).workArea;
    const inside = state.x >= area.x && state.y >= area.y && state.x + 40 < area.x + area.width && state.y + 40 < area.y + area.height;
    if (inside) return { x: state.x, y: state.y, ...size };
  }
  const area = screen.getPrimaryDisplay().workArea;
  return { x: area.x + area.width - size.width - SCREEN_MARGIN, y: area.y + area.height - size.height - SCREEN_MARGIN, ...size };
}

function createWindow() {
  const state = loadWindowState();
  const win = new BrowserWindow({
    ...initialBounds(state),
    transparent: true,
    frame: false,
    hasShadow: false,
    backgroundColor: "#00000000",
    resizable: false,
    alwaysOnTop: state.pinned,
    skipTaskbar: false,
    title: "Rina",
    icon: path.join(ROOT, "icons", "rina.png"),
    webPreferences: {
      preload: path.join(__dirname, "preload.cjs"),
      backgroundThrottling: false,
      contextIsolation: true,
      autoplayPolicy: "no-user-gesture-required",
    },
  });
  log.watch(win.webContents);
  win.loadURL("rina://app/index.html");
  win.webContents.on("console-message", (details) => {
    if ((SMOKE || E2E) && details.level !== "debug") console.log(`[render:${details.level}] ${details.message}`);
  });

  // Cambia de tamaño conservando la esquina inferior derecha, la más cercana al borde.
  const applySize = () => {
    const previous = win.getBounds();
    const size = sizeFor(state);
    win.setResizable(true);
    win.setBounds({
      x: previous.x + previous.width - size.width,
      y: previous.y + previous.height - size.height,
      ...size,
    });
    win.setResizable(false);
    saveWindowState(state);
  };
  const publicState = () => ({ debugKeys: Boolean(process.env.RINA_DEBUG_KEYS), view: state.view, scale: state.scale, pinned: state.pinned, outfit: state.outfit, bounds: win.getBounds() });
  ipcMain.handle("window:state", publicState);
  ipcMain.handle("window:view", (_, view) => {
    if (VIEW_SIZES[view]) {
      state.view = view;
      applySize();
    }
    return publicState();
  });
  ipcMain.handle("window:scale", (_, factor) => {
    state.scale = Math.min(SCALE_LIMITS[1], Math.max(SCALE_LIMITS[0], Number((state.scale * factor).toFixed(2))));
    applySize();
    return publicState();
  });
  ipcMain.handle("window:pin", () => {
    state.pinned = !state.pinned;
    win.setAlwaysOnTop(state.pinned);
    saveWindowState(state);
    applyPresence();
    return publicState();
  });
  ipcMain.on("window:move", (_, dx, dy) => {
    const { x, y, width, height } = win.getBounds();
    win.setBounds({ x: x + Math.round(dx), y: y + Math.round(dy), width, height });
    if (avatarBounds) return; // Mover el tablero no cambia dónde vive Rina.
    const moved = win.getBounds();
    state.x = moved.x;
    state.y = moved.y;
  });
  // El tablero crece desde la esquina de Rina y, al cerrarse, ella vuelve exactamente donde estaba.
  let avatarBounds = null;
  // Es un espacio de trabajo: al pasar a otra ventana, esa puede ponerse encima.
  win.on("blur", () => {
    if (avatarBounds) win.setAlwaysOnTop(false);
  });
  ipcMain.handle("window:board", (_, open) => {
    win.setResizable(true);
    if (open && !avatarBounds) {
      avatarBounds = win.getBounds();
      const area = screen.getDisplayNearestPoint({ x: avatarBounds.x, y: avatarBounds.y }).workArea;
      const width = Math.min(BOARD_SIZE.width, area.width - SCREEN_MARGIN);
      const height = Math.min(BOARD_SIZE.height, area.height - SCREEN_MARGIN);
      const right = Math.min(avatarBounds.x + avatarBounds.width, area.x + area.width);
      const bottom = Math.min(avatarBounds.y + avatarBounds.height, area.y + area.height);
      win.setBounds({ x: Math.max(area.x, right - width), y: Math.max(area.y, bottom - height), width, height });
      if (!process.env.RINA_NO_SHAPE) win.setShape([{ x: 0, y: 0, width, height }]);
    }
    if (open) {
      applyPresence();
      // Lo que se pide debe verse, aunque otra ventana tenga el foco. Al dejarlo, deja de estar encima.
      win.setAlwaysOnTop(true);
      win.moveTop();
      win.focus();
    } else if (avatarBounds) {
      win.setBounds(avatarBounds);
      if (!process.env.RINA_NO_SHAPE) win.setShape([{ x: 0, y: 0, width: avatarBounds.width, height: avatarBounds.height }]);
      avatarBounds = null;
      win.setAlwaysOnTop(state.pinned);
      applyPresence();
    }
    win.setResizable(false);
    return win.getBounds();
  });
  // Modo juego y pantalla completa ajena. Al volver no toma el foco y recupera su lugar, que el gestor de ventanas puede olvidar.
  let presentWanted = true;
  let otherFullscreen = false;
  // Pedirla a mano la muestra aunque haya un video; vale hasta que este deje la pantalla completa.
  let shownOverFullscreen = false;
  function applyPresence(focus) {
    const covered = otherFullscreen && state.pinned && !avatarBounds && !shownOverFullscreen;
    if (presentWanted && !covered && !win.isVisible()) {
      const bounds = win.getBounds();
      if (focus) win.show();
      else win.showInactive();
      win.setBounds(bounds);
      win.setAlwaysOnTop(state.pinned);
    } else if (!presentWanted || covered) {
      win.hide();
    }
  }
  ipcMain.on("window:present", (_, present, focus) => {
    presentWanted = present;
    if (present && focus) shownOverFullscreen = otherFullscreen;
    applyPresence(focus);
  });
  if (!SMOKE && !E2E) {
    const stopWatching = watchFullscreen((active) => {
      otherFullscreen = active;
      shownOverFullscreen = false;
      applyPresence();
    });
    app.on("will-quit", stopWatching);
  }
  // Cambiar de ropa recarga la página: cada traje es un modelo PMX distinto.
  ipcMain.on("window:outfit", (_, requested) => {
    const outfit = requested === "toggle" ? (state.outfit === "uniforme" ? "tokimeki" : "uniforme") : requested;
    if (OUTFITS.has(outfit) && outfit !== state.outfit) {
      state.outfit = outfit;
      saveWindowState(state);
      win.webContents.reload();
    }
  });
  // Lo transparente deja pasar los clics a lo que haya detrás. Nunca se envía una lista vacía: en X11 ocultaría la ventana.
  ipcMain.on("window:shape", (_, rects) => {
    if (process.env.RINA_NO_SHAPE || !Array.isArray(rects) || !rects.length || rects.length > MAX_SHAPE_RECTS) return;
    const clean = rects.map(({ x, y, width, height }) => ({ x: Math.round(x), y: Math.round(y), width: Math.round(width), height: Math.round(height) }))
      .filter((rect) => rect.width > 0 && rect.height > 0 && Number.isFinite(rect.x + rect.y));
    shapeRects = clean.length;
    win.setShape(clean);
  });
  // Las fuentes vienen de la web: solo se abren enlaces https y siempre en el navegador, nunca dentro de la app.
  ipcMain.on("window:open-link", (_, url) => {
    try {
      if (new URL(url).protocol === "https:") void shell.openExternal(url);
    } catch {
      // Enlace inválido: no se abre.
    }
  });
  win.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
  win.webContents.on("will-navigate", (event) => event.preventDefault());
  ipcMain.on("window:close", () => win.close());
  win.on("close", () => saveWindowState(state));
  return win;
}

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

// Recorre las expresiones, mide y guarda capturas sin intervención.
async function runSmoke(win, vramBefore) {
  fs.mkdirSync(SMOKE_DIR, { recursive: true });
  const ask = (code) => win.webContents.executeJavaScript(code);
  const capture = async (name) => {
    const image = await win.webContents.capturePage();
    fs.writeFileSync(path.join(SMOKE_DIR, `${name}.png`), image.toPNG());
    return image;
  };
  for (let i = 0; i < 300; i++) {
    if (await ask("window.__rina?.ready === true || window.__rina?.error || false")) break;
    await sleep(200);
  }
  const error = await ask("window.__rina?.error || null");
  if (error) throw new Error(error);

  await sleep(2500);
  const full = await capture("cuerpo");
  const size = full.getSize();
  const bitmap = full.toBitmap();
  const alpha = (x, y) => bitmap[(Math.round(y * size.height) * size.width + Math.round(x * size.width)) * 4 + 3];
  const pixels = { esquina: alpha(0.02, 0.02), torso: alpha(0.5, 0.36), size };

  // Hoja de caras: primer plano de la cabeza, recortado y pegado en una cuadrícula.
  await ask("window.__rina.focusHead(true)");
  await sleep(400);
  const faces = await ask("window.__rina.faces()");
  const CELL = 260;
  const COLUMNS = 5;
  const rows = Math.ceil(faces.length / COLUMNS);
  const sheet = Buffer.alloc(CELL * COLUMNS * CELL * rows * 4, 255);
  for (const [index, face] of faces.entries()) {
    await ask(`window.__rina.setFace(${JSON.stringify(face)})`);
    await sleep(300);
    const shot = await win.webContents.capturePage();
    const shotSize = shot.getSize();
    const side = Math.min(shotSize.width, shotSize.height);
    const crop = shot
      .crop({ x: (shotSize.width - side) >> 1, y: (shotSize.height - side) >> 1, width: side, height: side })
      .resize({ width: CELL, height: CELL })
      .toBitmap();
    const originX = (index % COLUMNS) * CELL;
    const originY = Math.floor(index / COLUMNS) * CELL;
    for (let y = 0; y < CELL; y++) {
      for (let x = 0; x < CELL; x++) {
        const from = (y * CELL + x) * 4;
        const to = ((originY + y) * CELL * COLUMNS + originX + x) * 4;
        const a = crop[from + 3] / 255;
        for (let c = 0; c < 3; c++) sheet[to + c] = Math.round(crop[from + c] + 245 * (1 - a));
      }
    }
  }
  fs.writeFileSync(
    path.join(SMOKE_DIR, "caras.png"),
    nativeImage.createFromBitmap(sheet, { width: CELL * COLUMNS, height: CELL * rows }).toPNG(),
  );
  await ask("window.__rina.focusHead(false)");
  await ask("window.__rina.setFace('neutral')");

  app.getAppMetrics();
  const busy = [];
  for (let i = 0; i < 10; i++) {
    await sleep(300);
    busy.push(Number(fs.readFileSync(GPU_BUSY_SYSFS, "utf8")));
  }
  const cpuReposo = app.getAppMetrics().reduce((sum, m) => sum + m.cpu.percentCPUUsage, 0);
  await ask("window.__rina.startPhysicsProbe(false)");
  await sleep(4000);
  const probeReposo = await ask("window.__rina.stopPhysicsProbe()");
  await ask("window.__rina.startPhysicsProbe(true)");
  await sleep(2000);
  await capture("fisica");
  await sleep(2000);
  const probe = await ask("window.__rina.stopPhysicsProbe()");
  await sleep(1500);
  for (const pose of await ask("window.__rina.poses()")) {
    await ask(`window.__rina.setPose(${JSON.stringify(pose)})`);
    await sleep(2500);
    await capture(`pose-${pose}`);
  }
  const stats = await ask("window.__rina.stats()");
  const metrics = app.getAppMetrics().map((m) => ({ type: m.type, mib: Math.round(m.memory.workingSetSize / 1024) }));
  const report = {
    platform: app.commandLine.getSwitchValue("ozone-platform") || "auto",
    siempreVisible: win.isAlwaysOnTop(),
    fpsPrueba: Math.round(probe.muestras / 4),
    session: process.env.XDG_SESSION_TYPE,
    electron: process.versions.electron,
    alpha: pixels,
    stats,
    probeReposo,
    probe,
    vramMibAntes: vramBefore,
    vramMibDespues: vramMib(),
    gpuOcupadaPct: Math.round(busy.reduce((a, b) => a + b, 0) / busy.length),
    cpuReposoPct: Math.round(cpuReposo),
    memoria: metrics,
    memoriaTotalMib: metrics.reduce((sum, m) => sum + m.mib, 0),
  };
  fs.writeFileSync(path.join(SMOKE_DIR, "report.json"), JSON.stringify(report, null, 2));
  console.log(JSON.stringify(report, null, 2));
}

// Prueba de punta a punta contra el backend, Gemma y VOICEVOX reales.
async function runE2e(win) {
  fs.mkdirSync(SMOKE_DIR, { recursive: true });
  const ask = (code) => win.webContents.executeJavaScript(code);
  for (let i = 0; i < 150; i++) {
    if (await ask("window.__rina?.ready === true && window.__rina.chat.connected")) break;
    await sleep(200);
  }
  if (!(await ask("window.__rina.chat.connected"))) throw new Error("El backend no conectó");
  const turns = [];
  const texts = JSON.parse(process.env.RINA_E2E_TEXTS);
  for (const [index, text] of texts.entries()) {
    await ask(`window.__rina.chat.send(${JSON.stringify(text)})`);
    await sleep(350);
    await capture(win, `e2e-${index}-pensando`);
    for (let i = 0; i < 300; i++) {
      const turn = await ask("window.__rina.chat.lastTurn");
      if (turn && turn.firstAudioMs !== null) break;
      if (turn && turn.error) break;
      await sleep(50);
    }
    await sleep(500);
    await capture(win, `e2e-${index}-hablando`);
    for (let i = 0; i < 300; i++) {
      const turn = await ask("window.__rina.chat.lastTurn");
      if (turn && turn.ended) break;
      await sleep(100);
    }
    turns.push({ text, ...(await ask("window.__rina.chat.lastTurn")) });
    await sleep(800);
  }
  const motion = ask("window.__rina.playMotion('prueba_saludo')");
  await sleep(1500);
  await capture(win, "vmd-saludo");
  const motionReport = await motion;
  await sleep(1200);
  await capture(win, "vmd-despues");
  await ask("window.__rina.chat.send('¿Qué tal?')");
  for (let i = 0; i < 200; i++) {
    const turn = await ask("window.__rina.chat.lastTurn");
    if (turn && turn.firstAudioMs !== null) break;
    await sleep(50);
  }
  await sleep(300);
  const bustBounds = win.getBounds();
  await capture(win, "vista-busto");
  await ask("window.__rina.selectView('cuerpo')");
  await sleep(700);
  const fullBounds = win.getBounds();
  await capture(win, "vista-cuerpo");
  await ask("window.__rina.selectView('busto')");
  await sleep(400);
  const report = {
    turns,
    motion: motionReport,
    fps: await ask("window.__rina.stats().fps"),
    bustBounds,
    fullBounds,
    workArea: screen.getPrimaryDisplay().workArea,
    scaleFactor: screen.getPrimaryDisplay().scaleFactor,
    pinned: win.isAlwaysOnTop(),
  };
  fs.writeFileSync(path.join(SMOKE_DIR, "e2e.json"), JSON.stringify(report, null, 2));
  console.log(JSON.stringify(report));
}

// Prueba de avisos sin tocar la ventana: orden, audio y conversación sobre el comando.
async function runNoticesE2e(win) {
  fs.mkdirSync(SMOKE_DIR, { recursive: true });
  const ask = (code) => win.webContents.executeJavaScript(code);
  const cli = path.join(ROOT, "..", "scripts", "rina_cli.py");
  const rinaRun = (...args) => execFileSync(cli, ["run", "--", ...args], { stdio: ["ignore", "ignore", "ignore"] , env: process.env });
  const rinaRunFail = (code) => {
    try {
      rinaRun("sh", "-c", `echo 'error: falta libfoo'; exit ${code}`);
    } catch {
      // Se espera un código distinto de cero.
    }
  };
  for (let i = 0; i < 150; i++) {
    if (await ask("window.__rina?.ready === true && window.__rina.chat.connected")) break;
    await sleep(200);
  }
  if (!(await ask("window.__rina.chat.connected"))) throw new Error("El backend no conectó");

  // Registra cada turno distinto con el momento en que empezó a sonar.
  const seen = [];
  const watch = async (untilCount, timeoutMs) => {
    const end = Date.now() + timeoutMs;
    while (Date.now() < end) {
      const turn = await ask("window.__rina.chat.lastTurn");
      if (turn && turn.firstAudioMs !== null && seen.at(-1)?.es !== turn.es) {
        seen.push({ es: turn.es, ja: turn.ja, expression: turn.expression, duration: turn.duration, audioState: await ask("window.__rina.chat.audioState"), t: Date.now() });
        if (seen.length === 1) await capture(win, "aviso-hablando");
      }
      if (seen.length >= untilCount && turn?.ended) return;
      await sleep(40);
    }
  };

  // 1. Primer aviso, sin ningún gesto previo en la ventana.
  rinaRunFail(2);
  await watch(1, 15000);
  // 2. Dos avisos seguidos: el segundo no debe cortar al primero.
  rinaRun("true");
  rinaRun("sh", "-c", "exit 0");
  await watch(3, 20000);
  // 3. Aviso enviado mientras Rina piensa una respuesta: suena después.
  await ask("window.__rina.chat.send('Hola, ¿qué tal?')");
  await sleep(100);
  rinaRun("echo", "durante");
  await watch(5, 60000);
  // 4. Preguntas al modelo sobre lo ocurrido, con la nota de comandos.
  rinaRunFail(2);
  await watch(6, 15000);
  const questions = JSON.parse(process.env.RINA_E2E_NOTICES);
  for (const text of questions) {
    await ask(`window.__rina.chat.send(${JSON.stringify(text)})`);
    await watch(seen.length + 1, 60000);
  }
  const report = seen.map((item, index) => ({
    ...item,
    separacionS: index ? (item.t - seen[index - 1].t) / 1000 : null,
    t: undefined,
  }));
  fs.writeFileSync(path.join(SMOKE_DIR, "avisos.json"), JSON.stringify(report, null, 2));
  console.log(JSON.stringify(report, null, 2));
}

// Movimiento: mide cuánto se mueve el cuerpo, que los pies no se deslicen y que la física no se dispare, y captura cada gesto.
async function runMotionSmoke(win) {
  fs.mkdirSync(SMOKE_DIR, { recursive: true });
  win.setIgnoreMouseEvents(true); // El cursor sobre la ventana muestra la barra y un clic cambiaría la vista a media prueba.
  win.setAlwaysOnTop(true); // Tapada dibuja a pocos FPS y las medidas no valdrían.
  const ask = (code) => win.webContents.executeJavaScript(code);
  const capture = async (name) => fs.writeFileSync(path.join(SMOKE_DIR, `${name}.png`), (await win.webContents.capturePage()).toPNG());
  for (let i = 0; i < 300; i++) {
    if (await ask("window.__rina?.ready === true || window.__rina?.error || false")) break;
    await sleep(200);
  }
  const error = await ask("window.__rina?.error || null");
  if (error) throw new Error(error);
  await sleep(6000); // Termina el saludo al abrir.

  const measure = async (name, shots) => {
    await ask("window.__rina.startMotionProbe(); window.__rina.startPhysicsProbe(false)");
    let elapsed = 0;
    for (const [at, label] of shots) {
      await sleep(at - elapsed);
      elapsed = at;
      if (label) await capture(`${name}-${label}`);
    }
    return { recorrido: await ask("window.__rina.stopMotionProbe()"), fisica: (await ask("window.__rina.stopPhysicsProbe()")).grados };
  };
  // Con RINA_MOTION_ONLY=saludo,pensando se repite solo lo que se está ajustando.
  const only = process.env.RINA_MOTION_ONLY?.split(",");
  const wanted = (name) => !only || only.includes(name);
  const report = { stats: await ask("window.__rina.stats()"), gestos: {} };
  if (wanted("reposo")) {
    const before = await ask("window.__rina.renderedFrames()");
    const resting = Array.from({ length: 6 }, (_, index) => [(index + 1) * 5000, `t${(index + 1) * 5}`]);
    const samples = [];
    const sampling = setInterval(() => samples.push(shapeRects), 500);
    report.reposo = await measure("reposo", resting);
    clearInterval(sampling);
    report.reposo.siluetaAjustada = samples.filter((rects) => rects > 1).length / samples.length;
    report.fotogramasPorSegundo = Math.round(((await ask("window.__rina.renderedFrames()")) - before) / 30);
  }
  for (const { name, duration } of await ask("window.__rina.gestures()")) {
    if (!wanted(name)) continue;
    await sleep(800);
    // Estos gestos siempre llegan con la pose de su expresión.
    const pose = { celebrar: "feliz", sobresalto: "sorpresa", timidez: "timida" }[name] ?? "reposo";
    await ask(`window.__rina.setPose(${JSON.stringify(pose)})`);
    await sleep(pose === "reposo" ? 0 : 500);
    await ask(`window.__rina.playGesture(${JSON.stringify(name)})`);
    const ms = duration * 1000;
    const before = await ask("window.__rina.renderedFrames()");
    const samples = [];
    const sampling = setInterval(() => samples.push(shapeRects), 100);
    report.gestos[name] = await measure(`gesto-${name}`, [[ms * 0.7, null], [ms + 300, null]]);
    clearInterval(sampling);
    // Se mira solo lo que dura el gesto; lo último ya es la espera tras él.
    report.gestos[name].ventanaEntera = samples.slice(1, Math.floor(samples.length * 0.75)).every((rects) => rects === 1);
    report.gestos[name].fotogramasPorSegundo = Math.round(((await ask("window.__rina.renderedFrames()")) - before) / ((ms + 300) / 1000));
    // Las capturas, con el gesto detenido: capturePage tarda y en movimiento no se sabe qué instante retrata.
    for (const [part, label] of [[0.3, "a"], [0.55, "b"], [0.8, "c"]]) {
      await ask(`window.__rina.holdGesture(${JSON.stringify(name)}, ${duration * part})`);
      await sleep(700);
      await capture(`gesto-${name}-${label}`);
    }
    await ask("window.__rina.holdGesture(null); window.__rina.setPose('reposo')");
    await sleep(900);
  }
  const during = async (name, code, undo) => {
    if (!wanted(name)) return;
    await ask(code);
    await sleep(1200);
    report[name] = await measure(name, [[3000, "a"], [6000, "b"], [9000, "c"]]);
    await ask(undo);
    await sleep(1200);
  };
  await during("pensando", "window.__rina.setPose('pensando'); window.__rina.setMotionState('thinking', false)", "window.__rina.setPose('reposo'); window.__rina.setMotionState(null, false)");
  await during("hablando", "window.__rina.setMotionState('speaking', true)", "window.__rina.setMotionState(null, false)");
  await during("escuchando", "document.body.classList.add('listening')", "document.body.classList.remove('listening')");
  if (wanted("vmd")) {
    await ask("window.__rina.startMotionProbe(); window.__rina.startPhysicsProbe(false)");
    const played = await ask("window.__rina.playMotion('prueba_saludo')");
    await capture("vmd-fin");
    report.vmd = { ...played, recorrido: await ask("window.__rina.stopMotionProbe()"), fisica: (await ask("window.__rina.stopPhysicsProbe()")).grados };
    await sleep(1500);
    await capture("vmd-despues");
  }
  fs.writeFileSync(path.join(SMOKE_DIR, "movimiento.json"), JSON.stringify(report, null, 2));
  console.log(JSON.stringify(report, null, 2));
}

// Prueba del modo juego con un proceso que imita a Steam. Exige RINA_NO_LAUNCH: no abre juegos.
async function runGamesE2e(win) {
  fs.mkdirSync(SMOKE_DIR, { recursive: true });
  const ask = (code) => win.webContents.executeJavaScript(code);
  const cli = path.join(ROOT, "..", "scripts", "rina_cli.py");
  const fakeGame = () => spawn("bash", ["-c", "sleep 300; true", "reaper", "SteamLaunch", "AppId=813780", "--"], { detached: true, stdio: "ignore" });
  const stopGame = (game) => process.kill(-game.pid);
  const inX = () => execFileSync("sh", ["-c", "for i in $(xprop -root _NET_CLIENT_LIST | grep -oE '0x[0-9a-f]+'); do xprop -id $i WM_NAME; done"]).toString().includes('"Rina"');
  const loaded = async () => (await (await fetch("http://127.0.0.1:11434/api/ps")).json()).models.length;
  const waitFor = async (check, timeoutMs) => {
    const end = Date.now() + timeoutMs;
    while (Date.now() < end) {
      if (await check()) return true;
      await sleep(100);
    }
    return false;
  };
  const turn = () => ask("window.__rina.chat.lastTurn");
  const waitSpoken = async (previous) => {
    await waitFor(async () => {
      const current = await turn();
      return current && current.es !== previous && current.ended;
    }, 60000);
    return turn();
  };
  const frames = async () => {
    const before = await ask("window.__rina.renderedFrames()");
    await sleep(1000);
    return (await ask("window.__rina.renderedFrames()")) - before;
  };
  for (let i = 0; i < 150; i++) {
    if (await ask("window.__rina?.ready === true && window.__rina.chat.connected")) break;
    await sleep(200);
  }
  await sleep(500);
  const report = { inicio: { enX: inX(), visible: win.isVisible(), fotogramasPorS: await frames() } };
  const bounds = win.getBounds();

  await ask("window.__rina.chat.send('Hola')");
  const hello = await waitSpoken(null);
  report.modeloCargado = await loaded();

  await ask("window.__rina.chat.send('abre age')");
  const opened = await waitSpoken(hello.es);
  report.abrir = { es: opened.es, ja: opened.ja, expression: opened.expression, llmMs: opened.llmMs, firstAudioMs: opened.firstAudioMs };

  let game = fakeGame();
  const startedAt = Date.now();
  report.seOculto = await waitFor(() => !win.isVisible(), 15000);
  report.segundosHastaOcultar = (Date.now() - startedAt) / 1000;
  await sleep(1500);
  report.enPartida = { enX: inX(), fotogramasPorS: await frames(), modeloCargado: await loaded() };

  const silent = (await turn()).es;
  try {
    execFileSync(cli, ["run", "--", "sh", "-c", "exit 1"], { stdio: "ignore", env: process.env });
  } catch {
    // Se espera un código distinto de cero.
  }
  await sleep(2500);
  report.comandoSilencioso = (await turn()).es === silent;

  stopGame(game);
  report.volvio = await waitFor(() => win.isVisible(), 20000);
  const closed = await waitSpoken(silent);
  await capture(win, "al-volver");
  report.alVolver = { es: closed.es, ja: closed.ja, expression: closed.expression, enX: inX(), mismaPosicion: JSON.stringify(win.getBounds()) === JSON.stringify(bounds), fotogramasPorS: await frames() };

  await ask("window.__rina.chat.send('¿Cuánto jugué hoy?')");
  const asked = await waitSpoken(closed.es);
  report.consulta = { es: asked.es, ja: asked.ja, llmMs: asked.llmMs };

  // Abierto desde Steam, con `rina show` a mitad de la partida.
  game = fakeGame();
  const external = await waitSpoken(asked.es);
  report.externo = { es: external.es, ja: external.ja };
  report.externoSeOculto = await waitFor(() => !win.isVisible(), 8000);
  execFileSync(cli, ["show"], { stdio: "ignore", env: process.env });
  report.rinaShow = await waitFor(() => win.isVisible(), 5000);
  await sleep(6000);
  report.noSeReoculta = win.isVisible();
  stopGame(game);
  const end = await waitSpoken(external.es);
  report.finExterno = { es: end.es, ja: end.ja };
  fs.writeFileSync(path.join(SMOKE_DIR, "juegos.json"), JSON.stringify(report, null, 2));
  console.log("INFORME " + JSON.stringify(report, null, 1));
}

async function capture(win, name) {
  const image = await win.webContents.capturePage();
  fs.writeFileSync(path.join(SMOKE_DIR, `${name}.png`), image.toPNG());
}

// Una sola Rina: pulsar el icono otra vez la trae al frente, en vez de abrir otra ventana con el mismo backend.
if (!SMOKE && !E2E && !app.requestSingleInstanceLock()) app.exit(0);
// Abrirla es pedir verla, aunque haya una partida. Recargar la página, como al cambiar de ropa, no cuenta.
let showRequested = true;
ipcMain.on("window:take-show", (event) => {
  event.returnValue = showRequested;
  showRequested = false;
});
let mainWindow = null;
app.on("second-instance", () => {
  if (!mainWindow) return;
  mainWindow.webContents.send("window:show-requested");
  if (mainWindow.isVisible()) {
    mainWindow.moveTop();
    mainWindow.focus();
  }
});

app.whenReady().then(async () => {
  protocol.handle("rina", async (request) => {
    const file = resolveAsset(request.url);
    if (!file || !fs.existsSync(file)) return new Response("No encontrado", { status: 404 });
    const response = await net.fetch(pathToFileURL(file).toString());
    // La física multihilo usa SharedArrayBuffer, que exige aislamiento de origen.
    const headers = new Headers(response.headers);
    headers.set("Cross-Origin-Opener-Policy", "same-origin");
    headers.set("Cross-Origin-Embedder-Policy", "require-corp");
    headers.set("Cross-Origin-Resource-Policy", "same-origin");
    return new Response(response.body, { status: response.status, headers });
  });
  // El micrófono solo para la propia app; lo abre mientras se mantiene pulsado para hablar.
  const isOurs = (origin) => (origin || "").startsWith("rina://app");
  session.defaultSession.setPermissionRequestHandler((_, permission, respond, details) => respond(permission !== "media" || isOurs(details.requestingUrl)));
  session.defaultSession.setPermissionCheckHandler((_, permission, origin) => permission !== "media" || isOurs(origin));
  // El humo solo mira el cuerpo: si Rina está abierta, un segundo cliente le quitaría el aviso de conexión al cerrarse.
  if (SMOKE) session.defaultSession.webRequest.onBeforeRequest({ urls: ["ws://127.0.0.1:8765/*"] }, (_, respond) => respond({ cancel: true }));
  const vramBefore = vramMib();
  const win = createWindow();
  mainWindow = win;
  if (!SMOKE && !E2E) return;
  try {
    const e2e = process.env.RINA_NO_LAUNCH ? runGamesE2e : process.env.RINA_E2E_NOTICES ? runNoticesE2e : runE2e;
    await (E2E ? e2e(win) : MOTION_SMOKE ? runMotionSmoke(win) : runSmoke(win, vramBefore));
    app.exit(0);
  } catch (error) {
    console.error("FALLO:", error);
    app.exit(1);
  }
});

app.on("window-all-closed", () => app.quit());
