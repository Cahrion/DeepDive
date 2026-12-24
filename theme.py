"""Look of DeepDive in one place: light/dark palette (follows Windows) and smooth shapes drawn with PIL.

Tk draws jagged edges, so cards, buttons and the voice wave are drawn larger with PIL and scaled down.
DEEPDIVE_THEME=light|dark overrides the Windows setting; it is read once, when DeepDive starts."""
from __future__ import annotations

import ctypes
import math
import os
import tkinter as tk
import tkinter.font as tkfont

from PIL import Image, ImageDraw, ImageTk

DARK = dict(KEY="#010102", BG="#131316", SURFACE="#17171b", RAISED="#26262c", HOVER="#31313a", EDGE="#2f2f37",
            TEXT="#ededf0", SOFT="#cfd3dc", MUTED="#8f8f9a", DISABLED="#5c5c66", GREEN="#7fd48b", YELLOW="#e8b86a",
            RED="#ff7a8a", BLUE="#86b4ff", ACCENT="#e0703f", ACCENT_HOVER="#f08550", WAVE="#ffc08f", DRY_BG="#3a2f1a")
# the key color is close to the light surface, so the smoothed edges do not get a dark rim
LIGHT = dict(KEY="#e9e7e4", BG="#f6f4f1", SURFACE="#fdfcfa", RAISED="#efebe5", HOVER="#e4dfd7", EDGE="#d6d1c9",
             TEXT="#1d1d21", SOFT="#3a3a42", MUTED="#6c6a72", DISABLED="#aaa6a0", GREEN="#23824a", YELLOW="#9a6400",
             RED="#c9304a", BLUE="#2b5fc4", ACCENT="#d1602e", ACCENT_HOVER="#b9501f", WAVE="#c9531f", DRY_BG="#f5e3bd")


def is_light() -> bool:
    forced = os.environ.get("DEEPDIVE_THEME", "").lower()
    if forced in ("light", "dark"):
        return forced == "light"
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
            return bool(winreg.QueryValueEx(k, "AppsUseLightTheme")[0])
    except OSError:
        return False


IS_LIGHT = is_light()
P = LIGHT if IS_LIGHT else DARK
KEY, BG, SURFACE, RAISED, HOVER, EDGE = (P[k] for k in ("KEY", "BG", "SURFACE", "RAISED", "HOVER", "EDGE"))
TEXT, SOFT, MUTED, DISABLED = (P[k] for k in ("TEXT", "SOFT", "MUTED", "DISABLED"))
GREEN, YELLOW, RED, BLUE = (P[k] for k in ("GREEN", "YELLOW", "RED", "BLUE"))
ACCENT, ACCENT_HOVER, WAVE, DRY_BG = (P[k] for k in ("ACCENT", "ACCENT_HOVER", "WAVE", "DRY_BG"))


def mix(a: str, b: str, t: float) -> str:
    a, b = [tuple(int(x[i:i + 2], 16) for i in (1, 3, 5)) for x in (a, b)]
    return "#%02x%02x%02x" % tuple(round(p + (q - p) * t) for p, q in zip(a, b))


def card(w: float, h: float, r: float, fill: str = SURFACE, edge: str = EDGE, bg: str = KEY, edge_w: float = 1,
         k: int = 2) -> Image.Image:
    """Rounded rectangle with smooth corners on a plain background."""
    w, h = max(2, round(w)), max(2, round(h))
    im = Image.new("RGB", (w * k, h * k), bg)
    r = min(r, w / 2, h / 2)
    ImageDraw.Draw(im).rounded_rectangle((0, 0, w * k - 1, h * k - 1), r * k, fill=fill, outline=edge,
                                         width=max(1, round(edge_w * k)))
    return im.reduce(k)


def wave(bars: list[float], listening: bool, w: int, h: int, bg: str = SURFACE, gap: int = 38, k: int = 2) -> Image.Image:
    """The voice wave: bars[0] is next to the logo, mirrored to both sides; colors fade toward the ends."""
    im = Image.new("RGB", (w * k, h * k), bg)
    d = ImageDraw.Draw(im)
    cx, cy, n = w * k / 2, h * k / 2, len(bars)
    for i, v in enumerate(bars):
        off = (gap + i * 8) * k
        if off > cx - 3 * k:
            break
        half = (2 + min(1.0, v) * (h / 2 - 3)) * k
        color = mix(mix(WAVE, ACCENT, i / n), bg, 0.65 * (i / n) ** 1.5)
        if not listening:
            color = mix(color, bg, 0.55 * (1 - min(1.0, v / 0.4)))
        for x in ((cx - off, cx + off) if off else (cx,)):
            d.rounded_rectangle((x - 2 * k, cy - half, x + 2 * k, cy + half), 2 * k, fill=color)
    return im.reduce(k)


