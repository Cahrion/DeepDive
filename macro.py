"""Macros: stores the coordinate-free steps of a successful task; when the same command comes again it is replayed
locally without waiting for Claude.

Only steps independent of screen layout are saved (open_app, open_url, click_element, type_text, press_key, wait).
Tasks with pixel clicks, approvals, questions or reflexes never become macros. If an element is not found while
replaying, the macro is deleted and the task is handed over to Claude."""
from __future__ import annotations

import contextlib
import json
import os
import threading
import time
from pathlib import Path
from typing import Callable

import i18n
import uia

ROOT = Path(__file__).parent
FILE = ROOT / "macros.json"
ENABLED = os.environ.get("SKYDIVE_MACRO", "1") != "0"
ELIGIBLE = {"open_app", "open_url", "click_element", "type_text", "press_key", "wait"}
PASSIVE = {"screenshot", "zoom", "list_elements"}
_lock = threading.Lock()


def _read() -> dict:
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _write(d: dict):
    FILE.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


def key(task: str) -> str:
    return uia.fold(task.splitlines()[0] if task else "")


def save(task: str, actions: list[tuple[str, dict]]) -> bool:
    if not ENABLED or not task:
        return False
    steps = [[a, g] for a, g in actions if a not in PASSIVE]
    if not steps or any(a not in ELIGIBLE for a, _ in steps):
        return False
    if any(a == "click_element" and uia.is_risky(g.get("name", "")) for a, g in steps):
        return False
    if all(a == "wait" for a, _ in steps):
        return False
    with _lock:
        d = _read()
        d[key(task)] = {"task": task, "steps": steps, "t": time.strftime("%Y-%m-%d %H:%M"), "uses": 0}
        _write(d)
    return True


def find(task: str) -> list | None:
    if not ENABLED:
        return None
    m = _read().get(key(task))
    return m["steps"] if m else None


def delete(task: str):
    with _lock:
        d = _read()
        if d.pop(key(task), None) is not None:
            _write(d)


def _sends(name: str, g: dict) -> bool:
    k = str(g.get("key", "")).lower()
    enter = "\n" in g.get("text", "") if name == "type_text" else k.split("+")[-1].strip() in ("return", "enter")
    return enter and "shift" not in k and bool(uia.enter_sends("ctrl" in k))


@contextlib.contextmanager
def injecting():
    """Tells the app that this input is DeepDive's own."""
    flag = ROOT / "injected.flag"
    flag.touch()
    try:
        yield
    finally:
        time.sleep(0.1)
        flag.unlink(missing_ok=True)


def do_step(agent, name: str, g: dict, notify: Callable[[dict], None]):
    """Does one coordinate-free step; raises if it did not work."""
    from agent import fast_click
    if name == "open_app":
        notify({"type": "working", "text": i18n.t("opening", name=g.get("name"))})
        r = uia.open_app(g.get("name", ""))
        if not r.startswith("Opened"):
            raise RuntimeError(r)
    elif name == "open_url":
        notify({"type": "working", "text": i18n.t("opening_browser")})
        r = uia.open_url(g.get("url", ""))
        if r.startswith("ERROR"):
            raise RuntimeError(r)
    elif name == "click_element":
        o = uia.find_element(g.get("name", ""), g.get("role", ""), max(1, int(g.get("index", 1))),
                             g.get("window", ""), wait=4)
        if not o:
            raise RuntimeError(f"“{g.get('name')}” not found")
        notify({"type": "left_click", "x": o["x"], "y": o["y"], "physical": True})
        with injecting():
            fast_click((o["x"], o["y"]), "left", 2 if g.get("double") else 1)
    elif name in ("type_text", "press_key") and _sends(name, g):
        raise RuntimeError("Enter would send here: needs approval")
    elif name == "type_text":
        notify({"type": "type", "text": g.get("text", "")})
        agent.apply("type", {"text": g.get("text", "")})
    elif name == "press_key":
        notify({"type": "key", "text": g.get("key", "")})
        agent.apply("key", {"text": g.get("key", ""), "repeat": max(1, min(int(g.get("repeat", 1)), 100))})
    elif name == "wait":
        agent.apply("wait", {"duration": min(float(g.get("seconds", 1)), 10)})


def play(task: str, steps: list, log: Callable[[str], None], stop: threading.Event,
         notify: Callable[[dict], None] = lambda o: None) -> bool:
    """True = completed. False = a step failed (macro is deleted) or it was stopped."""
    from agent import Agent, Stopped
    agent = Agent(log=lambda m: None, dry=False, api=False)
    agent.stop = stop
    for name, g in steps:
        if stop.is_set():
            return False
        try:
            do_step(agent, name, g, notify)
            log(f"⚡ {name} {json.dumps(g, ensure_ascii=False)[:80]}")
        except Stopped:
            return False
        except Exception as e:
            log("⚠ " + i18n.t("macro_failed", err=e))
            delete(task)
            return False
    with _lock:
        d = _read()
        if (m := d.get(key(task))):
            m["uses"] = m.get("uses", 0) + 1
            _write(d)
    return True
