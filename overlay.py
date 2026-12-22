"""Screen overlay: the live DeepDive logo in voice mode, a status pill at the top, the DeepDive cursor + typing bubble,
on-screen marks ("Click here") and the answer card. Clicks pass through; it is excluded from screenshots
(Claude never sees its own cursor or marks)."""
from __future__ import annotations

import ctypes
import math
import os
import time
import tkinter as tk

from PIL import Image, ImageDraw, ImageTk

import i18n
import logo

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass

KEY = "#010102"   # transparent color key
PILL_BG = "#0d0e12"
PILL_EDGE = "#2c3140"
TEXT = "#eef0f5"
MUTED = "#8b92a3"
ACCENT = "#7c9cff"
ACCENT2 = "#b48cff"
RED = "#ff6b81"
GREEN = "#7fd48b"
YELLOW = "#e8b86a"
MARK = "#e0703f"   # mark/label color (logo orange)
MARK_S = 25.0

GWL_EXSTYLE = -20
WS_EX_LAYERED, WS_EX_TRANSPARENT, WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE = 0x80000, 0x20, 0x80, 0x08000000
WDA_EXCLUDEFROMCAPTURE = 0x11
PREVIEW = os.environ.get("DEEPDIVE_PREVIEW") == "1"  # appearance testing only: let it show up in screenshots


def setup_window(w: tk.Misc, click_through: bool):
    """Exclude the window from screenshots; optionally pass clicks through to what is behind."""
    w.update_idletasks()
    u = ctypes.windll.user32
    hwnd = u.GetParent(w.winfo_id()) or w.winfo_id()
    style = u.GetWindowLongW(hwnd, GWL_EXSTYLE) | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
    if click_through:
        style |= WS_EX_LAYERED | WS_EX_TRANSPARENT
    u.SetWindowLongW(hwnd, GWL_EXSTYLE, style)
    if not PREVIEW:
        u.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE)


def mix(a: str, b: str, t: float) -> str:
    a, b = [tuple(int(x[i:i + 2], 16) for i in (1, 3, 5)) for x in (a, b)]
    return "#%02x%02x%02x" % tuple(round(p + (q - p) * t) for p, q in zip(a, b))


def rounded(c, x0, y0, x1, y1, r, **kw):
    p = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1, x1 - r, y1,
         x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0]
    return c.create_polygon(p, smooth=True, splinesteps=20, **kw)


