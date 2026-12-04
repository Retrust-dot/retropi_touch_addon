# -*- coding: utf-8 -*-
"""Zeichnet das Spielmenü (Karte, die von unten hereinfährt) mit PIL."""

from PIL import Image, ImageDraw, ImageFont

FONT_DIR = "/usr/share/fonts/truetype/dejavu/"
SS = 2                      # intern doppelt so groß zeichnen, dann verkleinern (glatte Kanten)
DESIGN_W = 966.0            # Entwurfsbreite, alles wird darauf bezogen

# Farben
C_CARD_TOP = (22, 28, 40, 242)
C_CARD_BOTTOM = (14, 18, 27, 242)
C_BORDER = (255, 255, 255, 38)
C_DIVIDER = (42, 50, 64, 255)
C_TEXT = (240, 242, 246, 255)
C_DIM = (150, 158, 170, 255)
C_BADGE_BG = (30, 38, 51, 255)
C_BADGE_BORDER = (74, 85, 104, 255)
C_BTN_TOP = (36, 44, 62, 255)
C_BTN_BOTTOM = (26, 32, 46, 255)
C_BTN_BORDER = (64, 74, 96, 255)
C_ICON_BLUE = (120, 170, 255, 255)
C_GREEN_TOP = (22, 196, 140, 255)
C_GREEN_BOTTOM = (12, 150, 106, 255)
C_GREEN_BORDER = (60, 220, 165, 255)
C_RED_BG = (62, 20, 34, 255)
C_RED_BORDER = (140, 42, 62, 255)
C_RED_TEXT = (240, 130, 150, 255)
C_RED_CONFIRM = (190, 40, 62, 255)
C_TRACK = (44, 52, 66, 255)
C_VOL_TOP = (100, 205, 255, 255)
C_VOL_BOTTOM = (40, 150, 240, 255)
C_BRI_TOP = (255, 214, 90, 255)
C_BRI_BOTTOM = (245, 170, 20, 255)
C_OK = (110, 220, 150, 255)


def _font(size, bold=False):
    name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    try:
        return ImageFont.truetype(FONT_DIR + name, max(6, int(size)))
    except OSError:
        return ImageFont.load_default()


def _text_size(draw, text, font):
    try:
        l, t, r, b = draw.textbbox((0, 0), text, font=font)
        return r - l, b - t, l, t
    except AttributeError:             # altes PIL (Buster)
        w, h = draw.textsize(text, font=font)
        return w, h, 0, 0


def _fit(draw, text, font, width):
    if _text_size(draw, text, font)[0] <= width:
        return text
    while text and _text_size(draw, text + "…", font)[0] > width:
        text = text[:-1]
    return text + "…"


def _gradient(size, top, bottom):
    w, h = size
    g = Image.new("RGBA", (1, max(1, h)))
    for y in range(h):
        t = y / float(max(1, h - 1))
        g.putpixel((0, y), tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(4)))
    return g.resize((max(1, w), max(1, h)))


def _rounded_mask(size, radius):
    m = Image.new("L", size, 0)
    d = ImageDraw.Draw(m)
    try:
        d.rounded_rectangle((0, 0, size[0] - 1, size[1] - 1), radius=radius, fill=255)
    except AttributeError:
        # PIL ohne rounded_rectangle
        r = radius
        d.rectangle((r, 0, size[0] - 1 - r, size[1] - 1), fill=255)
        d.rectangle((0, r, size[0] - 1, size[1] - 1 - r), fill=255)
        for cx, cy in ((r, r), (size[0] - 1 - r, r), (r, size[1] - 1 - r), (size[0] - 1 - r, size[1] - 1 - r)):
            d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=255)
    return m


def _box(img, rect, radius, fill_top, fill_bottom=None, border=None, border_w=1):
    """Abgerundetes Rechteck mit senkrechtem Farbverlauf und Rand."""
    x, y, w, h = [int(round(v)) for v in rect]
    if w <= 0 or h <= 0:
        return
    if border:
        bm = _rounded_mask((w, h), radius)
        layer = Image.new("RGBA", (w, h), border)
        img.alpha_composite(Image.composite(layer, Image.new("RGBA", (w, h), (0, 0, 0, 0)), bm), (x, y))
        x, y, w, h = x + border_w, y + border_w, w - 2 * border_w, h - 2 * border_w
        radius = max(0, radius - border_w)
    fill = _gradient((w, h), fill_top, fill_bottom or fill_top)
    m = _rounded_mask((w, h), radius)
    img.alpha_composite(Image.composite(fill, Image.new("RGBA", (w, h), (0, 0, 0, 0)), m), (x, y))


