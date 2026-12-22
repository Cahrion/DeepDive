"""Screen overlay: the island at the top (voice wave, live status and steps of the task), the DeepDive cursor + typing
bubble and on-screen marks ("Click here"). Clicks pass through; it is excluded from screenshots
(Claude never sees its own cursor or marks)."""
from __future__ import annotations

import ctypes
import math
import os
import time
import tkinter as tk
import tkinter.font as tkfont

from PIL import Image, ImageDraw, ImageTk

import i18n
import icons
import logo
import theme as th
from theme import mix

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass

KEY, TEXT, MUTED, RED, GREEN, YELLOW = th.KEY, th.TEXT, th.MUTED, th.RED, th.GREEN, th.YELLOW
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

        # the island: one shape that changes size between its states (voice, status + steps, message)
        self.pill_mode = "hidden"  # hidden | thinking | working | info
        self.pill_text = ""
        self.info_color, self.info_until = MUTED, 0.0
        self.center_mode = None   # None | "listening" | "understanding": voice wave
        self.steps: list[dict] = []  # {text, state: run | ok | bad} of the running task
        self.anchor = (self.sw / 2, 12)  # top center point; follows the command box
        self.size = [60.0, 20.0]
        self.vis = 0.0            # 0..1 appearing/disappearing
        self.morph = None         # (w, h, done): shrinking/growing into the command box
        self.levels = [0.0] * 18
        self.bars = [0.0] * 17    # smoothed wave heights, from the logo outward
        self._idle_drawn = False
        self.f_status = tkfont.Font(family=family, size=11)
        self.f_step = tkfont.Font(family=family, size=10)
        self._logo50, self._logo22 = logo.logo_image(50), logo.logo_image(22)
        self._card_key = None

        self.cursor_visible = False
        self.ix, self.iy = self.sw / 2, self.sh / 2
        self.hx, self.hy = self.ix, self.iy
        self.bubble = ""
        self.bubble_target = ""
        self.bubble_until = 0.0
        self.ripples: list[tuple[float, float, float]] = []  # x, y, start
        self.marks: list[dict] = []   # highlight tool: {x, y, box, text, start, n}
        from cards import AnswerCard  # uses this module too
        self.card = AnswerCard(root, family)  # the model's last message
        self.t0 = time.time()
        self._tick()

    # ---------- called from outside ----------
    def listening(self, level: float = 0.0):
        """Voice mode: the island opens and shows the voice as a wave around the logo."""
        self.pill_mode = "hidden"
        self.center_mode = "listening"
        self.levels = self.levels[1:] + [level]

    def understanding(self):
        self.pill_mode = "hidden"
        self.center_mode = "understanding"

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
        self.card.show(text)
        for m in self.marks:  # keep the marks while the answer is being read
            m["start"] = max(m["start"], time.time() - 5)

    def step(self, text: str):
        """A new step of the running task; the previous one is finished by then."""
        self.end_step("ok")
        self.steps = self.steps[-3:] + [{"text": " ".join(text.split()), "state": "run"}]

    def end_step(self, state: str):
        if self.steps and self.steps[-1]["state"] == "run":
            self.steps[-1]["state"] = state

    def clear(self):
        """New task or Esc: the answer card, the steps and the marks go away."""
        self.card.close()
        self.marks = []
        self.steps = []

    def hide(self):
        self.pill_mode = "hidden"
        self.center_mode = None
        self.cursor_visible = False

    # the command box and the island are one shape: the box turns into the island and back
    def from_box(self, w: float, h: float):
        """The command box is about to disappear: start from its size, in its place."""
        self.morph = None
        self.size, self.vis = [float(w), float(h)], 1.0
        self._draw_all()
        self.w.update_idletasks()

    def to_box(self, w: float, h: float, done) -> bool:
        """Turn the island into the command box, then call done(). False if there is no island to turn."""
        if self.vis < 0.5:
            return False
        self.morph = (w, h, done)
        return True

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
        self.marks = [m for m in self.marks if now - m["start"] < MARK_S]
        idle = (not self.center_mode and self.pill_mode == "hidden" and self.vis < 0.03
                and not self.cursor_visible and not self.ripples and not self.marks)
        if idle:  # when idle do not redraw the full screen: spare the system
            if not self._idle_drawn:
                c.delete("all")
                self._idle_drawn = True
            self.root.after(120, self._tick)
            return
        self._draw_all()
        self.root.after(33, self._tick)  # ~30 fps is enough

    def _draw_all(self):
        c, now, t = self.c, time.time(), time.time() - self.t0
        self._idle_drawn = False
        c.delete("all")
        self._marks(c, t, now)
        self._cursor(c, t, now)
        self._island(c, t)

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

    def _target(self) -> tuple[float, float]:
        if self.morph:
            return self.morph[:2]
        if self.center_mode:
            return 380, 104
        w = self.f_status.measure(self.pill_text) + 74
        if self.pill_mode == "info" or not self.steps:
            return min(640, max(180, w)), 46
        w = max([w] + [self.f_step.measure(s["text"]) + 74 for s in self.steps])
        return min(560, max(300, w)), 46 + 24 * len(self.steps) + 10

    def _island(self, c, t):
        shown = bool(self.center_mode or self.pill_mode != "hidden" or self.morph)
        if not shown and self.vis < 0.03:
            self.vis = 0.0
            return
        if shown:
            tw, th_ = self._target()
            if self.vis < 0.03:
                self.size = [tw * 0.55, th_ * 0.6]  # opens from the middle
            self.size[0] += (tw - self.size[0]) * 0.32
            self.size[1] += (th_ - self.size[1]) * 0.32
            self.vis += (1 - self.vis) * 0.35
            if self.morph and abs(tw - self.size[0]) < 8 and abs(th_ - self.size[1]) < 4:
                done, self.morph = self.morph[2], None
                self.hide()
                self.vis = 0.0
                return done()
        else:
            self.vis *= 0.55
            self.size[0] *= 0.86
            self.size[1] *= 0.9
        w, h = self.size
        cx, top = self.anchor
        loud = 0.0
        if self.center_mode:
            th.move_bars(self.bars, self.levels, self.center_mode == "listening", t)
            loud = max(self.bars[:4]) if self.center_mode == "listening" else 0.2
        edge = {"thinking": th.ACCENT, "working": th.ACCENT, "info": self.info_color}.get(self.pill_mode, th.ACCENT)
        edge = mix(th.EDGE, edge, round(min(1.0, 0.25 + loud), 1) if self.center_mode else 0.45)
        key = (round(w), round(h), edge)
        if key != self._card_key:
            self._card_key = key
            self._card = ImageTk.PhotoImage(th.card(w, h, 27, th.SURFACE, edge, KEY, 1.3))
        c.create_image(cx, top, image=self._card, anchor="n")
        if not shown or self.morph or self.vis < 0.55:
            return
        if self.center_mode:
            ww = int(min(360, w - 24))
            if h > 80 and ww > 100:
                self._wave = ImageTk.PhotoImage(th.wave(self.bars, self.center_mode == "listening", ww, 58))
                c.create_image(cx, top + 41, image=self._wave)
            c.create_image(cx, top + 41 + 2.5 * math.sin(t * 1.8) - 3 * loud, image=self._logo50)
            if h > 96:
                c.create_text(cx, top + 85, text=i18n.t(self.center_mode), fill=MUTED, font=self.f_step)  # speech is not shown
            return
        x0, y = cx - w / 2, top + 23
        if self.pill_mode == "info":
            c.create_image(x0 + 26, y, image=self._dot(self.info_color))
        else:
            c.create_image(x0 + 27, y + 1.5 * math.sin(t * 3), image=self._logo22)
        c.create_text(x0 + 48, y, text=th.fit(self.f_status, self.pill_text, w - 48 - 24), anchor="w", fill=TEXT,
                      font=self.f_status)
        if self.pill_mode == "info":
            return
        for i, s in enumerate(self.steps):
            y = top + 52 + 24 * i
            if y + 14 > top + h:  # still growing
                break
            if s["state"] == "run":
                self._spin = ImageTk.PhotoImage(self._spinner(t))
                c.create_image(x0 + 27, y, image=self._spin)
            else:
                c.create_image(x0 + 27, y, image=icons.image(*(("check", 14, GREEN) if s["state"] == "ok" else ("close", 14, RED))))
            c.create_text(x0 + 48, y, text=th.fit(self.f_step, s["text"], w - 48 - 24), anchor="w",
                          fill=TEXT if s["state"] == "run" else MUTED, font=self.f_step)

    def _dot(self, color):
        return icons.image("dot", 18, color)

    @staticmethod
    def _spinner(t):
        im = Image.new("RGB", (64, 64), th.SURFACE)
        d = ImageDraw.Draw(im)
        d.arc((8, 8, 56, 56), 0, 360, fill=th.RAISED, width=8)
        a = (t * 380) % 360
        d.arc((8, 8, 56, 56), a, a + 100, fill=th.ACCENT, width=8)
        return im.reduce(4)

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
            rounded(c, bx, by, bx + w, by + 32, 12, fill=th.SURFACE, outline=th.EDGE, width=1)
            c.create_text(bx + 12, by + 16, text=text, anchor="w", fill=TEXT, font=(self.family, 11))
        elif self.bubble_target and now >= self.bubble_until:
            self.bubble_target = ""
