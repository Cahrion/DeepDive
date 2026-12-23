"""Detects user intervention: reports real mouse/keyboard input that arrives while the agent is running.

Windows low-level hooks (WH_MOUSE_LL / WH_KEYBOARD_LL) carry an "injected" flag on each event:
what the agent sends via SendInput is injected, the user's hands are not. It also tracks keys/buttons the
agent pressed but did not release; on stop, release_held() releases them (so Ctrl/Shift never get stuck)."""
from __future__ import annotations

import ctypes
import ctypes.wintypes as w
import threading
import time
from typing import Callable

u32 = ctypes.WinDLL("user32", use_last_error=True)
k32 = ctypes.WinDLL("kernel32", use_last_error=True)

WH_KEYBOARD_LL, WH_MOUSE_LL = 13, 14
WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP = 0x100, 0x101, 0x104, 0x105
WM_MOUSEMOVE, WM_LBUTTONDOWN, WM_LBUTTONUP, WM_RBUTTONDOWN, WM_RBUTTONUP = 0x200, 0x201, 0x202, 0x204, 0x205
WM_MBUTTONDOWN, WM_MBUTTONUP, WM_MOUSEWHEEL, WM_MOUSEHWHEEL = 0x207, 0x208, 0x20A, 0x20E
LLKHF_INJECTED, LLMHF_INJECTED = 0x10, 0x01
WM_QUIT = 0x12


class KBD(ctypes.Structure):
    _fields_ = [("vkCode", w.DWORD), ("scanCode", w.DWORD), ("flags", w.DWORD), ("time", w.DWORD),
                ("dwExtraInfo", ctypes.c_size_t)]


class MSE(ctypes.Structure):
    _fields_ = [("pt", w.POINT), ("mouseData", w.DWORD), ("flags", w.DWORD), ("time", w.DWORD),
                ("dwExtraInfo", ctypes.c_size_t)]


HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, w.WPARAM, w.LPARAM)
u32.CallNextHookEx.argtypes = [w.HHOOK, ctypes.c_int, w.WPARAM, w.LPARAM]
u32.CallNextHookEx.restype = ctypes.c_ssize_t
u32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, w.HINSTANCE, w.DWORD]
u32.SetWindowsHookExW.restype = w.HHOOK
k32.GetModuleHandleW.restype = w.HMODULE

BUTTON = {WM_LBUTTONDOWN: "left", WM_RBUTTONDOWN: "right", WM_MBUTTONDOWN: "middle"}
BUTTON_UP = {WM_LBUTTONUP: "left", WM_RBUTTONUP: "right", WM_MBUTTONUP: "middle"}


