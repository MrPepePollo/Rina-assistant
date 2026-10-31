#!/usr/bin/env bash
# Registra a Rina en el menú de aplicaciones de GNOME, con su icono. Para deshacerlo, borra el archivo .desktop indicado al final.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TARGET="$HOME/.local/share/applications/rina.desktop"
mkdir -p "$(dirname "$TARGET")"
# Se abre con zsh interactiva porque uv, pnpm y claude solo están en el PATH de la terminal.
cat > "$TARGET" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Rina
Comment=Compañera de escritorio
Exec=zsh -ic "$ROOT/scripts/rina.sh"
Icon=$ROOT/app/icons/rina.png
Terminal=false
Categories=Utility;
StartupWMClass=rina-app
DESKTOP
update-desktop-database "$(dirname "$TARGET")" 2>/dev/null || true
echo "$TARGET"
