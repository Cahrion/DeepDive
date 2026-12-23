"""Pixel-free tools: opening apps/addresses and finding window elements by name (Windows UI Automation).

Everything that returns coordinates is in physical screen pixels; converting to screenshot space is the caller's job."""
from __future__ import annotations

import ctypes
import difflib
import json
import os
import re
import subprocess
import threading
import time
import unicodedata
import urllib.parse

import i18n

_u32 = ctypes.windll.user32

# ---------- text comparison ----------
def fold(s: str) -> str:
    """Ignores case, accents/diacritics (any language) and punctuation."""
    s = s.replace("İ", "i").replace("ı", "i").lower()
    s = "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", s)).strip()


def similarity(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, fold(a), fold(b)).ratio()


# ---------- window ----------
def foreground_window() -> tuple[int, str]:
    h = _u32.GetForegroundWindow()
    n = _u32.GetWindowTextLengthW(h)
    b = ctypes.create_unicode_buffer(n + 1)
    _u32.GetWindowTextW(h, b, n + 1)
    return h, b.value


def wait_for_window(old: int, seconds: float = 6.0) -> str | None:
    """Waits until the foreground window changes (a new app opened); returns its title."""
    end = time.time() + seconds
    while time.time() < end:
        h, title = foreground_window()
        if h and h != old and title:
            return title
        time.sleep(0.05)
    return None


# ---------- opening apps ----------
ALIASES = {  # common name -> what to run (localized names come from the locale files: _words.apps)
    "notepad": "notepad", "calculator": "calc", "paint": "mspaint", "command prompt": "cmd", "cmd": "cmd",
    "terminal": "wt", "powershell": "powershell", "file explorer": "explorer", "explorer": "explorer",
    "settings": "ms-settings:", "control panel": "control", "task manager": "taskmgr",
    "chrome": "chrome", "google chrome": "chrome", "edge": "msedge", "word": "winword", "excel": "excel",
    "powerpoint": "powerpnt", "snipping tool": "ms-screenclip:", "calendar": "outlookcal:",
}
_start_apps: list[tuple[str, str]] | None = None
_start_lock = threading.Lock()


def _aliases() -> dict:
    d = dict(ALIASES)
    for k, v in i18n.all_words("apps").items():
        d.setdefault(fold(k), v)
    return d


