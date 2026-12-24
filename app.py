"""DeepDive — a small command box at the top of the screen; a live logo in voice mode.
Ctrl+Space show/hide · Ctrl+Shift+Space voice · Esc Esc stop · Esc hide. Tasks run with claude -p (API key or the
user's Claude Code login)."""
from __future__ import annotations

import ctypes
import json
import os
import queue
import re
import socket
import sys
import threading
import time
import tkinter as tk
import tkinter.font as tkfont

import keyboard

from PIL import ImageTk

import settings

settings.migrate_legacy()  # before anything reads settings or model folders

import claude_bridge as bridge  # noqa: E402
import i18n  # noqa: E402
import icons  # noqa: E402
import intervention  # noqa: E402
import logo  # noqa: E402
import logs  # noqa: E402
import macro  # noqa: E402
import memory  # noqa: E402
import quick  # noqa: E402
import settings_window  # noqa: E402
import setup_wizard  # noqa: E402
import teach  # noqa: E402
import theme as th  # noqa: E402
import uia  # noqa: E402
from cards import ConversationBadge, WatchCard  # noqa: E402
from overlay import Overlay  # noqa: E402

t = i18n.t

try:
    import voice
except Exception as _e:  # voice packages missing: voice commands are off
    voice = None
    VOICE_ERROR = str(_e)

ACTION_TYPES = {"left_click", "double_click", "triple_click", "right_click", "middle_click", "type", "key",
                "scroll", "mouse_move", "left_click_drag"}
HOTKEY = "ctrl+space"
VOICE_HOTKEY = "ctrl+shift+space"  # press and speak, sends by itself on silence (no need to say "DeepDive")
OVERLAY_PORT = int(os.environ.get("DEEPDIVE_PORT", "47711"))
INJECTED = bridge.ROOT / "injected.flag"
GATE = bridge.ROOT / "gate.flag"
FINAL = bridge.ROOT / "final-text.txt"
VOICE_FLAG = bridge.ROOT / "voice.flag"
SPECULATIVE = os.environ.get("SKYDIVE_SPECULATIVE", "0") == "1"  # send while still speaking (no gain with the short-window Whisper)


def _words_re(kind: str, whole: bool = False) -> re.Pattern:
    words = sorted({uia.fold(w) for w in i18n.words(kind) if w.strip()}, key=len, reverse=True)
    body = "|".join(map(re.escape, words)) or "(?!)"
    return re.compile(rf"^({body})$" if whole else rf"(?<!\w)({body})(?!\w)")


def build_language_patterns():
    """Language-dependent voice patterns: wake word in live (Vosk) text, stop words, exit phrases."""
    global WAKE_LIVE, STOP_RE, EXIT_RE, WATCH_RE, WATCHED_RE
    extras = "".join("|" + re.escape(e[:3]) for e in settings.read().get("wake_extras", []) if len(e) >= 3)
    WAKE_LIVE = re.compile(r"^\W*(hey\s+)?(cl|kl|dip|deep|dib|tip|sky|skay" + extras + ")", re.I)
    STOP_RE = _words_re("stop")
    EXIT_RE = _words_re("exit", whole=True)
    WATCH_RE = re.compile(_words_re("watch").pattern.replace(r"(?<!\w)", "^", 1))
    WATCHED_RE = _words_re("watch_done", whole=True)


build_language_patterns()


def known_locally(task: str) -> bool:
    """Done without Claude (or at least started so): no point in sending it early."""
    return bool(macro.find(task) or teach.find(task) or WATCH_RE.match(uia.fold(task)))


# ---- palette (theme.py: light or dark, like Windows) ----
TRANSPARENT = th.KEY
BG = FIELD = th.SURFACE
EDGE, TEXT, MUTED, GREEN, YELLOW, RED, BLUE, ACCENT, DRY_BG = (
    th.EDGE, th.TEXT, th.MUTED, th.GREEN, th.YELLOW, th.RED, th.BLUE, th.ACCENT, th.DRY_BG)
RECENT = bridge.ROOT / "logs" / "recent.json"  # last typed/spoken commands, for the suggestions

W, H_SMALL, H_LARGE, R = 480, 56, 380, 27


def font(families, size, bold=False):
    have = set(tkfont.families())
    fam = next((a for a in families if a in have), "Segoe UI")
    return (fam, size, "bold" if bold else "normal")


