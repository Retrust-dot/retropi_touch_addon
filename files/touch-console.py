#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Touch-Bedienung für die Textmenüs von RetroPie (retropi_touch_addon).

RetroPie-Setup, raspi-config, Audio, Bluetooth, runcommand ... sind Textmenüs (dialog/whiptail)
auf der Konsole. Die können keine Maus. Dieser Dienst liest die Touch-Eingaben und schickt
passende Tasten, aber nur solange ein dialog- oder whiptail-Menü läuft:

  * Zeile antippen        -> Auswahl springt dorthin (Pfeiltasten)
  * markierte Zeile tippen -> bestätigen (Enter), bei Ankreuzlisten an-/abhaken (Leertaste)
  * Knopf antippen        -> <OK>/<Ja>/... = Enter, <Cancel>/<Zurück>/<Nein>/... = Esc
  * hoch/runter wischen   -> Liste scrollen
  * links/rechts wischen  -> Knopf wechseln
  * lange drücken oder Ecke oben links -> Esc (zurück)

Den markierten Eintrag findet er über den Bildschirminhalt der Konsole (/dev/vcsa).
"""

import os
import re
import select
import sys
import time

DEVICE_NAME = os.environ.get("TOUCH_DEVICE", "Universal-Touch-Pro")
LONG_PRESS = 0.6          # s
TAP_SLOP = 0.03           # Anteil der Bildschirmbreite
SCROLL_STEP_ROWS = 2.0    # Textzeilen Fingerweg pro Listenschritt
SWIPE = 0.1               # Anteil der Bildschirmbreite für links/rechts
CORNER = 0.1              # Größe der "Zurück"-Ecke oben links

BOX_CHARS = set(" │┌┐└┘─├┤┬┴┼║═╔╗╚╝╠╣▒░▓█") | {"\x00"}
CANCEL_WORDS = ("cancel", "abbr", "zur", "back", "exit", "nein", "no", "beenden", "quit", "ende", "schlie")


def log(msg):
    print(msg, flush=True)


# ------------------------------------------------------------------ screen

class Screen:
    """Bildschirminhalt: rows x cols Zellen (Zeichen, Attribut) und Cursor."""

    def __init__(self, cells, cx, cy):
        self.cells = cells
        self.rows = len(cells)
        self.cols = len(cells[0]) if cells else 0
        self.cx, self.cy = cx, cy

    def char(self, x, y):
        return self.cells[y][x][0]

    def attr(self, x, y):
        return self.cells[y][x][1]

    def bg(self, x, y):
        """Hintergrundfarbe einer Zelle (vcsa: Bits 4-6 des Attributs)."""
        a = self.cells[y][x][1]
        return a[1] if isinstance(a, tuple) else (a >> 4) & 0x07

    def text(self, y):
        return "".join(c for c, a in self.cells[y])


def parse_vcsa(data, uni_raw=None):
    """/dev/vcsa: 4 Byte Kopf (Zeilen, Spalten, Cursor x, Cursor y), dann je Zelle Zeichen + Attribut.
    /dev/vcsu (optional): je Zelle 4 Byte Unicode."""
    rows, cols, cx, cy = data[0], data[1], data[2], data[3]
    body = data[4:]
    uni = None
    if uni_raw and len(uni_raw) >= rows * cols * 4:
        uni = [chr(int.from_bytes(uni_raw[i * 4:i * 4 + 4], "little")) for i in range(rows * cols)]
    cells = []
    for y in range(rows):
        line = []
        for x in range(cols):
            i = y * cols + x
            ch = uni[i] if uni else bytes([body[i * 2]]).decode("cp437")
            line.append((ch, body[i * 2 + 1]))
        cells.append(line)
    return Screen(cells, cx, cy)


def read_vcsa():
    """Liest die gerade sichtbare Konsole (/dev/vcsaN, /dev/vcsuN)."""
    try:
        with open("/sys/class/tty/tty0/active") as f:
            n = re.sub(r"\D", "", f.read().strip()) or "1"
        with open("/dev/vcsa" + n, "rb") as f:
            data = f.read()
    except OSError:
        return None
    uni_raw = None
    try:
        with open("/dev/vcsu" + n, "rb") as f:
            uni_raw = f.read()
    except OSError:
        pass
    try:
        return parse_vcsa(data, uni_raw)
    except (IndexError, ValueError):
        return None


# ------------------------------------------------------------------ logic

def find_buttons(text):
    """Knöpfe wie '<  OK  >', '<Cancel>', '< Ja >' -> [(start, end, label)]"""
    out = []
    for m in re.finditer(r"<([^<>│]{1,24})>", text):
        label = m.group(1).strip()
        if label and not label.startswith("-"):
            out.append((m.start(), m.end() - 1, label))
    return out


def is_cancel(label):
    l = label.lower()
    return any(l.startswith(w) for w in CANCEL_WORDS)


def first_text_col(screen, y):
    for x in range(screen.cols):
        if screen.char(x, y) not in BOX_CHARS:
            return x
    return -1


def list_rows(screen, y):
    """Zeilen, die zur selben Liste gehören wie Zeile y (Text beginnt in derselben Spalte)."""
    x0 = first_text_col(screen, y)
    if x0 < 0:
        return x0, []
    rows = [y]
    for direction in (-1, 1):
        r = y + direction
        while 0 <= r < screen.rows:
            x = first_text_col(screen, r)
            if x != x0:
                break
            rows.append(r)
            r += direction
    return x0, sorted(rows)


def selected_row(screen, y):
    """Markierte Zeile der Liste, in der y liegt (oder None)."""
    x0, rows = list_rows(screen, y)
    if x0 < 0:
        return None
    # whiptail setzt den Cursor auf den markierten Eintrag
    if screen.cy in rows and screen.cx >= x0 - 1:
        return screen.cy
    # dialog: der markierte Eintrag hat einen anderen Hintergrund als der Rand links daneben
    if x0 > 0:
        marked = [r for r in rows if screen.bg(x0, r) != screen.bg(x0 - 1, r)]
        if len(marked) == 1:
            return marked[0]
    if len(rows) == 1:
        return None
    # sonst: der Eintrag, dessen Farbe nur einmal vorkommt
    attrs = {}
    for r in rows:
        attrs.setdefault(screen.attr(x0, r), []).append(r)
    odd = [rs[0] for a, rs in attrs.items() if len(rs) == 1]
    if len(attrs) == 2 and len(odd) >= 1:
        # die Farbe, die nur einmal vorkommt
        return odd[0] if len(odd) == 1 else None
    return None


def tap_keys(screen, col, row):
    """Welche Tasten ein Tippen auf (col, row) auslösen soll."""
    text = screen.text(row)

    # Knöpfe
    for start, end, label in find_buttons(text):
        if start - 1 <= col <= end + 1:
            return ["ESC"] if is_cancel(label) else ["ENTER"]

    if screen.char(col, row) in BOX_CHARS and first_text_col(screen, row) < 0:
        return []

    sel = selected_row(screen, row)
    if sel is None:
        return []
    if sel == row:
        # Ankreuz-/Auswahlliste: an-/abhaken, sonst bestätigen
        if re.search(r"[\[(][ *Xx][\])]", text):
            return ["SPACE"]
        return ["ENTER"]
    delta = row - sel
    return ["DOWN"] * delta if delta > 0 else ["UP"] * (-delta)


def tui_running():
    """Läuft gerade ein dialog-/whiptail-Menü?"""
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            with open("/proc/%s/comm" % pid) as f:
                if f.read().strip() in ("dialog", "whiptail"):
                    return True
        except OSError:
            pass
    return False


# ------------------------------------------------------------------ main

def main():
    from evdev import InputDevice, UInput, ecodes as e, list_devices

    keys = {"UP": e.KEY_UP, "DOWN": e.KEY_DOWN, "LEFT": e.KEY_LEFT, "RIGHT": e.KEY_RIGHT,
            "ENTER": e.KEY_ENTER, "ESC": e.KEY_ESC, "SPACE": e.KEY_SPACE, "TAB": e.KEY_TAB}
    ui = UInput({e.EV_KEY: list(keys.values())}, name="retropi-touch-console-keys")

    def press(names):
        for n in names:
            ui.write(e.EV_KEY, keys[n], 1); ui.syn()
            ui.write(e.EV_KEY, keys[n], 0); ui.syn()
            time.sleep(0.01)

    def find_device():
        for path in list_devices():
            try:
                d = InputDevice(path)
            except OSError:
                continue
            if d.name == DEVICE_NAME:
                return d
            d.close()
        return None

    log("touch-console: gestartet, warte auf '%s'" % DEVICE_NAME)
    while True:
        dev = find_device()
        if not dev:
            time.sleep(2)
            continue
        log("touch-console: nutze %s" % dev.path)
        try:
            run(dev, press, e)
        except OSError as err:
            log("touch-console: Gerät weg (%s), suche neu" % err)
            time.sleep(1)


def run(dev, press, e):
    absx = dev.absinfo(e.ABS_X)
    absy = dev.absinfo(e.ABS_Y)
    w = float(absx.max - absx.min) or 800.0
    h = float(absy.max - absy.min) or 480.0
    x = y = 0
    down = None            # (t, x, y)
    state = None           # None, "press", "dragx", "dragy", "done"
    step_y = 0

    while True:
        r, _, _ = select.select([dev.fd], [], [], 0.05)

        # langes Drücken
        if down and state == "press" and time.time() - down[0] >= LONG_PRESS:
            state = "done"
            if tui_running():
                press(["ESC"])

        if not r:
            continue

        for ev in dev.read():
            if ev.type == e.EV_ABS:
                if ev.code == e.ABS_X:
                    x = ev.value - absx.min
                elif ev.code == e.ABS_Y:
                    y = ev.value - absy.min
                if down and state in ("press", "dragx", "dragy"):
                    dx, dy = x - down[1], y - down[2]
                    if state == "press" and max(abs(dx), abs(dy)) > TAP_SLOP * w:
                        state = "dragx" if abs(dx) > abs(dy) else "dragy"
                        step_y = down[2]
                    if state == "dragy" and tui_running():
                        scr = read_vcsa()
                        step = SCROLL_STEP_ROWS * h / (scr.rows if scr else 30)
                        while abs(y - step_y) >= step:
                            up = y < step_y      # Finger nach oben -> Liste weiter (runter)
                            press(["DOWN" if up else "UP"])
                            step_y += -step if up else step
                    if state == "dragx" and abs(dx) >= SWIPE * w:
                        state = "done"
                        if tui_running():
                            press(["RIGHT" if dx < 0 else "LEFT"])

            elif ev.type == e.EV_KEY and ev.code in (e.BTN_LEFT, e.BTN_TOUCH):
                if ev.value == 1 and not down:
                    down = (time.time(), x, y)
                    state = "press"
                elif ev.value == 0 and down:
                    if state == "press" and tui_running():
                        if down[1] < CORNER * w and down[2] < CORNER * h:
                            press(["ESC"])
                        else:
                            scr = read_vcsa()
                            if scr:
                                col = min(scr.cols - 1, int(down[1] / w * scr.cols))
                                row = min(scr.rows - 1, int(down[2] / h * scr.rows))
                                press(tap_keys(scr, col, row))
                    down = None
                    state = None


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(0)
