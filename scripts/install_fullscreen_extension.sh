#!/usr/bin/env bash
# Instala la extensión de GNOME con la que Rina sabe que hay una ventana en pantalla completa.
# En Wayland, GNOME la carga al volver a iniciar sesión. Para deshacerlo: gnome-extensions uninstall rina-fullscreen@rina.local
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
UUID=rina-fullscreen@rina.local
TARGET="$HOME/.local/share/gnome-shell/extensions/$UUID"
mkdir -p "$TARGET"
cp "$ROOT/gnome-extension/$UUID/"* "$TARGET/"
enabled="$(gsettings get org.gnome.shell enabled-extensions)"
case "$enabled" in
  *"$UUID"*) ;;
  "@as []") gsettings set org.gnome.shell enabled-extensions "['$UUID']" ;;
  *) gsettings set org.gnome.shell enabled-extensions "${enabled%]*}, '$UUID']" ;;
esac
echo "Instalada en $TARGET. Cierra sesión y vuelve a entrar para activarla."
