#!/usr/bin/env python3
"""Tomate – ein kleiner, schöner Pomodoro-Timer für Linux (GTK3 + Cairo).

Steuerung:
  Leertaste   Start / Pause / nächste Phase starten (wenn Zeit abgelaufen)
  Klick Zahl  Arbeits- und Pausenzeit einstellen (Enter bestätigt, Esc bricht ab)
  M           Stummmodus umschalten (nur Benachrichtigung, kein Ton)
  R           aktuelle Phase zurücksetzen
  S           Phase überspringen
  Strg+Q      Beenden
Fenster mit der Maus am Hintergrund verschieben.
"""

import json
import math
import os
import shutil
import signal
import struct
import subprocess
import time
import wave

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gdk, Gio, GLib, Gtk, Pango, PangoCairo  # noqa: E402

APP_NAME = "Tomate"
CONFIG_DIR = os.path.join(GLib.get_user_config_dir(), "tomate")
CONFIG_FILE = os.path.join(CONFIG_DIR, "config.json")
DATA_DIR = os.path.join(GLib.get_user_data_dir(), "tomate")

# Statusdatei für die i3-Leiste (i3status: read_file). Existiert nur, solange Tomate läuft.
STATUS_FILE = os.path.join(GLib.get_user_runtime_dir(), "tomate-status")


def remove_status():
    try:
        os.remove(STATUS_FILE)
    except OSError:
        pass


WORK, BREAK = "work", "break"

# Farben (r, g, b)
# Nord-Palette (https://www.nordtheme.com)
def _hex(h):
    return tuple(int(h[i:i + 2], 16) / 255 for i in (1, 3, 5))


NORD = {n: _hex(h) for n, h in {
    0: "#2E3440", 1: "#3B4252", 2: "#434C5E", 3: "#4C566A",
    4: "#D8DEE9", 5: "#E5E9F0", 6: "#ECEFF4",
    7: "#8FBCBB", 8: "#88C0D0", 9: "#81A1C1", 10: "#5E81AC",
    11: "#BF616A", 12: "#D08770", 13: "#EBCB8B", 14: "#A3BE8C", 15: "#B48EAD",
}.items()}

BG = _hex("#242933")          # etwas dunkler als nord0 -> mehr Kontrast
BG_TOP = NORD[0]
TRACK = NORD[2]
TEXT = NORD[6]
MUTED_TEXT = NORD[4]
PHASE_COLORS = {
    WORK: (NORD[12], NORD[11]),   # Aurora orange -> rot
    BREAK: (NORD[14], NORD[7]),   # Aurora grün -> Frost türkis
}
PHASE_LABEL = {WORK: "ARBEIT", BREAK: "PAUSE"}

WIN_W, WIN_H = 300, 340


# --------------------------------------------------------------------------- #
# Einstellungen
# --------------------------------------------------------------------------- #
def load_config():
    cfg = {"work_min": 19, "break_min": 19, "muted": False}
    try:
        with open(CONFIG_FILE) as f:
            cfg.update(json.load(f))
    except (OSError, ValueError):
        pass
    return cfg


def save_config(cfg):
    try:
        os.makedirs(CONFIG_DIR, exist_ok=True)
        with open(CONFIG_FILE, "w") as f:
            json.dump(cfg, f, indent=2)
    except OSError:
        pass


# --------------------------------------------------------------------------- #
# Sound: sanfter, glockenartiger Akkord, einmalig als WAV erzeugt
# --------------------------------------------------------------------------- #
def _synth_chime(path, freqs, gap=0.16, length=1.6, rate=44100):
    total = int(rate * (gap * (len(freqs) - 1) + length))
    buf = [0.0] * total
    for i, f0 in enumerate(freqs):
        start = int(i * gap * rate)
        n = int(length * rate)
        for k in range(n):
            t = k / rate
            env = math.exp(-3.2 * t) * min(1.0, t / 0.004)
            s = (math.sin(2 * math.pi * f0 * t)
                 + 0.35 * math.sin(2 * math.pi * f0 * 2.0 * t) * math.exp(-2 * t)
                 + 0.12 * math.sin(2 * math.pi * f0 * 3.01 * t) * math.exp(-4 * t))
            idx = start + k
            if idx < total:
                buf[idx] += s * env
    peak = max(abs(x) for x in buf) or 1.0
    frames = b"".join(struct.pack("<h", int(x / peak * 0.6 * 32767)) for x in buf)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(frames)


