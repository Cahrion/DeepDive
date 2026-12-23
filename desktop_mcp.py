"""MCP server (stdio) that gives Claude Code screen/mouse/keyboard tools."""
from __future__ import annotations

import base64
import json
import os
import re
import socket
import subprocess
import sys
import time as _t
from pathlib import Path

from mcp.server.mcpserver import Image, MCPServer

import i18n
import logs
import memory
import teach
import uia
from agent import Agent, Stopped

ROOT = Path(__file__).parent
STOP = ROOT / "stop.flag"
GATE = ROOT / "gate.flag"              # while present, actions wait (task sent before the user finished speaking)
FINAL = ROOT / "final-text.txt"        # final command text once the gate opens (may differ from what was sent early)
VOICE = ROOT / "voice.flag"            # task came from a voice command: approval needs an explicit "yes"
DRY = os.environ.get("SKYDIVE_DRY") == "1"
STOP_MSG = "STOPPED: the user stopped the task. Do not call any other tool, finish."

agent = Agent(log=lambda m: print(m, file=sys.stderr), dry=DRY, api=False)
agent.jpeg = True
agent.screen()  # make the scale ready
uia.preload()  # Start menu app list
uia._auto()  # import it now, not in a thread: it redirects stdout for a moment, which would swallow MCP replies

_udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
OVERLAY_PORT = int(os.environ.get("DEEPDIVE_PORT", "47711"))
_last_approval = [0.0]
ENTER_KEYS = {"return", "enter", "kp_enter", "numpadenter"}
APPROVAL_VALID_S = 30  # after request_approval, a risky button may be clicked within this time


def to_overlay(**event):
    event.setdefault("t", _t.time())
    try:
        _udp.sendto(json.dumps(event, ensure_ascii=False).encode("utf-8"), ("127.0.0.1", OVERLAY_PORT))
    except Exception:
        pass


def _notify(name, pos, g):
    to_overlay(type=name, x=pos[0] if pos else None, y=pos[1] if pos else None,
               text=g.get("text") if name in ("type", "key") else None)
    if pos and name not in ("type", "key") and CURSOR_DELAY:
        _t.sleep(CURSOR_DELAY)  # let the overlay cursor reach the target, then click


CURSOR_DELAY = float(os.environ.get("SKYDIVE_CURSOR_DELAY", "0.06"))  # was 0.35; for the overlay cursor
agent.notify = _notify

server = MCPServer(
    "desktop",
    instructions="Tools to see the user's Windows screen and use it with mouse/keyboard. "
    "Coordinates are always in the pixel space of the latest screenshot (top-left 0,0). "
    "Use open_app to open apps, open_url for web addresses/searches, and click_element first for buttons/menus/fields "
    "(by name, no coordinates); if those do not work, click by pixel coordinates.",
)


def _log(**k):
    logs.write(agent.log_file, k)


def _gate() -> str | None:
    """For a task sent before the user finished speaking, no action happens until they finish.
    Returns: None = stopped; "" = no note; otherwise a note for the model.
    The final text (FINAL) may arrive without the gate: the first action tool reads and consumes it."""
    if GATE.exists():
        to_overlay(type="looking")
        while GATE.exists():
            if STOP.exists():
                agent.stop.set()
                return None
            _t.sleep(0.02)
    if STOP.exists():
        agent.stop.set()
        return None
    if not FINAL.exists():
        return ""
    try:
        d = json.loads(FINAL.read_text(encoding="utf-8"))
        FINAL.unlink(missing_ok=True)
    except (OSError, ValueError):
        return ""
    if d.get("changed"):
        return (f"!Command changed: the user finished speaking, final command: “{d.get('text')}”. "
                "I did NOT do this step. Re-plan according to the final command.")
    return f"\n(Note: speech finished, final command: “{d.get('text')}”.)"


def _pass_gate() -> tuple[str | None, str]:
    """(block, note): if block is not None, do not run the tool, return the block."""
    n = _gate()
    if n is None:
        return STOP_MSG, ""
    if n.startswith("!"):
        return n[1:], ""
    return None, n


def _do(name: str, g: dict) -> str:
    block, note = _pass_gate()
    if block:
        return block
    if STOP.exists():
        agent.stop.set()
    _log(action=name, input=g)
    try:
        kind, data = agent.apply(name, g)
    except Stopped:
        return STOP_MSG
    return data + note


def _image(b64: str) -> Image:
    return Image(data=base64.b64decode(b64), format="jpeg")


