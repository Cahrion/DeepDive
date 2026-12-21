"""Arayüz simgeleri: PIL ile 4x örneklenip küçültülen, yumuşak kenarlı çizgi simgeler (emoji yerine).
IkonDugme bir tk.Label'dır; `config(fg=...)` simgenin rengini değiştirir (eski emoji düğmeleriyle uyumlu)."""
from __future__ import annotations

import tkinter as tk

from PIL import Image, ImageDraw, ImageTk

_ON = {}
K = 4  # örnekleme katı


def _rgb(h: str):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _ciz(ad: str, boy: int, renk: str) -> Image.Image:
    B = boy * K
    im = Image.new("RGBA", (B, B), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    c = _rgb(renk) + (255,)
    w = max(K, int(B * 0.095))  # çizgi kalınlığı

    def cizgi(p, q):
        d.line([p, q], fill=c, width=w)
        for x, y in (p, q):
            d.ellipse([x - w / 2, y - w / 2, x + w / 2, y + w / 2], fill=c)

    if ad == "mik":
        gx, ust, alt = B * 0.19, B * 0.10, B * 0.60
        d.rounded_rectangle([B / 2 - gx / 1, ust, B / 2 + gx / 1, alt], radius=gx, fill=c)
        d.arc([B * 0.22, B * 0.28, B * 0.78, B * 0.76], 0, 180, fill=c, width=w)
        cizgi((B / 2, B * 0.76), (B / 2, B * 0.88))
        cizgi((B * 0.36, B * 0.89), (B * 0.64, B * 0.89))
    elif ad == "liste":
        for i, (y, son) in enumerate(((0.30, 0.80), (0.50, 0.80), (0.70, 0.56))):
            cizgi((B * 0.20, B * y), (B * son, B * y))
    elif ad == "kapat":
        a, b = B * 0.28, B * 0.72
        cizgi((a, a), (b, b))
        cizgi((a, b), (b, a))
    elif ad == "nokta":
        r = B * 0.22
        d.ellipse([B / 2 - r, B / 2 - r, B / 2 + r, B / 2 + r], fill=c)
    elif ad == "gonder":  # yukarı ok
        cizgi((B / 2, B * 0.78), (B / 2, B * 0.24))
        cizgi((B / 2, B * 0.22), (B * 0.28, B * 0.44))
        cizgi((B / 2, B * 0.22), (B * 0.72, B * 0.44))
    return im.resize((boy, boy), Image.LANCZOS)


def resim(ad: str, boy: int, renk: str) -> ImageTk.PhotoImage:
    anahtar = (ad, boy, renk)
    if anahtar not in _ON:
        _ON[anahtar] = ImageTk.PhotoImage(_ciz(ad, boy, renk))
    return _ON[anahtar]


class IkonDugme(tk.Label):
    def __init__(self, ebeveyn, ad: str, boy: int = 18, renk: str = "#8a909c", **kw):
        self._ad, self._boy, self._renk = ad, boy, renk
        super().__init__(ebeveyn, image=resim(ad, boy, renk), bd=0, **kw)

    def configure(self, cnf=None, **kw):
        if cnf:
            kw.update(cnf)
        if "fg" in kw:
            self._renk = kw.pop("fg")
            kw["image"] = resim(self._ad, self._boy, self._renk)
        return super().configure(**kw) if kw else None

    config = configure
