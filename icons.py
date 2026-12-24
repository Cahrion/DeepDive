"""Interface icons: smooth line icons drawn with PIL at 4x and scaled down (instead of emoji).
IconButton is a tk.Label; `config(fg=...)` recolors the icon (compatible with plain text buttons)."""
from __future__ import annotations

import math
import tkinter as tk

from PIL import Image, ImageDraw, ImageTk

_CACHE = {}
K = 4  # supersampling factor


def _rgb(h: str):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _draw(name: str, size: int, color: str) -> Image.Image:
    B = size * K
    im = Image.new("RGBA", (B, B), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    c = _rgb(color) + (255,)
    w = max(K, int(B * 0.095))  # stroke width

    def line(p, q):
        d.line([p, q], fill=c, width=w)
        for x, y in (p, q):
            d.ellipse([x - w / 2, y - w / 2, x + w / 2, y + w / 2], fill=c)

    if name == "mic":
        hw, top, bottom = B * 0.19, B * 0.10, B * 0.60
        d.rounded_rectangle([B / 2 - hw, top, B / 2 + hw, bottom], radius=hw, fill=c)
        d.arc([B * 0.22, B * 0.28, B * 0.78, B * 0.76], 0, 180, fill=c, width=w)
        line((B / 2, B * 0.76), (B / 2, B * 0.88))
        line((B * 0.36, B * 0.89), (B * 0.64, B * 0.89))
    elif name == "list":
        for y, end in ((0.30, 0.80), (0.50, 0.80), (0.70, 0.56)):
            line((B * 0.20, B * y), (B * end, B * y))
    elif name == "close":
        a, b = B * 0.28, B * 0.72
        line((a, a), (b, b))
        line((a, b), (b, a))
    elif name == "dot":
        r = B * 0.22
        d.ellipse([B / 2 - r, B / 2 - r, B / 2 + r, B / 2 + r], fill=c)
    elif name == "send":  # up arrow
        line((B / 2, B * 0.78), (B / 2, B * 0.24))
        line((B / 2, B * 0.22), (B * 0.28, B * 0.44))
        line((B / 2, B * 0.22), (B * 0.72, B * 0.44))
    elif name == "globe":
        r = B * 0.36
        d.ellipse([B / 2 - r, B / 2 - r, B / 2 + r, B / 2 + r], outline=c, width=w)
        d.ellipse([B / 2 - r * 0.42, B / 2 - r, B / 2 + r * 0.42, B / 2 + r], outline=c, width=w)
        line((B / 2 - r, B / 2), (B / 2 + r, B / 2))
    elif name == "gear":
        q, r = B / 2, B * 0.27
        for i in range(8):
            x, y = math.cos(i * math.pi / 4), math.sin(i * math.pi / 4)
            line((q + x * r, q + y * r), (q + x * B * 0.38, q + y * B * 0.38))
        d.ellipse([q - r, q - r, q + r, q + r], outline=c, width=w)
        d.ellipse([q - B * 0.08, q - B * 0.08, q + B * 0.08, q + B * 0.08], fill=c)
    elif name == "check":
        line((B * 0.20, B * 0.52), (B * 0.42, B * 0.73))
        line((B * 0.42, B * 0.73), (B * 0.80, B * 0.28))
    elif name == "copy":
        d.rounded_rectangle([B * 0.36, B * 0.36, B * 0.86, B * 0.86], radius=B * 0.1, outline=c, width=w)
        line((B * 0.18, B * 0.60), (B * 0.18, B * 0.22))
        line((B * 0.20, B * 0.18), (B * 0.60, B * 0.18))
    elif name == "clock":
        d.ellipse([B * 0.14, B * 0.14, B * 0.86, B * 0.86], outline=c, width=w)
        line((B / 2, B / 2), (B / 2, B * 0.30))
        line((B / 2, B / 2), (B * 0.64, B * 0.58))
    elif name == "spark":  # suggestion
        q = B / 2
        d.polygon([(q, B * 0.08), (B * 0.60, B * 0.40), (B * 0.92, q), (B * 0.60, B * 0.60), (q, B * 0.92),
                   (B * 0.40, B * 0.60), (B * 0.08, q), (B * 0.40, B * 0.40)], fill=c)
    return im.resize((size, size), Image.LANCZOS)


def image(name: str, size: int, color: str) -> ImageTk.PhotoImage:
    key = (name, size, color)
    if key not in _CACHE:
        _CACHE[key] = ImageTk.PhotoImage(_draw(name, size, color))
    return _CACHE[key]


class IconButton(tk.Label):
    def __init__(self, parent, name: str, size: int = 18, color: str = "#8a909c", **kw):
        self._icon, self._size, self._color = name, size, color
        super().__init__(parent, image=image(name, size, color), bd=0, **kw)

    def configure(self, cnf=None, **kw):
        if cnf:
            kw.update(cnf)
        if "fg" in kw:
            self._color = kw.pop("fg")
            kw["image"] = image(self._icon, self._size, self._color)
        return super().configure(**kw) if kw else None

    config = configure