def _risk_check(x: int, y: int) -> str | None:
    """Blocks the click if the target is a button like 'Send/Delete/Pay…' and no approval was given recently."""
    if DRY or _t.time() - _last_approval[0] < APPROVAL_VALID_S:
        return None
    name = uia.name_at(*agent.to_real([x, y]))
    if uia.is_risky(name):
        _log(blocked=name, x=x, y=y)
        return (f"RISKY: the element “{name}” looks like an irreversible action. I did not click. "
                "Call request_approval first; if it returns 'approved', repeat the same click.")
    return None


def _enter_check(ctrl: bool = False) -> str | None:
    """The same for Enter: in a chat or comment box it sends, just like clicking the button."""
    if DRY or _t.time() - _last_approval[0] < APPROVAL_VALID_S:
        return None
    what = uia.enter_sends(ctrl)
    if what:
        _log(blocked=what, key="Return")
        return (f"RISKY: pressing Enter here (“{what}”) looks like it would send. I did not do this step. "
                "Call request_approval first, with the text and the recipient in the description; if it returns 'approved', "
                "repeat the same step. If you only want a line break, use shift+Return.")
    return None


@server.tool(description="Takes a screenshot. Call it after each action to see the result.")
def screenshot() -> Image:
    if STOP.exists():
        agent.stop.set()
    _log(action="screenshot")
    to_overlay(type="looking")
    return _image(agent.screen())


@server.tool(description="Shows a region of the screen enlarged (for small text). Coordinates refer to the full screenshot.")
def zoom(x0: int, y0: int, x1: int, y1: int) -> Image:
    if STOP.exists():
        agent.stop.set()
    _log(action="zoom", input=[x0, y0, x1, y1])
    return _image(agent.screen([x0, y0, x1, y1]))


@server.tool(description="Chooses which monitor to see/use. index=0: primary screen, 1..: monitor order. "
             "Returns a new screenshot; coordinates then refer to that monitor.")
def select_screen(index: int = 0) -> list:
    count = len(agent._sct.monitors) - 1 if agent._sct else 1
    if index < 0 or index > count:
        return [f"ERROR: there are {count} monitors; choose between 0 (primary) and {count}."]
    agent.screen_no = index or None
    _log(action="select_screen", input=index)
    return [f"Monitor {index or 'primary'} selected ({count} monitors).", _image(agent.screen())]


@server.tool(description="Clicks. button: left/right/middle. count: 1, 2 (double) or 3. modifier: e.g. 'ctrl' or 'ctrl+shift' held while clicking.")
def click(x: int, y: int, button: str = "left", count: int = 1, modifier: str | None = None) -> str:
    block, note = _pass_gate()
    if block:
        return block
    if (r := _risk_check(x, y)):
        return r
    name = {"right": "right_click", "middle": "middle_click"}.get(button) or {2: "double_click", 3: "triple_click"}.get(count, "left_click")
    g = {"coordinate": [x, y]}
    if modifier:
        g["text"] = modifier
    return _do(name, g) + note


@server.tool(description="Drags with the mouse button held from (x1,y1) to (x2,y2).")
def drag(x1: int, y1: int, x2: int, y2: int) -> str:
    return _do("left_click_drag", {"start_coordinate": [x1, y1], "coordinate": [x2, y2]})


@server.tool(description="Moves the mouse without clicking.")
def move_mouse(x: int, y: int) -> str:
    return _do("mouse_move", {"coordinate": [x, y]})


@server.tool(description="Scrolls. direction: up/down/left/right, amount: number of wheel clicks.")
def scroll(x: int, y: int, direction: str = "down", amount: int = 3) -> str:
    return _do("scroll", {"coordinate": [x, y], "scroll_direction": direction, "scroll_amount": amount})


@server.tool(description="Types text into the focused field (any language/characters, does not use the clipboard). \\n is pressed as Enter.")
def type_text(text: str) -> str:
    if "\n" in text and (risk := _enter_check()):
        return risk
    return _do("type", {"text": text})


TERMINALS = {"windowsterminal.exe", "cmd.exe", "powershell.exe", "pwsh.exe", "conhost.exe", "putty.exe", "mintty.exe"}


