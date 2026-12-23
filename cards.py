"""Small windows that can be clicked (the overlay itself lets clicks through): the answer card with copy buttons and
the badge that shows the voice conversation is open. Both stay out of screenshots and never take the focus."""
from __future__ import annotations

import math
import re
import time
import tkinter as tk
import tkinter.font as tkfont

from PIL import Image, ImageDraw, ImageTk

import i18n
import icons
import logo
import theme as th
from overlay import setup_window

CODE = re.compile(r"```(?:\w*\n)?(.+?)```|`([^`\n]+)`", re.S)


def parse_answer(text: str) -> tuple[str, list[str]]:
    """Text for reading (line breaks kept) + the pieces worth copying (commands, paths) that the model put in backticks."""
    code = [(a or b).strip() for a, b in CODE.findall(text)]
    plain = CODE.sub(lambda m: (m.group(1) or m.group(2)).strip(), text).replace("**", "")
    plain = re.sub(r"\n{3,}", "\n\n", "\n".join(" ".join(x.split()) for x in plain.strip().splitlines()))
    code = [c for c in dict.fromkeys(code) if c]
    # a lone word that is already part of a longer command does not need its own copy box
    code = [c for c in code if " " in c or not any(c != o and c in o for o in code)]
    return plain, code[:3]


def _window(root: tk.Misc) -> tk.Toplevel:
    w = tk.Toplevel(root)
    w.withdraw()
    w.overrideredirect(True)
    w.attributes("-topmost", True)
    w.configure(bg=th.KEY)
    w.wm_attributes("-transparentcolor", th.KEY)
    return w


class AnswerCard:
    """The model's last message at the bottom center. Stays while the pointer is on it."""
    W = 640

    def __init__(self, root: tk.Tk, family: str):
        self.root, self.family = root, family
        self.w = None
        self._logo = logo.logo_image(20)
        self.until = self.start = 0.0

    @property
    def open(self) -> bool:
        return self.w is not None

    def show(self, text: str):
        self.close()
        self.text, code = parse_answer(text)  # copying gives all of it, the card shows what fits
        if not self.text:
            return
        shown = self.text if len(self.text) <= 1500 else self.text[:1499] + "…"
        w = self.w = _window(self.root)
        c = self.c = tk.Canvas(w, bg=th.KEY, highlightthickness=0, bd=0, width=self.W)
        c.pack()
        body = tkfont.Font(family=self.family, size=13)
        mono = tkfont.Font(family="Consolas", size=11)
        tid = c.create_text(24, 48, text=shown, width=self.W - 48, font=body, anchor="nw", fill=th.TEXT)
        while c.bbox(tid)[3] > self.root.winfo_screenheight() - 330 and len(shown) > 200:
            shown = shown[:int(len(shown) * 0.85)].rstrip(" …") + "…"
            c.itemconfig(tid, text=shown)
        y = c.bbox(tid)[3] + 14
        self.images = []
        for piece in code:  # commands: own box with its own copy button
            one_line = " ".join(piece.split())
            im = ImageTk.PhotoImage(th.card(self.W - 48, 36, 10, th.RAISED, th.RAISED, th.SURFACE))
            self.images.append(im)
            c.create_image(24, y, image=im, anchor="nw")
            c.create_text(38, y + 18, text=th.fit(mono, one_line, self.W - 48 - 64), anchor="w", font=mono, fill=th.TEXT)
            self._copy_icon(self.W - 24 - 20, y + 18, piece, th.RAISED)
            y += 44
        self.h = int(y + 14)
        c.config(height=self.h)
        self.bg = ImageTk.PhotoImage(th.card(self.W, self.h, 20))
        c.tag_lower(c.create_image(0, 0, image=self.bg, anchor="nw"))
        c.create_image(34, 26, image=self._logo)
        c.create_text(50, 26, text="DeepDive", anchor="w", fill=th.ACCENT, font=(self.family, 10, "bold"))
        self._icon(self.W - 28, 26, "close", self.close)
        self._copy_icon(self.W - 58, 26, self.text, th.SURFACE)
        self.line = c.create_line(0, 0, 0, 0, fill=th.EDGE, width=2, capstyle="round")
        self.start = time.time()
        self.life = min(90.0, 7.0 + len(self.text) * 0.07)
        self.until = self.start + self.life
        self.x = self.root.winfo_screenwidth() // 2 - self.W // 2
        self.y = self.root.winfo_screenheight() - 84 - self.h
        w.attributes("-alpha", 0.0)
        w.geometry(f"{self.W}x{self.h}+{self.x}+{self.y + 14}")
        w.deiconify()
        setup_window(w, click_through=False)
        self._tick(w)

    def _icon(self, x, y, name, cmd):
        c = self.c
        tag = f"i{x}_{y}"
        c.create_rectangle(x - 15, y - 15, x + 15, y + 15, fill="", outline="", tags=tag)  # larger click area
        i = c.create_image(x, y, image=icons.image(name, 16, th.MUTED), tags=tag)
        c.tag_bind(tag, "<Enter>", lambda e: (c.itemconfig(i, image=icons.image(name, 16, th.TEXT)), c.config(cursor="hand2")))
        c.tag_bind(tag, "<Leave>", lambda e: (c.itemconfig(i, image=icons.image(name, 16, th.MUTED)), c.config(cursor="")))
        c.tag_bind(tag, "<Button-1>", lambda e: cmd())
        return i

    def _copy_icon(self, x, y, text, bg):
        def copy():
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
            c = self.c
            c.itemconfig(i, image=icons.image("check", 16, th.GREEN))
            self.root.after(1400, lambda: c.winfo_exists() and c.itemconfig(i, image=icons.image("copy", 16, th.MUTED)))
        i = self._icon(x, y, "copy", copy)

    def _tick(self, w):
        if self.w is not w:  # closed or replaced meanwhile
            return
        now = time.time()
        px, py = w.winfo_pointerxy()
        if self.x <= px < self.x + self.W and self.y <= py < self.y + self.h:
            self.until = max(self.until, now + 3.0)  # being read or used: wait
        if now > self.until:
            return self.close()
        a = min(1.0, (now - self.start) / 0.22)
        a = 1 - (1 - a) ** 3
        w.attributes("-alpha", max(0.0, a * min(1.0, (self.until - now) / 0.4)))
        if a < 1:
            w.geometry(f"+{self.x}+{round(self.y + 14 * (1 - a))}")
        elif self.y != w.winfo_y():
            w.geometry(f"+{self.x}+{self.y}")
        frac = min(1.0, (self.until - now) / self.life)
        self.c.coords(self.line, 24, self.h - 8, 24 + (self.W - 48) * frac, self.h - 8)
        w.after(16 if a < 1 or self.until - now < 0.5 else 80, lambda: self._tick(w))

    def close(self):
        w, self.w = self.w, None
        if w is not None:
            w.destroy()


