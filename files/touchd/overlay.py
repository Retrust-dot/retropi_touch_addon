# -*- coding: utf-8 -*-
"""
Bildebene über dem laufenden Spiel (DispmanX des Raspberry Pi, Legacy-Grafiktreiber).

DispmanX setzt die Bilder aller Programme in Ebenen ("layer") übereinander. Unsere Ebene liegt
über RetroArch & Co., so sieht man das Menü, ohne dass der Emulator etwas davon wissen muss.
Mit dem KMS-Treiber (dtoverlay=vc4-kms-v3d) gibt es DispmanX nicht - dann ist available() False.
"""

import ctypes
import ctypes.util
import time

VC_IMAGE_RGBA32 = 15
DISPMANX_PROTECTION_NONE = 0
DISPMANX_NO_ROTATE = 0
DISPMANX_FLAGS_ALPHA_FROM_SOURCE = 0
DISPMANX_FLAGS_ALPHA_FIXED_ALL_PIXELS = 1
ELEMENT_CHANGE_OPACITY = 1 << 1
ELEMENT_CHANGE_DEST_RECT = 1 << 2

LAYER = 20000


class VC_RECT_T(ctypes.Structure):
    _fields_ = [("x", ctypes.c_int32), ("y", ctypes.c_int32),
                ("width", ctypes.c_int32), ("height", ctypes.c_int32)]


class VC_DISPMANX_ALPHA_T(ctypes.Structure):
    _fields_ = [("flags", ctypes.c_int32), ("opacity", ctypes.c_uint32), ("mask", ctypes.c_uint32)]


class DISPMANX_MODEINFO_T(ctypes.Structure):
    _fields_ = [("width", ctypes.c_int32), ("height", ctypes.c_int32), ("transform", ctypes.c_int32),
                ("input_format", ctypes.c_int32), ("display_num", ctypes.c_uint32)]


def _align16(x):
    return (x + 15) & ~15


class _Layer:
    def __init__(self, lib, display, w, h, layer, opacity, fixed_alpha):
        self.lib = lib
        self.display = display
        self.w, self.h = w, h
        self.pitch = _align16(w) * 4
        self.layer = layer
        handle = ctypes.c_uint32()
        self.resource = lib.vc_dispmanx_resource_create(
            VC_IMAGE_RGBA32, w | (self.pitch << 16), h | (_align16(h) << 16), ctypes.byref(handle))
        if not self.resource:
            raise OSError("vc_dispmanx_resource_create fehlgeschlagen")
        self.element = 0
        self.alpha = VC_DISPMANX_ALPHA_T(
            DISPMANX_FLAGS_ALPHA_FIXED_ALL_PIXELS if fixed_alpha else DISPMANX_FLAGS_ALPHA_FROM_SOURCE,
            opacity, 0)

    def write(self, rgba_bytes):
        """rgba_bytes: w*h*4 Bytes (Zeilen ohne Auffüllung)."""
        if self.pitch != self.w * 4:
            row = self.w * 4
            pad = b"\0" * (self.pitch - row)
            rgba_bytes = b"".join(rgba_bytes[i * row:(i + 1) * row] + pad for i in range(self.h))
        buf = ctypes.create_string_buffer(rgba_bytes, len(rgba_bytes))
        rect = VC_RECT_T(0, 0, self.w, self.h)
        self.lib.vc_dispmanx_resource_write_data(self.resource, VC_IMAGE_RGBA32, self.pitch, buf, ctypes.byref(rect))

    def show(self, update, x, y, w=None, h=None):
        dst = VC_RECT_T(x, y, w or self.w, h or self.h)
        src = VC_RECT_T(0, 0, self.w << 16, self.h << 16)
        self.element = self.lib.vc_dispmanx_element_add(
            update, self.display, self.layer, ctypes.byref(dst), self.resource, ctypes.byref(src),
            DISPMANX_PROTECTION_NONE, ctypes.byref(self.alpha), None, DISPMANX_NO_ROTATE)

    def move(self, update, x, y, opacity=255, w=None, h=None):
        if not self.element:
            return
        dst = VC_RECT_T(x, y, w or self.w, h or self.h)
        src = VC_RECT_T(0, 0, self.w << 16, self.h << 16)
        self.lib.vc_dispmanx_element_change_attributes(
            update, self.element, ELEMENT_CHANGE_DEST_RECT | ELEMENT_CHANGE_OPACITY, self.layer,
            opacity, ctypes.byref(dst), ctypes.byref(src), 0, DISPMANX_NO_ROTATE)

    def changed(self, update):
        if self.element:
            self.lib.vc_dispmanx_element_change_source(update, self.element, self.resource)

    def hide(self, update):
        if self.element:
            self.lib.vc_dispmanx_element_remove(update, self.element)
            self.element = 0

    def delete(self):
        if self.resource:
            self.lib.vc_dispmanx_resource_delete(self.resource)
            self.resource = 0