class Watcher:
    """on_intervention(reason: str) is called once, on the first real input while the agent runs."""

    def __init__(self, on_intervention: Callable[[str], None], mouse_threshold_px: int = 40):
        self.on_intervention = on_intervention
        self.threshold = mouse_threshold_px
        self.active = False
        self._fired = False
        self._start: tuple[int, int] | None = None
        self.held_keys: set[int] = set()       # keys the agent pressed and has not released yet
        self.held_buttons: set[str] = set()
        self.recorder: Callable | None = None  # teach.Recorder.feed while the user shows a task
        self.record_injected = False           # tests only
        self._tid = 0
        self._ready = threading.Event()
        threading.Thread(target=self._loop, daemon=True).start()
        self._ready.wait(2)

    # when the agent starts / finishes
    def start(self):
        self._fired = False
        self._start = None
        self.active = True

    def stop(self):
        self.active = False

    def _fire(self, reason: str):
        if self.active and not self._fired:
            self._fired = True
            threading.Thread(target=self.on_intervention, args=(reason,), daemon=True).start()

    def _keyboard(self, n, wp, lp):
        if n == 0:
            k = ctypes.cast(lp, ctypes.POINTER(KBD)).contents
            inj = bool(k.flags & LLKHF_INJECTED)
            if self.recorder and (not inj or self.record_injected):
                self.recorder("key", wp in (WM_KEYDOWN, WM_SYSKEYDOWN), k.vkCode, k.scanCode,
                              bool(u32.GetKeyState(0x14) & 1), time.time())
            if inj:
                if wp in (WM_KEYDOWN, WM_SYSKEYDOWN):
                    self.held_keys.add(k.vkCode)
                elif wp in (WM_KEYUP, WM_SYSKEYUP):
                    self.held_keys.discard(k.vkCode)
            elif wp in (WM_KEYDOWN, WM_SYSKEYDOWN):
                self._fire("keyboard")
        return u32.CallNextHookEx(None, n, wp, lp)

    def _mouse(self, n, wp, lp):
        if n == 0:
            m = ctypes.cast(lp, ctypes.POINTER(MSE)).contents
            inj = bool(m.flags & LLMHF_INJECTED)
            if self.recorder and wp != WM_MOUSEMOVE and (not inj or self.record_injected):
                if wp in BUTTON:
                    self.recorder("down", m.pt.x, m.pt.y, BUTTON[wp], time.time())
                elif wp in BUTTON_UP:
                    self.recorder("up", m.pt.x, m.pt.y, time.time())
                elif wp == WM_MOUSEWHEEL:
                    self.recorder("wheel", m.pt.x, m.pt.y, ctypes.c_short(m.mouseData >> 16).value, time.time())
            if inj:
                if wp in BUTTON:
                    self.held_buttons.add(BUTTON[wp])
                elif wp in BUTTON_UP:
                    self.held_buttons.discard(BUTTON_UP[wp])
            elif self.active:
                if wp == WM_MOUSEMOVE:
                    if self._start is None:
                        self._start = (m.pt.x, m.pt.y)
                    elif abs(m.pt.x - self._start[0]) + abs(m.pt.y - self._start[1]) > self.threshold:
                        self._fire("mouse")
                elif wp in BUTTON or wp in (WM_MOUSEWHEEL, WM_MOUSEHWHEEL):
                    self._fire("mouse")
        return u32.CallNextHookEx(None, n, wp, lp)

    def _loop(self):
        self._tid = k32.GetCurrentThreadId()
        self._kp, self._fp = HOOKPROC(self._keyboard), HOOKPROC(self._mouse)  # keep references alive
        mod = k32.GetModuleHandleW(None)
        self._kh = u32.SetWindowsHookExW(WH_KEYBOARD_LL, self._kp, mod, 0)
        self._fh = u32.SetWindowsHookExW(WH_MOUSE_LL, self._fp, mod, 0)
        self._ready.set()
        msg = w.MSG()
        while u32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            u32.TranslateMessage(ctypes.byref(msg))
            u32.DispatchMessageW(ctypes.byref(msg))
        u32.UnhookWindowsHookEx(self._kh)
        u32.UnhookWindowsHookEx(self._fh)

    def close(self):
        if self._tid:
            u32.PostThreadMessageW(self._tid, WM_QUIT, 0, 0)

    def release_held(self) -> list[str]:
        """Releases keys and buttons the agent left pressed. Returns what was released."""
        released = []
        KEYUP = 0x0002
        for vk in list(self.held_keys):
            u32.keybd_event(vk, 0, KEYUP, 0)
            released.append(f"key {vk:#x}")
        self.held_keys.clear()
        flag = {"left": 0x0004, "right": 0x0010, "middle": 0x0040}
        for d in list(self.held_buttons):
            u32.mouse_event(flag[d], 0, 0, 0, 0)
            released.append(f"{d} button")
        self.held_buttons.clear()
        return released


if __name__ == "__main__":
    # self-test: injected input must not fire, a stuck key must be released
    import pyautogui
    events = []
    b = Watcher(lambda n: events.append((n, time.perf_counter())))
    b.start()
    x, y = pyautogui.position()
    u32.SetCursorPos(x + 200, y + 50); time.sleep(0.05)
    u32.SetCursorPos(x, y); time.sleep(0.05)
    pyautogui.moveTo(x + 150, y + 10, duration=0.1); pyautogui.moveTo(x, y)
    pyautogui.keyDown("shift"); time.sleep(0.1)
    print("fired after injected input:", events, "held:", b.held_keys)
    print("released:", b.release_held())
    time.sleep(0.1)
    print("shift still down:", bool(u32.GetAsyncKeyState(0x10) & 0x8000))
    b.close()
