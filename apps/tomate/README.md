# Tomate

Kleiner Pomodoro-Timer (Python, GTK3). Zeit läuft aufwärts in einem schwebenden
Fenster mit Fortschrittsring, Nord-Farben. Standard: 19 min Arbeit, 19 min Pause.

| Eingabe | Aktion |
|---|---|
| Leertaste | Start / Pause; nach Ablauf: nächste Phase starten |
| Klick auf Zeit (oder Enter) | Arbeits-/Pausenzeit einstellen, Enter bestätigt, Esc bricht ab |
| Lautsprecher unten rechts / M | Stummmodus (nur Benachrichtigung) |
| R / S | Phase zurücksetzen / überspringen |
| Strg+Q, × | Beenden |

Nach Ablauf zählt die Überzeit weiter (`19:00 + 02:12`), mit Ton und Benachrichtigung.

**i3-Leiste:** Solange Tomate läuft, steht der Stand in `$XDG_RUNTIME_DIR/tomate-status`;
`config/i3status/config` zeigt ihn per `read_file` an.

**Installation:** `bash apps/tomate/install.sh` (als Benutzer; läuft auch in `run-setup.sh`).
Einstellungen: `~/.config/tomate/config.json`, Sounds: `~/.local/share/tomate/`.
