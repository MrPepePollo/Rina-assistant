#!/usr/bin/env bash
# Inicia los servicios locales y abre a Rina. Al cerrar la ventana, se detiene el backend.
# Lo que falla antes de que exista el registro del backend queda en data/logs/arranque.log:
# qué paso falló y su código, nunca la salida de los comandos ni sus argumentos.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
LOGS="${RINA_LOGS:-$ROOT/data/logs}"
LOG_FILE="$LOGS/arranque.log"
LOG_MAX_BYTES=1000000
LOG_BACKUPS=4
VOICEVOX_URL=http://127.0.0.1:50021/version
OLLAMA_URL=http://127.0.0.1:11434/api/version
BACKEND_URL=http://127.0.0.1:8765/health

log_event() {
  # En un subproceso, para que umask no llegue a los servicios. Sin registro, Rina sigue abriendo.
  (
    umask 077
    mkdir -p "$LOGS" && chmod 700 "$LOGS"
    if [ "$(stat -c %s "$LOG_FILE" 2>/dev/null || echo 0)" -ge "$LOG_MAX_BYTES" ]; then
      for index in $(seq "$((LOG_BACKUPS - 1))" -1 1); do
        [ ! -e "$LOG_FILE.$index" ] || mv -f "$LOG_FILE.$index" "$LOG_FILE.$((index + 1))"
      done
      mv -f "$LOG_FILE" "$LOG_FILE.1"
    fi
    printf '%s %s arranque: %s\n' "$(date '+%F %T')" "$1" "$2" >>"$LOG_FILE"
  ) 2>/dev/null || true
}

# Registra el fallo y lo muestra. Sin terminal, como al abrir desde el menú de GNOME, nadie vería stderr.
report() {
  log_event "$1" "$3"
  echo "Rina: $3" >&2
  if [ ! -t 2 ]; then
    notify-send -a Rina -i "$ROOT/app/icons/rina.png" -u "$2" "Rina: $3" "Queda en data/logs/arranque.log. La salida del comando está en journalctl --user." 2>/dev/null || true
  fi
}

warn() { report WARNING normal "$1"; }

fail() {
  report ERROR critical "$1"
  exit 1
}

responds() { curl -sf --max-time 1 "$1" >/dev/null; }

docker start rina-ollama rina-voicevox >/dev/null || fail "docker start falló (código $?)"
for _ in $(seq 1 40); do
  responds "$VOICEVOX_URL" && responds "$OLLAMA_URL" && break
  sleep 1
done
responds "$VOICEVOX_URL" || warn "VOICEVOX no responde, puede que hable sin voz"
responds "$OLLAMA_URL" || warn "Ollama no responde, puede que no conteste"

# Con Rina abierta no se arranca otro backend: el puerto está ocupado y sus avisos saldrían dobles.
if ! responds "$BACKEND_URL"; then
  (cd "$ROOT/backend" && exec uv run --quiet python main.py) &
  BACKEND=$!
  trap 'kill "$BACKEND" 2>/dev/null || true' EXIT
  for _ in $(seq 1 30); do
    responds "$BACKEND_URL" && break
    kill -0 "$BACKEND" 2>/dev/null || break
    sleep 0.5
  done
fi
if ! responds "$BACKEND_URL"; then
  # Si sigue vivo, quizá solo tarde: la ventana se conecta cuando esté listo.
  if kill -0 "$BACKEND" 2>/dev/null; then
    warn "el backend tarda en responder a /health"
  else
    code=0
    wait "$BACKEND" || code=$?
    fail "uv run terminó antes de responder (código $code)"
  fi
fi

cd "$ROOT/app"
pnpm exec vite build --logLevel error || fail "vite build falló (código $?)"
# XWayland permite colocar la ventana y mantenerla visible; en Wayland nativo GNOME no lo deja.
# Debe ir en la línea de comandos: con appendSwitch solo lo recibe la GPU y la ventana no llega a verse.
code=0
pnpm exec electron --ozone-platform="${RINA_PLATFORM:-x11}" . "$@" || code=$?
case "$code" in
  0 | 130 | 143) ;; # Se cerró con normalidad o con Ctrl+C.
  *) report ERROR critical "la ventana terminó con el código $code" ;;
esac
exit "$code"
