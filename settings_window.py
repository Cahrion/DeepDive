"""Settings window (gear button in the command box): tokens and cost per period (usage.py), and a system check
of what DeepDive needs. The check only reads: it changes nothing and sends no task to Claude."""
from __future__ import annotations

import ctypes
import re
import shutil
import subprocess
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import ttk

from PIL import ImageTk

import claude_bridge as bridge
import i18n
import icons
import logs
import settings
import setup_wizard
import theme as th
import usage

t = i18n.t
BG, BOX, TEXT, MUTED = th.BG, th.SURFACE, th.TEXT, th.MUTED
WIDTH, PAD, INNER = 560, 24, 20
PERIODS = (("usage_today", 1), ("usage_week", 7), ("usage_month", 30), ("usage_all", None))
COLORS = {"ok": th.GREEN, "warn": th.YELLOW, "error": th.RED, "off": th.MUTED}
FREE_MEMORY_GB, FREE_DISK_GB = 1.0, 3.0  # less than this is worth a warning


def number(x: float, digits: int = 0) -> str:
    """Thousands and decimals written the way the interface language does."""
    s = f"{x:,.{digits}f}"
    code = i18n.current()
    if code in ("tr", "de", "es", "it", "pt", "nl", "id"):
        return s.translate({44: ".", 46: ","})
    if code in ("fr", "ru", "uk", "pl"):
        return s.translate({44: "\u00a0", 46: ","})
    return s


def money(x: float) -> str:
    if 0 < x < 0.001:
        return "< $" + number(0.001, 3)
    return "$" + number(x, 3 if 0 < x < 1 else 2)


# ---------- system check: each returns (state, detail) ----------
def _claude():
    path = shutil.which(bridge.claude_path())
    if not path:
        return "error", t("check_missing")
    r = subprocess.run([path, "--version"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return ("ok", r.stdout.strip().split(" ")[0]) if r.returncode == 0 else ("error", (r.stderr or r.stdout).strip()[:160])


def _connection():
    if settings.read().get("connection") == "api":
        return ("ok", t("check_key_ok")) if settings.api_key() else ("error", t("check_key_missing"))
    d = bridge.login_status()
    return ("ok" if d.get("loggedIn") else "error"), setup_wizard.login_text(d)[0].removeprefix("✓ ")


def _mic(listener):
    if setup_wizard.voice is None:
        return "off", t("voice_unavailable")
    if settings.read().get("voice") is False:
        return "off", t("voice_off")
    import sounddevice as sd
    try:
        name = sd.query_devices(kind="input")["name"]
    except Exception:
        return "error", t("no_mic")
    return ("ok", name) if listener else ("error", f"{t('mic_failed')}: {name}")


def _speech():
    voice = setup_wizard.voice
    if voice is None:
        return "off", t("voice_unavailable")
    if voice.BACKEND == "dml":  # chosen only when the graphics card model is there, unless forced
        found, where = (voice.MODELS / "onnx-turbo" / "decoder_with_past_model_fp16.onnx").exists(), t("check_gpu")
    else:
        found, where = any(voice.MODELS.glob(f"models--*{voice.MODEL_NAME}/snapshots/*/model.bin")), t("check_cpu")
    return ("ok", f"Whisper {voice.MODEL_NAME} · {where}") if found else ("warn", t("check_model_missing"))


def _free(free: float, total: float, least: float):
    free, total = free / 2 ** 30, total / 2 ** 30
    return "ok" if free >= least else "warn", t("check_free", free=number(free, 1), total=number(total))


def _memory():
    class Status(ctypes.Structure):
        _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
            (n, ctypes.c_ulonglong) for n in ("total", "free", "page_total", "page_free", "v_total", "v_free", "ext")]
    s = Status(length=ctypes.sizeof(Status))
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s)):
        raise ctypes.WinError()
    return _free(s.free, s.total, FREE_MEMORY_GB)


def _disk():
    d = shutil.disk_usage(bridge.ROOT)
    return _free(d.free, d.total, FREE_DISK_GB)