class WatchCard:
    """Shown while the user teaches a task: what is happening, how many steps, Finish and Discard. Never takes the focus."""
    W, H = 470, 62

    def __init__(self, root: tk.Tk, on_finish, on_discard):
        self.root, self.on_finish, self.on_discard = root, on_finish, on_discard
        self.w = None

    def show(self):
        self.hide()
        w = self.w = _window(self.root)
        c = self.c = tk.Canvas(w, bg=th.KEY, highlightthickness=0, bd=0, width=self.W, height=self.H)
        c.pack()
        self.bg = ImageTk.PhotoImage(th.card(self.W, self.H, 24, th.SURFACE, th.mix(th.EDGE, th.RED, 0.5)))
        c.create_image(0, 0, image=self.bg, anchor="nw")
        self.dot = c.create_image(28, self.H // 2, image=icons.image("dot", 16, th.RED))
        self.label = c.create_text(48, self.H // 2, anchor="w", fill=th.TEXT, font=("Segoe UI Semibold", 11))
        row = tk.Frame(c, bg=th.SURFACE)
        th.Button(row, i18n.t("discard"), self.on_discard, "plain", h=34, pad=14).pack(side="left", padx=(0, 8))
        th.Button(row, i18n.t("finish"), self.on_finish, "main", h=34, pad=16).pack(side="left")
        c.create_window(self.W - 16, self.H // 2, window=row, anchor="e")
        self.steps(0)
        w.geometry(f"{self.W}x{self.H}+{self.root.winfo_screenwidth() // 2 - self.W // 2}+12")
        w.deiconify()
        setup_window(w, click_through=False)
        self._blink(w, True)

    def steps(self, n: int):
        if self.w is not None:
            self.c.itemconfig(self.label, text=i18n.t("watching", n=n))

    def _blink(self, w, on: bool):
        if self.w is w:
            self.c.itemconfig(self.dot, image=icons.image("dot", 16, th.RED if on else th.mix(th.SURFACE, th.RED, 0.35)))
            w.after(650, lambda: self._blink(w, not on))

    def hide(self):
        w, self.w = self.w, None
        if w is not None:
            w.destroy()


class ConversationBadge:
    """A small breathing parachute in the bottom right corner: the microphone is taking commands. Click = leave."""
    S, FRAMES = 52, 24

    def __init__(self, root: tk.Tk, on_click):
        self.root, self.on_click = root, on_click
        self.w = None
        self.i = 0

    def _render(self):
        base = Image.open(logo.LOGO_PNG).convert("RGBA")
        self.frames = []
        for n in range(self.FRAMES):
            b = 0.5 - 0.5 * math.cos(2 * math.pi * n / self.FRAMES)
            im = Image.new("RGB", (self.S * 2,) * 2, th.KEY)
            r = self.S - 7 + 5 * b  # ring that grows and fades
            m = self.S
            d = ImageDraw.Draw(im)
            d.ellipse((m - r, m - r, m + r, m + r), fill=th.SURFACE, outline=th.mix(th.EDGE, th.ACCENT, 0.35 + 0.65 * b), width=4)
            s = 54
            lg = base.resize((s, s), Image.LANCZOS)
            im.paste(lg, (m - s // 2, round(m - s / 2 - 3 * b + 1)), lg)
            self.frames.append(ImageTk.PhotoImage(im.reduce(2)))

    def show(self):
        if self.w is not None:
            return
        if not hasattr(self, "frames"):
            self._render()
        w = self.w = _window(self.root)
        self.l = tk.Label(w, bd=0, bg=th.KEY, image=self.frames[0], cursor="hand2")
        self.l.pack()
        self.l.bind("<Button-1>", lambda e: self.on_click())
        x, y = self.root.winfo_screenwidth() - self.S - 18, self.root.winfo_screenheight() - self.S - 58
        w.geometry(f"{self.S}x{self.S}+{x}+{y}")
        w.deiconify()
        setup_window(w, click_through=False)
        self._tick(w)

    def hide(self):
        w, self.w = self.w, None
        if w is not None:
            w.destroy()

    def _tick(self, w):
        if self.w is not w:
            return
        self.i = (self.i + 1) % self.FRAMES
        self.l.config(image=self.frames[self.i])
        w.after(90, lambda: self._tick(w))
