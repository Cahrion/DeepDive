"""Approval card before a risky step. Usage: countdown.py "description" [seconds]
Exit code: 0 = the countdown ran out (go ahead), 10 = "Approve" clicked, 1 = cancelled."""
import ctypes
import sys
import time
import tkinter as tk

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass

from PIL import Image, ImageDraw, ImageTk

import i18n
import logo
import theme as th

t = i18n.t
W = 480
TIMEOUT, APPROVED, CANCELLED = 0, 10, 1


def _ring(frac: float, size: int = 58) -> Image.Image:
    """Remaining time as a ring that empties."""
    k = 4
    im = Image.new("RGB", (size * k,) * 2, th.SURFACE)
    d = ImageDraw.Draw(im)
    box = (3 * k, 3 * k, (size - 3) * k, (size - 3) * k)
    d.arc(box, 0, 360, fill=th.RAISED, width=4 * k)
    if frac > 0.004:
        d.arc(box, -90, -90 + 360 * frac, fill=th.YELLOW, width=4 * k)
    return im.reduce(k)


def ask(description: str, seconds: int = 5) -> int:
    result = [CANCELLED]
    w = tk.Tk()
    w.withdraw()
    w.title("DeepDive")
    w.overrideredirect(True)
    w.attributes("-topmost", True)
    w.configure(bg=th.KEY)
    w.wm_attributes("-transparentcolor", th.KEY)
    c = tk.Canvas(w, width=W, bg=th.KEY, highlightthickness=0, bd=0)
    c.pack()
    x = 100
    logo_im = logo.logo_image(30)
    head = c.create_text(x, 24, text=t("risky_step"), anchor="nw", fill=th.YELLOW, font=("Segoe UI Semibold", 10))
    body = c.create_text(x, c.bbox(head)[3] + 3, text=description[:400], anchor="nw", width=W - x - 26, fill=th.TEXT,
                         font=("Segoe UI", 12))
    left = c.create_text(x, c.bbox(body)[3] + 5, text=t("runs_in", n=seconds), anchor="nw", fill=th.MUTED,
                         font=("Segoe UI", 10))
    y = max(c.bbox(left)[3] + 16, 96)
    h = y + 38 + 20
    c.config(height=h)
    bg = ImageTk.PhotoImage(th.card(W, h, 24, th.SURFACE, th.mix(th.EDGE, th.YELLOW, 0.55), th.KEY, 1.5))
    c.tag_lower(c.create_image(0, 0, image=bg, anchor="nw"))
    ring = c.create_image(54, 54)
    c.create_image(54, 54, image=logo_im)
    opened = time.time()

    def finish(code):
        if code == APPROVED and time.time() - opened < 0.5:
            return  # a click that was already on its way when the card appeared must not approve
        result[0] = code
        w.destroy()

    row = tk.Frame(w, bg=th.SURFACE)
    th.Button(row, t("cancel_esc"), lambda: finish(CANCELLED), "danger").pack(side="left", padx=(0, 10))
    th.Button(row, t("approve"), lambda: finish(APPROVED), "main").pack(side="left")
    c.create_window(W - 24, y, window=row, anchor="ne")
    try:
        import keyboard
        keyboard.on_press_key("esc", lambda e: w.after(0, lambda: finish(CANCELLED)))
    except Exception:
        w.bind("<Escape>", lambda e: finish(CANCELLED))

    def tick():
        rest = seconds - (time.time() - opened)
        if rest <= 0:
            return finish(TIMEOUT)
        w.ring_im = ImageTk.PhotoImage(_ring(rest / seconds))
        c.itemconfig(ring, image=w.ring_im)
        c.itemconfig(left, text=t("runs_in", n=int(rest) + 1))
        w.after(33, tick)

    w.geometry(f"{W}x{h}+{w.winfo_screenwidth() // 2 - W // 2}+12")
    w.deiconify()
    w.focus_force()
    tick()
    w.mainloop()
    return result[0]


if __name__ == "__main__":
    sys.exit(ask(sys.argv[1] if len(sys.argv) > 1 else "?", int(sys.argv[2]) if len(sys.argv) > 2 else 5))
