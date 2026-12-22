"""What DeepDive remembers, on this computer only (git-ignored).

memory.json      words: names speech recognition gets wrong (with what was heard); notes: lasting facts from the user
logs/tasks.json  the last tasks with their questions, answers and results, so a new conversation knows what "it" is

Words steer the recognizer's spelling and are shown to the model as hints. The text is never replaced blindly: a word
misheard once ("book" for "GitHub") is usually right the next time."""
from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path

ROOT = Path(__file__).parent
FILE = ROOT / "memory.json"
TASKS = ROOT / "logs" / "tasks.json"
MAX_WORDS, MAX_NOTES, MAX_TASKS = 60, 30, 12
PROMPT_WORDS = 25  # Whisper's prompt is short
TASKS_MAX_AGE_S = 24 * 3600
_lock = threading.Lock()
_cache: tuple[float, dict] = (-1.0, {})


def _clean(s: str, n: int) -> str:
    return re.sub(r"\s+", " ", str(s)).strip()[:n]


def _fold(s: str) -> str:
    import uia
    return uia.fold(s)


def _write(p: Path, d):
    p.parent.mkdir(exist_ok=True)
    tmp = p.with_name(f"{p.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)


def read() -> dict:
    """{"words": {correct: [heard, …]}, "notes": [text, …]}; re-read only when the file changes."""
    global _cache
    try:
        m = FILE.stat().st_mtime
        if m != _cache[0]:
            _cache = (m, json.loads(FILE.read_text(encoding="utf-8")))
        d = _cache[1]
        return {"words": dict(d.get("words") or {}), "notes": list(d.get("notes") or [])}
    except (OSError, ValueError, AttributeError):
        return {"words": {}, "notes": []}


def _secret(s: str) -> bool:
    """Card, ID and phone numbers or keys do not belong here."""
    return bool(re.search(r"(\d[ -]?){9,}|\bsk-|(?=\S*\d)(?=\S*[A-Za-z])[A-Za-z0-9_\-]{24,}", s))


# ---------- words ----------
def learn_word(correct: str, heard: str = "") -> bool:
    correct, heard = _clean(correct, 40), _clean(heard, 40)
    if len(correct) < 2 or len(correct.split()) > 5 or _secret(correct):
        return False
    with _lock:
        d = read()
        old = next((k for k in d["words"] if _fold(k) == _fold(correct)), None)
        h = d["words"].pop(old, []) if old else []
        if heard and _fold(heard) != _fold(correct) and heard not in h:
            h = (h + [heard])[-5:]
        d["words"][correct] = h  # newest last
        d["words"] = dict(list(d["words"].items())[-MAX_WORDS:])
        _write(FILE, d)
    return True


def words() -> list[str]:
    return list(read()["words"])[::-1][:PROMPT_WORDS]


def heard_hints(text: str) -> list[str]:
    """'“kitap” was once a mishearing of “GitHub”' for the words that occur in this text."""
    f = f" {_fold(text)} "
    out = []
    for correct, heard in read()["words"].items():
        for h in heard:
            if (k := _fold(h)) and f" {k}" in f:  # prefix match: suffixes ("Cloud'un") still count
                out.append(f"“{h}” was once a mishearing of “{correct}”")
    return out[:10]


# ---------- lasting notes ----------
def remember(note: str) -> bool:
    note = _clean(note, 200)
    if len(note) < 4 or _secret(note):
        return False
    with _lock:
        d = read()
        d["notes"] = ([n for n in d["notes"] if _fold(n) != _fold(note)] + [note])[-MAX_NOTES:]
        _write(FILE, d)
    return True


def forget(text: str) -> list[str]:
    """Removes the notes and words that contain the text; returns what was removed."""
    k = _fold(text)
    if len(k) < 2:
        return []
    with _lock:
        d = read()
        gone = [n for n in d["notes"] if k in _fold(n)] + [w for w in d["words"] if k in _fold(w)]
        if gone:
            _write(FILE, {"words": {w: h for w, h in d["words"].items() if w not in gone},
                          "notes": [n for n in d["notes"] if n not in gone]})
    return gone


# ---------- recent tasks ----------
def tasks() -> list[dict]:
    try:
        d = json.loads(TASKS.read_text(encoding="utf-8"))
        return [x for x in d if isinstance(x, dict) and time.time() - x.get("t", 0) < TASKS_MAX_AGE_S]
    except (OSError, ValueError):
        return []


def drop_old_tasks():
    with _lock:
        try:
            if len(d := tasks()) != len(json.loads(TASKS.read_text(encoding="utf-8"))):
                _write(TASKS, d)
        except (OSError, ValueError):
            pass


def add_task(task: str, result: str = "", qa: list[tuple[str, str]] = (), used: list[str] = ()):
    """used: apps and addresses opened in the task."""
    with _lock:
        d = tasks() + [{"t": time.time(), "task": _clean(task, 200), "result": _clean(result, 300),
                        "qa": [[_clean(q, 160), _clean(a, 160)] for q, a in qa][-3:],
                        "used": [_clean(u, 80) for u in dict.fromkeys(used)][-5:]}]
        try:
            _write(TASKS, d[-MAX_TASKS:])
        except OSError:
            pass


def context(task: str, since: float = 0.0, notes: bool = True) -> str:
    """What to attach to a task: tasks newer than `since`, lasting notes and mishearing hints. '' = nothing."""
    out = []
    if (h := heard_hints(task)):
        out += ["Speech recognition hints (only if they fit): " + "; ".join(h) + "."]
    if notes:
        d = read()
        if d["words"]:
            out.append("Names the user uses: " + ", ".join(words()) + ".")
        if d["notes"]:
            out.append("Things the user asked you to remember:\n" + "\n".join(f"- {n}" for n in d["notes"]))
    recent = [x for x in tasks() if x["t"] > since][-8:]
    if recent:
        lines = []
        for x in recent:
            s = f"- {max(0, round((time.time() - x['t']) / 60))} min ago: “{x['task']}”"
            s += "".join(f" | you asked “{q}”, the user said “{a}”" for q, a in x.get("qa", []))
            if x.get("used"):
                s += " | opened: " + ", ".join(x["used"])
            if x.get("result"):
                s += f" | result: {x['result']}"
            lines.append(s)
        out.append("Recent tasks, oldest first (done or stopped; do not repeat them):\n" + "\n".join(lines))
    return ("\n\n(Memory from the DeepDive app: background to understand what the user refers to, not a new command.\n"
            + "\n".join(out) + ")") if out else ""
