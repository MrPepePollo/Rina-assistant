// Registro de la ventana en archivos rotativos, con los límites de backend/core/logs.py.
// Guarda qué falló y dónde, nunca el texto de un error o de la consola: puede llevar lo que dijo Sebas.
const fs = require("node:fs");
const path = require("node:path");

const LOG_FILE = "ventana.log";
const MAX_BYTES = 1_000_000;
const BACKUPS = 4;
const MAX_FRAMES = 20;
const MAX_CAUSES = 5;
// Un error en el bucle de render se repite en cada fotograma y borraría el registro anterior al rotar.
const MAX_CONSOLE_PER_MINUTE = 30;
const ERROR_ABORTED = -3;
// Solo estos nombres se copian del texto de la consola: lo demás puede ser cualquier cosa que alguien imprimió.
const CONSOLE_ERRORS = new Set([
  "Error", "TypeError", "RangeError", "ReferenceError", "SyntaxError", "URIError", "EvalError", "AggregateError",
  "AbortError", "DataCloneError", "InvalidStateError", "NetworkError", "NotAllowedError", "NotFoundError",
  "NotReadableError", "NotSupportedError", "OperationError", "QuotaExceededError", "SecurityError",
]);
const CONSOLE_ERROR = /^(?:Uncaught (?:\(in promise\) )?)?(\w+)(?::|\s|$)/;
const ERROR_NAME = /^[A-Za-z_$][\w$]{0,60}$/;
const ERROR_CODE = /^[A-Z][A-Z0-9_]{1,40}$/;
const CHROMIUM_ERROR = /^ERR_[A-Z0-9_]{1,60}$/;
const FRAME = /^\s+at (?:(?:async )?([\w$.<>[\] ]{1,120}) \()?((?:file:\/\/|node:|rina:\/\/|\/)[^\s()]+):(\d+):\d+\)?$/;

const pad = (value) => String(value).padStart(2, "0");

function timestamp(now = new Date()) {
  const date = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
  return `${date} ${pad(now.getHours())}:${pad(now.getMinutes())}:${pad(now.getSeconds())}`;
}

function describeError(error) {
  if (error === null || typeof error !== "object") return `Valor lanzado de tipo ${error === null ? "null" : typeof error}`;
  const name = typeof error.name === "string" && ERROR_NAME.test(error.name) ? error.name : "Error";
  return typeof error.code === "string" && ERROR_CODE.test(error.code) ? `${name} ${error.code}` : name;
}

/** Las líneas de ubicación de la pila. Lo anterior al final del mensaje se descarta: el mensaje puede ocupar varias líneas. */
function frames(error) {
  if (typeof error?.stack !== "string") return [];
  const message = typeof error.message === "string" ? error.message : "";
  const end = error.stack.indexOf(message);
  if (end < 0) return []; // El mensaje cambió después de crearse: no se puede saber dónde termina el anterior.
  const found = [];
  for (const line of error.stack.slice(end + message.length).split("\n")) {
    const match = FRAME.exec(line);
    if (match) found.push(`    ${match[2]}:${match[3]} en ${match[1] ?? "(anónima)"}`);
    if (found.length === MAX_FRAMES) break;
  }
  return found;
}

/** La excepción y sus causas, de la original a la última. */
function chain(error) {
  const errors = [];
  for (let current = error; current !== undefined && errors.length < MAX_CAUSES && !errors.includes(current); current = current?.cause) {
    errors.unshift(current);
  }
  return errors;
}

function formatError(error) {
  return chain(error).flatMap((item) => [`  ${describeError(item)}`, ...frames(item)]).join("\n");
}

/** De dónde viene un mensaje de consola: la ruta si es de la app; si no, solo el sitio. Las direcciones pueden llevar datos. */
function describeSource(source, line) {
  try {
    const url = new URL(source);
    if (url.protocol === "rina:") return `${url.protocol}//${url.host}${url.pathname}:${Number(line) || 0}`;
    return url.host ? `${url.protocol}//${url.host}` : url.protocol;
  } catch {
    return "origen desconocido";
  }
}