def move_bars(bars: list[float], levels: list[float], listening: bool, t: float):
    """Next frame of the wave: sound leaves the logo and travels outward; fast up, soft down."""
    n, recent = len(bars), levels[::-1]
    for i in range(n):
        if listening:
            idle = 0.07 + 0.05 * math.sin(t * 2.6 - i * 0.55)  # quiet: slow breathing, so it never looks frozen
            texture = 0.72 + 0.28 * math.sin(i * 2.4 + t * 7)  # neighbours differ, so loud speech is not a solid block
            goal = max(idle, recent[min(i, len(recent) - 1)] * (1 - 0.6 * i / n) * texture)
        else:
            goal = 0.10 + 0.32 * max(0.0, math.sin(t * 5.5 - i * 0.6)) ** 3
        bars[i] += (goal - bars[i]) * (0.55 if goal > bars[i] else 0.18)


def fit(font: tkfont.Font, text: str, width: float) -> str:
    """Shortens the text with … so that it fits the width."""
    if font.measure(text) <= width:
        return text
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if font.measure(text[:mid].rstrip() + "…") <= width:
            lo = mid
        else:
            hi = mid - 1
    return text[:lo].rstrip() + "…"


def dark_titlebar(w: tk.Misc):
    """Title bar in the color of the page (dark mode: Windows 10 20H1+, exact color: Windows 11)."""
    w.update_idletasks()
    hwnd = ctypes.windll.user32.GetParent(w.winfo_id()) or w.winfo_id()
    try:
        on = ctypes.c_int(0 if IS_LIGHT else 1)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(on), 4)
        r, g, b = (int(BG[i:i + 2], 16) for i in (1, 3, 5))
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(ctypes.c_int(r | g << 8 | b << 16)), 4)
    except Exception:
        pass


class Tooltip:
    """Name of an icon button, shown below it after a short hover."""

    def __init__(self, widget: tk.Misc, text):
        self.widget, self.text, self.w, self.job = widget, text, None, None
        widget.bind("<Enter>", self._wait, add="+")
        widget.bind("<Leave>", self.hide, add="+")

    def _wait(self, _e=None):
        self.hide()
        self.job = self.widget.after(350, self._show)

    def _show(self):
        self.job = None
        w = self.w = tk.Toplevel(self.widget)
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        tk.Label(w, text=self.text(), bg=RAISED, fg=TEXT, font=("Segoe UI", 9), padx=8, pady=3,
                 highlightthickness=1, highlightbackground=EDGE).pack()
        w.update_idletasks()
        b = self.widget
        w.geometry(f"+{b.winfo_rootx() + (b.winfo_width() - w.winfo_reqwidth()) // 2}+{b.winfo_rooty() + b.winfo_height() + 8}")

    def hide(self, _e=None):
        if self.job:
            self.widget.after_cancel(self.job)
        if self.w:
            self.w.destroy()
        self.w = self.job = None


class Button(tk.Label):
    """Rounded button. kind: main (accent) | plain | danger. Works with the keyboard too (Tab, Space, Enter)."""

    def __init__(self, parent, text: str, command, kind: str = "plain", size: int = 10, h: int = 38, pad: int = 20):
        self.bg = parent.cget("bg")
        self.f = tkfont.Font(family="Segoe UI Semibold", size=size)
        self.command, self.kind, self.h, self.pad = command, kind, h, pad
        self.enabled, self.hover = True, False
        super().__init__(parent, bg=self.bg, bd=0, compound="center", font=self.f, cursor="hand2", takefocus=1,
                         highlightthickness=0, padx=0, pady=0)
        self.bind("<Enter>", lambda e: self._look(hover=True))
        self.bind("<Leave>", lambda e: self._look(hover=False))
        self.bind("<FocusIn>", lambda e: self._look())
        self.bind("<FocusOut>", lambda e: self._look())
        self.bind("<ButtonRelease-1>", lambda e: self._press() if self.hover else None)
        for key in ("<space>", "<Return>"):
            self.bind(key, lambda e: (self._press(), "break")[1])
        self.set(text=text)

    def _press(self):
        if self.enabled:
            self.command()

    def set(self, text: str | None = None, enabled: bool | None = None, kind: str | None = None):
        if text is not None:
            self.text = text
        if enabled is not None:
            self.enabled = enabled
        if kind is not None:
            self.kind = kind
        self._look()

    def _look(self, hover: bool | None = None):
        if hover is not None:
            self.hover = hover
        fill, over, fg = {"main": (ACCENT, ACCENT_HOVER, "#ffffff"), "danger": (mix(RAISED, RED, 0.16), mix(RAISED, RED, 0.30), RED),
                          "plain": (RAISED, HOVER, TEXT)}[self.kind]
        if not self.enabled:
            fill, over, fg = RAISED, RAISED, DISABLED
        color = over if self.hover else fill
        focused = self.enabled and self.focus_displayof() is self
        self.im = ImageTk.PhotoImage(card(self.f.measure(self.text) + 2 * self.pad, self.h, self.h / 2, color,
                                          mix(color, TEXT, 0.55) if focused else color, self.bg, 1.5), master=self)
        self.config(image=self.im, text=self.text, fg=fg, cursor="hand2" if self.enabled else "arrow")