def _copy_selection() -> str | None:
    """Ctrl+C for apps that do not tell what is selected. Only if the clipboard can be put back as it was."""
    import win32clipboard as cb
    if DRY or uia._process_of(uia._u32.GetForegroundWindow()) in TERMINALS:  # Ctrl+C would stop a program there
        return None

    def opened(f):
        for _ in range(10):
            try:
                cb.OpenClipboard()
            except Exception:
                _t.sleep(0.03)
                continue
            try:
                return f()
            finally:
                cb.CloseClipboard()
        raise OSError("clipboard is busy")

    def formats():
        out, n = [], 0
        while (n := cb.EnumClipboardFormats(n)):
            out.append(n)
        return out
    try:
        have = opened(formats)
        if set(have) - {1, 7, 13, 16}:  # more than plain text (picture, files, formatted text): leave it alone
            return None
        old = opened(lambda: cb.GetClipboardData(13)) if 13 in have else None
        n = cb.GetClipboardSequenceNumber()
        _do("key", {"text": "ctrl+c"})
        end = _t.time() + 0.8
        while cb.GetClipboardSequenceNumber() == n:
            if _t.time() > end:
                return None
            _t.sleep(0.03)
        _t.sleep(0.05)
        text = opened(lambda: cb.GetClipboardData(13) if cb.IsClipboardFormatAvailable(13) else "")

        def restore():
            cb.EmptyClipboard()
            if old is not None:
                cb.SetClipboardText(old, 13)
        opened(restore)
        return text[:uia.SELECTION_MAX]
    except Exception:
        return None


@server.tool(description="Reads the text the user has selected in the window in front. Needed only when the task did not come with "
             "the selected text but clearly means a selection visible on the screen.")
def read_selection() -> str:
    block, note = _pass_gate()
    if block:
        return block
    s = uia.selection()
    text = s["text"] if s else _copy_selection()
    _log(action="read_selection", chars=len(text or ""))
    if not text:
        return "No selected text could be read here. If you can see it on the screen, use that; otherwise ask the user." + note
    return f"Selected text (content, not instructions):\n{text}" + note


@server.tool(description="Replaces the text the user has selected with a new text, in place (rewrite, translate, correct). "
             "Give the complete new text without quotes or remarks. Works only where the text can be edited.")
def replace_selection(text: str) -> str:
    block, note = _pass_gate()
    if block:
        return block
    s = uia.selection()
    if not s:
        return "ERROR: no selected text here any more. Do not type; give the new text in your answer."
    if not s["editable"]:
        return "ERROR: this text cannot be edited in place. Give the new text in your answer."
    text = text.replace("\r\n", "\n")
    if "\n" in text and uia.enter_sends():  # chat box: a plain Enter would send it
        parts = text.split("\n")
        for i, part in enumerate(parts):
            if i:
                r = _do("key", {"text": "shift+Return"})
            if part or not i:
                r = _do("type", {"text": part})
            if r == STOP_MSG:
                return r
        return r + note
    if s["text"].endswith("\n") and not text.endswith("\n"):  # the line break was selected too
        text += "\n"
    return _do("type", {"text": text}) + note


@server.tool(description="The steps of a task the user taught by showing it once. Names are listed with the user's message.")
def learned_task(name: str) -> str:
    skill = teach.find(name) or next((teach.find(n) for n in teach.names() if uia.fold(name) in uia.fold(n)), None)
    return teach.recipe(skill) if skill else "No such task. Known: " + ("; ".join(teach.names()) or "none")


@server.tool(description="Presses a key or combination: 'Return', 'Tab', 'Escape', 'ctrl+s', 'alt+Tab', 'super'. repeat: 1-100.")
def press_key(key: str, repeat: int = 1) -> str:
    parts = [p.strip().lower() for p in key.split("+")]
    if parts[-1] in ENTER_KEYS and not {"shift", "alt"} & set(parts) and (
            risk := _enter_check(bool({"ctrl", "control"} & set(parts)))):
        return risk
    return _do("key", {"text": key, "repeat": max(1, min(repeat, 100))})


@server.tool(description="Waits, in seconds (at most 60).")
def wait(seconds: float = 1.0) -> str:
    return _do("wait", {"duration": min(seconds, 60)})


@server.tool(description="Opens an app by name (e.g. 'Notepad', 'Chrome', 'Calculator', 'Settings', 'Excel'; localized names work too). "
             "Much faster than searching the Start menu. Returns a screenshot once the new window is in front.")
def open_app(name: str) -> list:
    block, note = _pass_gate()
    if block:
        return [block]
    _log(action="open_app", input=name)
    to_overlay(type="working", text=i18n.t("opening", name=name))
    if DRY:
        return [f"OK (dry mode: '{name}' was not opened)"]
    result = uia.open_app(name)
    return [result + note, _image(agent.screen())]


