"""Task logs (logs/<time>.jsonl) without what the user typed or said, kept for a limited time.

A log shows which steps ran and when; texts are stored only as their length. DEEPDIVE_LOG_TEXT=1 keeps them (debugging)."""
from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime
from pathlib import Path

DIR = Path(__file__).parent / "logs"
KEEP_TEXT = os.environ.get("DEEPDIVE_LOG_TEXT") == "1"
DAYS = float(os.environ.get("DEEPDIVE_LOG_DAYS", "7"))
NAME = re.compile(r"^(\d{8}-\d{6})\.jsonl$")
# fields that hold the user's words or text about them (older versions used Turkish names)
TEXT_FIELDS = {"question", "answer", "approval", "task", "text", "soru", "cevap", "onay", "gorev", "metin"}
HIDDEN = re.compile(r"^\[\d+ characters\]$")


def _hide(s):
    return s if not isinstance(s, str) or not s or HIDDEN.match(s) else f"[{len(s)} characters]"


def redact(e: dict) -> dict:
    """The same log entry without typed or spoken text, page paths and searches."""
    e = {k: _hide(v) if k in TEXT_FIELDS else v for k, v in e.items()}
    action = e.get("action") or e.get("eylem")
    for field in ("input", "girdi"):
        g = e.get(field)
        if isinstance(g, dict) and isinstance(g.get("text"), str):
            if action != "key" or len(g["text"]) == 1:  # shortcuts stay readable, single letters are typing
                e[field] = {**g, "text": _hide(g["text"])}
        elif isinstance(g, str) and action in ("open_url", "url_ac"):
            m = re.match(r"^(?:[a-z][a-z0-9+.-]*://)?(?:[^/@\s]*@)?([\w-]+(?:\.[\w-]+)+)(?=[/:?#]|$)", g, re.I)
            e[field] = m.group(1) if m else _hide(g)  # the site only; anything else is a search
    return e


def write(path: Path, entry: dict):
    entry["t"] = datetime.now().isoformat(timespec="seconds")
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry if KEEP_TEXT else redact(entry), ensure_ascii=False) + "\n")


def _redact_file(p: Path) -> bool:
    old = p.read_text(encoding="utf-8", errors="replace").splitlines()
    new = []
    for line in old:
        try:
            new.append(json.dumps(redact(json.loads(line)), ensure_ascii=False))
        except (ValueError, AttributeError):
            pass  # a broken line could hold anything
    if new == old:
        return False
    st = p.stat()
    p.write_text("".join(x + "\n" for x in new), encoding="utf-8")
    os.utime(p, (st.st_atime, st.st_mtime))
    return True


def clean() -> tuple[int, int]:
    """Deletes task logs older than DAYS and hides texts in those left by older versions. Returns (deleted, hidden).
    Touches only logs/<time>.jsonl and claude-errors.log, never recordings or anything else in the folder."""
    deleted = hidden = 0
    now = time.time()
    for p in DIR.glob("*"):
        if not (NAME.match(p.name) or p.name == "claude-errors.log"):
            continue
        try:
            age = now - p.stat().st_mtime
            if age > DAYS * 86400:
                p.unlink()
                deleted += 1
            elif not KEEP_TEXT and age > 60 and p.suffix == ".jsonl":  # not one that is being written
                hidden += _redact_file(p)
        except OSError:
            pass
    return deleted, hidden