def _errors():
    try:
        text = (logs.DIR / "claude-errors.log").read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return "ok", t("check_none")
    since = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(time.time() - logs.DAYS * 86400))
    n = sum(d >= since for d in re.findall(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)$", text, re.M))
    return ("warn", t("check_errors_found", n=n)) if n else ("ok", t("check_none"))


def checks(listener=None) -> list[tuple[str, object]]:
    return [("Claude Code", _claude), (t("check_connection"), _connection), (t("check_mic"), lambda: _mic(listener)),
            (t("check_speech"), _speech), (t("check_memory"), _memory), (t("check_disk"), _disk),
            (t("check_errors", days=round(logs.DAYS)), _errors)]


def run_check(fn) -> tuple[str, str]:
    try:
        return fn()
    except Exception as e:
        return "error", str(e)[:160]


class SettingsWindow:
    def __init__(self, root: tk.Tk):
        self.root, self.w, self.listener = root, None, None
        self.days: int | None = 1
        self._run = 0  # number of the newest system check; older ones are ignored

    def is_open(self) -> bool:
        return bool(self.w and self.w.winfo_exists())

    def open(self, listener=None):
        self.listener = listener
        if self.is_open():
            self.w.deiconify()
            self.w.lift()
            self.w.focus_force()
            return self.redraw()
        w = self.w = tk.Toplevel(self.root, bg=BG)
        w.withdraw()  # shown once the title bar has its color
        sw, sh = w.winfo_screenwidth(), w.winfo_screenheight()
        h = min(830, sh - 110)
        w.geometry(f"{WIDTH + 2 * PAD}x{h}+{max(0, (sw - WIDTH - 2 * PAD) // 2)}+{max(0, (sh - h - 48) // 2)}")
        w.minsize(WIDTH + 2 * PAD, 320)
        w.resizable(False, True)
        try:
            w.iconbitmap(str(Path(__file__).parent / "deepdive.ico"))
        except tk.TclError:
            pass
        th.dark_titlebar(w)
        view = self.view = tk.Canvas(w, bg=BG, bd=0, highlightthickness=0, yscrollincrement=1)
        view.pack(fill="both", expand=True)
        bar = ttk.Scrollbar(w, orient="vertical", command=view.yview)

        def scrolled(first, last):
            bar.set(first, last)
            if float(last) - float(first) < 1:
                bar.place(relx=1, anchor="ne", relheight=1, in_=view)
            else:
                bar.place_forget()
        view.configure(yscrollcommand=scrolled)
        self.page = tk.Frame(view, bg=BG, pady=PAD)
        view.create_window(PAD, 0, anchor="nw", window=self.page, width=WIDTH)
        self.page.bind("<Configure>", lambda e: view.configure(scrollregion=view.bbox("all")))
        w.bind("<MouseWheel>", lambda e: view.yview_scroll(-int(e.delta / 2), "units"))
        w.bind("<Escape>", lambda e: w.destroy())
        self.redraw()
        w.deiconify()
        w.focus_force()

    def redraw(self):
        """Everything again: on opening and after a language change."""
        if not self.is_open():
            return
        self.w.title(f"DeepDive · {t('settings')}")
        for c in self.page.winfo_children():
            c.destroy()
        self._text(self.page, t("settings"), 18, bold=True).pack(fill="x", pady=(0, 14))
        head = tk.Frame(self.page, bg=BG)
        head.pack(fill="x", pady=(0, 10))
        self._text(head, t("usage_title"), 12, bold=True).pack(side="left")
        self.tabs = {}
        for key, days in reversed(PERIODS):
            b = self.tabs[days] = th.Button(head, t(key), lambda d=days: self._period(d), size=9, h=28, pad=11)
            b.pack(side="right", padx=(6, 0))
        self.usage_box = tk.Frame(self.page, bg=BG)
        self.usage_box.pack(fill="x")
        head = tk.Frame(self.page, bg=BG)
        head.pack(fill="x", pady=(22, 10))
        self._text(head, t("check_title"), 12, bold=True).pack(side="left")
        self.again = th.Button(head, t("check_again"), self.check, size=9, h=28, pad=11)
        self.again.pack(side="right")
        self.result = self._text(self.page, "", 10, MUTED)
        self.result.pack(fill="x", pady=(0, 8))
        self.check_box = tk.Frame(self.page, bg=BG)
        self.check_box.pack(fill="x")
        self.show_usage()
        self.check()

    # ---------- helpers ----------
    @staticmethod
    def _text(parent, text: str, size: int, color: str = TEXT, bold: bool = False, wrap: int = 0) -> tk.Label:
        return tk.Label(parent, text=text, bg=parent.cget("bg"), fg=color, anchor="w", justify="left", bd=0,
                        font=("Segoe UI Semibold" if bold else "Segoe UI", size), wraplength=wrap)

    @staticmethod
    def _card(parent, width: int, build) -> tk.Canvas:
        """Rounded card as high as what build(frame) puts into it."""
        c = tk.Canvas(parent, bg=BG, width=width, highlightthickness=0, bd=0)
        f = tk.Frame(c, bg=BOX)
        build(f)
        f.update_idletasks()
        h = f.winfo_reqheight() + 28
        c.im = ImageTk.PhotoImage(th.card(width, h, 14, BOX, th.EDGE, BG), master=c)
        c.create_image(0, 0, image=c.im, anchor="nw")
        c.create_window(INNER, 14, window=f, anchor="nw", width=width - 2 * INNER)
        c.config(height=h)
        return c

    # ---------- usage ----------
    def _period(self, days: int | None):
        self.days = days
        self.show_usage()

    def show_usage(self):
        """Also called by the app after every task, so an open window stays current."""
        if not self.is_open():
            return
        for days, b in self.tabs.items():
            b.set(kind="main" if days == self.days else "plain")
        entries = usage.read()
        s = usage.summary(entries, self.days)
        old = self.usage_box.winfo_children()
        tiles = tk.Frame(self.usage_box, bg=BG)
        gap = 10
        width = (WIDTH - 2 * gap) // 3
        for i, (key, value) in enumerate((("usage_cost", money(s["cost"])), ("usage_tokens", number(s["tokens"])),
                                          ("usage_tasks", number(s["tasks"])))):
            def build(f, key=key, value=value):
                self._text(f, t(key), 9, MUTED).pack(fill="x")
                self._text(f, value, 17 if len(value) < 11 else 13, bold=True).pack(fill="x", pady=(2, 0))
            self._card(tiles, width, build).grid(row=0, column=i, padx=(gap if i else 0, 0), sticky="n")
        for c in old:  # replaced in one go, without an empty frame in between
            c.destroy()
        tiles.pack(fill="x", pady=(0, 10))
        if not s["tasks"]:
            self._text(self.usage_box, t("usage_empty"), 9, MUTED, wrap=WIDTH).pack(fill="x")
            return

        def details(f):
            for key, field in (("usage_input", "input"), ("usage_output", "output"),
                               ("usage_cache_read", "cache_read"), ("usage_cache_write", "cache_write")):
                row = tk.Frame(f, bg=BOX)
                row.pack(fill="x", pady=2)
                self._text(row, t(key), 10, MUTED).pack(side="left")
                self._text(row, number(s[field]), 10).pack(side="right")
            tk.Frame(f, bg=th.EDGE, height=1).pack(fill="x", pady=8)
            for name, m in s["models"]:
                self._text(f, name, 10).pack(fill="x")
                self._text(f, t("usage_model", tasks=number(m["tasks"]), tokens=number(m["tokens"]), cost=money(m["cost"])),
                           9, MUTED).pack(fill="x", pady=(0, 4))
        self._card(self.usage_box, WIDTH, details).pack(fill="x", pady=(0, 8))
        if s["connections"] == {"api"}:
            notes = [t("usage_note_api")]
        elif "api" in s["connections"]:
            notes = [t("usage_note_mixed", cost=money(s["api_cost"]))]
        else:
            notes = [t("usage_note_subscription")]
        if s["no_cost"]:
            notes.append(t("usage_no_cost", n=number(s["no_cost"])))
        notes.append(t("usage_since", date=min(e["t"] for e in entries).strftime("%d.%m.%Y")))
        self._text(self.usage_box, " ".join(notes), 9, MUTED, wrap=WIDTH).pack(fill="x")

    # ---------- system check ----------
    def check(self):
        self._run += 1
        run, todo, found = self._run, checks(self.listener), {}
        self.again.set(enabled=False)
        self.result.config(text=t("checking"), fg=MUTED)
        for c in self.check_box.winfo_children():
            c.destroy()
        rows = []

        def build(f):
            for i, (name, _) in enumerate(todo):
                row = tk.Frame(f, bg=BOX)
                row.pack(fill="x", pady=4)
                dot = icons.IconButton(row, "dot", 14, th.EDGE, bg=BOX)
                dot.pack(side="left", padx=(0, 8))
                self._text(row, name, 10).pack(side="left", anchor="n")
                detail = tk.Label(row, text="…", bg=BOX, fg=MUTED, font=("Segoe UI", 9), justify="right", anchor="e",
                                  wraplength=290)
                detail.pack(side="right")
                rows.append((dot, detail))
        holder = tk.Frame(self.check_box, bg=BG)
        holder.pack(fill="x")
        card = self._card(holder, WIDTH, build)
        card.pack(fill="x")
        frame = rows[0][0].master.master

        def resize(e):  # a long detail wraps to more lines
            card.im = ImageTk.PhotoImage(th.card(WIDTH, e.height + 28, 14, BOX, th.EDGE, BG), master=card)
            card.itemconfig(1, image=card.im)
            card.config(height=e.height + 28)
        frame.bind("<Configure>", resize)

        def work(i, fn):
            found[i] = run_check(fn)
        for i, (_, fn) in enumerate(todo):  # side by side: the slowest one sets the time
            threading.Thread(target=work, args=(i, fn), daemon=True).start()
        shown = set()

        def poll():  # the workers never touch Tk
            if run != self._run or not self.is_open():
                return
            for i in set(found) - shown:
                shown.add(i)
                rows[i][0].config(fg=COLORS[found[i][0]])
                rows[i][1].config(text=found[i][1])
            if len(shown) < len(todo):
                return self.w.after(80, poll)
            bad = [s for s, _ in found.values() if s in ("warn", "error")]
            self.result.config(text=t("check_problems", n=len(bad)) if bad else t("check_ok"),
                               fg=th.RED if "error" in bad else th.YELLOW if bad else th.GREEN)
            self.again.set(enabled=True)
        poll()