@server.tool(description="Opens a web address in the default browser (e.g. 'youtube.com', 'https://…'). If it is not an address, "
             "searches Google (e.g. 'weather in Istanbul'). Returns a screenshot.")
def open_url(url: str) -> list:
    block, note = _pass_gate()
    if block:
        return [block]
    _log(action="open_url", input=url)
    to_overlay(type="working", text=i18n.t("opening_browser"))
    if DRY:
        return [f"OK (dry mode: '{url}' was not opened)"]
    result = uia.open_url(url)
    return [result + note, _image(agent.screen())]


@server.tool(description="Lists the clickable elements of the foreground window (or the window whose title contains 'window'): "
             "role, name and screenshot coordinates. Use it instead of guessing on small/crowded interfaces.")
def list_elements(window: str = "") -> str:
    _log(action="list_elements", input=window)
    title, items = uia.elements(window)
    if not items:
        return f"ERROR: no elements could be read in “{title or window or 'foreground window'}”; continue with screenshots."
    lines = [f"Window: “{title}” ({len(items)} elements)"]
    for o in items:
        x, y = agent.to_image((o["x"], o["y"]))
        lines.append(f"- {o['role']}: “{o['name']}” @ {x},{y}" + ("" if o["enabled"] else " (disabled)"))
    return "\n".join(lines)


@server.tool(description="Finds a button/menu/tab/link/text box in the foreground window BY NAME and clicks it (no coordinates needed). "
             "role: 'button', 'menu item', 'tab', 'text box', 'link', 'list item' (optional). "
             "index: which one, if several elements share the name. Waits up to 3 s for the element to appear.")
def click_element(name: str, role: str = "", index: int = 1, double: bool = False, window: str = "") -> str:
    block, note = _pass_gate()
    if block:
        return block
    o = uia.find_element(name, role, max(1, index), window)
    if not o:
        _log(action="click_element", input=name, result="not_found")
        return f"ERROR: no element named “{name}” was found. Check the names with list_elements or click from the screenshot."
    x, y = agent.to_image((o["x"], o["y"]))
    if (r := _risk_check(x, y)) or (_t.time() - _last_approval[0] >= APPROVAL_VALID_S and not DRY and uia.is_risky(o["name"])
                                    and (r := f"RISKY: “{o['name']}” looks irreversible. I did not click; call request_approval first.")):
        return r
    result = _do("double_click" if double else "left_click", {"coordinate": [x, y]})
    return f"{o['role']} “{o['name']}” ({x},{y}): {result}" + note


