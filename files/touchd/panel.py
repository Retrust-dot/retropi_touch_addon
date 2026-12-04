# -*- coding: utf-8 -*-
"""Zeichnet das Spielmenü (Panel, das von unten hereinfährt) mit PIL."""

from PIL import Image, ImageDraw, ImageFont

FONT_DIR = "/usr/share/fonts/truetype/dejavu/"

COL_BG = (22, 26, 32, 238)
COL_LINE = (255, 255, 255, 40)
COL_TEXT = (240, 240, 240, 255)
COL_DIM = (160, 168, 178, 255)
COL_BTN = (58, 63, 70, 255)
COL_BTN_PRESSED = (80, 128, 192, 255)
COL_GREEN = (46, 125, 50, 255)
COL_RED = (176, 48, 48, 255)
COL_ORANGE = (214, 120, 20, 255)
COL_ACCENT = (80, 128, 192, 255)


def _font(size, bold=False):
    name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    try:
        return ImageFont.truetype(FONT_DIR + name, size)
    except OSError:
        return ImageFont.load_default()


def _text_size(draw, text, font):
    try:
        l, t, r, b = draw.textbbox((0, 0), text, font=font)
        return r - l, b - t
    except AttributeError:             # altes PIL (Buster)
        return draw.textsize(text, font=font)


def _fit(draw, text, font, width):
    """Text kürzen, bis er passt."""
    if _text_size(draw, text, font)[0] <= width:
        return text
    while text and _text_size(draw, text + "…", font)[0] > width:
        text = text[:-1]
    return text + "…"


class Button:
    def __init__(self, name, rect, label, color):
        self.name = name
        self.rect = rect          # (x, y, w, h) im Panel
        self.label = label
        self.color = color

    def hit(self, x, y, grow=6):
        bx, by, bw, bh = self.rect
        return bx - grow <= x < bx + bw + grow and by - grow <= y < by + bh + grow


class Panel:
    """Layout + Zeichnen. Koordinaten der Knöpfe sind relativ zum Panel."""

    def __init__(self, screen_w, screen_h):
        self.w = screen_w
        self.h = int(round(min(screen_h * 0.62, 300) if screen_h >= 400 else screen_h * 0.8))
        self.scale = self.h / 300.0
        s = self.scale
        self.f_title = _font(int(26 * s), True)
        self.f_info = _font(int(17 * s))
        self.f_btn = _font(int(20 * s), True)
        self.f_small = _font(int(15 * s))
        self.buttons = []

    def layout(self, can_save):
        s = self.scale
        m = int(14 * s)
        gap = int(10 * s)
        y_btn = int(96 * s)
        h_btn = int(70 * s)
        names = [("resume", "Weiter", COL_GREEN)]
        if can_save:
            names += [("save", "Speichern", COL_BTN), ("load", "Laden", COL_BTN)]
        names += [("quit", "Beenden", COL_RED)]
        bw = (self.w - 2 * m - gap * (len(names) - 1)) / len(names)
        self.buttons = []
        for i, (n, l, c) in enumerate(names):
            self.buttons.append(Button(n, (int(m + i * (bw + gap)), y_btn, int(bw), h_btn), l, c))

        # Regler: Lautstärke und Helligkeit nebeneinander
        y_ctl = y_btn + h_btn + int(22 * s)
        h_ctl = self.h - y_ctl - m
        half = (self.w - 2 * m - gap) / 2
        sq = h_ctl
        for i, (n, label) in enumerate((("vol", "Lautstärke"), ("bri", "Helligkeit"))):
            x0 = int(m + i * (half + gap))
            self.buttons.append(Button(n + "-", (x0, y_ctl, sq, h_ctl), "−", COL_BTN))
            self.buttons.append(Button(n + "+", (int(x0 + half - sq), y_ctl, sq, h_ctl), "+", COL_BTN))
        self.ctl_y = y_ctl
        self.ctl_h = h_ctl
        self.ctl_half = half
        self.margin = m
        self.gap = gap

    def button_at(self, x, y):
        for b in self.buttons:
            if b.hit(x, y):
                return b
        return None

    def render(self, state):
        """state: dict mit title, system, session, total, message, volume, brightness,
        can_save, confirm_quit, pressed (Knopfname)"""
        self.layout(state.get("can_save", False))
        img = Image.new("RGBA", (self.w, self.h), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        s = self.scale
        m = self.margin
        r = int(18 * s)

        # Hintergrund mit runden Ecken oben
        try:
            d.rounded_rectangle((0, 0, self.w - 1, self.h + r), radius=r, fill=COL_BG)
        except AttributeError:
            d.rectangle((0, 0, self.w - 1, self.h), fill=COL_BG)
        # Griff
        gw = int(60 * s)
        d.rectangle(((self.w - gw) // 2, int(6 * s), (self.w + gw) // 2, int(10 * s)), fill=(110, 115, 122, 255))

        # Titel und System
        sys_text = state.get("system", "").upper()
        sw = _text_size(d, sys_text, self.f_small)[0] if sys_text else 0
        title = _fit(d, state.get("title", ""), self.f_title, self.w - 2 * m - sw - int(20 * s))
        d.text((m, int(18 * s)), title, font=self.f_title, fill=COL_TEXT)
        if sys_text:
            d.text((self.w - m - sw, int(26 * s)), sys_text, font=self.f_small, fill=COL_DIM)

        # Spielzeit oder Meldung
        msg = state.get("message")
        if msg:
            d.text((m, int(58 * s)), msg, font=self.f_info, fill=(120, 200, 120, 255))
        else:
            info = "Diese Sitzung  %s      Insgesamt  %s" % (state.get("session", "0:00"), state.get("total", "0:00"))
            d.text((m, int(58 * s)), info, font=self.f_info, fill=COL_DIM)

        # Knöpfe
        pressed = state.get("pressed")
        for b in self.buttons:
            x, y, w, h = b.rect
            color = b.color
            label = b.label
            if b.name == "quit" and state.get("confirm_quit"):
                color = COL_ORANGE
                label = "Wirklich?"
            if b.name == pressed:
                color = COL_BTN_PRESSED
            try:
                d.rounded_rectangle((x, y, x + w, y + h), radius=int(10 * s), fill=color)
            except AttributeError:
                d.rectangle((x, y, x + w, y + h), fill=color)
            font = self.f_btn if len(label) > 1 else _font(int(30 * s), True)
            tw, th = _text_size(d, label, font)
            d.text((x + (w - tw) / 2, y + (h - th) / 2 - int(3 * s)), label, font=font, fill=COL_TEXT)

        # Regler-Balken
        for i, (key, label) in enumerate((("volume", "Lautstärke"), ("brightness", "Helligkeit"))):
            x0 = m + i * (self.ctl_half + self.gap)
            bx = x0 + self.ctl_h + int(10 * s)
            bw = self.ctl_half - 2 * self.ctl_h - int(20 * s)
            value = state.get(key)
            text = label + ("  %d %%" % value if value is not None else "  –")
            tw, th = _text_size(d, text, self.f_small)
            d.text((bx + (bw - tw) / 2, self.ctl_y - int(2 * s)), text, font=self.f_small, fill=COL_DIM)
            by = self.ctl_y + self.ctl_h * 0.55
            bh = max(4, int(8 * s))
            d.rectangle((bx, by, bx + bw, by + bh), fill=(62, 68, 76, 255))
            if value is not None:
                d.rectangle((bx, by, bx + bw * max(0, min(100, value)) / 100.0, by + bh), fill=COL_ACCENT)

        return img