def ensure_sounds():
    os.makedirs(DATA_DIR, exist_ok=True)
    sounds = {
        # Arbeit vorbei -> absteigend, entspannend
        WORK: (os.path.join(DATA_DIR, "work_done.wav"), [987.77, 783.99, 659.25, 523.25]),
        # Pause vorbei -> aufsteigend, aktivierend
        BREAK: (os.path.join(DATA_DIR, "break_done.wav"), [523.25, 659.25, 783.99, 1046.5]),
    }
    out = {}
    for phase, (path, freqs) in sounds.items():
        if not os.path.exists(path):
            try:
                _synth_chime(path, freqs)
            except OSError:
                path = "/usr/share/sounds/freedesktop/stereo/complete.oga"
        out[phase] = path
    return out


def play_sound(path):
    for player in ("pw-play", "paplay", "aplay"):
        exe = shutil.which(player)
        if exe:
            try:
                subprocess.Popen([exe, path], stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, start_new_session=True)
                return
            except OSError:
                continue
    Gdk.beep()


# --------------------------------------------------------------------------- #
# Benachrichtigung direkt über D-Bus (kein notify-send nötig)
# --------------------------------------------------------------------------- #
class Notifier:
    def __init__(self):
        self.last_id = 0
        try:
            self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        except GLib.Error:
            self.bus = None

    def notify(self, summary, body):
        if not self.bus:
            return
        hints = {"urgency": GLib.Variant("y", 1),
                 "desktop-entry": GLib.Variant("s", "tomate"),
                 "suppress-sound": GLib.Variant("b", True)}
        params = GLib.Variant("(susssasa{sv}i)", (
            APP_NAME, self.last_id, "tomate", summary, body, [], hints, 15000))

        def done(bus, res):
            try:
                self.last_id = bus.call_finish(res).unpack()[0]
            except GLib.Error:
                pass

        self.bus.call("org.freedesktop.Notifications",
                      "/org/freedesktop/Notifications",
                      "org.freedesktop.Notifications", "Notify", params,
                      GLib.VariantType("(u)"), Gio.DBusCallFlags.NONE, -1, None, done)


