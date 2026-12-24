"""First-run setup in three steps: language + connection (Anthropic API key or Claude Code login), optional voice
calibration, and a last page with the basics and the desktop shortcut.
Opens when settings.json does not exist (or with --setup). The result is written to settings.json."""
from __future__ import annotations

import re
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import ttk

from PIL import ImageTk

import claude_bridge as bridge
import i18n
import icons
import settings
import shortcut
import theme as th

try:
    import voice
except Exception:  # without the voice packages the voice step is skipped
    voice = None

t = i18n.t
BG, BOX, TEXT, MUTED, GREEN, RED, ACCENT = th.BG, th.SURFACE, th.TEXT, th.MUTED, th.GREEN, th.RED, th.ACCENT
BOX_LIGHT = th.EDGE
WIDTH = 624  # inside the margins
INSTALL_COMMAND = "irm https://claude.ai/install.ps1 | iex"


def needed() -> bool:
    return not settings.exists()


def _have_claude() -> bool:
    return Path(bridge.claude_path()).exists()


def _sentences() -> list[str]:
    return i18n.words("test_sentences", with_english=False)[:3] or ["DeepDive, open Notepad.", "DeepDive, turn the volume down.", "DeepDive, stop."]


class Wizard:
    def __init__(self):
        self.ok = False
        self.result: dict = {"voice": voice is not None}
        r = self.r = tk.Tk()
        r.withdraw()  # shown once the title bar has its color: Windows 10 does not repaint it afterwards
        sw, sh = r.winfo_screenwidth(), r.winfo_screenheight()
        height = min(740, max(320, sh - 110))
        r.geometry(f"680x{height}+{max(0, (sw - 680) // 2)}+{max(0, (sh - height - 48) // 2)}")
        r.minsize(680, 320)
        r.configure(bg=BG)
        r.resizable(False, True)
        try:
            r.iconbitmap(str(Path(__file__).parent / "deepdive.ico"))
        except Exception:
            pass
        th.dark_titlebar(r)
        self.F = ("Segoe UI", 11)
        self.FB = ("Segoe UI Semibold", 18)
        st = ttk.Style(r)
        st.theme_use("clam")
        st.configure("Dark.TCombobox", fieldbackground=BOX, background=BOX, foreground=TEXT, arrowcolor=TEXT,
                     bordercolor=BOX_LIGHT, lightcolor=BOX, darkcolor=BOX, selectbackground=BOX, selectforeground=TEXT)
        st.map("Dark.TCombobox", fieldbackground=[("readonly", BOX)], foreground=[("readonly", TEXT)],
               selectbackground=[("readonly", BOX)], selectforeground=[("readonly", TEXT)],
               background=[("active", BOX_LIGHT), ("readonly", BOX)])
        r.option_add("*TCombobox*Listbox.background", BOX)
        r.option_add("*TCombobox*Listbox.foreground", TEXT)
        r.option_add("*TCombobox*Listbox.selectBackground", ACCENT)
        r.option_add("*TCombobox*Listbox.font", ("Segoe UI", 10))
        # Reserve action space before allocating the remaining height to the page.
        self.footer = tk.Frame(r, bg=BG)
        self.footer.pack(side="bottom", fill="x", padx=28, pady=16)
        tk.Frame(r, bg=BOX_LIGHT, height=1).pack(side="bottom", fill="x", padx=28)
        view = self.view = tk.Canvas(r, bg=BG, bd=0, highlightthickness=0)
        view.pack(fill="both", expand=True)
        bar = ttk.Scrollbar(r, orient="vertical", command=view.yview)

        def scroll_state(first, last):
            bar.set(first, last)
            if float(last) - float(first) < 1:
                bar.place(relx=1, anchor="ne", relheight=1, in_=view)
            else:
                bar.place_forget()

        view.configure(yscrollcommand=scroll_state, yscrollincrement=1)
        self.page = tk.Frame(view, bg=BG, pady=18)
        view.create_window(28, 0, anchor="nw", window=self.page, width=WIDTH)
        self.page.bind("<Configure>", self._layout_page)
        r.bind("<MouseWheel>", lambda e: view.yview_scroll(-int(e.delta / 2), "units")
               if not isinstance(e.widget, ttk.Combobox) else None)
        r.bind("<Prior>", lambda e: view.yview_scroll(-1, "pages"))
        r.bind("<Next>", lambda e: view.yview_scroll(1, "pages"))
        r.bind("<FocusIn>", self._reveal)
        if not settings.read().get("language"):
            i18n.set_language(i18n.system_language())
        self._connection_page()
        r.deiconify()
        r.focus_force()

    # ---------- helpers ----------
    def _layout_page(self, event):
        self.view.configure(scrollregion=self.view.bbox("all"))
        if self.follow_bottom:
            self.view.yview_moveto(1)

    def _clear(self):
        self.follow_bottom = False
        self.view.yview_moveto(0)
        for w in self.page.winfo_children() + self.footer.winfo_children():
            w.destroy()

    def _reveal(self, event):
        w = event.widget
        if not str(w).startswith(str(self.page) + ".") or not w.winfo_ismapped():
            return
        top = w.winfo_rooty() - self.view.winfo_rooty()
        overflow = top + w.winfo_height() - self.view.winfo_height()
        if top < 0 or overflow > 0:
            self.view.yview_scroll(top - 10 if top < 0 else overflow + 10, "units")

    def _label(self, text, color=TEXT, font=None, **k):
        l = tk.Label(self.page, text=text, fg=color, bg=BG, font=font or self.F, justify="left",
                     wraplength=580, anchor="w")
        l.pack(fill="x", **k)
        return l

    def _header(self, step: int, title: str):
        """Logo + title on the left, the three steps on the right."""
        self._clear()
        self.r.title(f"DeepDive · {t('setup')}")
        names = [t("step_connect"), t("step_voice"), t("step_ready")]
        row = tk.Frame(self.page, bg=BG)
        row.pack(fill="x", pady=(0, 18))
        for i, name in enumerate(names, 1):
            if i > 1:
                tk.Frame(row, bg=ACCENT if i <= step else BOX_LIGHT, height=2).pack(side="left", fill="x", expand=True, padx=10)
            color = ACCENT if i <= step else th.RAISED
            im = ImageTk.PhotoImage(th.card(26, 26, 13, color, color, BG))
            l = tk.Label(row, image=im, bg=BG, bd=0, compound="center", font=("Segoe UI Semibold", 10),
                         text="✓" if i < step else str(i), fg="#ffffff" if i <= step else MUTED)
            l.im = im
            l.pack(side="left")
            tk.Label(row, text=name, bg=BG, fg=TEXT if i == step else MUTED,
                     font=("Segoe UI Semibold" if i == step else "Segoe UI", 10)).pack(side="left", padx=(8, 0))
        head = tk.Frame(self.page, bg=BG)
        head.pack(fill="x", pady=(0, 6))
        try:
            import logo
            self._logo = logo.logo_image(44)
            tk.Label(head, image=self._logo, bg=BG).pack(side="left", padx=(0, 12))
        except Exception:
            pass
        tk.Label(head, text=title, fg=TEXT, bg=BG, font=self.FB).pack(side="left")
        return head

    def _card(self, title: str, note: str, build=None, choice: str | None = None) -> tk.Canvas:
        """A rounded card; with `choice` it is a selectable option (click anywhere on it)."""
        c = tk.Canvas(self.page, bg=BG, width=WIDTH, highlightthickness=0, bd=0, cursor="hand2" if choice else "")
        x = 54 if choice else 22
        a = c.create_text(x, 16, text=title, anchor="nw", width=WIDTH - x - 20, fill=TEXT, font=("Segoe UI Semibold", 11))
        b = c.create_text(x, c.bbox(a)[3] + 3, text=note, anchor="nw", width=WIDTH - x - 20, fill=MUTED, font=("Segoe UI", 9))
        y = c.bbox(b)[3] + 12
        if build:
            f = tk.Frame(c, bg=BOX)
            build(f)
            c.create_window(x, y, window=f, anchor="nw", width=WIDTH - x - 22)
            offset = y + 14
            y = offset + f.winfo_reqheight()

            def resize(event):
                nonlocal y
                if y != offset + event.height:
                    y = offset + event.height
                    c.config(height=y)
                    look(choice is not None and self.choice.get() == choice)

            f.bind("<Configure>", resize)
        else:
            y += 4
        c.config(height=y)

        def look(on: bool):
            c.im = ImageTk.PhotoImage(th.card(WIDTH, y, 16, BOX, ACCENT if on else BOX_LIGHT, BG, 1.8 if on else 1))
            c.delete("look")
            c.create_image(0, 0, image=c.im, anchor="nw", tags="look")
            if choice:
                c.r = ImageTk.PhotoImage(th.card(20, 20, 10, BOX, ACCENT if on else MUTED, BOX, 6 if on else 1.6))
                c.create_image(30, 27, image=c.r, tags="look")
            c.tag_lower("look")
        c.look = look
        look(False)
        if choice:
            c.bind("<Button-1>", lambda e: self.choice.set(choice))
        c.pack(fill="x", pady=(0, 12))
        return c

    def _button(self, parent, text, cmd, main=False):
        return th.Button(parent, text, cmd, "main" if main else "plain")

    def _later(self, fn):  # safe hop from a worker thread to Tk
        self.r.after(0, fn)

    # ---------- 1. language + connection ----------
    def _language_row(self):
        row = tk.Frame(self.page, bg=BG)
        row.pack(fill="x", pady=(0, 12))
        tk.Label(row, text="🌐  " + t("language"), fg=MUTED, bg=BG, font=("Segoe UI", 10)).pack(side="left")
        codes = sorted(i18n.LANGUAGES, key=lambda c: (not i18n.has_ui(c), i18n.native_name(c).lower()))
        labels = [i18n.native_name(c) + ("" if i18n.has_ui(c) else f"  ({i18n.LANGUAGES[c][1]})") for c in codes]
        cb = ttk.Combobox(row, values=labels, state="readonly", width=28, style="Dark.TCombobox", font=("Segoe UI", 10))
        cur = i18n.current()
        cb.current(codes.index(cur) if cur in codes else 0)
        cb.pack(side="left", padx=10)

        def chosen(_e):
            code = codes[cb.current()]
            if code != i18n.current():
                key = self.key.get() if hasattr(self, "key") else ""
                i18n.set_language(code)
                self._connection_page()  # redraw in the new language
                if key:
                    self.key.insert(0, key)
        cb.bind("<<ComboboxSelected>>", chosen)
        if not i18n.has_ui(cur):
            tk.Label(row, text=t("interface_english"), fg=MUTED, bg=BG, font=("Segoe UI", 9)).pack(side="left")

    def _connection_page(self):
        self._header(1, t("welcome"))
        self._language_row()
        self._label(t("setup_intro"), MUTED, font=("Segoe UI", 10), pady=(0, 14))
        self.missing_cli = not _have_claude()
        if self.missing_cli:
            self._label(t("no_claude"), RED, font=("Segoe UI", 10))
            command = tk.Entry(self.page, readonlybackground=BOX, fg=TEXT, relief="flat",
                               font=("Consolas", 10))
            command.insert(0, INSTALL_COMMAND)
            command.configure(state="readonly")
            command.pack(fill="x", ipady=8, pady=(6, 14))
            command.bind("<FocusIn>", lambda e: command.selection_range(0, "end"))
        self.choice = tk.StringVar(self.r, value="api")

        def key_field(f):
            edge = tk.Frame(f, bg=BOX_LIGHT)
            edge.pack(fill="x")
            self.key = tk.Entry(edge, show="•", font=self.F, bg=BG, fg=TEXT, insertbackground=ACCENT, relief="flat",
                                highlightthickness=0)
            self.key.pack(fill="x", padx=1, pady=1, ipady=8, ipadx=6)
            self.key.bind("<FocusIn>", lambda e: (self.choice.set("api"), edge.config(bg=ACCENT)))
            self.key.bind("<FocusOut>", lambda e: edge.config(bg=BOX_LIGHT))

        def login_row(f):
            self.login_b = self._button(f, t("login_button"), self._open_login)
            self.login_b.pack(side="left")
            self.login_label = tk.Label(f, text=t("checking_login"), fg=MUTED, bg=BOX, font=("Segoe UI", 9),
                                        wraplength=280, justify="left")
            self.login_label.pack(side="left", padx=12)

        cards = {"api": self._card(t("api_key_option"), t("api_key_note"), key_field, "api"),
                 "subscription": self._card(t("subscription_option"), t("subscription_note"), login_row, "subscription")}

        def chosen(*_):
            for name, c in cards.items():
                if c.winfo_exists():
                    c.look(self.choice.get() == name)
        self.choice.trace_add("write", chosen)
        chosen()
        self.status = self._label("", MUTED, font=("Segoe UI", 10))
        self.status.bind("<Configure>", lambda e: self.view.after_idle(self.view.yview_moveto, 1)
                         if e.widget.cget("text") else None)
        self._check_login(lambda d: d.get("loggedIn") and not self.key.get() and self.choice.set("subscription"))
        bottom = self.footer
        self.next_b = self._button(bottom, t("continue"), self._try_connection, main=True)
        self.next_b.pack(side="right")
        self.r.bind("<Return>", lambda e: self._try_connection())

    # ---------- Claude Code login (claude auth login / status) ----------
    def _login_text(self, d: dict) -> tuple[str, str]:
        if d.get("loggedIn"):
            plan = d.get("subscriptionType") or d.get("planTier") or d.get("authMethod") or ""
            who = d.get("email") or t("your_account")
            return f"✓ {t('logged_in')}: {who}" + (f" · {plan}" if plan else ""), GREEN
        return t("not_logged_in"), MUTED

    def _check_login(self, then=None):
        """Asks `claude auth status` in the background and shows the result."""
        def work():
            d = bridge.login_status() if _have_claude() else {"loggedIn": False}
            self._later(lambda: self._show_login(d, then))
        threading.Thread(target=work, daemon=True).start()

    def _show_login(self, d, then=None):
        self.login = d
        if getattr(self, "login_label", None) and self.login_label.winfo_exists():
            text, color = self._login_text(d)
            self.login_label.config(text=text, fg=color)
            if d.get("loggedIn") and getattr(self, "login_b", None):
                self.login_b.set(text=t("login_other"))
        if then:
            then(d)

    def _open_login(self):
        self.choice.set("subscription")
        if not _have_claude():
            return self._no_claude()
        try:
            p = bridge.start_login()
        except Exception as e:
            return self.status.config(text=f"{t('login_start_failed')}: {e}", fg=RED)
        self.login_b.set(enabled=False)
        self.status.config(text=t("login_opened"), fg=MUTED)

        def wait():
            try:
                p.wait(timeout=600)
            except Exception:
                p.kill()
            d = bridge.login_status()
            self._later(lambda: self._login_done(d))
        threading.Thread(target=wait, daemon=True).start()

    def _login_done(self, d):
        self.login_b.set(enabled=True)
        self._show_login(d)
        if d.get("loggedIn"):
            self.status.config(text=t("ready_continue"), fg=GREEN)
        else:
            self.status.config(text=t("login_incomplete"), fg=RED)

    def _no_claude(self):
        if self.missing_cli:
            return self.view.yview_moveto(0)
        self.status.config(fg=RED, text=t("no_claude") + "\n" + INSTALL_COMMAND)

    def _try_connection(self):
        if not _have_claude():
            return self._no_claude()
        if self.choice.get() == "subscription":
            def decide(d):
                if not d.get("loggedIn"):
                    return self.status.config(text=t("login_first"), fg=RED)
                self.result.update(connection="subscription", api_key=None)
                self._voice_page()
            self.status.config(text=t("checking_login"), fg=MUTED)
            return self._check_login(decide)
        k = self.key.get().strip()
        if not k.startswith("sk-"):
            return self.status.config(text=t("paste_key"), fg=RED)
        self.next_b.set(enabled=False)
        self.status.config(text=t("testing_key"), fg=MUTED)

        def test():
            try:
                import anthropic
                anthropic.Anthropic(api_key=k, max_retries=0, timeout=15).models.list(limit=1)
                err = None
            except Exception as e:
                err = str(e)[:160]
            self._later(lambda: self._key_result(k, err))

        threading.Thread(target=test, daemon=True).start()

    def _key_result(self, k, err):
        self.next_b.set(enabled=True)
        if err:
            return self.status.config(text=f"{t('key_failed')}: {err}", fg=RED)
        self.result.update(connection="api", api_key=settings.encrypt(k))
        self._voice_page()

    # ---------- 2. voice ----------
    def _voice_page(self):
        self.r.unbind("<Return>")
        self._header(2, t("voice_commands"))
        if voice is None:
            self._label(t("voice_unavailable"), MUTED)
            self.result["voice"] = False
            return self._bottom_buttons(record=False)
        self.voice_on = tk.BooleanVar(self.r, value=True)
        self._switch(self.page, t("listen_option"), self.voice_on).pack(fill="x", pady=(8, 0))
        self._label(t("voice_privacy"), MUTED, font=("Segoe UI", 9), padx=(54, 0), pady=(0, 16))

        def body(f):  # sentence to read + the live voice wave
            self.sentence = tk.Label(f, text="", bg=BOX, fg=TEXT, font=("Segoe UI Semibold", 16), wraplength=WIDTH - 60,
                                     justify="left", anchor="w")
            self.sentence.pack(fill="x", pady=(2, 2))
            self.status = tk.Label(f, text="", bg=BOX, fg=MUTED, font=("Segoe UI", 10), wraplength=WIDTH - 60,
                                   justify="left", anchor="nw")
            self.wave = tk.Label(f, bg=BOX, bd=0)
            self.wave_blank = ImageTk.PhotoImage(th.card(WIDTH - 60, 64, 0, BOX, BOX, BOX))
            self.wave.config(image=self.wave_blank)
            self.wave.pack(fill="x", pady=6)
            self.status.pack(fill="x")
        note = t("calibrate_note") + " " + t("voice_model_note")
        self._card(t("calibrate_title"), note, body)
        self._bottom_buttons(record=True)

    def _switch(self, parent, text: str, var: tk.BooleanVar) -> tk.Frame:
        """On/off switch with a label; click or Space toggles it."""
        f = tk.Frame(parent, bg=BG, cursor="hand2")
        s = tk.Label(f, bg=BG, bd=0, takefocus=1)
        s.pack(side="left", padx=(0, 12))
        l = tk.Label(f, text=text, bg=BG, fg=TEXT, font=("Segoe UI Semibold", 11), wraplength=WIDTH - 70, justify="left")
        l.pack(side="left")

        def look(*_):
            if not s.winfo_exists():
                return
            on = var.get()
            im = th.card(42, 24, 12, ACCENT if on else th.HOVER, TEXT if s.focus_displayof() is s else (ACCENT if on else th.HOVER), BG, 1.5)
            im.paste(th.card(16, 16, 8, "#ffffff", "#ffffff", ACCENT if on else th.HOVER), (22 if on else 4, 4))
            s.im = ImageTk.PhotoImage(im)
            s.config(image=s.im)
        var.trace_add("write", look)
        for w in (f, s, l):
            w.bind("<Button-1>", lambda e: var.set(not var.get()))
        s.bind("<space>", lambda e: var.set(not var.get()))
        s.bind("<FocusIn>", look)
        s.bind("<FocusOut>", look)
        look()
        return f

    def _bottom_buttons(self, record: bool):
        bottom = self.footer
        self.finish_b = self._button(bottom, t("skip") if record else t("continue"), self._ready_page, main=not record)
        self.finish_b.pack(side="right")
        if record:
            self.record_b = self._button(bottom, t("record_voice"), self._start_recording, main=True)
            self.record_b.pack(side="right", padx=8)

    def _animate(self):
        """Voice wave while the sentences are read."""
        if not self.recording or not self.wave.winfo_exists():
            return
        listening = self.listener.enabled.is_set()
        th.move_bars(self.bars, self.levels, listening, time.time() - self._t0)
        self._wave_im = ImageTk.PhotoImage(th.wave(self.bars, listening, WIDTH - 60, 64, BOX, gap=0))
        self.wave.config(image=self._wave_im)
        self.r.after(33, self._animate)

    def _level(self, v: float):
        self.levels = self.levels[1:] + [v]

    def _start_recording(self):
        self.record_b.set(enabled=False)
        self.recordings: list = []
        self.bars, self.levels, self._t0, self.recording = [0.0] * 34, [0.0] * 34, time.time(), False
        self.sentences = _sentences()
        self.follow_bottom = True
        self.view.yview_moveto(1)
        self.sentence.config(text="", fg=TEXT)
        try:
            self.transcriber = voice.make_transcriber()
            self.transcriber.load_in_background()
        except Exception as e:
            return self._voice_error(str(e))
        try:
            self.listener = voice.Listener(on_start=lambda: self._later(lambda: self.status.winfo_exists() and self.status.config(text=t("recording"), fg=RED)),
                                           on_level=self._level, on_done=self._sentence_done, silence_s=0.9)
            self.listener.start()
        except Exception as e:
            return self._voice_error(f"{t('mic_failed')}: {e}")
        self.recording = True
        self._animate()
        self._next()

    def _voice_error(self, message):
        if self.sentence.winfo_exists():
            self.recording = False
            self.wave.config(image=self.wave_blank)
            self.status.config(text=message, fg=RED)
            self.record_b.set(enabled=True)

    def _next(self):
        if not self.sentence.winfo_exists():  # skipped meanwhile
            return
        n = len(self.recordings)
        if n >= len(self.sentences):
            self.listener.enabled.clear()
            self.sentence.config(text="")
            self.status.config(text=t("transcribing_first"), fg=MUTED)
            return threading.Thread(target=self._analyse, daemon=True).start()
        self.sentence.config(text=self.sentences[n])
        self.status.config(text=t("read_prompt", n=n + 1, total=len(self.sentences)), fg=GREEN)
        self.listener.enabled.set()

    def _sentence_done(self, rec):
        if len(rec) < 16000 * 0.4:
            return
        self.listener.enabled.clear()
        self.recordings.append(rec)
        self._later(lambda: self.r.after(500, self._next))

    def _analyse(self):
        floor = float(self.listener.noise_floor)
        self.listener.close()
        self.transcriber.ready.wait()
        if self.transcriber.error:
            return self._later(lambda: self._voice_error(self.transcriber.error))
        extras, heard = [], []
        for k in self.recordings:
            try:
                text = self.transcriber.transcribe(k)
            except Exception:
                continue
            if not text.strip():
                continue
            heard.append(text)
            if voice.split_wake(text)[0]:
                continue
            m = re.match(r"^\W*([^,.!?:;]{2,25}?)\s*[,.!?:;]", text) or re.match(r"^\W*(\S+(?:\s+\S+)?)", text)
            if m and (e := m.group(1).strip().lower()) not in extras:
                extras.append(e)
        self._later(lambda: self._recording_result(heard, extras, floor))

    def _recording_result(self, heard, extras, floor):
        if not self.sentence.winfo_exists():  # skipped meanwhile
            return
        if not heard:
            return self._voice_error(t("nothing_heard"))
        self.result.update(noise_floor=round(floor, 5), wake_extras=extras)
        self.recording = False
        self.wave.pack_forget()
        self.sentence.config(text=t("ok_check"), fg=GREEN)
        lines = "\n".join(f"• {d}" for d in heard)
        note = ("\n" + t("learned_wake", words=", ".join(extras))) if extras else ("\n" + t("wake_ok"))
        self.status.config(text=f"{t('what_i_heard')}:\n{lines}{note}", fg=MUTED)
        self.record_b.pack_forget()
        self.finish_b.set(text=t("continue"), kind="main")

    # ---------- 3. ready ----------
    def _ready_page(self):
        self.recording = False
        if getattr(self, "listener", None):
            self.listener.close()
        if voice is not None and hasattr(self, "voice_on"):
            self.result["voice"] = bool(self.voice_on.get())
        self._header(3, t("all_set"))
        c = tk.Frame(self.page, bg=BG)
        c.pack(fill="x", pady=(14, 18))
        for icon, text in (("mic", t("tip_say")), ("list", t("tip_box")), ("close", t("tip_stop"))):
            row = tk.Frame(c, bg=BG)
            row.pack(fill="x", pady=7)
            im = ImageTk.PhotoImage(th.card(40, 40, 12, th.RAISED, th.RAISED, BG))
            box = tk.Canvas(row, width=40, height=40, bg=BG, highlightthickness=0)
            box.im = im
            box.create_image(0, 0, image=im, anchor="nw")
            box.create_image(20, 20, image=icons.image(icon, 18, ACCENT))
            box.pack(side="left", padx=(0, 14))
            tk.Label(row, text=text, bg=BG, fg=TEXT, font=self.F, wraplength=WIDTH - 70, justify="left").pack(side="left")
        self.shortcut_on = tk.BooleanVar(self.r, value=True)
        self._switch(self.page, t("add_shortcut"), self.shortcut_on).pack(fill="x", pady=(6, 0))
        self.status = self._label("", MUTED, font=("Segoe UI", 10), pady=(12, 0))
        bottom = self.footer
        self.start_b = self._button(bottom, t("start_button"), self._finish, main=True)
        self.start_b.pack(side="right")
        self.r.bind("<Return>", lambda e: self._finish())

    def _finish(self):
        if self.shortcut_on.get():
            try:
                shortcut.create()
            except Exception as e:  # not worth blocking the setup: say it once, the next click goes on
                self.shortcut_on.set(False)
                return self.status.config(text=f"⚠ {e}", fg=RED)
        settings.write({**settings.read(), **self.result, "language": i18n.current(), "setup_done": True})
        self.ok = True
        self.r.destroy()


def run() -> bool:
    """Shows the setup; True if it was completed."""
    w = Wizard()
    w.r.mainloop()
    return w.ok


if __name__ == "__main__":
    run()