class App:
    def __init__(self, dry: bool = False):
        self.dry = dry
        self.process = None
        self.running = False
        self.q: queue.Queue = queue.Queue()
        self.h, self.panel = H_SMALL, None  # panel under the input: None | "log" | "suggest" | "question"
        self._anim = 0
        self._note = None  # (text, color): short message shown inside the empty input
        self._last_esc = 0.0
        self._shown = False
        self.auto = True          # picks up speech that starts with "DeepDive, ..." by itself
        self.conversation = False  # opened once "DeepDive" is said: every utterance is a command until "exit"
        self._forced = False
        self.transcriber = voice.make_transcriber() if voice else None
        self.draft_transcriber = voice.DraftTranscriber() if (voice and SPECULATIVE) else None
        self.listener = None
        self.live = None           # streaming live transcript (Vosk)
        self.question_port = None  # if DeepDive asked a question: where the answer goes
        self.m: dict = {}          # stage timings of this task
        self._agent = None
        self._transcribing = False
        self._held = None          # (text, forced): unfinished sentence waiting for its continuation
        self.spec = None           # task sent early (before speech ended)
        self._spec_lock = threading.Lock()
        self._recorder: teach.Recorder | None = None  # while the user shows a task
        self._taught: list | None = None  # shown steps that wait for a name
        self._taught_name = ""
        self._selection = None    # (time, uia.selection()): text the user has selected
        self._voice_running = False
        self.watcher = intervention.Watcher(lambda reason: self.q.put(("intervention", reason)))

        r = self.root = tk.Tk()
        r.withdraw()
        r.overrideredirect(True)
        r.attributes("-topmost", True)
        r.configure(bg=TRANSPARENT)
        r.wm_attributes("-transparentcolor", TRANSPARENT)

        self.F_INPUT = font(["Segoe UI Variable Text", "Segoe UI"], 12)
        self.F_SMALL = font(["Segoe UI Variable Text", "Segoe UI"], 9)
        self.F_LOG = font(["Segoe UI Variable Text", "Segoe UI"], 10)
        self.F_MONO = font(["Cascadia Mono", "Cascadia Code", "Consolas"], 9)

        self.c = tk.Canvas(r, bg=TRANSPARENT, highlightthickness=0, bd=0)
        self.c.pack(fill="both", expand=True)

        # small box: [logo] [input] [● 🌐 🎙 ≡ ⚙ ✕]
        self.bar = tk.Frame(self.c, bg=FIELD)
        self.logo_c = tk.Canvas(self.bar, width=36, height=40, bg=FIELD, highlightthickness=0, bd=0, cursor="fleur")
        self.logo_c.pack(side="left", padx=(2, 6))
        self._logo_img = logo.logo_image(34)
        self.logo_c.create_image(18, 20, image=self._logo_img)
        self.logo_c.bind("<ButtonPress-1>", self._drag_start)
        self.logo_c.bind("<B1-Motion>", self._drag)
        self.entry_text = tk.StringVar(r)
        self.entry = tk.Entry(self.bar, font=self.F_INPUT, bg=FIELD, fg=TEXT, relief="flat", textvariable=self.entry_text,
                              insertbackground=ACCENT, insertwidth=2, highlightthickness=0, bd=0)
        self.entry.pack(side="left", fill="x", expand=True, ipady=4)
        # placeholder / short message: lies over the empty input, so the text in the input is always the user's
        self.ghost = tk.Label(self.entry, bg=FIELD, fg=MUTED, font=self.F_INPUT, anchor="w", padx=0, pady=0, bd=0,
                              cursor="xterm")
        self.ghost.bind("<Button-1>", lambda e: (self.entry.focus_force(), self._suggest()))

        def button(name, hover, cmd, size=18):
            b = icons.IconButton(self.bar, name, size, MUTED, bg=FIELD, cursor="hand2")
            b.pack(side="right", padx=(5, 5))
            b.bind("<Button-1>", lambda e: cmd())
            b.bind("<Enter>", lambda e: b.config(fg=hover))
            b.bind("<Leave>", lambda e: (b.config(fg=MUTED), self._mic_color()))
            return b
        self.close_b = button("close", RED, self.close, 16)
        self.settings_b = button("gear", TEXT, self._open_settings)
        self.settings_tip = th.Tooltip(self.settings_b, lambda: t("settings"))
        self.settings = settings_window.SettingsWindow(r)
        self.log_b = button("list", TEXT, self._toggle_log)
        self.mic = button("mic", ACCENT, lambda: self.q.put(("mic", None)))  # during a conversation: click to leave it
        self.mic.bind("<Button-3>", lambda e: self.q.put(("auto_toggle", None)))  # right click: "DeepDive, …" auto-listening
        self.lang_b = button("globe", TEXT, self._language_menu, 17)
        self.status_dot = icons.IconButton(self.bar, "dot", 12, GREEN, bg=FIELD)
        self.status_dot.pack(side="right", padx=(6, 2))
        if dry:
            self.dry_badge = tk.Label(self.bar, text=t("dry_badge"), bg=DRY_BG, fg=YELLOW,
                                      font=(self.F_SMALL[0], 8, "bold"))
            self.dry_badge.pack(side="right", padx=(6, 2))
        self.entry_text.trace_add("write", lambda *_: self._typed())
        self._show_ghost()
        self.entry.bind("<FocusIn>", lambda e: self._focus(True))
        self.entry.bind("<FocusOut>", lambda e: self._focus(False))
        self.entry.bind("<Button-1>", lambda e: self._suggest(), add="+")
        self.entry.bind("<Down>", lambda e: self._pick(1))
        self.entry.bind("<Up>", lambda e: self._pick(-1))
        self.entry.bind("<Return>", lambda e: self.start())
        self.entry.bind("<Escape>", lambda e: self.hide())

        # log (opened with ≡; opens by itself on errors and questions)
        self.log = tk.Text(self.c, bg=BG, fg=TEXT, font=self.F_LOG, relief="flat", bd=0,
                           wrap="word", state="disabled", highlightthickness=0, padx=4, pady=2,
                           spacing1=3, spacing3=3, cursor="arrow")
        g = self.log
        g.tag_config("task", foreground=TEXT, font=(self.F_LOG[0], 10, "bold"), spacing1=10)
        g.tag_config("say", foreground=th.SOFT, lmargin1=18, lmargin2=18)
        g.tag_config("action", foreground=BLUE, font=self.F_MONO, lmargin1=18, lmargin2=34)
        g.tag_config("approval", foreground=YELLOW, lmargin1=18, lmargin2=18)
        g.tag_config("ok", foreground=GREEN, lmargin1=18)
        g.tag_config("error", foreground=RED, lmargin1=18, lmargin2=18)
        g.tag_config("muted", foreground=MUTED, font=self.F_MONO)
        self.hint = tk.Label(self.c, bg=BG, fg=MUTED, font=self.F_SMALL, text=t("hint"))

        self.below = tk.Frame(self.c, bg=BG)  # suggestions or DeepDive's question

        # island at the top + DeepDive cursor
        self.overlay = Overlay(r, self.F_INPUT[0])
        self.badge = ConversationBadge(r, lambda: self.q.put(("mic", None)))
        self.watch_card = WatchCard(r, lambda: self.q.put(("watched", True)), lambda: self.q.put(("watched", False)))
        self._taskbar_button()

        self._draw(H_SMALL)
        keyboard.add_hotkey(HOTKEY, lambda: self.q.put(("toggle", None)), suppress=True)
        if voice:
            keyboard.add_hotkey(VOICE_HOTKEY, lambda: self.q.put(("voice_now", None)), suppress=True)
            self.transcriber.load_in_background()
            if self.draft_transcriber:
                self.draft_transcriber.load_in_background()
            self._start_live()
            try:
                self.stream = voice.StreamTranscriber(self.transcriber)
                self.listener = voice.Listener(
                    on_frame=self._live_frame,
                    on_early=self._early,  # speculative sending + (on the GPU) early transcription
                    on_start=self._voice_started,
                    on_level=self.overlay.level,
                    on_chunk=None,  # chunked transcription slows Whisper down (each call is a 30 s window)
                    on_done=self._voice_done)
                self.listener.start()
                if self.auto:
                    self.listener.enabled.set()
            except Exception as e:
                self.listener = None
                self.root.after(500, lambda h=str(e): self.write(f"⚠ {t('mic_failed')}: {h}"))
        threading.Thread(target=self._udp_listen, daemon=True).start()
        uia.preload()  # Start menu list for quick commands
        bridge.remove_empty_logs()
        threading.Thread(target=self._clean_logs, daemon=True).start()
        bridge.warm(dry)  # get the Claude Code sessions ready in advance
        keyboard.on_press_key("esc", self._esc, suppress=False)
        r.after(40, self._process)
        self.show()
        self._mic_color()
        if os.environ.get("DEEPDIVE_PREVIEW") != "1":
            r.after(200, lambda: ctypes.windll.user32.SetWindowDisplayAffinity(
                ctypes.windll.user32.GetParent(r.winfo_id()) or r.winfo_id(), 0x11))  # keep out of screenshots

    # ---------- taskbar ----------
    def _taskbar_button(self):
        """The command box is borderless, so Windows gives it no taskbar button. A minimized, invisible host window
        carries DeepDive's name and icon there: clicking it opens the box, closing it quits DeepDive."""
        try:  # own taskbar identity, so the icon is DeepDive's and not Python's
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("DeepDive.DesktopAgent")
        except Exception:
            pass
        h = self.taskbar = tk.Toplevel(self.root)
        h.title("DeepDive")
        ico = bridge.ROOT / "deepdive.ico"
        if ico.exists():
            h.iconbitmap(str(ico))
            self.root.iconbitmap(str(ico))
        h.geometry("1x1-32000-32000")
        h.attributes("-alpha", 0.0)
        h.protocol("WM_DELETE_WINDOW", self.close)
        h.iconify()

        def restored(_e=None):
            if h.state() == "normal":  # taskbar button clicked
                h.after(10, h.iconify)
                if not self.running:
                    self.hide() if self._shown else self.show()
        h.bind("<Map>", restored)

    # ---------- settings ----------
    def _open_settings(self):
        self.settings_tip.hide()
        self.settings.open(listener=self.listener)

    # ---------- language ----------
    def _start_live(self):
        """Live transcript (Vosk) for the current language; its model may be downloaded first, so off the UI thread."""
        self.live = None
        lang = i18n.current()

        def work():
            try:
                live = voice.LiveTranscriber(lambda m: self.q.put(("live", m)))
            except Exception as e:
                return self.q.put(("log", f"• {t('live_off')}: {str(e)[:120]}"))
            if i18n.current() == lang:  # not switched again meanwhile
                self.live = live
        threading.Thread(target=work, daemon=True).start()

    def _live_frame(self, f):
        if self.live:
            self.live.frame(f)

    def _language_menu(self):
        m = tk.Menu(self.root, tearoff=0, bg=BG, fg=TEXT, activebackground=EDGE, activeforeground=TEXT,
                    font=self.F_LOG, bd=0)
        cur = tk.StringVar(value=i18n.current())
        full = [c for c in i18n.LANGUAGES if i18n.has_ui(c)]
        other = [c for c in i18n.LANGUAGES if c not in full]
        for code in sorted(full, key=i18n.native_name):
            m.add_radiobutton(label=i18n.native_name(code), value=code, variable=cur,
                              command=lambda c=code: self.set_language(c))
        if other:
            sub = tk.Menu(m, tearoff=0, bg=BG, fg=TEXT, activebackground=EDGE, activeforeground=TEXT, font=self.F_LOG)
            for code in sorted(other, key=i18n.native_name):
                sub.add_radiobutton(label=i18n.native_name(code), value=code, variable=cur,
                                    command=lambda c=code: self.set_language(c))
            m.add_separator()
            m.add_cascade(label=t("more_languages"), menu=sub)
        x, y = self.lang_b.winfo_rootx(), self.lang_b.winfo_rooty() + self.lang_b.winfo_height() + 4
        m.tk_popup(x, y)

    def set_language(self, code: str):
        if code == i18n.current():
            return
        i18n.set_language(code)
        build_language_patterns()
        # static texts
        self._close_panel()
        self._show_ghost()
        self.hint.config(text=t("hint"))
        self.settings.redraw()
        if self.dry:
            self.dry_badge.config(text=t("dry_badge"))
        # speech: Whisper reads the language on every call; the live (Vosk) model is per language
        if voice and self.listener:
            self._start_live()
        bridge.restart_all()  # new system prompt (reply language)
        note = "" if i18n.has_ui(code) else f" {t('interface_english')}"
        self._info(f"{t('language')}: {i18n.native_name(code)}{note}", 2.5)
        self.write(f"• {t('language')}: {i18n.native_name(code)}{note}")

    # ---------- drawing ----------
    def _draw(self, h: int, window_h: int | None = None):
        """The command box: one card; the panel (log, suggestions, question) opens inside it, below the input."""
        self.h = h
        sw = self.root.winfo_screenwidth()
        if not hasattr(self, "_pos"):
            self._pos = (sw // 2 - W // 2, 12)  # top center
        self.root.geometry(f"{W}x{window_h or h}+{self._pos[0]}+{self._pos[1]}")
        c = self.c
        focused = getattr(self, "_focused", False)
        self._bg_image = ImageTk.PhotoImage(th.card(W, h, R, FIELD, th.mix(EDGE, ACCENT, 0.8) if focused else EDGE,
                                                    TRANSPARENT, 1.3))
        c.delete("bg", "win")
        c.create_image(0, 0, image=self._bg_image, anchor="nw", tags="bg")
        c.create_window(14, 7, anchor="nw", window=self.bar, width=W - 28, height=H_SMALL - 14, tags="win")
        if h > H_SMALL:
            c.create_line(22, H_SMALL, W - 22, H_SMALL, fill=EDGE, tags="bg")
            if self.panel == "log" and h > H_SMALL + 60:
                c.create_window(22, H_SMALL + 10, anchor="nw", window=self.log, width=W - 44,
                                height=h - H_SMALL - 10 - 30, tags="win")
                c.create_window(W // 2, h - 16, anchor="center", window=self.hint, tags="win")
            elif self.panel in ("suggest", "question", "name"):
                c.create_window(12, H_SMALL + 6, anchor="nw", window=self.below, width=W - 24,
                                height=max(1, h - H_SMALL - 26), tags="win")

    def _open_panel(self, panel: str | None, h: int = H_SMALL):
        """Opens/closes the panel with a short slide."""
        self.panel = panel or self.panel
        self._anim += 1
        run, h0, t0 = self._anim, self.h, time.time()

        def frame():
            if run != self._anim:  # another size was asked for meanwhile
                return
            p = min(1.0, (time.time() - t0) / 0.16)
            if p >= 1:
                self.panel = panel
            # the window has the larger size for the whole slide (resizing it every frame flashes black)
            self._draw(round(h0 + (h - h0) * (1 - (1 - p) ** 3)), max(h, h0) if p < 1 else None)
            if p < 1:
                self.root.after(12, frame)
        if not self._shown or h0 == h:
            self.panel = panel
            return self._draw(h)
        frame()

    def _close_panel(self):
        if self.panel or self.h != H_SMALL:
            self._open_panel(None)

    def _toggle_log(self, open_: bool | None = None):
        open_ = (self.panel != "log") if open_ is None else open_
        self._open_panel("log", H_LARGE) if open_ else self._close_panel()

    def _focus(self, has: bool):
        self._focused = has
        if not has and self.panel == "suggest":
            return self._close_panel()
        self._draw(self.h)

    # ---------- input: placeholder, short messages, suggestions ----------
    def _show_ghost(self):
        text, color = self._note or (t("placeholder"), MUTED)
        if self.entry.get():
            return self.ghost.place_forget()
        self.ghost.config(text=text, fg=color)
        self.ghost.place(x=5, rely=0.5, anchor="w", relwidth=1.0)

    def _typed(self):
        if self.entry.get():
            self._note = None
            if self.panel == "suggest" and not getattr(self, "_picking", False):
                self._close_panel()
        self._show_ghost()

    def _info(self, text: str, seconds: float = 3.0, color: str = MUTED):
        """Short message: inside the command box while it is open, otherwise on the island."""
        if not self._shown:
            return self.overlay.info(text, seconds, color)
        self._note = note = (text, color)
        self._show_ghost()

        def expire():
            if self._note is note:
                self._note = None
                self._show_ghost()
        self.root.after(int(seconds * 1000), expire)

    def _recent(self) -> list[str]:
        try:
            return [x for x in json.loads(RECENT.read_text(encoding="utf-8")) if isinstance(x, str)][:3]
        except (OSError, ValueError):
            return []

    def _remember(self, task: str):
        rest = [x for x in self._recent() if uia.fold(x) != uia.fold(task)]
        try:
            RECENT.parent.mkdir(exist_ok=True)
            RECENT.write_text(json.dumps([task[:200], *rest][:3], ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass

    def _clear_below(self):
        for w in self.below.winfo_children():
            w.destroy()

    def _suggest(self):
        """Recent commands and examples under the empty input. Choosing one only fills the input; Enter runs it."""
        if self.running or self.entry.get() or self.panel:
            return
        self._clear_below()
        self._rows, self._row = [], -1
        recent = self._recent()
        seen = {uia.fold(x) for x in recent}
        examples = [x for x in (t("ex1"), t("ex2"), t("ex3")) if uia.fold(x) not in seen][:2 if recent else 3]
        h = 26
        for title, icon, items in ((t("recent"), "clock", recent), (t("learned_title"), "check", teach.names()[:3]),
                                   (t("try_saying"), "spark", [*examples[:2], t("watch_me")])):
            if not items:
                continue
            tk.Label(self.below, text=title, bg=BG, fg=MUTED, font=self.F_SMALL, anchor="w").pack(fill="x", padx=12, pady=(6, 2))
            h += 27
            for text in items:
                row = tk.Label(self.below, text="  " + text, image=icons.image(icon, 15, MUTED), compound="left", bg=BG,
                               fg=TEXT, font=self.F_LOG, anchor="w", padx=12, cursor="hand2", height=30, bd=0)
                row.pack(fill="x")
                h += 30
                i = len(self._rows)
                self._rows.append((row, text))
                row.bind("<Enter>", lambda e, i=i: self._mark_row(i))
                row.bind("<Button-1>", lambda e, i=i: self._use(i))
        self._open_panel("suggest", H_SMALL + h)

    def _mark_row(self, i: int):
        self._row = i
        for n, (row, _) in enumerate(self._rows):
            row.config(bg=th.RAISED if n == i else BG)

    def _use(self, i: int):
        self.entry.delete(0, "end")
        self.entry.insert(0, self._rows[i][1])  # typing closes the panel
        self.entry.icursor("end")
        self.entry.focus_force()

    def _pick(self, step: int):
        if self.panel != "suggest":
            self._suggest()
            return "break"
        self._mark_row((self._row + step) % len(self._rows) if self._row >= 0 or step > 0 else len(self._rows) - 1)
        self._picking = True  # keep the panel open while moving with the arrow keys
        self.entry.delete(0, "end")
        self.entry.insert(0, self._rows[self._row][1])
        self.entry.icursor("end")
        self._picking = False
        return "break"

    def _show_question(self, text: str):
        self._clear_below()
        l = tk.Label(self.below, text=text, bg=BG, fg=TEXT, font=(self.F_LOG[0], 11), anchor="w", justify="left",
                     wraplength=W - 60)
        l.pack(fill="x", padx=12, pady=(8, 0))
        l.update_idletasks()
        self._info(t("answer_prompt"), 90, YELLOW)
        self._open_panel("question", H_SMALL + l.winfo_reqheight() + 34)

    def _drag_start(self, e):
        self._dx, self._dy = e.x_root - self.root.winfo_x(), e.y_root - self.root.winfo_y()

    def _drag(self, e):
        self._pos = (e.x_root - self._dx, e.y_root - self._dy)
        self.root.geometry(f"+{self._pos[0]}+{self._pos[1]}")
        x, y = self._pos[0] + W / 2, self._pos[1]  # the island opens where the box is (on the main screen)
        o = self.overlay
        inside = 200 < x < o.sw - 200 and 0 <= y < o.sh - 240
        o.anchor = (x, y) if inside else (o.sw / 2, 12)

    def _status(self, color: str):
        self.status_dot.config(fg=color)

    @staticmethod
    def _clean_logs():
        while True:  # it may stay open for days
            logs.clean()
            memory.drop_old_tasks()
            time.sleep(12 * 3600)

    # ---------- voice ----------
    def _mic_color(self):
        if not voice or not self.listener:
            self.mic.config(fg=th.DISABLED)
        else:
            self.mic.config(fg=GREEN if self.auto else MUTED)

    def _conversation_on(self):
        if not self.conversation:
            self.conversation = bridge.conversation = True  # the context stays open as long as this
            if self.listener:
                self.listener.enabled.set()
            self.write(f"• 🎙 {t('conversation_on')}")
            self.badge.show()

    def _conversation_off(self, quiet: bool = False):
        """Leave the voice conversation, back to the typed box."""
        if not self.conversation:
            return
        self.conversation = bridge.conversation = False
        self.badge.hide()
        if self.listener and not self.auto and not self.running:
            self.listener.enabled.clear()
        if not quiet:
            self.write(f"• ⌨ {t('conversation_off')}")
            self.show(note=(t("typed_mode_info"), 2.5, MUTED))

    def _voice_now(self):
        if not self.listener:
            return self.write(f"⚠ {t('voice_off')}: {globals().get('VOICE_ERROR', t('no_mic'))}")
        self._forced = True
        self.listener.listen_now()
        self.overlay.listening()
        self.hide()  # the box turns into the voice wave

    def _voice_started(self):
        self.stream.begin()
        self.q.put(("voice_started", None))
        if not self.running:
            self._prepare_screen()  # screenshot as soon as speech starts: used for speculative sending

    def _early(self, rec, no):
        if not self.running and not self.question_port and self.draft_transcriber:
            # first pause: send the task early with the small Whisper (CPU) draft; large Whisper (GPU) runs in parallel
            threading.Thread(target=self._draft_text, args=(rec, no), daemon=True).start()
        if voice.BACKEND != "dml":
            return  # early transcription is a burden on the CPU, GPU only
        if (self.running and not self.question_port) or getattr(self, "_early_busy", False):
            return  # do not pile up while the previous early transcription is still running
        self._early_busy = True
        ev = threading.Event()
        self._early_result = (no, ev, [None])
        try:
            self._early_result[2][0] = self.transcriber.transcribe(rec)
        except Exception:
            pass
        finally:
            self._early_busy = False
            ev.set()

    def _voice_done(self, rec):
        forced, self._forced = self._forced, False
        if self.running and not self.question_port:
            return  # while a task runs only the live transcript is searched for "stop"; spare Whisper
        d = self.listener
        if not len(rec):  # nothing was said (forced listening timed out): do not let Whisper guess
            return self.q.put(("voice_text", ("", forced)))
        if not self.running:
            self.m = {"speech_end": d.last_voice_t, "end_decided": d.end_t, "audio_s": len(rec) / 16000}
        self.q.put(("transcribing", None))
        self._transcribing = True
        if not self.running:
            threading.Thread(target=self._prepare_screen, daemon=True).start()  # in parallel with STT
        try:
            e = getattr(self, "_early_result", None)
            if e and d.early_valid == e[0] and e[1].wait(30) and e[2][0] is not None:
                text = e[2][0]  # transcription started during the silence: same utterance
                self.m["early"] = True
            else:
                text = self.stream.finish(rec)
            if not self.running:
                self.m["stt_done"] = time.perf_counter()
        except Exception as e:
            self.q.put(("log", f"⚠ {e}"))
            text = ""
        if forced and not text:
            text = "…"  # a sound was heard but no words: "say it again" instead of silence
        self.q.put(("voice_text", (text, forced)))
        self._transcribing = False

    def _prepare_screen(self):
        """Grab the screen as soon as speech ends (alongside STT); it is sent with the task."""
        threading.Thread(target=self._read_selection, daemon=True).start()
        try:
            if self._agent is None:
                from agent import Agent
                self._agent = Agent(log=lambda m: None, dry=True, api=False)
                self._agent.jpeg = True
            t0 = time.perf_counter()
            self._ready_screen = (t0, self._agent.screen())
            self.m["screen_s"] = time.perf_counter() - t0
        except Exception as e:
            self._ready_screen = None
            self.q.put(("log", f"⚠ {t('screen_failed')}: {e}"))

    def _read_selection(self):
        ready = self._sel_ready = threading.Event()
        try:
            hwnd = quick._target_window()
            end = time.time() + 0.3  # the command box has just closed: the user's window comes to the front again
            while not self._shown and hwnd and uia.foreground_window()[0] != hwnd and time.time() < end:
                time.sleep(0.02)
            self._selection = (time.perf_counter(), uia.selection(hwnd) if hwnd else None)
        except Exception:
            self._selection = None
        ready.set()

    def _selected(self) -> dict | None:
        """What was selected when the command was given (waits a little if it is still being read)."""
        if (ready := getattr(self, "_sel_ready", None)):
            ready.wait(0.7)
        s = self._selection
        return s[1] if s and time.perf_counter() - s[0] < 30 else None

    # ---------- learning by watching ----------
    def _watch(self, name: str = ""):
        """Record what the user does until they say they are finished."""
        self._taught, self._taught_name = None, name
        self._recorder = r = teach.Recorder(lambda n: self.q.put(("watch_step", n)))
        self._close_panel()
        self.overlay.clear()
        self.overlay.hide()
        self.hide()
        self.watch_card.show()
        self.watcher.recorder = r.feed
        self.write(f"• {t('watching', n=0)}")

        def limit():
            if self._recorder is r:
                self._watched(True) if r.full else self.root.after(1000, limit)
        limit()

    def _watched(self, keep: bool):
        r, self._recorder = self._recorder, None
        self.watcher.recorder = None
        self.watch_card.hide()
        if not r:
            return

        def work():
            steps = r.stop()
            if keep:
                self.q.put(("taught", steps))
        threading.Thread(target=work, daemon=True).start()
        if not keep:
            self.show(note=(t("discarded"), 2.5, MUTED))

    def _ask_name(self):
        """The recorded steps and the question for a name; Enter saves."""
        steps = self._taught
        self._clear_below()
        tk.Label(self.below, text=t("name_prompt"), bg=BG, fg=TEXT, font=(self.F_LOG[0], 11), anchor="w").pack(
            fill="x", padx=12, pady=(8, 4))
        lines = [f"{i}. {teach.readable(s)}" for i, s in enumerate(steps, 1)]
        if len(lines) > 9:
            lines = lines[:8] + [f"… +{len(lines) - 8}"]
        l = tk.Label(self.below, text="\n".join(x[:86] for x in lines), bg=BG, fg=MUTED, font=self.F_SMALL, anchor="w",
                     justify="left")
        l.pack(fill="x", padx=12)
        drop = tk.Label(self.below, text=t("discard"), bg=BG, fg=RED, font=self.F_SMALL, anchor="w", cursor="hand2")
        drop.pack(anchor="w", padx=12, pady=(4, 0))
        drop.bind("<Button-1>", lambda e: self._drop_taught())
        l.update_idletasks()
        if self._taught_name and not self.entry.get():
            self.entry.insert(0, self._taught_name)
            self.entry.icursor("end")
        self._info(t("name_example"), 90, MUTED)
        self._open_panel("name", H_SMALL + l.winfo_reqheight() + 92)

    def _drop_taught(self):
        self._taught = None
        self.entry.delete(0, "end")
        self._close_panel()
        self._info(t("discarded"), 2.5)

    def _save_taught(self, name: str):
        k = uia.fold(name)
        if STOP_RE.fullmatch(k) or EXIT_RE.match(k) or WATCH_RE.match(k) or not teach.save(name, self._taught):
            return self._info(t("name_prompt"), 4, YELLOW)
        self._taught = None
        self.entry.delete(0, "end")
        self._close_panel()
        self._note = None
        name = name.strip(" .")
        self.write(f"• {t('skill_saved', name=name)}")
        self._info(f"✓ {t('log_learned')}: {name}", 5, GREEN)  # the whole sentence does not fit in the box

    # ---------- speculative sending ----------
    def _draft_text(self, rec, no):
        """Draft text from the small Whisper at the first pause (0.3 s); unused if speech continued meanwhile."""
        try:
            text = self.draft_transcriber.transcribe(rec)
        except Exception as e:
            return self.q.put(("log", f"⚠ draft: {e}"))
        if text and self.listener and self.listener.early_valid == no:
            self.q.put(("spec", text))

    def _spec_start(self, draft: str):
        """Sends the task to DeepDive early with the small-Whisper draft (while the large Whisper produces the final text).
        DeepDive starts thinking and planning; actions wait in MCP until gate.flag is deleted (final text arrives)."""
        if not SPECULATIVE or self.running or self.question_port or self.spec:
            return
        woke, task = voice.split_wake(draft)
        if not woke and not self._forced:
            return
        task = task if woke else draft.strip()
        if len(task.split()) < 2 or STOP_RE.search(uia.fold(task)) or known_locally(task):
            return
        o = bridge.pick(self.dry)
        if not o.alive():  # no warm process: no point in sending early
            o.busy = False
            return
        screen = getattr(self, "_ready_screen", None)
        s = self.spec = {"task": task, "confirmed": False, "cancelled": False, "buffer": [], "session": o,
                         "done": False, "process": None, "send": time.perf_counter(), "send_wall": time.time()}
        text = (f"{task}\n\n(This task was taken from the live recognizer WHILE THE USER WAS SPEAKING; it is a rough draft and "
                "words may be misheard. The final text will be reported in the result of the first action tool; actions are "
                "held until then. Plan and call the first step right away.)")

        def work():
            try:
                o.run(text, lambda m: self._spec_log(s, ("log", m)), lambda p: s.__setitem__("process", p),
                      screen_jpeg_b64=screen[1] if screen else None, on_first=lambda m: self._spec_log(s, ("first", m)),
                      gate=True, macro_key=task, selection=self._selected(), on_answer=lambda m: self._spec_log(s, ("answer", m)))
            except Exception as e:
                self._spec_log(s, ("log", f"⚠ {e}"))
            finally:
                with self._spec_lock:
                    s["done"] = True
                    if s["confirmed"] and not s["cancelled"]:
                        self.m["model"] = dict(o.metrics)
                        self.q.put(("finished", None))

        threading.Thread(target=work, daemon=True).start()

    def _spec_log(self, s, event):
        with self._spec_lock:
            if s["cancelled"]:
                return
            if s["confirmed"]:
                self.q.put(event)
            else:
                s["buffer"].append(event)

    def _spec_cancel(self, s):
        with self._spec_lock:
            s["cancelled"] = True
        GATE.unlink(missing_ok=True)
        bridge.stop(s["process"] or s["session"].p)

    def _spec_confirm(self, s, task: str, forced: bool):
        changed = uia.similarity(s["task"], task) < 0.9
        FINAL.write_text(json.dumps({"text": task, "changed": changed}, ensure_ascii=False), encoding="utf-8")
        self._prepare_task(voiced=True)
        self.process = s["process"]
        self.m.update(send=s["send"], send_wall=s["send_wall"], speculative=True)
        with self._spec_lock:
            s["confirmed"] = True
            buf, s["buffer"] = s["buffer"], []
            done = s["done"]
        for event in buf:
            self.q.put(event)
        GATE.unlink(missing_ok=True)  # actions released
        self.write(f"• ⚡ {t('sent_early')}" + (f" ({t('sent_early_fixed', draft=s['task'][:40])})" if changed else ""))
        if done:
            self.m["model"] = dict(s["session"].metrics)
            self.q.put(("finished", None))

    HOLD_MS = 1800

    def _hold(self, text: str, forced: bool):
        """The sentence stopped at "and", "but" …: keep listening and join it with what comes next."""
        self._held = held = (text, forced)
        self.listener.enabled.set()
        self.overlay.listening()

        def expire():
            if self._held is not held:  # the continuation arrived
                return
            if self.listener.speaking or self._transcribing:
                return self.root.after(200, expire)
            self._held = None
            self._voice_text(text, forced, final=True)
        self.root.after(self.HOLD_MS, expire)

    def _voice_text(self, text: str, forced: bool, final: bool = False):
        if self._recorder:  # showing a task: only "I'm done" counts
            if WATCHED_RE.match(uia.fold(voice.split_wake(text)[1] or text)):
                self._watched(True)
            return
        if self._held:
            (first, first_forced), self._held = self._held, None
            forced = forced or first_forced
            if text and not voice.is_noise(text):
                text = f"{first.rstrip(' .,…')} {text}"
            else:  # only noise followed: go on with what there is
                text, final = first, True
        if (not final and self.listener and (not self.running or self.question_port) and voice.unfinished(text)
                and (forced or self.conversation or self.question_port or voice.split_wake(text)[0])):
            return self._hold(text, forced)
        s = self.spec
        if s and not s["confirmed"]:
            self.spec = None
            woke, task = voice.split_wake(text)
            task = task if woke else text.strip()
            valid = (not voice.is_noise(text) and (woke or forced) and task and not STOP_RE.search(uia.fold(task))
                     and not known_locally(task))
            if valid and not (s["done"] and uia.similarity(s["task"], task) < 0.9):
                return self._spec_confirm(s, task, forced)
            self._spec_cancel(s)  # invalid/too different: the early send is dropped, the normal path follows
        if self.question_port:  # spoken answer to DeepDive's question (no need to say "DeepDive")
            if voice.is_noise(text):  # silence or a Whisper invention is not an answer: keep waiting
                self._info(t("didnt_catch"), 2.5, YELLOW)
                if self.listener:
                    self._forced = True
                    self.listener.listen_now()
                return
            return self._answer_question(text)
        if voice.is_noise(text):
            if forced and text:  # something was heard but not understood (silence stays silent)
                self._info(t("didnt_catch"), 2.5, YELLOW)
            elif not self.running:
                self.overlay.hide()
            return
        woke, task = voice.split_wake(text)
        if self.running:
            if (woke or self.conversation) and STOP_RE.search(uia.fold(task)):
                self._stop("■ " + t("stopped_by_voice"))
            return
        if (woke or forced or self.conversation) and EXIT_RE.match(uia.fold(task or text)):
            if self.conversation:
                return self._conversation_off()
            return self._info(t("already_typed"), 2)
        if self.conversation and not woke:
            task = text.strip()  # no wake word needed during a conversation
        elif not (forced or woke):
            # spoken without "DeepDive": ignore, but briefly show what was heard
            self._info(t("heard_hint", text=text[:50]), 2.5)
            return
        if not task:  # just "DeepDive": open the conversation and wait for the command
            self._conversation_on()
            self._info(t("yes_what"), 2.0)
            return self.root.after(300, self._voice_now)
        self._conversation_on()
        self._info(f"“{task}”", 1.2, GREEN)
        self.entry.delete(0, "end")
        self.entry.config(fg=TEXT)
        self.entry.insert(0, task)
        self._voice_task = True
        self.start()

    def _udp_listen(self):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.bind(("127.0.0.1", OVERLAY_PORT))
        except OSError as e:
            return self.q.put(("log", f"⚠ {t('overlay_failed')}: {e}"))
        while True:
            data, _ = s.recvfrom(65536)
            try:
                self.q.put(("overlay", json.loads(data.decode("utf-8"))))
            except Exception:
                pass

    def _overlay_event(self, o: dict):
        k, kind, x, y, text = self.overlay, o.get("type"), o.get("x"), o.get("y"), o.get("text")
        if kind == "looking":
            k.thinking(t("looking"))
        elif kind == "working":
            k.working(text or t("working"))
        elif kind in ("left_click", "double_click", "triple_click", "right_click", "middle_click"):
            k.working({"double_click": t("double_clicking"), "right_click": t("right_clicking")}.get(kind, t("clicking")))
            if x is not None:
                k.cursor(x, y, click=True)
        elif kind in ("mouse_move", "left_click_drag"):
            k.working(t("dragging") if kind == "left_click_drag" else t("moving_cursor"))
            if x is not None:
                k.cursor(x, y)
        elif kind == "scroll":
            k.working(t("scrolling"))
            if x is not None:
                k.cursor(x, y)
        elif kind == "type":
            k.working(t("typing"))
            k.typing(text or "")
        elif kind == "key":
            k.working(f"{t('log_key')}  {text}")
        elif kind == "approval":
            self.watcher.stop()  # reaching for the buttons is not an intervention
            k.step(f"{t('approval')}: {text}")
            k.hide()  # the approval card takes the island's place
        elif kind == "approval_done":
            k.end_step("ok" if o.get("ok") else "bad")
            k.thinking(t("continuing"))
            # after a click the hand is still on the mouse: give it a moment before "touching the mouse stops"
            self.root.after(700 if o.get("clicked") else 0, lambda: self.running and self.watcher.start())
        elif kind == "highlight" and x is not None:
            k.highlight(x, y, text or t("click_here"), o.get("box"), bool(o.get("clear")))
        elif kind == "question":
            self.question_port = o.get("port")
            self.watcher.stop()  # typing/speaking the answer is not an intervention
            self._show_question(text or "")  # already in the log as a tool line
            self.show()
            if self.listener:
                self._forced = True
                self.listener.listen_now()
        if kind in ACTION_TYPES and "action" not in self.m and o.get("t") and self.m.get("send_wall"):
            self.m["action"] = o["t"] - self.m["send_wall"]

    # ---------- log ----------
    def write(self, msg: str):
        tag, text = "say", msg
        for prefix, tg in (("▶", "task"), ("💬", "say"), ("🖱", "action"), ("⌨", "action"), ("…", "action"),
                           ("•", "action"), ("⏳", "approval"), ("✔", "ok"), ("⚠", "error"), ("■", "error")):
            if msg.startswith(prefix):
                tag, text = tg, msg[len(prefix):].strip()
                break
        mark = {"task": "", "say": "", "action": "→ ", "approval": "⏳ ", "ok": "✓ ", "error": "! "}[tag]
        if tag == "error" or msg.startswith("❓"):
            self._toggle_log(True)
        if msg == "✗":  # the running step did not work (the model tries something else)
            return self.overlay.end_step("bad")
        text = text.replace("`", "")
        if self.running and msg[0] in "🖱⌨…":
            self.overlay.step(text)
        g = self.log
        g.config(state="normal")
        if tag == "task":
            g.insert("end", time.strftime("%H:%M  "), "muted")
        g.insert("end", mark + text + "\n", tag)
        g.see("end")
        g.config(state="disabled")
        if self.running and tag == "say":
            self.overlay.thinking(text.replace("\n", " ")[:90])

    # ---------- events ----------
    def _answer_question(self, answer: str):
        port, self.question_port = self.question_port, None
        if not port:
            return
        socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(answer.encode("utf-8"), ("127.0.0.1", port))
        self.write(f"▶ {t('answer')}: {answer or t('empty')}")
        self._note = None
        self._show_ghost()
        self.overlay.thinking(t("continuing"))
        self.hide()
        self.root.after(400, self.watcher.start)

    def _stop(self, message: str):
        if getattr(self, "_macro_stop", None):
            self._macro_stop.set()
        bridge.stop(self.process)
        self.watcher.stop()
        released = self.watcher.release_held()
        self.write(message + (f" · {t('released')}: {', '.join(released)}" if released else ""))

    def _esc(self, _e):
        if INJECTED.exists():  # an Esc pressed by the agent itself
            return
        now = time.time()
        if now - self._last_esc < 0.45:
            self.q.put(("stop", None))
        else:
            self.q.put(("esc", None))  # when idle: remove the answer card and the marks
        self._last_esc = now

    def _process(self):
        try:
            while True:
                kind, data = self.q.get_nowait()
                if kind == "log":
                    self.write(data)
                elif kind == "toggle":
                    if self._recorder:
                        self._watched(True)
                    elif not self.running:
                        self.hide() if self._shown else self.show(suggest=True)
                        # wakes the browser's accessibility tree, so the selection is there when the command comes
                        threading.Thread(target=self._read_selection, daemon=True).start()
                elif kind == "stop" and self.running:
                    self._stop("■ " + t("stopped_esc"))
                elif kind == "intervention" and self.running and not self.question_port:
                    self._stop("■ " + t("intervention", reason=t(data)))
                elif kind == "live":
                    if self.running:
                        if STOP_RE.search(uia.fold(data)) and not self.question_port:
                            self._stop("■ " + t("stopped_by_voice") + f" (“{data[-30:]}”)")
                    elif self.listener and self.listener.speaking:
                        if not self.overlay.center_mode and (self._forced or self.conversation or WAKE_LIVE.match(data)):
                            self.overlay.listening()
                elif kind == "answer":
                    self.overlay.answer(data)
                elif kind == "watch_step":
                    self.watch_card.steps(data)
                elif kind == "watched":
                    self._watched(data)
                elif kind == "taught":
                    if data:
                        self._taught = data
                        self.show()
                    else:
                        self.show(note=(t("nothing_shown"), 3, YELLOW))
                elif kind == "esc":
                    if not self.running:
                        self.overlay.clear()
                elif kind == "first":
                    self.m.setdefault("first_response", time.perf_counter())
                    self.overlay.thinking(data[:90] or t("responding"))
                elif kind == "mic":
                    if self.conversation and not self.running:
                        self._conversation_off()
                    elif not self.running:
                        self._voice_now()
                elif kind == "voice_now":
                    if not self.running:
                        self._voice_now()
                elif kind == "auto_toggle" and self.listener:
                    self.auto = not self.auto
                    (self.listener.enabled.set if self.auto else self.listener.enabled.clear)()
                    self._mic_color()
                    self._info(t("auto_on") if self.auto else t("auto_off"), 2)
                elif kind == "voice_started":
                    if not self.running and self._forced:
                        self.overlay.listening()
                elif kind == "transcribing":
                    if not self.running and self.overlay.center_mode:
                        self.overlay.understanding()
                elif kind == "voice_text":
                    self._voice_text(*data)
                elif kind == "spec":
                    self._spec_start(data)
                elif kind == "overlay":
                    if self.running:
                        self._overlay_event(data)
                elif kind == "finished":
                    self.running = False
                    VOICE_FLAG.unlink(missing_ok=True)
                    GATE.unlink(missing_ok=True)
                    self._voice_running = False
                    self.watcher.stop()
                    self.watcher.release_held()
                    self.question_port = None
                    self._write_metrics()
                    self.settings.show_usage()
                    if self.listener and not self.auto and not self.conversation:
                        self.listener.enabled.clear()
                    self._status(GREEN)
                    self.overlay.end_step("ok")
                    if self.conversation:  # voice conversation continues: the box stays closed, keep listening
                        self.overlay.hide()
                        self._info("✓ " + t("done_listening"), 3, GREEN)
                    else:
                        self.show(note=("✓ " + t("done"), 2.5, GREEN))
        except queue.Empty:
            pass
        self.root.after(40, self._process)

    def show(self, note: tuple | None = None, suggest: bool = False):
        """Open the command box; if the island is on screen it turns into the box."""
        if not self._shown:
            self._shown = True
            if self.overlay.to_box(W, self.h, lambda: self._shown and self._appear()):
                self.overlay.pill_mode = "hidden"
            else:
                self.overlay.hide()
                self._appear()
        if note:
            self._info(*note)
        if self._taught:
            self.root.after(60, self._ask_name)
        elif suggest:
            self.root.after(60, self._suggest)

    def _appear(self):
        self.root.deiconify()
        self.root.lift()
        self.root.after(30, lambda: self._shown and (self.root.focus_force(), self.entry.focus_set()))

    def hide(self):
        o = self.overlay
        if self._shown and self.root.state() == "normal" and (o.pill_mode != "hidden" or o.center_mode):
            o.from_box(W, self.h)  # the island takes over from the box
        self._shown = False
        o.morph = None
        self.root.withdraw()
        if self.panel in ("suggest", "question", "name"):
            self._close_panel()

    def start(self):
        task = self.entry.get().strip()
        if self.running and self.question_port and task:
            self.entry.delete(0, "end")
            return self._answer_question(task)
        if not task or self.running or self._recorder:
            return
        voiced = getattr(self, "_voice_task", False)
        if self._taught:
            self._voice_task = False
            return self._save_taught(task)
        self.entry.delete(0, "end")
        plain = task
        if (m := WATCH_RE.match(uia.fold(plain))):  # "watch me: download the weekly report"
            self._voice_task = False
            return self._watch(" ".join(plain.split()[len(m[0].split()):]).strip(" .,:;!-"))
        if not voiced:
            self._conversation_off(quiet=True)  # typed + Enter: switch to typed mode
        if voiced:
            self._voice_task = False
            task = (f"{task}\n\n(This task was transcribed from a voice command; there may be mishearings. Fix small "
                    "transcription errors, but if what is wanted is unclear do not guess from the screen: ask with ask_user.)")
            live = (self.live.text if self.live else "") or ""
            if live and uia.similarity(live, plain) < 0.85:
                task += f"\n(The second recognizer heard: “{live}”.)"
        else:
            self.m = {}
        screen = getattr(self, "_ready_screen", None)
        self._ready_screen = None
        self._prepare_task(voiced)
        self._remember(plain)

        if (skill := teach.find(plain)):
            return self._play_taught(plain, skill)
        action = None if self.dry else quick.find(plain)
        if action:
            return self._play_macro(plain, [], task, screen, action)
        steps = None if self.dry else macro.find(plain)
        if steps:
            return self._play_macro(plain, steps, task, screen)

        def work():
            try:
                b64 = None
                if screen and time.perf_counter() - screen[0] < 3:
                    b64 = screen[1]  # screen grabbed alongside STT when speech ended
                else:
                    self._prepare_screen()
                    b64 = self._ready_screen[1] if self._ready_screen else None
                    self._ready_screen = None
                o = bridge.pick(self.dry)
                self.m["send"] = time.perf_counter()
                self.m["send_wall"] = time.time()
                o.run(task, lambda m: self.q.put(("log", m)), lambda p: setattr(self, "process", p),
                      screen_jpeg_b64=b64, on_first=lambda m: self.q.put(("first", m)), macro_key=plain,
                      on_answer=lambda m: self.q.put(("answer", m)), selection=self._selected())
                self.m["model"] = dict(o.metrics)
            except Exception as e:
                self.q.put(("log", f"⚠ {e}"))
            finally:
                self.q.put(("finished", None))

        threading.Thread(target=work, daemon=True).start()

    def _prepare_task(self, voiced: bool):
        self.running = True
        self._voice_running = voiced
        if voiced:
            VOICE_FLAG.write_text("1")
        else:
            VOICE_FLAG.unlink(missing_ok=True)
        self._status(ACCENT)
        self._close_panel()
        self.overlay.clear()
        self.overlay.thinking(t("looking"))
        self.hide()
        self.watcher.start()
        if self.listener:
            self.listener.enabled.set()  # while running, always listen for "stop"

    def _play_macro(self, plain: str, steps: list, task: str, screen,
                    action: tuple[str, str] | None = None):
        """Do a quick command or play a saved macro without AI; if it fails, give the same task to DeepDive."""
        stop = threading.Event()
        self._macro_stop = stop
        self.write(f"▶ {plain}  ⚡" + ("" if action else f" {t('macro')}"))
        t0 = time.perf_counter()
        note = ("A quick local attempt did not work; look at the current screen and do the task." if action else
                "A saved macro stopped halfway; look at the current screen and finish the task.")

        def work():
            try:
                if action:
                    self.m.update(send=t0, send_wall=time.time())
                    try:
                        result = quick.run(*action)
                    except Exception as e:
                        result = self.q.put(("log", f"⚠ {e}"))
                    if result:
                        memory.add_task(plain, "done")
                        self.m["action"] = time.perf_counter() - t0
                        self.q.put(("log", f"⚡ {result}"))
                        self.q.put(("log", "✔ " + t("quick_done", s=round(time.perf_counter() - t0, 1))))
                        return
                ok = not action and macro.play(plain, steps, lambda m: self.q.put(("log", m)), stop,
                                notify=lambda o: self.q.put(("overlay", {**o, "t": time.time()})))
                if ok:
                    memory.add_task(plain, "done")
                    self.q.put(("log", "✔ " + t("macro_done", s=round(time.perf_counter() - t0, 1))))
                elif not stop.is_set():
                    o = bridge.pick(self.dry)
                    self.m["send"] = time.perf_counter()
                    self.m["send_wall"] = time.time()
                    o.run(f"{task}\n\n({note})",
                          lambda m: self.q.put(("log", m)), lambda p: setattr(self, "process", p),
                          on_first=lambda m: self.q.put(("first", m)), macro_key=plain,
                          on_answer=lambda m: self.q.put(("answer", m)))
                    self.m["model"] = dict(o.metrics)
            except Exception as e:
                self.q.put(("log", f"⚠ {e}"))
            finally:
                self._macro_stop = None
                self.q.put(("finished", None))

        threading.Thread(target=work, daemon=True).start()

    def _play_taught(self, plain: str, skill: dict):
        """Repeat a task the user showed: locally as far as possible, the rest by Claude with the recorded steps."""
        stop = self._macro_stop = threading.Event()
        self.write(f"▶ {plain}  ⚡ {t('learned_title')}")
        t0 = time.perf_counter()

        def work():
            try:
                done, why = (0, "") if self.dry else teach.play(
                    skill, lambda m: self.q.put(("log", m)), stop,
                    notify=lambda o: self.q.put(("overlay", {**o, "t": time.time()})))
                if stop.is_set():
                    return
                if done == len(skill["steps"]):
                    memory.add_task(plain, "done")
                    return self.q.put(("log", "✔ " + t("macro_done", s=round(time.perf_counter() - t0, 1))))
                self._prepare_screen()
                screen, self._ready_screen = self._ready_screen, None
                o = bridge.pick(self.dry)
                self.m.update(send=time.perf_counter(), send_wall=time.time())
                o.run(f"{plain}\n\n({teach.recipe(skill, done, why)})",
                      lambda m: self.q.put(("log", m)), lambda p: setattr(self, "process", p),
                      screen_jpeg_b64=screen[1] if screen else None, on_first=lambda m: self.q.put(("first", m)),
                      macro_key=plain, on_answer=lambda m: self.q.put(("answer", m)), learn=False)
                self.m["model"] = dict(o.metrics)
            except Exception as e:
                self.q.put(("log", f"⚠ {e}"))
            finally:
                self._macro_stop = None
                self.q.put(("finished", None))

        threading.Thread(target=work, daemon=True).start()

    def _write_metrics(self):
        """Writes this task's stage timings to the log and to logs/live-metrics.jsonl."""
        o, m = self.m, self.m.get("model", {})
        g = o.get("send")
        if not g:
            return
        r = {}
        if o.get("speech_end") and o.get("end_decided"):
            r["endpoint"] = o["end_decided"] - o["speech_end"]
            r["stt"] = o.get("stt_done", g) - o["end_decided"]
            r["stt_to_send"] = g - o.get("stt_done", g)
        r["screen"] = o.get("screen_s")
        for k in ("first_text", "first_tool", "first_action_ready"):
            if m.get(k):
                r[k] = m[k] - m["send"]
        r["first_action"] = o.get("action")
        if o.get("speech_end") and o.get("first_response"):
            r["speech_end_to_first_response"] = o["first_response"] - o["speech_end"]
        if o.get("speech_end") and o.get("action") is not None:
            r["speech_end_to_first_action"] = g - o["speech_end"] + o["action"]
        parts = [("silence", "endpoint"), ("STT", "stt"), ("first response", "first_text"), ("first action", "first_action"),
                 ("speech end→action", "speech_end_to_first_action")]
        line = " · ".join(f"{a} {r[k]:.2f}" for a, k in parts if r.get(k) is not None)
        if line:
            self.write(f"• ⏱ {line} s")
        try:
            (bridge.ROOT / "logs").mkdir(exist_ok=True)
            with (bridge.ROOT / "logs" / "live-metrics.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps({"t": time.strftime("%Y-%m-%d %H:%M:%S"), "stt": voice.BACKEND if voice else None,
                                    **{k: (round(v, 3) if isinstance(v, float) else v) for k, v in r.items()}}) + "\n")
        except OSError:
            pass

    def close(self):
        self.watcher.close()
        self.badge.hide()
        self.watch_card.hide()
        if self.spec:
            self._spec_cancel(self.spec)
        bridge.close_all()
        if self.listener:
            self.listener.close()
        keyboard.unhook_all()
        self.root.destroy()

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    if (setup_wizard.needed() or "--setup" in sys.argv) and not setup_wizard.run():
        sys.exit(0)  # setup was closed before finishing
    build_language_patterns()  # the language may have been chosen in setup
    if voice and settings.read().get("voice") is False:
        voice = None
    App(dry="--dry" in sys.argv).run()