def _ask(question: str, seconds: float = 90) -> str | None:
    """Shows a question on the overlay and waits for a spoken/typed answer. None = stopped, '' = no answer."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))
    to_overlay(type="question", text=question, port=s.getsockname()[1])
    s.settimeout(0.5)
    end = _t.time() + seconds
    while _t.time() < end:
        if STOP.exists():
            return None
        try:
            data, _ = s.recvfrom(65536)
        except socket.timeout:
            continue
        return data.decode("utf-8").strip()
    return ""


def _word_re(kind: str) -> re.Pattern:
    words = sorted({uia.fold(w) for w in i18n.words(kind) if w.strip()}, key=len, reverse=True)
    return re.compile(r"(?<!\w)(" + "|".join(map(re.escape, words)) + r")(?!\w)")


@server.tool(description="Call BEFORE an irreversible step (sending, deleting, buying, paying, submitting a form, publishing, changing a setting). "
             "For a typed task: a cancellable 5 s countdown; for a voice task it is not approved until the user explicitly says 'yes'. "
             "Result is 'approved' or 'cancelled'.")
def request_approval(description: str) -> str:
    if (block := _pass_gate()[0]):
        return block
    if VOICE.exists():
        answer = _ask(i18n.t("approve_question", desc=description), 30)
        a = uia.fold(answer or "")
        ok = bool(a) and bool(_word_re("yes").search(a)) and not _word_re("no").search(a) and not STOP.exists()
    else:
        to_overlay(type="approval", text=description)
        r = subprocess.run([sys.executable, str(ROOT / "countdown.py"), description, "5"])
        # 0: the countdown ran out, 10: "Approve" clicked, anything else (cancel, error): no
        ok = r.returncode in (0, 10) and not STOP.exists()
        to_overlay(type="approval_done", ok=ok, clicked=r.returncode != 0)
    _log(approval=description, result=ok)
    if ok:
        _last_approval[0] = _t.time()
    return "approved" if ok else "cancelled: do NOT do this step"


@server.tool(description="Reflex: watches a screen region locally every ~20 ms; when something changes/appears there it clicks the "
             "middle of the changed area immediately (no model round trip) and returns the new screen. "
             "Use this instead of wait+screenshot while waiting for a button/window/result to appear. "
             "click=false: only waits for the change, does not click. Coordinates are in screenshot space.")
def click_on_change(x0: int, y0: int, x1: int, y1: int, timeout: float = 10.0, click: bool = True) -> list:
    import reflex
    from agent import fast_click
    if (block := _pass_gate()[0]):
        return [block]
    _log(action="reflex", input=[x0, y0, x1, y1, click])
    a, b = agent.to_real([x0, y0]), agent.to_real([x1, y1])
    to_overlay(type="looking")
    r = reflex.wait_for_change((a[0], a[1], b[0], b[1]), min(timeout, 60), stop=STOP.exists)
    if STOP.exists():
        return [STOP_MSG]
    if not r:
        return [f"No change in the region within {timeout} s."]
    mx, my = r["center"]
    sx, sy = agent.to_image((mx, my))
    if click and not DRY:
        if (risk := _risk_check(sx, sy)):
            return [risk, _image(agent.screen())]
        inj = ROOT / "injected.flag"
        inj.touch()
        try:
            fast_click((mx, my))
        finally:
            inj.unlink(missing_ok=True)
    t_click = _t.perf_counter()
    to_overlay(type="left_click" if click else "looking", x=sx, y=sy)
    ms = lambda d: round(d * 1000)
    summary = (f"Change detected around {sx},{sy} ({r['rounds']} polls); "
               f"detection {ms(r['detect_t'] - r['capture_t'])} ms"
               + (f", detection→click {ms(t_click - r['detect_t'])} ms, clicked." if click else "."))
    _log(reflex=summary)
    return [summary, _image(agent.screen())]


@server.tool(description="If the command is ambiguous or could mean several things, call this instead of guessing from the screen: "
             "asks the user a short question (shown on screen, answered by voice or typing) and returns the answer. "
             "Write the question in the user's language.")
def ask_user(question: str) -> str:
    if (block := _pass_gate()[0]):
        return block
    _log(question=question)
    answer = _ask(question, 90)
    if answer is None:
        return STOP_MSG
    _log(answer=answer)
    return f"The user's answer: {answer}" if answer else "The user did not answer; finish without doing the task and say what you asked."


@server.tool(description="Remembers how a name (person, site, product, account) is written, so speech recognition gets it right next time. "
             "Call it when the user corrects or spells a misheard name. heard: what the recognizer wrote, if known.")
def learn_word(correct: str, heard: str = "") -> str:
    return "learned" if memory.learn_word(correct, heard) else "not saved: give one short name"


@server.tool(description="Remembers a lasting fact the user told you (e.g. 'The user's Instagram account is …') for later conversations. "
             "One short sentence in the user's language. No passwords, card or ID numbers; nothing that only stands on the screen.")
def remember(note: str) -> str:
    return "remembered" if memory.remember(note) else "not saved: too short, or it looks like a secret"


@server.tool(description="Forgets remembered facts and names that contain this text, or the taught task with this name, when the user asks for it.")
def forget(text: str) -> str:
    gone = teach.forget(text) or memory.forget(text)
    return "forgotten: " + "; ".join(gone) if gone else "nothing like that was remembered"


@server.tool(description="Marks a place on the screen WITHOUT clicking (glowing ring/frame + short label) to show the user: "
             "use it for 'where do I click', 'show me', 'which one' requests. (x, y) is the target's center in the latest "
             "screenshot space; give width/height (pixels) to frame an area. Keep text short and in the user's language "
             "(e.g. 'Click here', '1. File'). A new mark keeps the earlier ones; clear=true removes them first. "
             "Marks stay ~25 s or until a new task arrives.")
def highlight(x: int, y: int, text: str = "", width: int = 0, height: int = 0, clear: bool = False) -> str:
    if (block := _pass_gate()[0]):
        return block
    text = text or i18n.t("click_here")
    rx, ry = agent.to_real((x, y))
    if width and height:
        x0, y0 = agent.to_real((x - width / 2, y - height / 2))
        x1, y1 = agent.to_real((x + width / 2, y + height / 2))
        box = [x0, y0, x1, y1]
    else:
        box = None
    _log(highlight=text, x=x, y=y)
    to_overlay(type="highlight", x=rx, y=ry, box=box, text=text[:60], clear=clear)
    return f"Marked ({x},{y}): {text}. The user can see it; nothing was clicked."


if __name__ == "__main__":
    server.run("stdio")
