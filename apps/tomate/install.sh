#!/usr/bin/env bash
# Installiert Tomate (Pomodoro-Timer) für den aktuellen Benutzer.
# Programm und Icon werden aufs Repo verlinkt: Änderungen hier wirken sofort.
# Abhängigkeiten (apt): python3-gi python3-gi-cairo gir1.2-gtk-3.0 fonts-inter
set -euo pipefail

if [[ $EUID -eq 0 ]]; then
    echo "Bitte als normaler Benutzer ausführen, nicht als root."
    exit 1
fi

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

mkdir -p "$HOME/.local/bin" \
         "$HOME/.local/share/applications" \
         "$HOME/.local/share/icons/hicolor/scalable/apps"

ln -sfn "$APP_DIR/tomate.py"  "$HOME/.local/bin/tomate"
ln -sfn "$APP_DIR/tomate.svg" "$HOME/.local/share/icons/hicolor/scalable/apps/tomate.svg"

# Desktop-Eintrag mit absolutem Pfad: i3/rofi kennen ~/.local/bin nicht im PATH
sed "s|^Exec=.*|Exec=$HOME/.local/bin/tomate|" "$APP_DIR/tomate.desktop" \
    > "$HOME/.local/share/applications/tomate.desktop"

# Reste einer älteren Kopier-Installation entfernen (Sounds bleiben)
rm -f "$HOME/.local/share/tomate/tomate.py"

command -v update-desktop-database >/dev/null && update-desktop-database "$HOME/.local/share/applications" || true
command -v gtk-update-icon-cache  >/dev/null && gtk-update-icon-cache -q -t "$HOME/.local/share/icons/hicolor" || true

echo "Tomate installiert. Start mit: tomate (oder über rofi)"
