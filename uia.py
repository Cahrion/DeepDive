"""Pikselsiz araçlar: uygulama/adres açma ve pencere öğelerini (Windows UI Automation) adıyla bulma.

Koordinat döndüren her şey fiziksel ekran pikselindedir; ekran görüntüsü uzayına çevirmek çağıranın işidir."""
from __future__ import annotations

import ctypes
import difflib
import json
import os
import re
import subprocess
import threading
import time
import urllib.parse

_u32 = ctypes.windll.user32

# ---------- Türkçe metin karşılaştırma ----------
_KATLA = str.maketrans("çğıöşüâîûİI", "cgiosuaiuii")


def katla(s: str) -> str:
    """Büyük/küçük harf, Türkçe karakter ve noktalama farkını yok sayar."""
    s = s.replace("İ", "i").replace("I", "ı").lower().translate(_KATLA)
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", s)).strip()


def benzerlik(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, katla(a), katla(b)).ratio()


# ---------- pencere ----------
def on_pencere() -> tuple[int, str]:
    h = _u32.GetForegroundWindow()
    n = _u32.GetWindowTextLengthW(h)
    b = ctypes.create_unicode_buffer(n + 1)
    _u32.GetWindowTextW(h, b, n + 1)
    return h, b.value


def pencere_bekle(eski: int, sure: float = 6.0) -> str | None:
    """Ön plandaki pencere değişene (yeni uygulama açılana) kadar bekler; başlığını döndürür."""
    son = time.time() + sure
    while time.time() < son:
        h, baslik = on_pencere()
        if h and h != eski and baslik:
            return baslik
        time.sleep(0.05)
    return None


# ---------- uygulama açma ----------
TAKMA = {  # sık söylenen ad -> çalıştırılacak şey
    "not defteri": "notepad", "notepad": "notepad", "hesap makinesi": "calc", "calculator": "calc",
    "paint": "mspaint", "boya": "mspaint", "komut istemi": "cmd", "cmd": "cmd", "terminal": "wt",
    "powershell": "powershell", "dosya gezgini": "explorer", "gezgin": "explorer", "explorer": "explorer",
    "ayarlar": "ms-settings:", "denetim masasi": "control", "gorev yoneticisi": "taskmgr",
    "chrome": "chrome", "google chrome": "chrome", "edge": "msedge", "word": "winword", "excel": "excel",
    "powerpoint": "powerpnt", "ekran alintisi": "ms-screenclip:", "takvim": "outlookcal:",
}
_baslat_uyg: list[tuple[str, str]] | None = None
_baslat_kilit = threading.Lock()


