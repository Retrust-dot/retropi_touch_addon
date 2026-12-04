# -*- coding: utf-8 -*-
"""Das Spielmenü: öffnen/schließen, Knöpfe, Spielzeit."""

import time

import system
from panel import Panel

DAEMON_START = time.time()


class Session:
    """Ein laufendes Spiel: Sitzungsdauer ohne die Zeit im Menü, Gesamtzeit."""

    def __init__(self, game, playtime):
        self.game = game
        self.playtime = playtime
        self.paused_total = 0.0
        self.paused_since = None
        self.last_flush = time.time()
        # ab Spielstart zählen - aber nicht doppelt, falls der Dienst mitten im Spiel neu startet
        self.counted_until = max(game.started, DAEMON_START)

    def pause(self, on):
        now = time.time()
        if on and self.paused_since is None:
            self.flush(now)
            self.paused_since = now
        elif not on and self.paused_since is not None:
            self.paused_total += now - self.paused_since
            self.paused_since = None
            self.counted_until = now

    def session_seconds(self, now=None):
        now = now or time.time()
        paused = self.paused_total + ((now - self.paused_since) if self.paused_since else 0)
        return max(0, now - self.game.started - paused)

    def flush(self, now=None):
        """Gespielte Zeit seit dem letzten Mal zur Gesamtzeit addieren."""
        now = now or time.time()
        if self.paused_since is None and now > self.counted_until:
            self.playtime.add(self.game.rom, now - self.counted_until)
            self.playtime.save()
        self.counted_until = now
        self.last_flush = now

    def total_seconds(self, now=None):
        now = now or time.time()
        pending = (now - self.counted_until) if self.paused_since is None else 0
        return self.playtime.total(self.game.rom) + max(0, pending)


class InGameMenu:
    def __init__(self, overlay):
        self.overlay = overlay
        self.panel = None
        self.session = None
        self.is_open = False
        self.confirm_until = 0
        self.message = None
        self.message_until = 0
        self.pressed = None
        self.pressed_until = 0
        self.volume = None
        self.brightness = None
        self.brightness_changed = False
        self.last_render_sec = -1
        self.drag_slider = None
        self.last_drag_apply = 0

    # ---------------------------------------------------------------- state
    def _state(self):
        now = time.time()
        g = self.session.game
        return {
            "title": g.title,
            "system": g.system,
            "session": system.fmt_duration(self.session.session_seconds(now)),
            "total": system.fmt_duration(self.session.total_seconds(now)),
            "message": self.message if now < self.message_until else None,
            "volume": self.volume,
            "brightness": self.brightness,
            "can_save": g.is_retroarch,
            "confirm_quit": now < self.confirm_until,
            "pressed": self.pressed if now < self.pressed_until else None,
        }

    def _render(self):
        return self.panel.render(self._state())

    def _refresh(self):
        if self.is_open:
            self.overlay.update_panel(self._render())

    # ---------------------------------------------------------------- open / close
    def open(self, session):
        if self.is_open:
            return
        self.session = session
        if not self.panel:
            self.panel = Panel(self.overlay.width, self.overlay.height)
        g = session.game

        # Spiel anhalten
        if g.is_retroarch:
            system.ra_set_pause(True)
        else:
            system.pause_process(g, True)
        session.pause(True)

        self.volume = system.get_volume()
        self.brightness = system.get_brightness()
        self.brightness_changed = False
        self.confirm_until = 0
        self.message = None
        self.is_open = True
        self.overlay.show(self._render())

    def close(self, resume=True):
        if not self.is_open:
            return
        self.is_open = False
        self.overlay.hide()
        g = self.session.game
        if resume:
            if g.is_retroarch:
                system.ra_set_pause(False)
            else:
                system.pause_process(g, False)
        self.session.pause(False)
        if self.brightness_changed:
            system.save_brightness(self.brightness)
            self.brightness_changed = False

    # ---------------------------------------------------------------- input
    def touch_down(self, x, y):
        """Finger aufgesetzt. True, wenn ein Regler gegriffen wurde (dann folgen touch_move/touch_up)."""
        if not self.is_open:
            return False
        top = self.overlay.panel_top()
        name = self.panel.slider_at(x, y - top)
        if not name:
            return False
        self.drag_slider = name
        self.last_drag_apply = 0
        self.touch_move(x, y)
        return True

    def touch_move(self, x, y, final=False):
        if not self.drag_slider:
            return
        value = self.panel.slider_value(self.drag_slider, y - self.overlay.panel_top())
        if self.drag_slider == "volume":
            self.volume = value
        else:
            self.brightness = max(5, value)
        # amixer / PWM nicht bei jedem Pixel aufrufen
        now = time.time()
        if final or now - self.last_drag_apply >= 0.08:
            self.last_drag_apply = now
            if self.drag_slider == "volume":
                system.set_volume(self.volume)
            elif system.set_brightness_live(self.brightness):
                self.brightness_changed = True
        self._refresh()

    def touch_up(self, x, y):
        if self.drag_slider:
            self.touch_move(x, y, final=True)
            self.drag_slider = None

    def tap(self, x, y):
        """x, y in Bildschirm-Pixeln."""
        if not self.is_open:
            return
        top = self.overlay.panel_top()
        if y < top:
            # neben das Menü getippt: weiterspielen
            self.close()
            return
        b = self.panel.button_at(x, y - top)
        if not b:
            return
        self.pressed = b.name
        self.pressed_until = time.time() + 0.15
        self.action(b.name)

    def action(self, name):
        g = self.session.game
        if name == "resume":
            self.close()
        elif name == "save":
            if not g.is_retroarch:
                self._message("Speichern geht nur bei RetroArch")
                return
            ok = system.ra_command("SAVE_STATE")
            self._message("Spielstand gespeichert" if ok else "Speichern nicht möglich")
        elif name == "load":
            if not g.is_retroarch:
                self._message("Laden geht nur bei RetroArch")
                return
            if system.ra_command("LOAD_STATE"):
                self.close()
            else:
                self._message("Laden nicht möglich")
        elif name == "quit":
            if time.time() < self.confirm_until:
                self.is_open = False
                self.overlay.hide()
                self.session.pause(False)
                self.session.flush()
                if self.brightness_changed:
                    system.save_brightness(self.brightness)
                    self.brightness_changed = False
                system.quit_game(g)
                return
            self.confirm_until = time.time() + 3
            self._refresh()

    def _message(self, text):
        self.message = text
        self.message_until = time.time() + 2.5
        self._refresh()

    def tick(self):
        """Einmal pro Durchlauf: Uhr, abgelaufene Hinweise, gedrückte Knöpfe."""
        if not self.is_open:
            return
        sec = int(time.time() * 4)
        if sec != self.last_render_sec:
            self.last_render_sec = sec
            self._refresh()