# ------------------------------------------------------------------ Symbole

def _icon(d, kind, cx, cy, s, color):
    """Einfache Strich-Symbole, s = Größe (Breite) in Pixeln."""
    lw = max(2, int(s * 0.11))
    h = s / 2.0
    if kind in ("download", "upload"):
        # Ablage
        d.line([(cx - h, cy + h * 0.2), (cx - h, cy + h), (cx + h, cy + h), (cx + h, cy + h * 0.2)], fill=color, width=lw)
        top, bottom = cy - h, cy + h * 0.45
        d.line([(cx, top), (cx, bottom)], fill=color, width=lw)
        if kind == "download":
            d.line([(cx - h * 0.55, bottom - h * 0.55), (cx, bottom), (cx + h * 0.55, bottom - h * 0.55)], fill=color, width=lw)
        else:
            d.line([(cx - h * 0.55, top + h * 0.55), (cx, top), (cx + h * 0.55, top + h * 0.55)], fill=color, width=lw)
    elif kind == "play":
        d.polygon([(cx - h * 0.6, cy - h * 0.8), (cx - h * 0.6, cy + h * 0.8), (cx + h * 0.8, cy)], fill=color)
    elif kind == "x":
        k = h * 0.65
        d.line([(cx - k, cy - k), (cx + k, cy + k)], fill=color, width=lw)
        d.line([(cx - k, cy + k), (cx + k, cy - k)], fill=color, width=lw)
    elif kind == "speaker":
        d.polygon([(cx - h, cy - h * 0.35), (cx - h * 0.45, cy - h * 0.35), (cx + h * 0.05, cy - h * 0.8),
                   (cx + h * 0.05, cy + h * 0.8), (cx - h * 0.45, cy + h * 0.35), (cx - h, cy + h * 0.35)], fill=color)
        for r in (h * 0.45, h * 0.85):
            d.arc((cx + h * 0.05 - r, cy - r, cx + h * 0.05 + r, cy + r), -45, 45, fill=color, width=max(1, lw - 1))
    elif kind == "sun":
        r = h * 0.38
        d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=color, width=max(1, lw - 1))
        import math
        for i in range(8):
            a = i * math.pi / 4
            d.line([(cx + math.cos(a) * h * 0.62, cy + math.sin(a) * h * 0.62),
                    (cx + math.cos(a) * h * 0.95, cy + math.sin(a) * h * 0.95)], fill=color, width=max(1, lw - 1))


class Button:
    def __init__(self, name, rect):
        self.name = name
        self.rect = rect          # (x, y, w, h) im Panel, in Bildschirm-Pixeln

    def hit(self, x, y, grow=6):
        bx, by, bw, bh = self.rect
        return bx - grow <= x < bx + bw + grow and by - grow <= y < by + bh + grow


