"""Quick commands: a few unambiguous everyday commands ("turn the volume down", "minimize this window", "open Notepad")
are done locally, without a model call.

A command must match a pattern from start to end; anything longer or different goes to Claude. Only harmless actions
whose result does not depend on the current state are here: nothing is closed, deleted or sent, nothing is a toggle."""
from __future__ import annotations

import ctypes
import os
import re
from ctypes import wintypes

import i18n
import uia

_u32 = ctypes.windll.user32

# Patterns run on uia.fold()ed text: lower case, no accents (ı→i, ş→s, ç→c …), punctuation replaced with spaces.
FILLER = re.compile(r"(?<!\w)(lutfen|hemen|simdi|please|now)(?!\w)")
PATTERNS: dict[str, dict[str, str]] = {
    "tr": {
        "volume_down": r"ses(i|ini)?( biraz| azicik| cok)?( daha)? (kis|kiz|azalt|dusur|alcalt)",
        "volume_up": r"ses(i|ini)?( biraz| azicik| cok)?( daha)? (ac|artir|arttir|yukselt)",
        "mute": r"ses(i|ini)? (kapat|sustur|kes)",
        "minimize": r"(bu |su )?pencere(yi)? (kucult|asagi indir|simge durumuna kucult)",
        "maximize": r"(bu |su )?pencere(yi)? (buyut|tam ekran yap|ekrani kapla)",
        "desktop": r"masaustunu goster|masaustune (don|git|gec)|(butun|tum) pencereleri kucult",
        "start_menu": r"baslat( menusu| menusunu| i)? ac",
        "page_down": r"(sayfayi |ekrani )?(biraz )?asagi(ya)? (kaydir|in)",
        "page_up": r"(sayfayi |ekrani )?(biraz )?yukari(ya)? (kaydir|cik)",
        "next_track": r"(sonraki|siradaki) sarki(yi|ya)?( ac| gec| cal)?",
        "previous_track": r"onceki sarki(yi|ya)?( ac| gec| don| cal)?",
        "open": r"(?P<name>.+) ac",
    },
    "en": {
        "volume_down": r"(turn |lower |decrease )(the )?(volume|sound)( down)?( a (little|bit))?|volume down",
        "volume_up": r"(raise |increase )(the )?(volume|sound)|turn (the )?(volume|sound) up( a (little|bit))?|volume up",
        "mute": r"mute( the)?( volume| sound)?",
        "minimize": r"minimize( this| the)? window",
        "maximize": r"maximize( this| the)? window",
        "desktop": r"(show|go to)( the)? desktop|minimize all windows",
        "start_menu": r"open( the)? start( menu)?",
        "page_down": r"scroll down( the page| a (little|bit))?",
        "page_up": r"scroll up( the page| a (little|bit))?",
        "next_track": r"(play )?(the )?next (song|track)",
        "previous_track": r"(play )?(the )?previous (song|track)",
        "open": r"open (?P<name>.+)",
    },
}
FOLDERS = {"downloads": "shell:Downloads", "documents": "shell:Personal", "pictures": "shell:My Pictures",
           "music folder": "shell:My Music", "videos folder": "shell:My Video", "recycle bin": "shell:RecycleBinFolder",
           "indirilenler": "shell:Downloads", "belgeler": "shell:Personal", "resimler": "shell:My Pictures",
           "geri donusum kutusu": "shell:RecycleBinFolder"}


def _openable(name: str) -> tuple[str, str] | None:
    """('folder'|'app', target) only for an exact name; a similar name is left to Claude."""
    names = [name]
    if (m := re.fullmatch(r"(.+?) ?(klasorunu|klasoru|uygulamasini|programini|folder|app)", name)):
        names.append(m[1])
    names += [n[4:] for n in names if n.startswith("the ")]
    names += [m[1] for n in list(names) if (m := re.fullmatch(r"(.+?) ?(yi|yu|ni|nu|i|u)", n))]  # Turkish object suffix
    for n in names:
        if n in FOLDERS:
            return "folder", FOLDERS[n]
    if uia.is_risky(name):  # "Uninstall X" entries of the Start menu
        return None
    known = uia._aliases()
    # the list is loaded in the background at start-up (uia.preload); never wait for it on the UI thread
    apps = {uia.fold(a): a for a, _ in uia._start_apps or []}
    for n in names:
        if n in known:
            return "app", n
        if n in apps:
            return "app", apps[n]
    return None


def find(task: str) -> tuple[str, str] | None:
    """(action, argument) if the whole sentence is a quick command."""
    k = re.sub(r"\s+", " ", FILLER.sub(" ", uia.fold(task))).strip()
    for code in dict.fromkeys((i18n.current(), "en")):
        for action, pattern in PATTERNS.get(code, {}).items():
            m = re.fullmatch(pattern, k)
            if not m:
                continue
            if action != "open":
                return action, ""
            if (target := _openable(m["name"])):
                return target
    return None