# --------------------------------------------------------------------------- #
# Hauptfenster
# --------------------------------------------------------------------------- #
class TomateWindow(Gtk.Window):
    def __init__(self, app):
        super().__init__(application=app, title=APP_NAME)
        self.cfg = load_config()
        self.sounds = ensure_sounds()
        self.notifier = Notifier()

        self.phase = WORK
        self.running = False
        self.finished = False
        self.elapsed_before = 0.0      # Sekunden vor dem aktuellen Lauf
        self.run_start = None          # monotonic() beim Start
        self.pulse = 0.0
        self.hover = None              # "time" | "mute" | "close" | None
        self.editing = False

        # Fenster: klein, schwebend, immer oben
        self.set_default_size(WIN_W, WIN_H)
        self.set_resizable(False)
        self.set_decorated(False)
        self.set_keep_above(True)
        self.stick()
        self.set_type_hint(Gdk.WindowTypeHint.DIALOG)  # i3 & Co. lassen es schweben
        self.set_position(Gtk.WindowPosition.CENTER)
        self.set_icon_name("tomate")

        overlay = Gtk.Overlay()
        self.add(overlay)

        self.area = Gtk.DrawingArea()
        self.area.set_size_request(WIN_W, WIN_H)
        self.area.add_events(Gdk.EventMask.BUTTON_PRESS_MASK
                             | Gdk.EventMask.POINTER_MOTION_MASK
                             | Gdk.EventMask.LEAVE_NOTIFY_MASK)
        self.area.connect("draw", self.on_draw)
        self.area.connect("button-press-event", self.on_click)
        self.area.connect("motion-notify-event", self.on_motion)
        self.area.connect("leave-notify-event", self.on_leave)
        overlay.add(self.area)

        overlay.add_overlay(self._build_editor())

        self.connect("key-press-event", self.on_key)
        self._apply_css()
        GLib.timeout_add(50, self.tick)

    # ---- Editor (Zeiten einstellen) -------------------------------------- #
    def _build_editor(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.set_halign(Gtk.Align.CENTER)
        box.set_valign(Gtk.Align.CENTER)
        box.get_style_context().add_class("editor")

        title = Gtk.Label(label="Zeiten einstellen")
        title.get_style_context().add_class("editor-title")
        box.pack_start(title, False, False, 0)

        grid = Gtk.Grid(column_spacing=10, row_spacing=8)
        self.entries = {}
        for row, (phase, text) in enumerate(((WORK, "Arbeit"), (BREAK, "Pause"))):
            lbl = Gtk.Label(label=text, xalign=0)
            lbl.get_style_context().add_class(f"lbl-{phase}")
            entry = Gtk.Entry()
            entry.set_width_chars(4)
            entry.set_max_width_chars(4)
            entry.set_alignment(0.5)
            entry.set_input_purpose(Gtk.InputPurpose.DIGITS)
            entry.connect("activate", lambda *_: self.commit_edit())
            unit = Gtk.Label(label="min", xalign=0)
            unit.get_style_context().add_class("unit")
            grid.attach(lbl, 0, row, 1, 1)
            grid.attach(entry, 1, row, 1, 1)
            grid.attach(unit, 2, row, 1, 1)
            self.entries[phase] = entry
        box.pack_start(grid, False, False, 0)

        hint = Gtk.Label(label="Enter  bestätigen   ·   Esc  abbrechen")
        hint.get_style_context().add_class("hint")
        box.pack_start(hint, False, False, 0)

        box.set_no_show_all(True)
        for child in [title, grid, hint] + grid.get_children():
            child.show()
        self.editor = box
        return box

    def _apply_css(self):
        css = b"""
        .editor { background: #2E3440; padding: 18px 22px;
                  border-radius: 16px; border: 1px solid #4C566A; }
        .editor-title { color: #ECEFF4; font: 600 13px Inter, sans-serif;
                        letter-spacing: 1px; }
        .editor label { color: #D8DEE9; font: 12px Inter, sans-serif; }
        .editor .lbl-work { color: #D08770; font-weight: 600; }
        .editor .lbl-break { color: #A3BE8C; font-weight: 600; }
        .editor .unit, .editor .hint { color: #D8DEE9; font-size: 11px; }
        .editor entry { background: #3B4252; color: #ECEFF4; border: 1px solid #4C566A;
                        border-radius: 8px; padding: 4px 6px; box-shadow: none;
                        font: 500 15px Inter, sans-serif; caret-color: #D08770; }
        .editor entry:focus { border-color: #D08770; }
        .editor entry selection { background: #88C0D0; color: #2E3440; }
        """
        prov = Gtk.CssProvider()
        prov.load_from_data(css)
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(), prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    def open_edit(self):
        self.editing = True
        self.entries[WORK].set_text(str(self._fmt_min(self.cfg["work_min"])))
        self.entries[BREAK].set_text(str(self._fmt_min(self.cfg["break_min"])))
        self.editor.show()
        self.entries[WORK].grab_focus()
        self.area.queue_draw()

    def close_edit(self):
        self.editing = False
        self.editor.hide()
        self.area.grab_focus()
        self.area.queue_draw()

    def commit_edit(self):
        vals = {}
        for phase, entry in self.entries.items():
            txt = entry.get_text().strip().replace(",", ".")
            try:
                v = float(txt)
                if not (0 < v <= 600):
                    raise ValueError
            except ValueError:
                entry.grab_focus()
                entry.select_region(0, -1)
                return
            vals[phase] = v
        self.cfg["work_min"] = vals[WORK]
        self.cfg["break_min"] = vals[BREAK]
        save_config(self.cfg)
        # Neue Dauer länger als bisher gelaufen -> Phase läuft normal weiter.
        # Kürzer -> tick() meldet beim laufenden Timer das Ende, Rest zählt als Überzeit.
        if self.finished and self.elapsed() < self.duration():
            self.finished = False
        self.close_edit()

    @staticmethod
    def _fmt_min(v):
        return int(v) if float(v).is_integer() else v

    # ---- Timer-Logik ----------------------------------------------------- #
    def duration(self, phase=None):
        phase = phase or self.phase
        return float(self.cfg["work_min" if phase == WORK else "break_min"]) * 60.0

    def elapsed(self):
        e = self.elapsed_before
        if self.running and self.run_start is not None:
            e += time.monotonic() - self.run_start
        return e

    def toggle(self):
        if self.finished:
            # nächste Phase starten
            self.phase = BREAK if self.phase == WORK else WORK
            self.finished = False
            self.elapsed_before = 0.0
            self.run_start = time.monotonic()
            self.running = True
        elif self.running:
            self.elapsed_before = self.elapsed()
            self.running = False
            self.run_start = None
        else:
            self.run_start = time.monotonic()
            self.running = True
        self.area.queue_draw()

    def reset(self):
        self.running = False
        self.finished = False
        self.elapsed_before = 0.0
        self.run_start = None
        self.area.queue_draw()

    def skip(self):
        self.phase = BREAK if self.phase == WORK else WORK
        self.reset()

    def overtime(self):
        return max(0.0, self.elapsed() - self.duration())

    def _finish(self):
        # Timer läuft weiter: alles über der Dauer zählt als Überzeit
        self.finished = True
        if self.phase == WORK:
            summary = "🍅 Arbeitszeit vorbei"
            body = f"Zeit für {self._fmt_min(self.cfg['break_min'])} Minuten Pause. Leertaste zum Starten."
        else:
            summary = "🍅 Pause vorbei"
            body = f"Weiter geht's mit {self._fmt_min(self.cfg['work_min'])} Minuten Arbeit. Leertaste zum Starten."
        self.notifier.notify(summary, body)
        if not self.cfg["muted"]:
            play_sound(self.sounds[self.phase])
        self.set_urgency_hint(True)

    def tick(self):
        if self.running and not self.finished and self.elapsed() >= self.duration():
            self._finish()
        if self.finished:
            self.pulse = (self.pulse + 0.05) % (2 * math.pi)
        if self.running or self.finished or self.elapsed_before > 0:
            self.area.queue_draw()
        self.write_status()
        return True

    @staticmethod
    def _fmt_time(sec):
        e = int(sec)
        return f"{e // 3600}:{(e // 60) % 60:02d}:{e % 60:02d}" if e >= 3600 else f"{e // 60:02d}:{e % 60:02d}"

    def status_text(self):
        icon = "🍅" if self.phase == WORK else "☕"
        if self.finished:
            return f"{icon} {self._fmt_time(self.duration())} +{self._fmt_time(self.overtime())}"
        if self.running:
            return f"{icon} {self._fmt_time(self.elapsed())}"
        if self.elapsed() > 0:
            return f"{icon} {self._fmt_time(self.elapsed())} ⏸"
        return f"{icon} bereit"

    def write_status(self):
        text = self.status_text()
        if text == getattr(self, "_last_status", None):
            return
        try:
            tmp = STATUS_FILE + ".tmp"
            with open(tmp, "w") as f:
                f.write(text + "\n")
            os.replace(tmp, STATUS_FILE)
            self._last_status = text
        except OSError:
            pass

    def toggle_mute(self):
        self.cfg["muted"] = not self.cfg["muted"]
        save_config(self.cfg)
        self.area.queue_draw()

    # ---- Eingabe --------------------------------------------------------- #
    def on_key(self, _w, ev):
        key = ev.keyval
        ctrl = ev.state & Gdk.ModifierType.CONTROL_MASK
        if ctrl and key in (Gdk.KEY_q, Gdk.KEY_Q, Gdk.KEY_w, Gdk.KEY_W):
            self.get_application().quit()
            return True
        if self.editing:
            if key == Gdk.KEY_Escape:
                self.close_edit()
                return True
            if key in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
                self.commit_edit()
                return True
            return False  # Eingabe ins Feld
        self.set_urgency_hint(False)
        if key == Gdk.KEY_space:
            self.toggle()
        elif key in (Gdk.KEY_m, Gdk.KEY_M):
            self.toggle_mute()
        elif key in (Gdk.KEY_r, Gdk.KEY_R):
            self.reset()
        elif key in (Gdk.KEY_s, Gdk.KEY_S):
            self.skip()
        elif key in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_e, Gdk.KEY_E):
            self.open_edit()
        else:
            return False
        return True

    # Trefferzonen
    def _hit(self, x, y):
        w, h = self.area.get_allocated_width(), self.area.get_allocated_height()
        if w - 46 <= x <= w - 10 and h - 46 <= y <= h - 10:
            return "mute"
        if w - 34 <= x <= w - 8 and 8 <= y <= 34:
            return "close"
        cx, cy = w / 2, self._cy(h)
        if abs(x - cx) <= 78 and abs(y - cy) <= 30:
            return "time"
        return None

    def _cy(self, h):
        return h / 2 - 12

    def on_click(self, _w, ev):
        if ev.type != Gdk.EventType.BUTTON_PRESS or self.editing:
            return False
        self.set_urgency_hint(False)
        hit = self._hit(ev.x, ev.y)
        if ev.button == 1:
            if hit == "mute":
                self.toggle_mute()
            elif hit == "close":
                self.get_application().quit()
            elif hit == "time":
                self.open_edit()
            else:
                self.begin_move_drag(ev.button, int(ev.x_root), int(ev.y_root), ev.time)
        return True

    def on_motion(self, _w, ev):
        hit = None if self.editing else self._hit(ev.x, ev.y)
        if hit != self.hover:
            self.hover = hit
            win = self.area.get_window()
            if win:
                cur = Gdk.Cursor.new_from_name(win.get_display(), "pointer" if hit else "default")
                win.set_cursor(cur)
            self.area.queue_draw()

    def on_leave(self, *_):
        if self.hover:
            self.hover = None
            self.area.queue_draw()

    # ---- Zeichnen -------------------------------------------------------- #
    def _text(self, cr, text, font, color, cx, cy, alpha=1.0, letter_spacing=0, tnum=False):
        layout = PangoCairo.create_layout(cr)
        layout.set_font_description(Pango.FontDescription.from_string(font))
        attrs = Pango.AttrList()
        if letter_spacing:
            attrs.insert(Pango.attr_letter_spacing_new(int(letter_spacing * Pango.SCALE)))
        if tnum and hasattr(Pango, "attr_font_features_new"):
            attrs.insert(Pango.attr_font_features_new("tnum 1"))
        layout.set_attributes(attrs)
        layout.set_text(text, -1)
        _ink, log = layout.get_pixel_extents()
        cr.set_source_rgba(*color, alpha)
        cr.move_to(cx - log.width / 2 - log.x, cy - log.height / 2 - log.y)
        PangoCairo.show_layout(cr, layout)
        return log

    def on_draw(self, _w, cr):
        w, h = self.area.get_allocated_width(), self.area.get_allocated_height()
        cx, cy = w / 2, self._cy(h)
        c1, c2 = PHASE_COLORS[self.phase]

        # Hintergrund mit dezentem Verlauf
        bg = cairo.LinearGradient(0, 0, 0, h)
        bg.add_color_stop_rgb(0, *BG_TOP)
        bg.add_color_stop_rgb(1, *BG)
        cr.set_source(bg)
        cr.paint()

        # weicher Farbschein hinter dem Ring
        glow_a = 0.0
        if self.finished:
            glow_a = 0.06 + 0.08 * (0.5 + 0.5 * math.sin(self.pulse))
        rg = cairo.RadialGradient(cx, cy, 20, cx, cy, 150)
        rg.add_color_stop_rgba(0, *c1, glow_a)
        rg.add_color_stop_rgba(1, *c1, 0)
        cr.set_source(rg)
        cr.paint()

        R, lw = 104, 12
        progress = min(1.0, self.elapsed() / max(1.0, self.duration()))

        # Spur
        cr.set_line_width(lw)
        cr.set_source_rgb(*TRACK)
        cr.arc(cx, cy, R, 0, 2 * math.pi)
        cr.stroke()

        # Fortschrittsbogen
        if progress > 0:
            start = -math.pi / 2
            end = start + 2 * math.pi * progress
            grad = cairo.LinearGradient(cx - R, cy - R, cx + R, cy + R)
            grad.add_color_stop_rgb(0, *c1)
            grad.add_color_stop_rgb(1, *c2)
            cr.set_source(grad)
            cr.set_line_cap(cairo.LINE_CAP_ROUND)
            cr.arc(cx, cy, R, start, end)
            cr.stroke()

            # Kopf des Bogens: leuchtender Punkt
            if progress < 1.0:
                hx, hy = cx + R * math.cos(end), cy + R * math.sin(end)
                halo = cairo.RadialGradient(hx, hy, 0, hx, hy, 16)
                halo.add_color_stop_rgba(0, *c1, 0.55)
                halo.add_color_stop_rgba(1, *c1, 0)
                cr.set_source(halo)
                cr.arc(hx, hy, 16, 0, 2 * math.pi)
                cr.fill()
                cr.set_source_rgb(*TEXT)
                cr.arc(hx, hy, 3.2, 0, 2 * math.pi)
                cr.fill()

        if not self.editing:
            # Phase
            self._text(cr, PHASE_LABEL[self.phase], "Inter Bold 10", c1,
                       cx, cy - 44, letter_spacing=3)

            # Zeit (aufwärts)
            e = int(min(self.elapsed(), self.duration()) if self.finished else self.elapsed())
            t = f"{e // 3600}:{(e // 60) % 60:02d}:{e % 60:02d}" if e >= 3600 else f"{e // 60:02d}:{e % 60:02d}"
            time_alpha = 1.0
            if not self.running and not self.finished and self.elapsed() > 0:
                time_alpha = 0.55 + 0.25 * (0.5 + 0.5 * math.sin(time.monotonic() * 3))
            log = self._text(cr, t, "Inter Display Medium 44", TEXT, cx, cy + 2,
                             alpha=time_alpha, tnum=True)
            if self.hover == "time":
                cr.set_source_rgba(*TEXT, 0.6)
                cr.set_line_width(1)
                cr.move_to(cx - log.width / 2, cy + 30.5)
                cr.line_to(cx + log.width / 2, cy + 30.5)
                cr.stroke()

            if self.finished:
                # Überzeit
                o = int(self.overtime())
                ot = f"{o // 3600}:{(o // 60) % 60:02d}:{o % 60:02d}" if o >= 3600 else f"{o // 60:02d}:{o % 60:02d}"
                self._text(cr, f"+ {ot}", "Inter SemiBold 15", c1, cx, cy + 45, tnum=True)
            else:
                # Ziel
                target = f"von {self._fmt_min(self.cfg['work_min' if self.phase == WORK else 'break_min'])} min"
                self._text(cr, target, "Inter Medium 10", MUTED_TEXT, cx, cy + 42)

        # Statuszeile unten
        if self.finished:
            nxt = "Pause" if self.phase == WORK else "Arbeit"
            status = f"Zeit um!  ␣  startet {nxt}"
            col = c1
        elif self.running:
            status = "␣  pausieren"
            col = MUTED_TEXT
        elif self.elapsed() > 0:
            status = "pausiert  ·  ␣  weiter"
            col = MUTED_TEXT
        else:
            status = "␣  starten"
            col = MUTED_TEXT
        self._text(cr, status, "Inter SemiBold 10", col, cx, h - 28)

        # Phasen-Punkte oben links (Arbeit / Pause)
        for i, ph in enumerate((WORK, BREAK)):
            col = PHASE_COLORS[ph][0]
            cr.set_source_rgba(*col, 1.0 if ph == self.phase else 0.35)
            cr.arc(20 + i * 14, 21, 4, 0, 2 * math.pi)
            cr.fill()

        # Schließen-Kreuz oben rechts
        a = 1.0 if self.hover == "close" else 0.7
        cr.set_source_rgba(*TEXT, a)
        cr.set_line_width(2)
        x0, y0 = w - 21, 21
        cr.move_to(x0 - 5, y0 - 5); cr.line_to(x0 + 5, y0 + 5)
        cr.move_to(x0 + 5, y0 - 5); cr.line_to(x0 - 5, y0 + 5)
        cr.stroke()

        # Stumm-Knopf unten rechts
        self._draw_speaker(cr, w - 28, h - 28, self.cfg["muted"], self.hover == "mute")

    def _draw_speaker(self, cr, x, y, muted, hover):
        if hover:
            cr.set_source_rgba(*TEXT, 0.08)
            cr.arc(x, y, 17, 0, 2 * math.pi)
            cr.fill()
        a = 1.0 if hover else 0.8
        cr.set_source_rgba(*TEXT, a)
        # Lautsprecherkörper
        cr.move_to(x - 9, y - 3.5)
        cr.line_to(x - 5, y - 3.5)
        cr.line_to(x, y - 8)
        cr.line_to(x, y + 8)
        cr.line_to(x - 5, y + 3.5)
        cr.line_to(x - 9, y + 3.5)
        cr.close_path()
        cr.fill()
        cr.set_line_width(2)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        if muted:
            cr.set_source_rgba(*NORD[11], 1.0)
            cr.move_to(x + 3.5, y - 4); cr.line_to(x + 10.5, y + 4)
            cr.move_to(x + 10.5, y - 4); cr.line_to(x + 3.5, y + 4)
            cr.stroke()
        else:
            for r in (5, 9):
                cr.arc(x, y, r, -math.pi / 4, math.pi / 4)
                cr.stroke()


class TomateApp(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="de.local.Tomate",
                         flags=Gio.ApplicationFlags.FLAGS_NONE)
        self.win = None

    def do_activate(self):
        if self.win is None:
            self.win = TomateWindow(self)
            self.win.show_all()
            self.win.editor.hide()
            self.win.area.set_can_focus(True)
            self.win.area.grab_focus()
        self.win.present()

    def do_shutdown(self):
        remove_status()
        Gtk.Application.do_shutdown(self)


def main():
    GLib.set_prgname("tomate")
    GLib.set_application_name(APP_NAME)
    Gdk.set_program_class("Tomate")
    app = TomateApp()
    # Auch bei kill/Strg+C sauber beenden, damit die Statusdatei verschwindet
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, lambda *_: (app.quit(), False)[1])
    try:
        return app.run(None)
    finally:
        remove_status()


if __name__ == "__main__":
    raise SystemExit(main())
