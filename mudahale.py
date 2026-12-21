"""Kullanıcı müdahalesini algılar: ajan çalışırken gerçek fare/klavye girdisi gelirse haber verir.

Windows düşük seviye kancaları (WH_MOUSE_LL / WH_KEYBOARD_LL) her olayda "enjekte edildi" bayrağını verir:
ajanın SendInput ile bastıkları enjekte, kullanıcının elleri değildir. Ajanın bastığı ama bırakmadığı
tuş/düğmeleri de izler; durunca serbest_birak() bunları bırakır (Ctrl/Shift takılı kalmasın)."""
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

DUGME = {WM_LBUTTONDOWN: "sol", WM_RBUTTONDOWN: "sag", WM_MBUTTONDOWN: "orta"}
DUGME_UP = {WM_LBUTTONUP: "sol", WM_RBUTTONUP: "sag", WM_MBUTTONUP: "orta"}


class Bekci:
    """on_mudahale(neden: str) ajan çalışırken ilk gerçek girdide bir kez çağrılır."""

    def __init__(self, on_mudahale: Callable[[str], None], fare_esik_px: int = 40):
        self.on_mudahale = on_mudahale
        self.esik = fare_esik_px
        self.etkin = False
        self._tetiklendi = False
        self._bas: tuple[int, int] | None = None
        self.basili_tus: set[int] = set()       # ajanın bastığı, henüz bırakmadığı tuşlar
        self.basili_dugme: set[str] = set()
        self._tid = 0
        self._hazir = threading.Event()
        threading.Thread(target=self._dongu, daemon=True).start()
        self._hazir.wait(2)

    # ajan başlarken / bitince
    def baslat(self):
        self._tetiklendi = False
        self._bas = None
        self.etkin = True

    def bitir(self):
        self.etkin = False

    def _tetikle(self, neden: str):
        if self.etkin and not self._tetiklendi:
            self._tetiklendi = True
            threading.Thread(target=self.on_mudahale, args=(neden,), daemon=True).start()

    def _klavye(self, n, wp, lp):
        if n == 0:
            k = ctypes.cast(lp, ctypes.POINTER(KBD)).contents
            enj = bool(k.flags & LLKHF_INJECTED)
            if enj:
                if wp in (WM_KEYDOWN, WM_SYSKEYDOWN):
                    self.basili_tus.add(k.vkCode)
                elif wp in (WM_KEYUP, WM_SYSKEYUP):
                    self.basili_tus.discard(k.vkCode)
            elif wp in (WM_KEYDOWN, WM_SYSKEYDOWN):
                self._tetikle("klavye")
        return u32.CallNextHookEx(None, n, wp, lp)

    def _fare(self, n, wp, lp):
        if n == 0:
            m = ctypes.cast(lp, ctypes.POINTER(MSE)).contents
            enj = bool(m.flags & LLMHF_INJECTED)
            if enj:
                if wp in DUGME:
                    self.basili_dugme.add(DUGME[wp])
                elif wp in DUGME_UP:
                    self.basili_dugme.discard(DUGME_UP[wp])
            elif self.etkin:
                if wp == WM_MOUSEMOVE:
                    if self._bas is None:
                        self._bas = (m.pt.x, m.pt.y)
                    elif abs(m.pt.x - self._bas[0]) + abs(m.pt.y - self._bas[1]) > self.esik:
                        self._tetikle("fare")
                elif wp in DUGME or wp in (WM_MOUSEWHEEL, WM_MOUSEHWHEEL):
                    self._tetikle("fare")
        return u32.CallNextHookEx(None, n, wp, lp)

    def _dongu(self):
        self._tid = k32.GetCurrentThreadId()
        self._kp, self._fp = HOOKPROC(self._klavye), HOOKPROC(self._fare)  # çöpe gitmesin
        mod = k32.GetModuleHandleW(None)
        self._kh = u32.SetWindowsHookExW(WH_KEYBOARD_LL, self._kp, mod, 0)
        self._fh = u32.SetWindowsHookExW(WH_MOUSE_LL, self._fp, mod, 0)
        self._hazir.set()
        msg = w.MSG()
        while u32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            u32.TranslateMessage(ctypes.byref(msg))
            u32.DispatchMessageW(ctypes.byref(msg))
        u32.UnhookWindowsHookEx(self._kh)
        u32.UnhookWindowsHookEx(self._fh)

    def kapat(self):
        if self._tid:
            u32.PostThreadMessageW(self._tid, WM_QUIT, 0, 0)

    def serbest_birak(self) -> list[str]:
        """Ajanın basılı bıraktığı tuş ve düğmeleri bırakır. Bırakılanları döndürür."""
        birakilan = []
        KEYUP = 0x0002
        for vk in list(self.basili_tus):
            u32.keybd_event(vk, 0, KEYUP, 0)
            birakilan.append(f"tuş {vk:#x}")
        self.basili_tus.clear()
        bayrak = {"sol": 0x0004, "sag": 0x0010, "orta": 0x0040}
        for d in list(self.basili_dugme):
            u32.mouse_event(bayrak[d], 0, 0, 0, 0)
            birakilan.append(f"{d} düğme")
        self.basili_dugme.clear()
        return birakilan


if __name__ == "__main__":
    # Kendini dener: enjekte girdiler tetiklememeli, takılı tuş bırakılmalı
    import pyautogui
    olaylar = []
    b = Bekci(lambda n: olaylar.append((n, time.perf_counter())))
    b.baslat()
    x, y = pyautogui.position()
    u32.SetCursorPos(x + 200, y + 50); time.sleep(0.05)
    u32.SetCursorPos(x, y); time.sleep(0.05)
    pyautogui.moveTo(x + 150, y + 10, duration=0.1); pyautogui.moveTo(x, y)
    pyautogui.keyDown("shift"); time.sleep(0.1)
    print("enjekte sonrası tetik:", olaylar, "basılı:", b.basili_tus)
    print("bırakılan:", b.serbest_birak())
    time.sleep(0.1)
    print("shift şimdi basılı mı:", bool(u32.GetAsyncKeyState(0x10) & 0x8000))
    b.kapat()