class Overlay:
    def __init__(self, root: tk.Tk, family: str = "Segoe UI"):
        self.root = root
        self.family = family
        w = self.w = tk.Toplevel(root)
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        w.configure(bg=KEY)
        w.wm_attributes("-transparentcolor", KEY)
        self.sw, self.sh = root.winfo_screenwidth(), root.winfo_screenheight()
        w.geometry(f"{self.sw}x{self.sh}+0+0")
        self.c = tk.Canvas(w, bg=KEY, highlightthickness=0, bd=0)
        self.c.pack(fill="both", expand=True)
        setup_window(w, click_through=True)

        # state
        self.pill_mode = "hidden"  # hidden | listening | thinking | working | info
        self.pill_text = ""
        self.pill_w = 0.0  # animated width
        self.pill_target = 0.0
        self.pill_alpha = 0.0
        self.levels = [0.0] * 18
        self.center_mode = None   # None | "listening" | "understanding": live logo in voice mode
        self.center_text = ""
        self.center_open = 0.0    # 0..1: capsule opening animation
        self.bars = [0.0] * 17    # smoothed wave heights, from the logo outward
        self._idle_drawn = False
        self.info_until = 0.0

        self.cursor_visible = False
        self.ix, self.iy = self.sw / 2, self.sh / 2
        self.hx, self.hy = self.ix, self.iy
        self.bubble = ""
        self.bubble_target = ""
        self.bubble_until = 0.0
        self.ripples: list[tuple[float, float, float]] = []  # x, y, start
        self.marks: list[dict] = []   # highlight tool: {x, y, box, text, start, n}
        self.answer_text = ""         # the model's last message: card at the bottom center
        self.answer_start = self.answer_until = 0.0
        self.t0 = time.time()
        self._tick()

    # ---------- called from outside ----------
    def listening(self, level: float = 0.0):
        """Voice mode: instead of the top pill, the logo comes alive at the top center."""
        self.pill_mode = "hidden"
        self.center_mode, self.center_text = "listening", i18n.t("listening")
        self.levels = self.levels[1:] + [level]

    def understanding(self, text: str = ""):
        self.pill_mode = "hidden"
        self.center_mode = "understanding"
        if text:
            self.center_text = text

    def live_text(self, text: str):
        """Live transcript while speaking (under the logo)."""
        if self.center_mode:
            text = text.strip()
            self.center_text = ("…" + text[-60:]) if len(text) > 60 else (text or i18n.t("listening"))

    def level(self, s: float):
        self.levels = self.levels[1:] + [s]

    def thinking(self, text: str = ""):
        self.pill_mode, self.pill_text = "thinking", text or i18n.t("thinking")
        self.center_mode = None

    def working(self, text: str):
        self.pill_mode, self.pill_text = "working", text
        self.center_mode = None

    def info(self, text: str, seconds: float = 3.0, color: str = MUTED):
        self.pill_mode, self.pill_text, self.info_color = "info", text, color
        self.info_until = time.time() + seconds

    def highlight(self, x: float, y: float, text: str = "", box: list | None = None, clear: bool = False):
        if clear:
            self.marks = []
        self.marks.append({"x": x, "y": y, "box": box, "text": text or i18n.t("click_here"), "start": time.time(),
                           "n": len(self.marks) + 1})

    def answer(self, text: str):
        text = " ".join(text.replace("**", "").split())
        if len(text) > 600:
            text = text[:599] + "…"
        self.answer_text = text
        self.answer_start = time.time()
        self.answer_until = self.answer_start + min(45.0, 7.0 + len(text) * 0.07)
        for m in self.marks:  # keep the marks while the answer is being read
            m["start"] = max(m["start"], time.time() - 5)

    def clear(self):
        """New task or Esc: the answer card and the marks go away."""
        self.answer_text = ""
        self.marks = []

    def hide(self):
        self.pill_mode = "hidden"
        self.center_mode = None
        self.cursor_visible = False

    def cursor(self, x: float, y: float, bubble: str | None = None, click: bool = False):
        if not self.cursor_visible:
            self.ix, self.iy = (x, y) if self.ix == self.sw / 2 else (self.ix, self.iy)
        self.cursor_visible = True
        self.hx, self.hy = x, y
        if bubble is not None:
            self.text_bubble(bubble)
        if click:
            self.root.after(240, lambda: self.ripples.append((x, y, time.time())))

    def text_bubble(self, text: str, seconds: float = 4.0):
        self.bubble_target = text
        self.bubble = ""
        self.bubble_until = time.time() + seconds + len(text) * 0.03
        self.cursor_visible = True

    def typing(self, text: str):
        self.text_bubble(text)

    # ---------- drawing loop ----------
    def _tick(self):
        c = self.c
        t = time.time() - self.t0
        now = time.time()
        if self.pill_mode == "info" and now > self.info_until:
            self.pill_mode = "hidden"
        if self.answer_text and now > self.answer_until:
            self.answer_text = ""
        self.marks = [m for m in self.marks if now - m["start"] < MARK_S]
        idle = (not self.center_mode and self.pill_mode == "hidden" and self.pill_alpha < 0.03
                and not self.cursor_visible and not self.ripples and not self.answer_text and not self.marks)
        if idle:  # when idle do not redraw the full screen: spare the system
            if not self._idle_drawn:
                c.delete("all")
                self._idle_drawn = True
            self.root.after(120, self._tick)
            return
        self._idle_drawn = False
        c.delete("all")
        self._center(c, t)
        self._pill(c, t)
        self._marks(c, t, now)
        self._cursor(c, t, now)
        self._answer(c, now)
        self.root.after(33, self._tick)  # ~30 fps is enough

    def _marks(self, c, t, now):
        many = len(self.marks) > 1
        for m in self.marks:
            age = now - m["start"]
            a = min(1.0, age / 0.25) * min(1.0, (MARK_S - age) / 1.0)
            pulse = 0.5 + 0.5 * math.sin(t * 5)
            color = mix(KEY, MARK, max(0.05, a))
            x, y = m["x"], m["y"]
            if m["box"]:
                x0, y0, x1, y1 = m["box"]
                p = 4 + 3 * pulse
                rounded(c, x0 - p - 3, y0 - p - 3, x1 + p + 3, y1 + p + 3, 12, fill="",
                        outline=mix(KEY, MARK, a * 0.35), width=2)
                rounded(c, x0 - p, y0 - p, x1 + p, y1 + p, 10, fill="", outline=color, width=3)
                lx, ly = (x0 + x1) / 2, y0 - p - 8  # label above
            else:
                # target ring: outgoing ripple + fixed ring + dot
                d = (t * 0.9) % 1.0
                r = 18 + d * 26
                c.create_oval(x - r, y - r, x + r, y + r, outline=mix(KEY, MARK, a * (1 - d)), width=2)
                r = 16 + 2 * pulse
                c.create_oval(x - r, y - r, x + r, y + r, outline=color, width=3)
                c.create_oval(x - 4, y - 4, x + 4, y + 4, fill=color, outline="")
                lx, ly = x, y - 30
            # label pill (kept on screen; below the target if there is no room above)
            text = (f"{m['n']}. " if many else "") + m["text"]
            font = (self.family, 11, "bold")
            w, h = len(text) * 7.8 + 28, 30
            if ly - h < 6:
                ly = (m["box"][3] + 14 if m["box"] else y + 30) + h
            bx = min(max(8, lx - w / 2), self.sw - 8 - w)
            rounded(c, bx, ly - h, bx + w, ly, h / 2, fill=color, outline="")
            tip = min(max(bx + 14, lx), bx + w - 14)  # small arrow pointing at the target
            if ly <= y:
                c.create_polygon(tip - 7, ly - 1, tip + 7, ly - 1, tip, ly + 7, fill=color, outline="")
            c.create_text(bx + w / 2, ly - h / 2, text=text, fill=mix(KEY, "#ffffff", a), font=font)

    def _answer(self, c, now):
        """The model's last message: a card at the bottom center, like subtitles."""
        if not self.answer_text:
            return
        fade_in = min(1.0, (now - self.answer_start) / 0.3)
        a = max(0.05, fade_in * min(1.0, (self.answer_until - now) / 0.8))
        w = min(680, max(320, self.sw * 0.42))
        font = (self.family, 13)
        tid = c.create_text(0, 0, text=self.answer_text, width=w - 48, font=font, anchor="nw")
        bx0, by0, bx1, by1 = c.bbox(tid)
        c.delete(tid)
        h = (by1 - by0) + 66
        x0 = self.sw / 2 - w / 2
        y1 = self.sh - 96 + (1 - fade_in) * 14  # slides up while fading in
        y0 = y1 - h
        bg = mix(KEY, PILL_BG, min(1, a * 1.1))
        rounded(c, x0 - 1, y0 - 1, x0 + w + 1, y1 + 1, 19, fill="", outline=mix(KEY, PILL_EDGE, a), width=1)
        rounded(c, x0, y0, x0 + w, y1, 18, fill=bg, outline="")
        if not hasattr(self, "_answer_logo"):
            self._answer_logo = logo.logo_image(20)
        c.create_image(x0 + 34, y0 + 24, image=self._answer_logo)
        c.create_text(x0 + 50, y0 + 24, text="DeepDive", anchor="w", fill=mix(KEY, MARK, a),
                      font=(self.family, 10, "bold"))
        # remaining-time line
        frac = max(0.0, (self.answer_until - now) / max(1e-3, self.answer_until - self.answer_start))
        c.create_line(x0 + 24, y1 - 8, x0 + 24 + (w - 48) * frac, y1 - 8, fill=mix(KEY, PILL_EDGE, a), width=2,
                      capstyle="round")
        c.create_text(x0 + 24, y0 + 44, text=self.answer_text, width=w - 48, anchor="nw",
                      fill=mix(KEY, TEXT, a), font=font)

    def _center(self, c, t):
        """Voice mode: one capsule at the top center. The logo floats in the middle and the user's voice runs outward
        from it as a mirrored wave; while understanding, a light sweeps through the bars instead."""
        if not self.center_mode:
            self.center_open = 0.0
            return
        self.center_open += (1.0 - self.center_open) * 0.25
        listening = self.center_mode == "listening"
        n = len(self.bars)
        recent = self.levels[::-1]  # newest first: sound leaves the logo and travels outward
        for i in range(n):
            if listening:
                idle = 0.07 + 0.05 * math.sin(t * 2.6 - i * 0.55)  # quiet: slow breathing, so it never looks frozen
                texture = 0.72 + 0.28 * math.sin(i * 2.4 + t * 7)  # neighbours differ, so loud speech is not a solid block
                goal = max(idle, recent[min(i, len(recent) - 1)] * (1 - 0.6 * i / n) * texture)
            else:
                goal = 0.10 + 0.32 * max(0.0, math.sin(t * 5.5 - i * 0.6)) ** 3
            self.bars[i] += (goal - self.bars[i]) * (0.55 if goal > self.bars[i] else 0.18)  # fast up, soft down
        loud = max(self.bars[:4])
        self._voice_photo = ImageTk.PhotoImage(self._voice_image(listening, loud))
        cx, top = self.sw / 2, 12
        c.create_image(cx, top, image=self._voice_photo, anchor="n")
        if not hasattr(self, "_logo_img"):
            self._logo_img = logo.logo_image(50)
        c.create_image(cx, top + 41 + 2.5 * math.sin(t * 1.8) - 3 * loud, image=self._logo_img)
        if self.center_open > 0.8:
            c.create_text(cx, top + 85, text=i18n.t("listening" if listening else "understanding"),  # speech is not shown
                          fill=MUTED, font=(self.family, 10))

    def _voice_image(self, listening: bool, loud: float):
        """Capsule + bars, drawn at 2x and scaled down because Tk's own shapes have jagged edges."""
        k, W, H = 2, 380, 104
        w = (110 + (W - 6 - 110) * self.center_open) * k
        im = Image.new("RGB", (W * k, H * k), KEY)
        d = ImageDraw.Draw(im)
        x0 = W * k / 2 - w / 2
        edge = mix(PILL_EDGE, MARK, min(1.0, 0.25 + loud) if listening else 0.25)
        d.rounded_rectangle((x0, 2 * k, x0 + w, (H - 2) * k), 34 * k, fill=PILL_BG, outline=edge, width=3)
        cx, cy, n = W * k / 2, 41 * k, len(self.bars)
        for i, v in enumerate(self.bars):
            off = (38 + i * 8) * k
            if off > w / 2 - 14 * k:
                break
            half = (2 + v * 25) * k
            color = mix(mix("#ffc08f", MARK, i / n), PILL_BG, 0.65 * (i / n) ** 1.5)  # fades toward the ends
            if not listening:
                color = mix(color, PILL_BG, 0.55 * (1 - min(1.0, v / 0.4)))
            for x in (cx - off, cx + off):
                d.rounded_rectangle((x - 2 * k, cy - half, x + 2 * k, cy + half), 2 * k, fill=color)
        return im.reduce(k)

    def _pill(self, c, t):
        visible = self.pill_mode != "hidden"
        self.pill_alpha += ((1.0 if visible else 0.0) - self.pill_alpha) * 0.2
        if self.pill_alpha < 0.03:
            self.pill_w = 0
            return
        font = (self.family, 11)
        text_w = len(self.pill_text) * 7.4
        extra = {"listening": 150, "thinking": 60, "working": 46, "info": 40}.get(self.pill_mode, 40)
        self.pill_target = min(680, max(170, text_w + extra))
        self.pill_w += (self.pill_target - self.pill_w) * 0.22
        g, y0, h = self.pill_w, 62, 42
        x0 = self.sw / 2 - g / 2
        a = self.pill_alpha
        bg = mix(KEY, PILL_BG, min(1, a * 1.1))
        # outer glow
        color = {"listening": RED, "thinking": ACCENT2, "working": ACCENT, "info": MUTED}.get(self.pill_mode, MUTED)
        if self.pill_mode == "info":
            color = getattr(self, "info_color", MUTED)
        pulse = 0.5 + 0.5 * math.sin(t * 4)
        rounded(c, x0 - 2, y0 - 2, x0 + g + 2, y0 + h + 2, 22,
                fill="", outline=mix(PILL_EDGE, color, 0.35 + 0.4 * pulse * a), width=2)
        rounded(c, x0, y0, x0 + g, y0 + h, 21, fill=bg, outline="")
        cx, cy = x0 + 22, y0 + h / 2
        text_x = cx + 16
        if self.pill_mode == "listening":
            # live sound wave
            r = 6 + 3 * self.levels[-1]
            c.create_oval(cx - r, cy - r, cx + r, cy + r, fill=RED, outline="")
            bx = cx + 18
            for i, s in enumerate(self.levels):
                hh = 3 + s * 24 * (0.6 + 0.4 * math.sin(t * 9 + i))
                c.create_line(bx + i * 6, cy - hh / 2, bx + i * 6, cy + hh / 2,
                              fill=mix(RED, TEXT, i / len(self.levels) * 0.5), width=3, capstyle="round")
            text_x = bx + len(self.levels) * 6 + 10
        elif self.pill_mode == "thinking":
            for i in range(3):
                d = 0.5 + 0.5 * math.sin(t * 6 - i * 0.9)
                c.create_oval(cx - 8 + i * 9 - 3, cy - 3 - d * 3, cx - 8 + i * 9 + 3, cy + 3 - d * 3,
                              fill=mix(PILL_BG, ACCENT2, 0.4 + 0.6 * d), outline="")
            text_x = cx + 24
        elif self.pill_mode == "working":
            a0 = (t * 360) % 360
            c.create_arc(cx - 8, cy - 8, cx + 8, cy + 8, start=a0, extent=270, style="arc", outline=ACCENT, width=2)
        else:
            c.create_oval(cx - 4, cy - 4, cx + 4, cy + 4, fill=color, outline="")
        limit = int((x0 + g - 18 - text_x) / 7.2)
        text = self.pill_text if len(self.pill_text) <= limit else self.pill_text[:max(0, limit - 1)] + "…"
        c.create_text(text_x, cy, text=text, anchor="w", fill=mix(PILL_BG, TEXT, a), font=font)

    def _cursor(self, c, t, now):
        if not self.cursor_visible:
            return
        # smooth follow
        self.ix += (self.hx - self.ix) * 0.18
        self.iy += (self.hy - self.iy) * 0.18
        x, y = self.ix, self.iy
        # click ripples
        rest = []
        for (dx, dy, b) in self.ripples:
            p = (now - b) / 0.6
            if p < 1:
                rest.append((dx, dy, b))
                r = 8 + p * 34
                c.create_oval(dx - r, dy - r, dx + r, dy + r, outline=mix(logo.ORANGE, KEY, p), width=3)
        self.ripples = rest
        # DeepDive cursor: a V whose tip is at the clicked point (no label)
        logo.v_cursor_tk(c, x, y, 26)
        lx, ly = x + 16, y + 4
        # text bubble (typewriter effect)
        if self.bubble_target and now < self.bubble_until:
            if len(self.bubble) < len(self.bubble_target):
                self.bubble = self.bubble_target[:len(self.bubble) + 2]
            text = self.bubble + ("▍" if int(t * 2.5) % 2 == 0 else " ")
            w = min(520, 22 + len(text) * 7.6)
            bx, by = lx, ly + 26
            if bx + w > self.sw - 10:
                bx = self.sw - 10 - w
            rounded(c, bx, by, bx + w, by + 32, 12, fill=PILL_BG, outline=PILL_EDGE, width=1)
            c.create_text(bx + 12, by + 16, text=text, anchor="w", fill=TEXT, font=(self.family, 11))
        elif self.bubble_target and now >= self.bubble_until:
            self.bubble_target = ""