# ---------- actions ----------
def _volume():
    """IAudioEndpointVolume of the default output."""
    import comtypes
    from comtypes import COMMETHOD, GUID, HRESULT, IUnknown
    f, dw, p = ctypes.c_float, wintypes.DWORD, ctypes.POINTER

    class Volume(IUnknown):
        _iid_ = GUID("{5CDF2C82-841E-4546-9722-0CF74078229A}")
        _methods_ = [COMMETHOD([], HRESULT, n) for n in ("Register", "Unregister", "GetChannelCount", "SetLevel")] + [
            COMMETHOD([], HRESULT, "SetScalar", (["in"], f), (["in"], ctypes.c_void_p)),
            COMMETHOD([], HRESULT, "GetLevel"),
            COMMETHOD([], HRESULT, "GetScalar", (["out"], p(f)))] + [
            COMMETHOD([], HRESULT, n) for n in ("SetChLevel", "SetChScalar", "GetChLevel", "GetChScalar")] + [
            COMMETHOD([], HRESULT, "SetMute", (["in"], wintypes.BOOL), (["in"], ctypes.c_void_p)),
            COMMETHOD([], HRESULT, "GetMute", (["out"], p(wintypes.BOOL)))]

    class Device(IUnknown):
        _iid_ = GUID("{D666063F-1587-4E43-81F1-B948E807363F}")
        _methods_ = [COMMETHOD([], HRESULT, "Activate", (["in"], p(GUID)), (["in"], dw), (["in"], ctypes.c_void_p),
                               (["out"], p(p(IUnknown))))]

    class Enumerator(IUnknown):
        _iid_ = GUID("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
        _methods_ = [COMMETHOD([], HRESULT, "EnumAudioEndpoints"),
                     COMMETHOD([], HRESULT, "GetDefaultAudioEndpoint", (["in"], dw), (["in"], dw),
                               (["out"], p(p(Device))))]

    e = comtypes.CoCreateInstance(GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}"), Enumerator, comtypes.CLSCTX_ALL)
    device = e.GetDefaultAudioEndpoint(0, 1)  # output, multimedia
    return device.Activate(ctypes.byref(Volume._iid_), comtypes.CLSCTX_ALL, None).QueryInterface(Volume)


def _target_window() -> int | None:
    """The user's window: the topmost normal window that is not DeepDive's own."""
    h = _u32.GetForegroundWindow() or _u32.GetTopWindow(None)
    while h:
        pid = wintypes.DWORD()
        _u32.GetWindowThreadProcessId(h, ctypes.byref(pid))
        name = ctypes.create_unicode_buffer(64)
        _u32.GetClassNameW(h, name, 64)
        cloaked = wintypes.DWORD()
        ctypes.windll.dwmapi.DwmGetWindowAttribute(h, 14, ctypes.byref(cloaked), 4)
        tool = _u32.GetWindowLongW(h, -20) & 0x80
        if (pid.value != os.getpid() and _u32.IsWindowVisible(h) and not _u32.IsIconic(h) and not cloaked.value
                and not tool and _u32.GetWindowTextLengthW(h)
                and name.value not in ("Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd")):
            return h
        h = _u32.GetWindow(h, 2)  # next one below
    return None


def run(action: str, arg: str = "") -> str | None:
    """Does it; returns a short description, or None if it did not work (the task then goes to Claude)."""
    import comtypes
    import keyboard
    comtypes.CoInitialize()
    try:
        if action == "app":
            r = uia.open_app(arg)
            return r if r.startswith("Opened") else None
        if action == "folder":
            old, _ = uia.foreground_window()
            os.startfile(arg)
            title = uia.wait_for_window(old)
            return f"Opened, foreground window: “{title}”" if title else None
        if action in ("volume_down", "volume_up", "mute"):
            v = _volume()
            if action == "mute":
                v.SetMute(True, None)
                return "Muted"
            level = min(1.0, max(0.0, v.GetScalar() + (0.1 if action == "volume_up" else -0.1)))
            v.SetScalar(level, None)
            if action == "volume_up":
                v.SetMute(False, None)
            return f"Volume {level:.0%}"
        if action in ("minimize", "maximize"):
            h = _target_window()
            if not h:
                return None
            _u32.ShowWindow(h, 6 if action == "minimize" else 3)
            return f"{action}: window {h}"
        if action == "desktop":
            from comtypes.client import CreateObject
            CreateObject("Shell.Application", dynamic=True).MinimizeAll()
            return "Desktop"
        keyboard.send({"start_menu": "windows", "page_down": "page down", "page_up": "page up",
                       "next_track": "next track", "previous_track": "previous track"}[action])
        return action
    finally:
        comtypes.CoUninitialize()
