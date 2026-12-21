"""First-run setup: language, connection (Anthropic API key or Claude Code login) and optional voice calibration.
Opens when settings.json does not exist (or with --setup). The result is written to settings.json."""
from __future__ import annotations

import re
import threading
import tkinter as tk
from pathlib import Path
from tkinter import ttk

import claude_bridge as bridge
import i18n
import settings

try:
    import voice
except Exception:  # without the voice packages the voice step is skipped
    voice = None

t = i18n.t
BG, BOX, TEXT, MUTED, GREEN, RED, ACCENT = "#131316", "#202025", "#ededf0", "#8a8a94", "#7fd48b", "#ff7a8a", "#e0703f"
BOX_LIGHT = "#2a2a30"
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
        r.geometry("660x540+300+160")
        r.configure(bg=BG)
        r.resizable(False, False)
        try:
            r.iconbitmap(str(Path(__file__).parent / "deepdive.ico"))
        except Exception:
            pass
        self.F = ("Segoe UI", 11)
        self.FB = ("Segoe UI Semibold", 17)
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
        self.page = tk.Frame(r, bg=BG)
        self.page.pack(fill="both", expand=True, padx=28, pady=22)
        if not settings.read().get("language"):
            i18n.set_language(i18n.system_language())
        self._connection_page()

    # ---------- helpers ----------
    def _clear(self):
        for w in self.page.winfo_children():
            w.destroy()

    def _label(self, text, color=TEXT, font=None, **k):
        l = tk.Label(self.page, text=text, fg=color, bg=BG, font=font or self.F, justify="left",
                     wraplength=580, anchor="w")
        l.pack(fill="x", **k)
        return l

    def _button(self, parent, text, cmd, main=False):
        b = tk.Button(parent, text=text, command=cmd, font=("Segoe UI Semibold", 10), relief="flat", bd=0,
                      cursor="hand2", bg=ACCENT if main else BOX, fg="#ffffff" if main else TEXT,
                      activebackground="#f08550" if main else BOX_LIGHT, activeforeground="#ffffff" if main else TEXT,
                      disabledforeground=MUTED, padx=18, pady=7)
        normal = b.cget("bg")
        b.bind("<Enter>", lambda e: b.config(bg="#f08550" if main else BOX_LIGHT))
        b.bind("<Leave>", lambda e: b.config(bg=normal))
        return b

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
        self._clear()
        self.r.title(f"DeepDive · {t('setup')}")
        head = tk.Frame(self.page, bg=BG)
        head.pack(fill="x", pady=(0, 8))
        try:
            import logo
            self._logo = logo.logo_image(48)
            tk.Label(head, image=self._logo, bg=BG).pack(side="left", padx=(0, 12))
        except Exception:
            pass
        tk.Label(head, text=t("welcome"), fg=TEXT, bg=BG, font=("Segoe UI Semibold", 18)).pack(side="left")
        self._language_row()
        self._label(t("setup_intro"), MUTED, pady=(0, 12))
        self.choice = tk.StringVar(value="api")
        common = dict(variable=self.choice, bg=BG, fg=TEXT, selectcolor=BOX, activebackground=BG,
                      activeforeground=TEXT, font=("Segoe UI", 11, "bold"), anchor="w")
        tk.Radiobutton(self.page, text=t("api_key_option"), value="api", **common).pack(fill="x")
        self.key = tk.Entry(self.page, show="•", font=self.F, bg=BOX, fg=TEXT, insertbackground=ACCENT, relief="flat",
                            highlightthickness=1, highlightbackground=BOX_LIGHT, highlightcolor=ACCENT)
        self.key.pack(fill="x", padx=(26, 0), pady=6, ipady=7)
        self.key.bind("<FocusIn>", lambda e: self.choice.set("api"))
        self._label(t("api_key_note"), MUTED, font=("Segoe UI", 9), padx=(26, 0), pady=(0, 12))
        tk.Radiobutton(self.page, text=t("subscription_option"), value="subscription", **common).pack(fill="x")
        self._label(t("subscription_note"), MUTED, font=("Segoe UI", 9), padx=(26, 0))
        row = tk.Frame(self.page, bg=BG)
        row.pack(fill="x", padx=(26, 0), pady=(4, 0))
        self.login_b = self._button(row, t("login_button"), self._open_login)
        self.login_b.pack(side="left")
        self.login_label = tk.Label(row, text=t("checking_login"), fg=MUTED, bg=BG, font=("Segoe UI", 9))
        self.login_label.pack(side="left", padx=12)
        self.status = self._label("", MUTED, pady=(14, 0))
        self._check_login(lambda d: d.get("loggedIn") and not self.key.get() and self.choice.set("subscription"))
        bottom = tk.Frame(self.page, bg=BG)
        bottom.pack(side="bottom", fill="x")
        self.next_b = self._button(bottom, t("continue"), self._try_connection, main=True)
        self.next_b.pack(side="right")
        self.key.focus_set()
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
                self.login_b.config(text=t("login_other"))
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
        self.login_b.config(state="disabled")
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
        self.login_b.config(state="normal")
        self._show_login(d)
        if d.get("loggedIn"):
            self.status.config(text=t("ready_continue"), fg=GREEN)
        else:
            self.status.config(text=t("login_incomplete"), fg=RED)

    def _no_claude(self):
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
        self.next_b.config(state="disabled")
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
        self.next_b.config(state="normal")
        if err:
            return self.status.config(text=f"{t('key_failed')}: {err}", fg=RED)
        self.result.update(connection="api", api_key=settings.encrypt(k))
        self._voice_page()

    # ---------- 2. voice ----------
    def _voice_page(self):
        self._clear()
        self.r.unbind("<Return>")
        self._label(t("voice_commands"), font=self.FB, pady=(0, 6))
        if voice is None:
            self._label(t("voice_unavailable"), MUTED)
            self.result["voice"] = False
            return self._bottom_buttons(record=False)
        self.voice_on = tk.BooleanVar(value=True)
        tk.Checkbutton(self.page, text=t("listen_option"), variable=self.voice_on,
                       bg=BG, fg=TEXT, selectcolor=BOX, activebackground=BG, activeforeground=TEXT,
                       font=("Segoe UI", 11, "bold"), anchor="w").pack(fill="x")
        self._label(t("voice_privacy"), MUTED, font=("Segoe UI", 9), padx=(26, 0), pady=(0, 16))
        self._label(t("calibrate_title"), font=("Segoe UI", 12, "bold"))
        self._label(t("calibrate_note"), MUTED)
        self.sentence = self._label("", TEXT, font=("Segoe UI", 17, "bold"), pady=(16, 4))
        self.status = self._label("", MUTED)
        self._bottom_buttons(record=True)

    def _bottom_buttons(self, record: bool):
        bottom = tk.Frame(self.page, bg=BG)
        bottom.pack(side="bottom", fill="x")
        self.finish_b = self._button(bottom, t("finish"), self._finish, main=not record)
        self.finish_b.pack(side="right")
        if record:
            self.record_b = self._button(bottom, t("record_voice"), self._start_recording, main=True)
            self.record_b.pack(side="right", padx=8)

    def _start_recording(self):
        self.record_b.config(state="disabled")
        self.finish_b.config(text=t("skip"))
        self.recordings: list = []
        self.sentences = _sentences()
        self.transcriber = voice.make_transcriber()
        self.transcriber.load_in_background()  # load the model while recording
        try:
            self.listener = voice.Listener(on_start=lambda: self._later(lambda: self.status.config(text=t("recording"), fg=RED)),
                                           on_level=lambda v: None, on_done=self._sentence_done, silence_s=0.9)
            self.listener.start()
        except Exception as e:
            self.status.config(text=f"{t('mic_failed')}: {e}", fg=RED)
            return
        self._next()

    def _next(self):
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
        extras, heard = [], []
        for k in self.recordings:
            try:
                text = self.transcriber.transcribe(k)
            except Exception:
                continue
            heard.append(text)
            if voice.split_wake(text)[0]:
                continue
            m = re.match(r"^\W*([^,.!?:;]{2,25}?)\s*[,.!?:;]", text) or re.match(r"^\W*(\S+(?:\s+\S+)?)", text)
            if m and (e := m.group(1).strip().lower()) not in extras:
                extras.append(e)
        self.result.update(noise_floor=round(floor, 5), wake_extras=extras)
        self._later(lambda: self._recording_result(heard, extras))

    def _recording_result(self, heard, extras):
        self.sentence.config(text=t("ok_check"), fg=GREEN)
        lines = "\n".join(f"• {d}" for d in heard) or t("nothing_heard")
        note = ("\n" + t("learned_wake", words=", ".join(extras))) if extras else ("\n" + t("wake_ok"))
        self.status.config(text=f"{t('what_i_heard')}:\n{lines}{note}", fg=MUTED)
        self.finish_b.config(text=t("finish"), bg=ACCENT, fg=BG)

    def _finish(self):
        if getattr(self, "listener", None):
            self.listener.close()
        if voice is not None and hasattr(self, "voice_on"):
            self.result["voice"] = bool(self.voice_on.get())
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