class Panel:
    """Layout + Zeichnen. Koordinaten der Knöpfe sind relativ zum Panel (Bildschirm-Pixel)."""

    def __init__(self, screen_w, screen_h):
        self.screen_w, self.screen_h = screen_w, screen_h
        self.s = screen_w / DESIGN_W                 # Entwurf -> Bildschirm
        self.margin_x = int(round(24 * self.s))
        self.margin_b = int(round(12 * self.s))
        self.card_w = screen_w - 2 * self.margin_x
        self.card_h = int(round(240 * self.s))
        # das Bild umfasst Karte + Rand unten
        self.w = screen_w
        self.h = self.card_h + self.margin_b
        self.buttons = []
        self.sliders = {}
        self._layout()

    def _u(self, v):
        """Entwurfseinheiten (relativ zur Karte) -> Bildschirm-Pixel relativ zum Panel."""
        return v * self.s

    def _layout(self):
        u = self._u
        mx = self.margin_x
        scale_x = self.card_w / (918 * self.s)     # Karte füllt die Breite
        def X(v):
            return mx + v * self.s * scale_x
        self.X = X
        self.buttons = [
            Button("save", (X(18), u(72), X(306) - X(18), u(70))),
            Button("load", (X(18), u(154), X(306) - X(18), u(70))),
            Button("resume", (X(590), u(72), X(900) - X(590), u(80))),
            Button("quit", (X(590), u(166), X(900) - X(590), u(58))),
        ]
        # Regler: Karte und darin die Spur
        self.sliders = {
            "volume": (X(362), u(72), X(438) - X(362), u(154)),
            "brightness": (X(454), u(72), X(530) - X(454), u(154)),
        }

    def track_rect(self, name):
        x, y, w, h = self.sliders[name]
        tw = self._u(16)
        return (x + (w - tw) / 2, y + self._u(30), tw, self._u(94))

    def button_at(self, x, y):
        for b in self.buttons:
            if b.hit(x, y):
                return b
        return None

    def slider_at(self, x, y):
        for name, (sx, sy, sw, sh) in self.sliders.items():
            if sx - 6 <= x < sx + sw + 6 and sy - 6 <= y < sy + sh + 6:
                return name
        return None

    def slider_value(self, name, y):
        """Wert 0..100 für eine Fingerposition y (relativ zum Panel)."""
        tx, ty, tw, th = self.track_rect(name)
        f = 1.0 - (y - ty) / th
        return int(round(max(0.0, min(1.0, f)) * 100))

    # ------------------------------------------------------------------ zeichnen
    def render(self, state):
        """state: title, system, session, total, message, volume, brightness,
        can_save, confirm_quit, pressed"""
        S = SS
        W, H = self.w * S, self.h * S
        img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        u = lambda v: self._u(v) * S
        X = lambda v: self.X(v) * S
        card = (self.margin_x * S, 0, self.card_w * S, self.card_h * S)

        _box(img, card, u(20), C_CARD_TOP, C_CARD_BOTTOM, C_BORDER, max(1, int(S * 1)))
        d = ImageDraw.Draw(img)

        # Griff
        hw = u(44)
        _box(img, (W / 2 - hw / 2, u(10), hw, u(4)), u(2), (120, 126, 136, 255))

        # Kopfzeile
        f_title = _font(u(21), True)
        f_badge = _font(u(11), True)
        f_time = _font(u(13), True)
        f_small = _font(u(11))
        right_w = u(170)
        sys_text = (state.get("system") or "").upper()
        badge_w = (_text_size(d, sys_text, f_badge)[0] + u(16)) if sys_text else 0
        title = _fit(d, state.get("title", ""), f_title, X(900) - X(18) - right_w - badge_w - u(20))
        tw, th, tl, tt = _text_size(d, title, f_title)
        ty = u(28)
        d.text((X(18) - tl, ty - tt), title, font=f_title, fill=C_TEXT)
        if sys_text:
            bx = X(18) + tw + u(12)
            bh = u(22)
            by = ty + th / 2 - bh / 2
            _box(img, (bx, by, badge_w, bh), u(6), C_BADGE_BG, None, C_BADGE_BORDER, max(1, S))
            sw, sh, sl, st = _text_size(d, sys_text, f_badge)
            d.text((bx + (badge_w - sw) / 2 - sl, by + (bh - sh) / 2 - st), sys_text, font=f_badge, fill=(210, 216, 226, 255))

        msg = state.get("message")
        if msg:
            mw, mh, ml, mt = _text_size(d, msg, f_time)
            d.text((X(900) - mw - ml, u(33) - mt), msg, font=f_time, fill=C_OK)
        else:
            t1 = "Sitzung: %s" % state.get("session", "0:00")
            t2 = "Gesamt: %s" % state.get("total", "0:00")
            w1, h1, l1, tp1 = _text_size(d, t1, f_time)
            w2, h2, l2, tp2 = _text_size(d, t2, f_small)
            d.text((X(900) - w1 - l1, u(26) - tp1), t1, font=f_time, fill=C_TEXT)
            d.text((X(900) - w2 - l2, u(44) - tp2), t2, font=f_small, fill=C_DIM)

        # Trennlinien
        d.rectangle((X(18), u(62), X(900), u(62) + max(1, S)), fill=C_DIVIDER)
        for xv in (323, 573):
            d.rectangle((X(xv), u(72), X(xv) + max(1, S), u(226)), fill=C_DIVIDER)

        pressed = state.get("pressed")
        can_save = state.get("can_save", False)
        f_btn = _font(u(15), True)
        f_big = _font(u(17), True)

        def label(rect, text, font, color, icon, icon_color=None, icon_size=None):
            x, y, w, h = rect
            iw = icon_size or u(18)
            gap = u(10)
            tw2, th2, tl2, tt2 = _text_size(d, text, font)
            total = iw + gap + tw2
            sx = x + (w - total) / 2
            _icon(d, icon, sx + iw / 2, y + h / 2, iw, icon_color or color)
            d.text((sx + iw + gap - tl2, y + (h - th2) / 2 - tt2), text, font=font, fill=color)

        for b in self.buttons:
            rect = tuple(v * S for v in b.rect)
            is_pressed = b.name == pressed
            if b.name in ("save", "load"):
                top, bottom = (C_BTN_TOP, C_BTN_BOTTOM)
                if is_pressed:
                    top, bottom = (60, 76, 108, 255), (46, 58, 84, 255)
                _box(img, rect, u(12), top, bottom, C_BTN_BORDER, max(1, S))
                color = C_TEXT if can_save else (110, 116, 128, 255)
                icon_color = C_ICON_BLUE if can_save else color
                label(rect, "Speichern" if b.name == "save" else "Laden", f_btn, color,
                      "download" if b.name == "save" else "upload", icon_color)
            elif b.name == "resume":
                top, bottom = (C_GREEN_TOP, C_GREEN_BOTTOM)
                if is_pressed:
                    top, bottom = (40, 220, 165, 255), (20, 175, 125, 255)
                # leichter Schein
                glow = (rect[0] - u(4), rect[1] - u(2), rect[2] + u(8), rect[3] + u(8))
                _box(img, glow, u(16), (22, 196, 140, 40))
                _box(img, rect, u(12), top, bottom, C_GREEN_BORDER, max(1, S))
                label(rect, "Weiter", f_big, (255, 255, 255, 255), "play", icon_size=u(16))
            elif b.name == "quit":
                if state.get("confirm_quit"):
                    _box(img, rect, u(12), C_RED_CONFIRM, (160, 30, 50, 255), (230, 90, 110, 255), max(1, S))
                    label(rect, "Wirklich beenden?", f_btn, (255, 255, 255, 255), "x", icon_size=u(14))
                else:
                    bg = (90, 28, 46, 255) if is_pressed else C_RED_BG
                    _box(img, rect, u(12), bg, None, C_RED_BORDER, max(1, S))
                    label(rect, "Beenden", f_btn, C_RED_TEXT, "x", icon_size=u(14))

        # Regler
        f_pct = _font(u(12), True)
        for name, (c_top, c_bottom, icon) in (("volume", (C_VOL_TOP, C_VOL_BOTTOM, "speaker")),
                                               ("brightness", (C_BRI_TOP, C_BRI_BOTTOM, "sun"))):
            rect = tuple(v * S for v in self.sliders[name])
            _box(img, rect, u(14), (20, 26, 38, 255), (16, 21, 31, 255), (52, 60, 76, 255), max(1, S))
            value = state.get(name)
            txt = ("%d%%" % value) if value is not None else "–"
            pw, ph, pl, pt = _text_size(d, txt, f_pct)
            d.text((rect[0] + (rect[2] - pw) / 2 - pl, rect[1] + u(10) - pt), txt, font=f_pct, fill=C_TEXT)
            tx, ty2, tw3, th3 = [v * S for v in self.track_rect(name)]
            _box(img, (tx, ty2, tw3, th3), tw3 / 2, C_TRACK)
            if value is not None and value > 0:
                fh = max(tw3, th3 * value / 100.0)
                _box(img, (tx, ty2 + th3 - fh, tw3, fh), tw3 / 2, c_top, c_bottom)
            _icon(d, icon, rect[0] + rect[2] / 2, rect[1] + u(138), u(14), (200, 206, 216, 255))

        return img.resize((self.w, self.h), Image.LANCZOS if hasattr(Image, "LANCZOS") else Image.ANTIALIAS)