function createWriter(directory) {
  const file = path.join(directory, LOG_FILE);
  let warned = false;
  const rotate = () => {
    for (let index = BACKUPS - 1; index >= 1; index--) {
      if (fs.existsSync(`${file}.${index}`)) fs.renameSync(`${file}.${index}`, `${file}.${index + 1}`);
    }
    fs.renameSync(file, `${file}.1`);
  };
  // Síncrono: tras un error no controlado o una caída quizá no haya otra oportunidad de escribir.
  return (level, text) => {
    const entry = `${timestamp()} ${level} ventana: ${text}\n`;
    try {
      fs.mkdirSync(directory, { recursive: true });
      fs.chmodSync(directory, 0o700);
      if (fs.existsSync(file) && fs.statSync(file).size + Buffer.byteLength(entry) > MAX_BYTES) rotate();
      // También los archivos nuevos de cada rotación nacen privados.
      const descriptor = fs.openSync(file, "a", 0o600);
      try {
        fs.writeSync(descriptor, entry);
      } finally {
        fs.closeSync(descriptor);
      }
    } catch (error) {
      // Sin registro en archivo, Rina sigue abierta.
      if (!warned) console.error(`No se pudo escribir el registro de la ventana: ${describeError(error)}`);
      warned = true;
    }
  };
}

/** Empieza a registrar los fallos del proceso principal. `app` es el de Electron. */
function setupLogging(directory, app) {
  const write = createWriter(directory);
  let consoleMinute = 0;
  let consoleCount = 0;
  let consoleDropped = 0;

  const logConsole = ({ level, message, lineNumber, sourceId }) => {
    if (level !== "error") return;
    const minute = Math.floor(Date.now() / 60000);
    if (minute !== consoleMinute) {
      if (consoleDropped) write("WARNING", `Se omitieron ${consoleDropped} errores de consola por exceso`);
      consoleMinute = minute;
      consoleCount = 0;
      consoleDropped = 0;
    }
    if (++consoleCount > MAX_CONSOLE_PER_MINUTE) {
      consoleDropped++;
      return;
    }
    const name = CONSOLE_ERROR.exec(typeof message === "string" ? message : "")?.[1];
    const kind = CONSOLE_ERRORS.has(name) ? `${name} ` : "";
    write("ERROR", `Error de consola: ${kind}en ${describeSource(sourceId, lineNumber)}`);
  };

  // El monitor no cambia lo que hace Electron: sigue mostrando su diálogo, que es lo único que Sebas vería.
  process.on("uncaughtExceptionMonitor", (error) => write("CRITICAL", `Error no controlado\n${formatError(error)}`));
  // Electron solo avisa por stderr de estos rechazos y sigue abierto, con este oyente o sin él.
  process.on("unhandledRejection", (reason) => write("ERROR", `Promesa rechazada sin controlar\n${formatError(reason)}`));
  app.on("child-process-gone", (_, { type, reason, exitCode }) => {
    if (reason === "clean-exit") return;
    write("ERROR", `Un proceso auxiliar terminó: ${type}, ${reason}, código ${exitCode}`);
  });

  return {
    /** Registra los fallos del renderer. Todo llega desde Chromium, sin pasar por código de la página. */
    watch(webContents) {
      webContents.on("console-message", logConsole);
      webContents.on("render-process-gone", (_, { reason, exitCode }) => {
        if (reason === "clean-exit") return;
        write("CRITICAL", `El renderer terminó: ${reason}, código ${exitCode}`);
      });
      webContents.on("did-fail-load", (_, code, description, __, isMainFrame) => {
        if (!isMainFrame || code === ERROR_ABORTED) return;
        write("ERROR", `La página no cargó: ${CHROMIUM_ERROR.test(description) ? description : "error desconocido"}, código ${code}`);
      });
    },
  };
}

module.exports = { setupLogging, BACKUPS, LOG_FILE, MAX_BYTES, MAX_CONSOLE_PER_MINUTE };