def start_menu_apps() -> list[tuple[str, str]]:
    """Start menu apps (with their localized names) and AppIDs; ~1 s on first call, cached afterwards."""
    global _start_apps
    with _start_lock:
        if _start_apps is None:
            try:
                r = subprocess.run(
                    ["powershell", "-NoProfile", "-Command",
                     "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | ConvertTo-Json -Compress"],
                    capture_output=True, text=True, encoding="utf-8", timeout=15,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                data = json.loads(r.stdout or "[]")
                data = [data] if isinstance(data, dict) else data
                _start_apps = [(v["Name"], v["AppID"]) for v in data if v.get("Name") and v.get("AppID")]
            except Exception:
                _start_apps = []
        return _start_apps


def preload():
    threading.Thread(target=start_menu_apps, daemon=True).start()


def find_app(name: str) -> tuple[str, str] | None:
    """('appid'|'command', value)."""
    k = fold(name)
    aliases = _aliases()
    if k in aliases:
        return ("command", aliases[k])
    apps = start_menu_apps()
    for n, aid in apps:  # exact match
        if fold(n) == k:
            return ("appid", aid)
    candidates = [(similarity(name, n) + (0.3 if k in fold(n) else 0), aid) for n, aid in apps]
    if candidates:
        score, aid = max(candidates)
        if score >= 0.75:
            return ("appid", aid)
    return None


def open_app(name: str) -> str:
    old, _ = foreground_window()
    target = find_app(name)
    try:
        if target and target[0] == "appid":
            subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{target[1]}"])
        else:
            os.startfile(target[1] if target else name)
    except OSError as e:
        return f"ERROR: could not open '{name}' ({e}). Try searching the Start menu."
    title = wait_for_window(old)
    if title:
        time.sleep(0.3)  # let the window paint
        return f"Opened, foreground window: “{title}”"
    return f"'{name}' was started but no new window came to the front within 6 s; look at the screen."


def open_url(address: str) -> str:
    a = address.strip()
    if not re.match(r"^[a-z][a-z0-9+.-]*:", a, re.I):
        a = ("https://" + a) if re.match(r"^[\w-]+(\.[\w-]+)+(/\S*)?$", a) else \
            "https://www.google.com/search?q=" + urllib.parse.quote_plus(a)
    old, _ = foreground_window()
    try:
        os.startfile(a)
    except OSError as e:
        return f"ERROR: could not open {a} ({e})"
    title = wait_for_window(old, 4.0)
    time.sleep(0.8)  # let the page load
    return f"Opened: {a}" + (f" · window: “{title}”" if title else "")


# ---------- UI Automation ----------
CLICKABLE = {"ButtonControl", "EditControl", "MenuItemControl", "ListItemControl", "TabItemControl",
             "HyperlinkControl", "CheckBoxControl", "RadioButtonControl", "ComboBoxControl", "TreeItemControl",
             "SplitButtonControl", "DataItemControl", "DocumentControl", "MenuBarControl"}
ROLE_NAME = {"ButtonControl": "button", "EditControl": "text box", "MenuItemControl": "menu item",
             "ListItemControl": "list item", "TabItemControl": "tab", "HyperlinkControl": "link",
             "CheckBoxControl": "checkbox", "RadioButtonControl": "radio button", "ComboBoxControl": "dropdown",
             "TreeItemControl": "tree item", "SplitButtonControl": "button", "DataItemControl": "row",
             "DocumentControl": "document", "MenuBarControl": "menu bar"}


def _auto():
    import contextlib
    import sys
    with contextlib.redirect_stdout(sys.stderr):  # MCP stdio: not a single line may go to stdout
        import uiautomation as auto
    auto.SetGlobalSearchTimeout(1.0)
    return auto


def _root(window: str = ""):
    auto = _auto()
    if window:
        k = fold(window)
        for c in auto.GetRootControl().GetChildren():
            if k in fold(c.Name or ""):
                return c
    return auto.ControlFromHandle(_u32.GetForegroundWindow())


def elements(window: str = "", limit: int = 150, seconds: float = 2.0) -> tuple[str, list[dict]]:
    """Visible, named, interactive elements of the window (breadth first, time limited)."""
    auto = _auto()
    result: list[dict] = []
    with auto.UIAutomationInitializerInThread():
        root = _root(window)
        if not root:
            return "", []
        title = root.Name or ""
        end = time.time() + seconds
        queue = [(root, 0)]
        while queue and len(result) < limit and time.time() < end:
            c, d = queue.pop(0)
            try:
                child = c.GetFirstChildControl()
                while child:
                    queue.append((child, d + 1))
                    child = child.GetNextSiblingControl()
            except Exception:
                pass
            if c is root:
                continue
            try:
                ctype, name = c.ControlTypeName, (c.Name or "").strip()
                if ctype not in CLICKABLE or not name or c.IsOffscreen:
                    continue
                r = c.BoundingRectangle
                if r.width() <= 0 or r.height() <= 0:
                    continue
                result.append({"name": name[:60], "role": ROLE_NAME.get(ctype, ctype), "x": (r.left + r.right) // 2,
                               "y": (r.top + r.bottom) // 2, "enabled": bool(c.IsEnabled)})
            except Exception:
                continue
    return title, result


def find_element(name: str, role: str = "", index: int = 1, window: str = "", wait: float = 3.0) -> dict | None:
    """Element by name: exact match first, then contains, then similar. Polls for up to `wait` seconds."""
    k, kr = fold(name), fold(role)
    end = time.time() + wait
    while True:
        _, items = elements(window, limit=400, seconds=1.5)
        if kr:
            items = [o for o in items if kr in fold(o["role"])]
        for cond in (lambda o: fold(o["name"]) == k, lambda o: k and k in fold(o["name"]),
                     lambda o: similarity(o["name"], name) >= 0.8):
            matches = [o for o in items if cond(o)]
            if len(matches) >= index:
                return matches[index - 1]
        if time.time() >= end:
            return None
        time.sleep(0.2)


def name_at(x: int, y: int) -> str:
    """Name of the element (and its parent) at physical point (x,y), for the risky-button check."""
    try:
        auto = _auto()
        with auto.UIAutomationInitializerInThread():
            c = auto.ControlFromPoint(x, y)
            if not c:
                return ""
            names = [c.Name or ""]
            if c.ControlTypeName not in ("ButtonControl", "HyperlinkControl", "MenuItemControl"):
                p = c.GetParentControl()
                if p and p.ControlTypeName in ("ButtonControl", "HyperlinkControl", "MenuItemControl"):
                    names.append(p.Name or "")
            return " / ".join(a for a in names if a)[:120]
    except Exception:
        return ""


RISKY_EN = ["send", "delete", "remove", "buy", "purchase", "pay", "checkout", "place order", "publish", "post",
            "submit", "transfer", "uninstall", "permanently", "close account"]
_risky: re.Pattern | None = None


def _risky_re() -> re.Pattern:
    """Risky button words in English plus every available locale (the screen language may differ from the UI's)."""
    global _risky
    if _risky is None:
        words = {fold(w) for w in RISKY_EN + list(i18n.all_words("risky")) if w.strip()}
        _risky = re.compile(r"(?<!\w)(" + "|".join(sorted(map(re.escape, words), key=len, reverse=True)) + r")(?!\w)")
    return _risky


def _vocab_re(kind: str) -> re.Pattern:
    """A word list from every locale as one pattern ("_words.<kind>")."""
    if kind not in _vocab:
        w = sorted({fold(x) for x in i18n.all_words(kind) if x.strip()}, key=len, reverse=True)
        # languages without spaces between words cannot use word boundaries
        spaced = [re.escape(x) for x in w if x.isascii() or not re.search(r"[\u0e00-\u0e7f\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7af]", x)]
        joined = [re.escape(x) for x in w if re.escape(x) not in spaced]
        _vocab[kind] = re.compile("|".join([rf"(?<!\w)({'|'.join(spaced) or '(?!)'})(?!\w)"] + joined))
    return _vocab[kind]


_vocab: dict[str, re.Pattern] = {}
CHAT_APPS = re.compile(r"(?<!\w)(whatsapp|telegram|slack|discord|teams|messenger|signal|claude|chatgpt|gemini|copilot)(?!\w)")
EDITORS = {"winword.exe", "excel.exe", "powerpnt.exe", "notepad.exe", "notepad++.exe", "explorer.exe", "wordpad.exe"}


def _process_name(pid: int) -> str:
    k32 = ctypes.WinDLL("kernel32")
    k32.OpenProcess.restype = ctypes.c_void_p
    h = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    b, n = ctypes.create_unicode_buffer(1024), ctypes.c_ulong(1024)
    ok = k32.QueryFullProcessImageNameW(ctypes.c_void_p(h), 0, b, ctypes.byref(n))
    k32.CloseHandle(ctypes.c_void_p(h))
    return os.path.basename(b.value).lower() if ok else ""


def enter_verdict(role: str, label: str, title: str, process: str = "", ctrl: bool = False,
                  send_button: str = "") -> str:
    """Would Enter send something here? Returns what makes it look so, "" if not.
    role: UIA control type of the focused element ("" = could not be read); label: its name and hint."""
    if role in ("ButtonControl", "HyperlinkControl", "MenuItemControl", "SplitButtonControl"):
        return label if is_risky(label) else ""  # Enter presses the button
    k = fold(label)
    if process in EDITORS or _vocab_re("search").search(k):
        return ""
    if _vocab_re("compose").search(k) and (ctrl or not _vocab_re("mail_body").search(k)):
        return label
    if CHAT_APPS.search(f"{fold(title)} {fold(process.removesuffix('.exe'))}"):
        return title or process
    if send_button and (ctrl or not _vocab_re("mail_body").search(k)):
        return send_button
    return ""


def _send_button_near(c, seconds: float = 0.7) -> str:
    """A Send/Post button that belongs to the focused field: looks through its nearest ancestors."""
    r = c.BoundingRectangle
    if r.height() > 500:  # a whole page or document, not a message box
        return ""
    end, seen, parent = time.time() + seconds, 0, c
    for _ in range(6):
        parent = parent.GetParentControl()
        if not parent:
            break
        queue = [parent]
        while queue and time.time() < end and seen < 400:
            x = queue.pop(0)
            seen += 1
            if x.ControlTypeName in ("ButtonControl", "SplitButtonControl") and _vocab_re("send").search(fold(x.Name or "")):
                b = x.BoundingRectangle
                if b.width() > 0 and b.top < r.bottom + 220 and b.bottom > r.top - 220:
                    return x.Name
            child = x.GetFirstChildControl()
            while child:
                queue.append(child)
                child = child.GetNextSiblingControl()
        if time.time() >= end:
            break
    return ""


def enter_sends(ctrl: bool = False) -> str:
    """Would pressing Enter now send a message, a comment or a form? (what makes it look so, or "")"""
    h, title = foreground_window()
    pid = ctypes.c_ulong()
    _u32.GetWindowThreadProcessId(h, ctypes.byref(pid))
    process = _process_name(pid.value)
    # Browsers build their accessibility tree only once somebody asks: give a new window time to answer
    first = h not in _asked
    _asked.add(h)
    end = time.time() + (1.5 if first else 0.4)
    while True:
        role, label, button = _focused_field(process, title, ctrl)
        v = enter_verdict(role, label, title, process, ctrl, button)
        readable = role in FIELDS or role in ("ButtonControl", "HyperlinkControl", "MenuItemControl", "SplitButtonControl")
        if v or process in EDITORS or time.time() >= end or (
                readable and (not first or _vocab_re("search").search(fold(label)))):
            return v[:120]
        time.sleep(0.1)


_asked: set[int] = set()
FIELDS = ("EditControl", "DocumentControl", "ComboBoxControl", "GroupControl", "CustomControl")


def _focused_field(process: str, title: str, ctrl: bool) -> tuple[str, str, str]:
    """(role, label, Send button that belongs to it) of the element with the keyboard focus."""
    role = label = button = ""
    try:
        auto = _auto()
        with auto.UIAutomationInitializerInThread():
            c = auto.GetFocusedControl()
            if c:
                role = c.ControlTypeName
                label = " ".join(x for x in (c.Name, c.HelpText) if x)[:200]
                if role in FIELDS and process not in EDITORS and not enter_verdict(role, label, title, process, ctrl) \
                        and not _vocab_re("search").search(fold(label)):
                    button = _send_button_near(c)
    except Exception:
        pass
    return role, label, button


def _is_editable(c, process: str) -> bool:
    if c.ControlTypeName not in FIELDS or c.IsPassword:
        return False
    v = c.GetPattern(_auto().PatternId.ValuePattern)
    if v:
        return not v.IsReadOnly
    return c.ControlTypeName == "EditControl" or process in EDITORS


def _process_of(hwnd) -> str:
    pid = ctypes.c_ulong()
    _u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return _process_name(pid.value)


def focused() -> dict:
    """The element with the keyboard focus: name, whether it can be typed into, whether it is a password field."""
    try:
        auto = _auto()
        with auto.UIAutomationInitializerInThread():
            c = auto.GetFocusedControl()
            if c:
                return {"name": (c.Name or "").strip()[:200], "password": bool(c.IsPassword),
                        "editable": _is_editable(c, _process_of(_u32.GetForegroundWindow()))}
    except Exception:
        pass
    return {"name": "", "password": False, "editable": False}


def element_at(x: int, y: int) -> dict:
    """Name and role of the clickable element at a physical point; {} if there is none with a name."""
    try:
        auto = _auto()
        with auto.UIAutomationInitializerInThread():
            c = auto.ControlFromPoint(x, y)
            for _ in range(5):
                if not c or c.ControlTypeName == "DocumentControl":  # a whole page: says nothing about the spot
                    break
                if c.ControlTypeName in CLICKABLE and (name := (c.Name or "").strip()):
                    return {"name": name[:60], "role": ROLE_NAME.get(c.ControlTypeName, "")}
                c = c.GetParentControl()
    except Exception:
        pass
    return {}


SELECTION_MAX = 8000


def _selected_text(c) -> str:
    if c.IsPassword or not (p := c.GetPattern(_auto().PatternId.TextPattern)):
        return ""
    return "\n".join(r.GetText(SELECTION_MAX + 1) for r in p.GetSelection() or [])


def selection(hwnd: int | None = None, seconds: float = 0.6) -> dict | None:
    """The text the user has selected in a window (default: the one in front), read without the clipboard.
    {"text", "window", "editable" (None: not known), "cut"}; None if nothing is selected or the app does not tell."""
    hwnd = hwnd or _u32.GetForegroundWindow()
    if not hwnd:
        return None
    first = hwnd not in _asked  # browsers answer only once they have built their accessibility tree
    _asked.add(hwnd)
    end = time.time() + (max(seconds, 1.5) if first else seconds)
    process = _process_of(hwnd)
    n = _u32.GetWindowTextLengthW(hwnd)
    title = ctypes.create_unicode_buffer(n + 1)
    _u32.GetWindowTextW(hwnd, title, n + 1)
    try:
        auto = _auto()
        with auto.UIAutomationInitializerInThread():
            while True:
                text, editable = "", None
                if hwnd == _u32.GetForegroundWindow() and (c := auto.GetFocusedControl()):
                    editable = _is_editable(c, process)
                    for _ in range(12):
                        if not c or (text := _selected_text(c)).strip():
                            break
                        c = c.GetParentControl()
                if not text.strip():  # not in front (the command box is): look for its text areas
                    queue = [auto.ControlFromHandle(hwnd)]
                    while queue and time.time() < end:
                        c = queue.pop(0)
                        if c.ControlTypeName in ("DocumentControl", "EditControl") and (text := _selected_text(c)).strip():
                            break  # whether the field in it can be edited is not known from outside
                        if c.ControlTypeName in ("DocumentControl", "EditControl", "ListControl", "TreeControl"):
                            continue
                        child = c.GetFirstChildControl()
                        while child:
                            queue.append(child)
                            child = child.GetNextSiblingControl()
                if text.strip() and first and not editable and time.time() < end - 0.8:
                    time.sleep(0.25)  # the tree may still be growing and the field in it not known yet
                    first = False
                    continue
                if text.strip():
                    return {"text": text[:SELECTION_MAX].replace("\r\n", "\n").replace("\r", "\n"),
                            "window": title.value[:80], "editable": editable, "cut": len(text) > SELECTION_MAX}
                if not first or time.time() >= end:
                    return None
                time.sleep(0.15)
    except Exception:
        return None


def is_risky(name: str) -> bool:
    return bool(name and _risky_re().search(fold(name)))
