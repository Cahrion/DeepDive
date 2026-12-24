"""Mouse/keyboard hooks and hotkeys in a process of their own.

Windows sends every mouse move and key press through a low-level hook and waits ~0.3 s for its answer. Loading the GPU
speech model holds Python's lock for seconds, so a hook in the app's own process froze the user's input at startup.
This process only runs intervention.Watcher and the hotkeys, and never loads anything heavy.

Hooks       used by the app: starts the process, same interface as intervention.Watcher
__main__    the process itself: commands on stdin, events on stdout (one JSON per line); ends when stdin closes"""
from __future__ import annotations

import json
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).parent
INJECTED = ROOT / "injected.flag"  # exists while the agent itself presses keys


class Hooks:
    """on_event(kind, data): ("intervention", reason), ("esc", time), ("log", text) or (name of a hotkey, None).
    Called from a background thread."""

    def __init__(self, hotkeys: dict[str, str], on_event: Callable[[str, object], None]):
        self.hotkeys, self.on_event = hotkeys, on_event
        self.active = False
        self.ready = threading.Event()
        self._no = 0  # number of the current start(): a late event of an earlier one is ignored
        self._recorder: Callable | None = None
        self._released: queue.Queue = queue.Queue()
        self._lock = threading.Lock()
        self._closing = threading.Event()
        self.p: subprocess.Popen | None = None
        threading.Thread(target=self._run, daemon=True).start()

    # same interface as intervention.Watcher
    def start(self):
        with self._lock:
            self._no += 1
            self.active = True
            self._send(start=self._no)

    def stop(self):
        with self._lock:
            self.active = False
            self._send(stop=1)

    @property
    def recorder(self) -> Callable | None:
        return self._recorder

    @recorder.setter
    def recorder(self, feed: Callable | None):
        with self._lock:
            self._recorder = feed
            self._send(record=bool(feed))

    def release_held(self) -> list[str]:
        with self._lock:
            while not self._released.empty():
                self._released.get_nowait()
            if not self._send(release=1):
                return []
        try:
            return self._released.get(timeout=1)
        except queue.Empty:
            return []

    def close(self):
        self._closing.set()
        with self._lock:
            p = self.p
            if p:
                try:
                    p.stdin.close()
                except OSError:
                    pass
        if p:
            try:
                p.wait(2)
            except subprocess.TimeoutExpired:
                p.kill()

    def _send(self, **command) -> bool:
        try:
            self.p.stdin.write(json.dumps(command) + "\n")
            self.p.stdin.flush()
            return True
        except (AttributeError, OSError, ValueError):  # not running (yet): _run sends the state once it is
            return False

    def _run(self):
        failed = False
        while not self._closing.is_set():
            code = None
            try:
                p = subprocess.Popen(
                    [sys.executable.replace("pythonw.exe", "python.exe"), str(ROOT / "input_hooks.py"),
                     json.dumps(self.hotkeys)],
                    cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                    text=True, encoding="utf-8", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                with self._lock:
                    self.p = p
                    self._send(record=bool(self._recorder))
                    if self.active:
                        self._send(start=self._no)
                for line in p.stdout:
                    failed = False
                    self._event(*json.loads(line))
                code = p.wait()
            except Exception as e:
                code = str(e)[:120]
            self.ready.clear()
            if self._closing.is_set():
                return
            if not failed:  # without the hooks touching the mouse no longer stops a task: say so, and start them again
                self.on_event("log", f"⚠ input_hooks.py: {code}")
            failed = True
            self._closing.wait(1)

    def _event(self, kind: str, data):
        if kind == "ready":
            self.ready.set()
        elif kind == "released":
            self._released.put(data)
        elif kind == "record":
            if feed := self._recorder:
                feed(*data)
        elif kind == "intervention":
            no, reason = data
            if self.active and no == self._no:
                self.on_event(kind, reason)
        else:
            self.on_event(kind, data)


def main():
    import ctypes

    import keyboard

    import intervention

    k32 = ctypes.WinDLL("kernel32")
    k32.SetPriorityClass.argtypes = [ctypes.c_void_p, ctypes.c_uint]
    k32.SetPriorityClass(ctypes.c_void_p(-1), 0x8000)  # above normal: input must not wait for a busy CPU either

    out: queue.Queue = queue.Queue()  # the hooks only queue; a full pipe must never hold them up

    def write():
        while True:
            sys.stdout.write(json.dumps(out.get()) + "\n")
            sys.stdout.flush()

    threading.Thread(target=write, daemon=True).start()
    no = 0
    watcher = intervention.Watcher(lambda reason: out.put(("intervention", (no, reason))))
    # after the watcher, so a suppressed hotkey does not reach it
    for combo, name in json.loads(sys.argv[1]).items():
        keyboard.add_hotkey(combo, lambda name=name: out.put((name, None)), suppress=True)
    keyboard.on_press_key("esc", lambda _e: INJECTED.exists() or out.put(("esc", time.time())), suppress=False)
    out.put(("ready", None))

    for line in sys.stdin:
        command = json.loads(line)
        if "start" in command:
            no = command["start"]
            watcher.start()
        elif "stop" in command:
            watcher.stop()
        elif "record" in command:
            watcher.recorder = (lambda *e: out.put(("record", e))) if command["record"] else None
        elif "release" in command:
            out.put(("released", watcher.release_held()))
    watcher.close()
    keyboard.unhook_all()


if __name__ == "__main__":
    main()