def baslat_uygulamalari() -> list[tuple[str, str]]:
    """Başlat menüsündeki uygulamalar (yerel adlarıyla) ve AppID'leri; ilk çağrıda ~1 sn, sonra önbellekten."""
    global _baslat_uyg
    with _baslat_kilit:
        if _baslat_uyg is None:
            try:
                r = subprocess.run(
                    ["powershell", "-NoProfile", "-Command",
                     "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | ConvertTo-Json -Compress"],
                    capture_output=True, text=True, encoding="utf-8", timeout=15,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                veri = json.loads(r.stdout or "[]")
                veri = [veri] if isinstance(veri, dict) else veri
                _baslat_uyg = [(v["Name"], v["AppID"]) for v in veri if v.get("Name") and v.get("AppID")]
            except Exception:
                _baslat_uyg = []
        return _baslat_uyg


def onden_yukle():
    threading.Thread(target=baslat_uygulamalari, daemon=True).start()


def uygulama_bul(ad: str) -> tuple[str, str] | None:
    """('appid'|'komut', değer)."""
    k = katla(ad)
    if k in TAKMA:
        return ("komut", TAKMA[k])
    uyg = baslat_uygulamalari()
    for ad_, aid in uyg:  # tam eşleşme
        if katla(ad_) == k:
            return ("appid", aid)
    adaylar = [(benzerlik(ad, ad_) + (0.3 if k in katla(ad_) else 0), aid) for ad_, aid in uyg]
    if adaylar:
        puan, aid = max(adaylar)
        if puan >= 0.75:
            return ("appid", aid)
    return None


def uygulama_ac(ad: str) -> str:
    eski, _ = on_pencere()
    hedef = uygulama_bul(ad)
    try:
        if hedef and hedef[0] == "appid":
            subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{hedef[1]}"])
        else:
            os.startfile(hedef[1] if hedef else ad)
    except OSError as e:
        return f"HATA: '{ad}' açılamadı ({e}). Başlat menüsünden aramayı dene."
    baslik = pencere_bekle(eski)
    if baslik:
        time.sleep(0.3)  # pencere çizilsin
        return f"Açıldı, ön plandaki pencere: “{baslik}”"
    return f"'{ad}' başlatıldı ama 6 sn içinde yeni pencere öne gelmedi; ekrana bak."


def url_ac(adres: str) -> str:
    a = adres.strip()
    if not re.match(r"^[a-z][a-z0-9+.-]*:", a, re.I):
        a = ("https://" + a) if re.match(r"^[\w-]+(\.[\w-]+)+(/\S*)?$", a) else \
            "https://www.google.com/search?q=" + urllib.parse.quote_plus(a)
    eski, _ = on_pencere()
    try:
        os.startfile(a)
    except OSError as e:
        return f"HATA: {a} açılamadı ({e})"
    baslik = pencere_bekle(eski, 4.0)
    time.sleep(0.8)  # sayfa yüklensin
    return f"Açıldı: {a}" + (f" · pencere: “{baslik}”" if baslik else "")


# ---------- UI Automation ----------
TIKLANIR = {"ButtonControl", "EditControl", "MenuItemControl", "ListItemControl", "TabItemControl",
            "HyperlinkControl", "CheckBoxControl", "RadioButtonControl", "ComboBoxControl", "TreeItemControl",
            "SplitButtonControl", "DataItemControl", "DocumentControl", "MenuBarControl"}
TUR_AD = {"ButtonControl": "düğme", "EditControl": "metin kutusu", "MenuItemControl": "menü", "ListItemControl": "liste öğesi",
          "TabItemControl": "sekme", "HyperlinkControl": "bağlantı", "CheckBoxControl": "onay kutusu",
          "RadioButtonControl": "seçenek", "ComboBoxControl": "açılır liste", "TreeItemControl": "ağaç öğesi",
          "SplitButtonControl": "düğme", "DataItemControl": "satır", "DocumentControl": "belge", "MenuBarControl": "menü çubuğu"}


def _auto():
    import contextlib
    import sys
    with contextlib.redirect_stdout(sys.stderr):  # MCP stdio: stdout'a tek satır bile yazılmamalı
        import uiautomation as auto
    auto.SetGlobalSearchTimeout(1.0)
    return auto


def _kok(pencere: str = ""):
    auto = _auto()
    if pencere:
        k = katla(pencere)
        for c in auto.GetRootControl().GetChildren():
            if k in katla(c.Name or ""):
                return c
    return auto.ControlFromHandle(_u32.GetForegroundWindow())


def ogeler(pencere: str = "", en_cok: int = 150, sure: float = 2.0) -> tuple[str, list[dict]]:
    """Penceredeki görünür, adı olan etkileşimli öğeler (genişlik öncelikli, süre sınırlı)."""
    auto = _auto()
    sonuc: list[dict] = []
    with auto.UIAutomationInitializerInThread():
        kok = _kok(pencere)
        if not kok:
            return "", []
        baslik = kok.Name or ""
        son = time.time() + sure
        kuyruk = [(kok, 0)]
        while kuyruk and len(sonuc) < en_cok and time.time() < son:
            c, d = kuyruk.pop(0)
            try:
                cocuk = c.GetFirstChildControl()
                while cocuk:
                    kuyruk.append((cocuk, d + 1))
                    cocuk = cocuk.GetNextSiblingControl()
            except Exception:
                pass
            if c is kok:
                continue
            try:
                tur, ad = c.ControlTypeName, (c.Name or "").strip()
                if tur not in TIKLANIR or not ad or c.IsOffscreen:
                    continue
                r = c.BoundingRectangle
                if r.width() <= 0 or r.height() <= 0:
                    continue
                sonuc.append({"ad": ad[:60], "tur": TUR_AD.get(tur, tur), "x": (r.left + r.right) // 2,
                              "y": (r.top + r.bottom) // 2, "etkin": bool(c.IsEnabled)})
            except Exception:
                continue
    return baslik, sonuc


def oge_bul(ad: str, tur: str = "", sira: int = 1, pencere: str = "", bekle: float = 3.0) -> dict | None:
    """Ada göre öğe: önce tam eşleşme, sonra içeren, sonra benzer. Bulana kadar `bekle` sn yoklar."""
    k, kt = katla(ad), katla(tur)
    son = time.time() + bekle
    while True:
        _, liste = ogeler(pencere, en_cok=400, sure=1.5)
        if kt:
            liste = [o for o in liste if kt in katla(o["tur"])]
        for kosul in (lambda o: katla(o["ad"]) == k, lambda o: k and k in katla(o["ad"]),
                      lambda o: benzerlik(o["ad"], ad) >= 0.8):
            esler = [o for o in liste if kosul(o)]
            if len(esler) >= sira:
                return esler[sira - 1]
        if time.time() >= son:
            return None
        time.sleep(0.2)


def noktadaki_ad(x: int, y: int) -> str:
    """Fiziksel (x,y) noktasındaki öğenin ve üst öğesinin adı (riskli düğme denetimi için)."""
    try:
        auto = _auto()
        with auto.UIAutomationInitializerInThread():
            c = auto.ControlFromPoint(x, y)
            if not c:
                return ""
            adlar = [c.Name or ""]
            if c.ControlTypeName not in ("ButtonControl", "HyperlinkControl", "MenuItemControl"):
                p = c.GetParentControl()
                if p and p.ControlTypeName in ("ButtonControl", "HyperlinkControl", "MenuItemControl"):
                    adlar.append(p.Name or "")
            return " / ".join(a for a in adlar if a)[:120]
    except Exception:
        return ""


RISKLI = re.compile(
    r"\b(g[oö]nder|sil|kald[ıi]r|sat[ıi]n al|[oö]de|[oö]deme|sipari[sş]i? (ver|tamamla)|yay[ıi]nla|payla[sş]|"
    r"onayla ve|kal[ıi]c[ıi] olarak|hesab[ıi] kapat|send|delete|remove|buy|purchase|pay|checkout|place order|publish|"
    r"post|submit|transfer|uninstall|kald[ıi]r)\b", re.I)


def riskli_mi(ad: str) -> bool:
    return bool(ad and RISKLI.search(ad))
