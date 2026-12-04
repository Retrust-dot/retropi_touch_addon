#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Touch-Dienst von retropi_touch_addon.

Liest den Touchscreen und kümmert sich um alles, was nicht EmulationStation ist:

  * Textmenüs (dialog/whiptail: RetroPie-Setup, raspi-config, ...): Tippen/Wischen -> Tasten
  * Laufendes Spiel: Tippen öffnet ein Menü, das von unten hereinfährt
    (Weiter, Speichern, Laden, Beenden, Lautstärke, Helligkeit, Spielzeit)

In EmulationStation selbst macht er nichts - das kann Touch selbst.
"""

import os
import select
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import system          # noqa: E402
import tui             # noqa: E402
from ingame import InGameMenu, Session   # noqa: E402
from overlay import DispmanxOverlay      # noqa: E402

DEVICE_NAME = os.environ.get("TOUCH_DEVICE", "Universal-Touch-Pro")
LONG_PRESS = 0.6          # s
TAP_SLOP = 0.03           # Anteil der Bildschirmbreite
SCROLL_STEP_ROWS = 2.0    # Textzeilen Fingerweg pro Listenschritt (Textmenüs)
SWIPE = 0.1               # Anteil der Bildschirmbreite für links/rechts
CORNER = 0.1              # Größe der "Zurück"-Ecke oben links
GAME_CHECK = 1.0          # s zwischen zwei Suchen nach dem laufenden Spiel
FLUSH_EVERY = 30.0        # s, Spielzeit zwischendurch speichern

log = system.log


class TouchDaemon:
    def __init__(self, e, ui, keys):
        self.e = e
        self.ui = ui
        self.keys = keys
        self.playtime = system.PlayTime()
        self.session = None
        self.last_game_check = 0
        self.overlay = DispmanxOverlay()
        self.overlay_ok = None
        self.menu = None
        self.grabbed = False

    # ---------------------------------------------------------------- helpers
    def press(self, names):
        e = self.e
        for n in names:
            self.ui.write(e.EV_KEY, self.keys[n], 1); self.ui.syn()
            self.ui.write(e.EV_KEY, self.keys[n], 0); self.ui.syn()
            time.sleep(0.01)

    def check_game(self, force=False):
        now = time.time()
        if not force and now - self.last_game_check < GAME_CHECK:
            return
        self.last_game_check = now
        game = system.running_game()
        if self.session and (not game or game.key() != self.session.game.key()):
            # Spiel ist zu Ende
            if self.menu and self.menu.is_open:
                self.menu.close(resume=False)
            self.session.flush()
            log("Spiel beendet: %s (%s)" % (self.session.game.title,
                system.fmt_duration(self.session.session_seconds())))
            self.session = None
        if game and not self.session:
            self.session = Session(game, self.playtime)
            log("Spiel läuft: %s [%s, %s]" % (game.title, game.system, game.comm))
        if self.session and now - self.session.last_flush > FLUSH_EVERY:
            self.session.flush(now)

    def ensure_menu(self):
        if self.overlay_ok is None:
            self.overlay_ok = self.overlay.open()
            if self.overlay_ok:
                log("Bildebene bereit: %dx%d" % (self.overlay.width, self.overlay.height))
                self.menu = InGameMenu(self.overlay)
            else:
                log("Keine DispmanX-Bildebene (KMS-Treiber?) - Spielmenü nicht möglich. "
                    "Notlösung: Ecke oben links 2 s halten beendet das Spiel.")
        return self.overlay_ok

    def grab(self, dev, on):
        if on == self.grabbed:
            return
        try:
            if on:
                dev.grab()
            else:
                dev.ungrab()
            self.grabbed = on
        except OSError:
            pass

    # ---------------------------------------------------------------- main loop
    def run(self, dev):
        e = self.e
        absx = dev.absinfo(e.ABS_X)
        absy = dev.absinfo(e.ABS_Y)
        w = float(absx.max - absx.min) or 800.0
        h = float(absy.max - absy.min) or 480.0
        x = y = 0
        down = None            # (t, x, y)
        state = None           # None, "press", "dragx", "dragy", "done"
        step_y = 0
        mode = None            # "tui", "game", None

        while True:
            r, _, _ = select.select([dev.fd], [], [], 0.05)

            self.check_game()
            if self.menu:
                self.menu.tick()
                if not self.menu.is_open:
                    self.grab(dev, False)

            # langes Drücken
            if down and state == "press" and time.time() - down[0] >= LONG_PRESS:
                if mode == "tui":
                    state = "done"
                    self.press(["ESC"])
                elif mode == "game" and not self.overlay_ok and down[1] < CORNER * w and down[2] < CORNER * h \
                        and time.time() - down[0] >= 2.0 and self.session:
                    state = "done"
                    system.quit_game(self.session.game)

            if not r:
                continue

            for ev in dev.read():
                if ev.type == e.EV_ABS:
                    if ev.code == e.ABS_X:
                        x = ev.value - absx.min
                    elif ev.code == e.ABS_Y:
                        y = ev.value - absy.min
                    if down and state == "slider" and self.menu:
                        self.menu.touch_move(x / w * self.overlay.width, y / h * self.overlay.height)
                    if down and state in ("press", "dragx", "dragy"):
                        dx, dy = x - down[1], y - down[2]
                        if state == "press" and max(abs(dx), abs(dy)) > TAP_SLOP * w:
                            state = "dragx" if abs(dx) > abs(dy) else "dragy"
                            step_y = down[2]
                        if mode == "tui" and state == "dragy":
                            scr = tui.read_vcsa()
                            step = SCROLL_STEP_ROWS * h / (scr.rows if scr else 30)
                            while abs(y - step_y) >= step:
                                up = y < step_y      # Finger nach oben -> Liste weiter (runter)
                                self.press(["DOWN" if up else "UP"])
                                step_y += -step if up else step
                        if mode == "tui" and state == "dragx" and abs(dx) >= SWIPE * w:
                            state = "done"
                            self.press(["RIGHT" if dx < 0 else "LEFT"])

                elif ev.type == e.EV_KEY and ev.code in (e.BTN_LEFT, e.BTN_TOUCH):
                    if ev.value == 1 and not down:
                        down = (time.time(), x, y)
                        state = "press"
                        # wer ist gerade dran?
                        if tui.tui_running():
                            mode = "tui"
                        else:
                            self.check_game(force=not self.session)
                            mode = "game" if self.session else None
                        # Regler im offenen Spielmenü folgen dem Finger
                        if mode == "game" and self.menu and self.menu.is_open and \
                                self.menu.touch_down(x / w * self.overlay.width, y / h * self.overlay.height):
                            state = "slider"
                    elif ev.value == 0 and down:
                        if state == "slider" and self.menu:
                            self.menu.touch_up(x / w * self.overlay.width, y / h * self.overlay.height)
                        if state == "press":
                            self.on_tap(dev, mode, down[1], down[2], w, h)
                        down = None
                        state = None

    def on_tap(self, dev, mode, tx, ty, w, h):
        if mode == "tui":
            if tx < CORNER * w and ty < CORNER * h:
                self.press(["ESC"])
                return
            scr = tui.read_vcsa()
            if scr:
                col = min(scr.cols - 1, int(tx / w * scr.cols))
                row = min(scr.rows - 1, int(ty / h * scr.rows))
                self.press(tui.tap_keys(scr, col, row))
        elif mode == "game" and self.session:
            if not self.ensure_menu():
                return
            sx = tx / w * self.overlay.width
            sy = ty / h * self.overlay.height
            if self.menu.is_open:
                self.menu.tap(sx, sy)
                if not self.menu.is_open:
                    self.grab(dev, False)
            else:
                # Touch-Eingaben gehören jetzt dem Menü, nicht dem Spiel
                self.grab(dev, True)
                self.menu.open(self.session)


def main():
    from evdev import InputDevice, UInput, ecodes as e, list_devices

    keys = {"UP": e.KEY_UP, "DOWN": e.KEY_DOWN, "LEFT": e.KEY_LEFT, "RIGHT": e.KEY_RIGHT,
            "ENTER": e.KEY_ENTER, "ESC": e.KEY_ESC, "SPACE": e.KEY_SPACE, "TAB": e.KEY_TAB}
    ui = UInput({e.EV_KEY: list(keys.values())}, name="retropi-touch-keys")
    daemon = TouchDaemon(e, ui, keys)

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

    log("touchd: gestartet, warte auf '%s'" % DEVICE_NAME)
    while True:
        dev = find_device()
        if not dev:
            daemon.check_game()
            time.sleep(2)
            continue
        log("touchd: nutze %s" % dev.path)
        daemon.grabbed = False
        try:
            daemon.run(dev)
        except OSError as err:
            log("touchd: Gerät weg (%s), suche neu" % err)
            time.sleep(1)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(0)
