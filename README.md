# debian-i3-dotfiles

Dotfiles und Setup-Scripts für eine frische Debian i3-Installation.

## Was wird installiert

- **Window Manager**: i3
- **Login Manager**: lightdm
- **Terminal**: alacritty
- **Editor**: Sublime Text
- **Browser**: Firefox (Mozilla-Repo)
- **Sync**: Dropbox
- **Notizen**: Obsidian
- **GTK Theme**: Arc-Dark + Papirus-Dark Icons
- **Autotiling**: [better_autotile](vendor/better-autotile-c) 0.2.0 (wird aus vendortem Quellcode gebaut)
- **Pomodoro-Timer**: [Tomate](apps/tomate) (eigene App, mit Anzeige in der i3-Leiste)
- Weitere Tools: rofi, dunst, thunar, picom, nitrogen, arandr, ...

## Bootstrap auf einer frischen Debian-Installation

### 1. Als root einloggen und Grundvoraussetzungen installieren

```bash
su -
apt install -y sudo git
usermod -aG sudo laurenz
exit
```

### 2. Neu als nutzer einloggen

Achtung: der benutzername ist in den dotfiles hardcoded. bei bedarf muss dieser einfach per suchen-ersetzen global ersetzt werden.
Die sudo-Gruppe wird erst nach einem neuen Login aktiv.

### 3. Repo klonen

```bash
git clone https://github.com/metzna/debian-i3-dotfiles.git ~/.dotfiles/debian-i3-dotfiles
cd ~/.dotfiles/debian-i3-dotfiles
```

### 4. Setup ausführen

```bash
sudo bash scripts/run-setup.sh
```

### 5. Neu starten

```bash
reboot
```

### 6. Firefox einrichten (nach erstem Firefox-Start)

```bash
bash ~/.dotfiles/debian-i3-dotfiles/scripts/setup-firefox.sh
```

## Auf einem bestehenden System

### Wie die Konfiguration eingebunden ist

Alle Dateien unter `config/` werden per Symlink eingebunden, z. B.
`~/.config/i3 -> ~/.dotfiles/debian-i3-dotfiles/config/i3`. Änderungen im Repo
wirken also sofort, und Änderungen über die Programme landen direkt im Repo.
Was im Repo ausgecheckt ist, ist die laufende Konfiguration.

Symlinks neu setzen (z. B. nach dem Hinzufügen eines neuen Ordners unter `config/`):

```bash
sudo bash scripts/setup-symlinks.sh
```

Existiert ein Ziel schon als echte Datei oder echter Ordner, wird es vorher nach
`~/.dotfiles-backup/<Datum_Uhrzeit>/` verschoben und erst dann verlinkt.
Das Skript kann beliebig oft laufen.

### better_autotile aktualisieren

Der Quellcode liegt als Kopie in `vendor/better-autotile-c`
(Upstream: [metzna/better-autotile-c](https://github.com/metzna/better-autotile-c)).

1. `main.c`, `Makefile` und `vendor/cJSON.{c,h}` aus dem Upstream-Repo darüberkopieren
   und die Version in `vendor/better-autotile-c/VENDORED.md` anpassen.
2. Bauen und nach `/usr/local/bin` installieren:
   ```bash
   sudo bash scripts/build-better-autotile.sh
   ```
3. i3 neu starten (`Mod+Shift+R`): die alte Instanz beendet sich, `exec_always`
   startet die neue. Prüfen:
   ```bash
   better_autotile -v          # installierte Version
   pgrep -a better_autotile    # genau ein Prozess
   ```

### Tomate (Pomodoro-Timer)

```bash
bash apps/tomate/install.sh    # als Benutzer, nicht mit sudo
```

Programm und Icon werden aus `apps/tomate/` verlinkt. Start mit `tomate` oder über rofi.
Solange Tomate läuft, zeigt die i3-Leiste den Stand an (`🍅 07:42`); dafür sorgt der
`read_file`-Block in `config/i3status/config`. Bedienung: siehe
[apps/tomate/README.md](apps/tomate/README.md).

### Sublime-Text-Pakete

Die Paketliste steht in `config/sublime-text/Package Control.sublime-settings`
(`installed_packages`). Package Control installiert fehlende Pakete beim nächsten Start
von Sublime automatisch. Neu installierte Pakete trägt Package Control selbst dort ein,
also danach committen.

## Repo-Struktur

```
config/         Konfigurationsdateien (werden per Symlink eingebunden)
  i3/           i3 Window Manager (+ picom.conf, derzeit nicht aktiv)
  i3status/     Statusleiste (inkl. Tomate-Pomodoro-Anzeige)
  rofi/         Rofi App-Launcher
  alacritty/    Terminal
  sublime-text/ Sublime Text Packages/User
  nitrogen/     Hintergrundbild und Bildordner
  firefox/      userChrome.css
  bashrc        Shell-Konfiguration
  gitconfig     Git-Konfiguration
apps/
  tomate/       Pomodoro-Timer (wird per apps/tomate/install.sh verlinkt)
data/           Wallpaper und andere statische Dateien
scripts/        Setup-Scripts
  run-setup.sh              Komplett-Setup (ruft die anderen Scripts auf)
  apt-packages.txt          APT-Paketliste
  install-packages.sh       Pakete, Firefox/Sublime/Dropbox-Repos, Obsidian, Quarto
  build-better-autotile.sh  better_autotile bauen und installieren
  setup-symlinks.sh         Symlinks für config/ setzen (mit Backup)
  configure-environment.sh  Locale, Zeitzone usw.
  check-system.sh           Prüft wichtige Pakete
  setup-firefox.sh          userChrome.css ins Firefox-Profil verlinken
vendor/
  better-autotile-c/  Vendorter Quellcode von better_autotile (wird von
                       scripts/build-better-autotile.sh gebaut und nach
                       /usr/local/bin installiert)
```
