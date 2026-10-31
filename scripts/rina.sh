#!/usr/bin/env bash
# Inicia los servicios locales y abre a Rina. Al cerrar la ventana, se detiene el backend.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"

docker start rina-ollama rina-voicevox >/dev/null
for _ in $(seq 1 40); do
  curl -sf --max-time 1 http://127.0.0.1:50021/version >/dev/null && curl -sf --max-time 1 http://127.0.0.1:11434/api/version >/dev/null && break
  sleep 1
done

(cd "$ROOT/backend" && exec uv run --quiet python main.py) &
BACKEND=$!
trap 'kill "$BACKEND" 2>/dev/null || true' EXIT
for _ in $(seq 1 30); do
  curl -sf --max-time 1 http://127.0.0.1:8765/health >/dev/null && break
  sleep 0.5
done

cd "$ROOT/app"
pnpm exec vite build --logLevel error
# XWayland permite colocar la ventana y mantenerla visible; en Wayland nativo GNOME no lo deja.
# Debe ir en la línea de comandos: con appendSwitch solo lo recibe la GPU y la ventana no llega a verse.
pnpm exec electron --ozone-platform="${RINA_PLATFORM:-x11}" . "$@"