class DispmanxOverlay:
    """Abgedunkelter Hintergrund + Panel, das von unten hereinfährt."""

    def __init__(self):
        self.lib = None
        self.display = 0
        self.width = self.height = 0
        self.dim = None
        self.panel = None
        self.panel_h = 0
        self.visible = False

    @staticmethod
    def _load():
        for path in ("/opt/vc/lib/libbcm_host.so", ctypes.util.find_library("bcm_host") or ""):
            if not path:
                continue
            try:
                return ctypes.CDLL(path)
            except OSError:
                continue
        return None

    def open(self):
        """Verbindet mit dem Bildschirm. False, wenn DispmanX nicht verfügbar ist."""
        lib = self._load()
        if not lib:
            return False
        lib.bcm_host_init()
        for name in ("vc_dispmanx_display_open", "vc_dispmanx_resource_create", "vc_dispmanx_update_start",
                     "vc_dispmanx_element_add"):
            getattr(lib, name).restype = ctypes.c_uint32
        lib.vc_dispmanx_element_change_attributes.argtypes = [
            ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_int32, ctypes.c_uint8,
            ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int32]
        lib.vc_dispmanx_element_add.argtypes = [
            ctypes.c_uint32, ctypes.c_uint32, ctypes.c_int32, ctypes.c_void_p, ctypes.c_uint32,
            ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int32]
        for name in ("vc_dispmanx_element_change_source",):
            getattr(lib, name).argtypes = [ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32]
        for name in ("vc_dispmanx_element_remove",):
            getattr(lib, name).argtypes = [ctypes.c_uint32, ctypes.c_uint32]
        for name in ("vc_dispmanx_resource_delete", "vc_dispmanx_update_submit_sync", "vc_dispmanx_display_close"):
            getattr(lib, name).argtypes = [ctypes.c_uint32]
        lib.vc_dispmanx_display_get_info.argtypes = [ctypes.c_uint32, ctypes.c_void_p]
        lib.vc_dispmanx_display_open.argtypes = [ctypes.c_uint32]
        lib.vc_dispmanx_update_start.argtypes = [ctypes.c_int32]
        lib.vc_dispmanx_resource_create.argtypes = [ctypes.c_int32, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p]
        lib.vc_dispmanx_resource_write_data.argtypes = [
            ctypes.c_uint32, ctypes.c_int32, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p]
        # Hauptdisplay (DPI/LCD), sonst HDMI
        for dev in (0, 2, 4, 5, 7):
            display = lib.vc_dispmanx_display_open(dev)
            if display:
                info = DISPMANX_MODEINFO_T()
                if lib.vc_dispmanx_display_get_info(display, ctypes.byref(info)) == 0 and info.width > 0:
                    self.lib, self.display = lib, display
                    self.width, self.height = info.width, info.height
                    return True
                lib.vc_dispmanx_display_close(display)
        return False

    def _update(self, fn):
        upd = self.lib.vc_dispmanx_update_start(10)
        fn(upd)
        self.lib.vc_dispmanx_update_submit_sync(upd)

    def show(self, panel_img, duration=0.18):
        """Panel einblenden (von unten hereinfahren), Hintergrund abdunkeln."""
        if self.visible:
            self.update_panel(panel_img)
            return
        w, h = panel_img.size
        self.panel_h = h
        self.dim = _Layer(self.lib, self.display, 16, 16, LAYER, 0, True)
        self.dim.write(b"\0\0\0\xff" * 256)
        self.panel = _Layer(self.lib, self.display, w, h, LAYER + 1, 255, False)
        self.panel.write(panel_img.tobytes())
        self._update(lambda u: (self.dim.show(u, 0, 0, self.width, self.height),
                                self.panel.show(u, 0, self.height)))
        self.visible = True
        self._animate(0.0, 1.0, duration)

    def _animate(self, a, b, duration):
        steps = max(1, int(duration / 0.02))
        for i in range(1, steps + 1):
            t = a + (b - a) * i / steps
            t2 = 1 - (1 - t) ** 3   # ease-out
            y = int(self.height - self.panel_h * t2)
            self._update(lambda u: (self.dim.move(u, 0, 0, int(140 * t), self.width, self.height),
                                    self.panel.move(u, 0, y)))
            time.sleep(0.015)

    def update_panel(self, panel_img):
        if not self.visible:
            return
        self.panel.write(panel_img.tobytes())
        self._update(self.panel.changed)

    def hide(self, duration=0.15):
        if not self.visible:
            return
        self._animate(1.0, 0.0, duration)
        self._update(lambda u: (self.dim.hide(u), self.panel.hide(u)))
        self.dim.delete()
        self.panel.delete()
        self.dim = self.panel = None
        self.visible = False

    def panel_top(self):
        return self.height - self.panel_h


class ImageOverlay:
    """Ersatz für Tests ohne Pi: zeichnet in ein Bild (screen.png)."""

    def __init__(self, w=800, h=480, background=None):
        self.width, self.height = w, h
        self.background = background
        self.visible = False
        self.panel_h = 0
        self.frame = None

    def open(self):
        return True

    def _compose(self, panel_img):
        from PIL import Image
        bg = (self.background or Image.new("RGBA", (self.width, self.height), (40, 90, 160, 255))).copy()
        bg = Image.alpha_composite(bg, Image.new("RGBA", bg.size, (0, 0, 0, 140)))
        bg.alpha_composite(panel_img, (0, self.height - panel_img.size[1]))
        self.frame = bg

    def show(self, panel_img, duration=0):
        self.panel_h = panel_img.size[1]
        self.visible = True
        self._compose(panel_img)

    def update_panel(self, panel_img):
        if self.visible:
            self._compose(panel_img)

    def hide(self, duration=0):
        self.visible = False
        self.frame = None

    def panel_top(self):
        return self.height - self.panel_h
