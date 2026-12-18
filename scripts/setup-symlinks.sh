#!/usr/bin/env bash
set -euo pipefail

if [[ $EUID -ne 0 ]]; then
    echo "Bitte als root ausführen (sudo)."
    exit 1
fi

TARGET_USER="${SUDO_USER:-}"
if [[ -z "$TARGET_USER" ]]; then
    echo "Fehler: SUDO_USER nicht gesetzt. Skript mit sudo ausführen."
    exit 1
fi

USER_HOME="/home/$TARGET_USER"
REPO_DIR="$USER_HOME/.dotfiles/debian-i3-dotfiles"

echo "Setze Symlinks..."

runuser -u "$TARGET_USER" -- env REPO_DIR="$REPO_DIR" bash -lc '
set -euo pipefail
BACKUP_DIR="$HOME/.dotfiles-backup/$(date +%Y-%m-%d_%H%M%S)"

# link <quelle> <ziel>: ersetzt <ziel> durch einen Symlink auf <quelle>.
# Existiert <ziel> bereits als echte Datei/echter Ordner, wird es vorher nach
# $BACKUP_DIR verschoben (sonst legt "ln -sfn" den Link IN den Ordner).
link() {
    local src="$1" dst="$2"
    mkdir -p "$(dirname "$dst")"
    if [[ -L "$dst" ]]; then
        rm "$dst"
    elif [[ -e "$dst" ]]; then
        local rel="${dst#"$HOME"/}"
        mkdir -p "$BACKUP_DIR/$(dirname "$rel")"
        mv "$dst" "$BACKUP_DIR/$rel"
        echo "Gesichert: $dst -> $BACKUP_DIR/$rel"
    fi
    ln -s "$src" "$dst"
}

link "$REPO_DIR/config/i3"           "$HOME/.config/i3"
link "$REPO_DIR/config/i3status"     "$HOME/.config/i3status"
link "$REPO_DIR/config/rofi"         "$HOME/.config/rofi"
link "$REPO_DIR/config/alacritty"    "$HOME/.config/alacritty"
link "$REPO_DIR/config/sublime-text" "$HOME/.config/sublime-text/Packages/User"
link "$REPO_DIR/config/bashrc"       "$HOME/.bashrc"
link "$REPO_DIR/config/gitconfig"    "$HOME/.gitconfig"
link "$REPO_DIR/config/nitrogen"     "$HOME/.config/nitrogen"
echo "Symlinks für i3, i3status, rofi, alacritty, Sublime Text, bashrc, gitconfig und nitrogen gesetzt."
'

echo "Symlink-Einrichtung beendet."
