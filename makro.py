"""Makro: başarıyla biten görevin koordinatsız adımlarını saklar; aynı komut tekrar gelince Claude beklenmeden yerelde oynatır.

Yalnız ekran düzeninden bağımsız adımlar kaydedilir (uygulama_ac, url_ac, ogeye_tikla, yaz, tus, bekle).
Piksel tıklaması, onay, soru, refleks içeren görev makro olmaz. Oynatırken bir öğe bulunamazsa makro silinir
ve görev Claude'a devredilir."""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Callable

import uia

KOK = Path(__file__).parent
DOSYA = KOK / "makrolar.json"
ACIK = os.environ.get("SKYDIVE_MAKRO", "1") != "0"
UYGUN = {"uygulama_ac", "url_ac", "ogeye_tikla", "yaz", "tus", "bekle"}
GORMEZ = {"ekran_goruntusu", "yakinlastir", "ogeleri_listele"}
_kilit = threading.Lock()


def _oku() -> dict:
    try:
        return json.loads(DOSYA.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _yaz(d: dict):
    DOSYA.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


def anahtar(gorev: str) -> str:
    return uia.katla(gorev.splitlines()[0] if gorev else "")


def kaydet(gorev: str, eylemler: list[tuple[str, dict]]) -> bool:
    if not ACIK or not gorev:
        return False
    adimlar = [[a, g] for a, g in eylemler if a not in GORMEZ]
    if not adimlar or any(a not in UYGUN for a, _ in adimlar):
        return False
    if any(a == "ogeye_tikla" and uia.riskli_mi(g.get("ad", "")) for a, g in adimlar):
        return False
    if all(a == "bekle" for a, _ in adimlar):
        return False
    with _kilit:
        d = _oku()
        d[anahtar(gorev)] = {"gorev": gorev, "adimlar": adimlar, "t": time.strftime("%Y-%m-%d %H:%M"), "kullanim": 0}
        _yaz(d)
    return True


def bul(gorev: str) -> list | None:
    if not ACIK:
        return None
    m = _oku().get(anahtar(gorev))
    return m["adimlar"] if m else None


def sil(gorev: str):
    with _kilit:
        d = _oku()
        if d.pop(anahtar(gorev), None) is not None:
            _yaz(d)


def oynat(gorev: str, adimlar: list, log: Callable[[str], None], dur: threading.Event,
          bildir: Callable[[dict], None] = lambda o: None) -> bool:
    """True = tamamlandı. False = bir adım tutmadı (makro silinir) ya da durduruldu."""
    from ajan import Ajan, Durdur, hizli_tik
    ajan = Ajan(log=lambda m: None, kuru=False, api=False)
    ajan.dur = dur
    enj = KOK / "enjekte.flag"
    for ad, g in adimlar:
        if dur.is_set():
            return False
        try:
            if ad == "uygulama_ac":
                bildir({"tip": "yapiyor", "metin": f"{g.get('ad')} açılıyor"})
                r = uia.uygulama_ac(g.get("ad", ""))
                if not r.startswith("Açıldı"):
                    raise RuntimeError(r)
            elif ad == "url_ac":
                bildir({"tip": "yapiyor", "metin": "Tarayıcı açılıyor"})
                r = uia.url_ac(g.get("adres", ""))
                if r.startswith("HATA"):
                    raise RuntimeError(r)
            elif ad == "ogeye_tikla":
                o = uia.oge_bul(g.get("ad", ""), g.get("tur", ""), max(1, int(g.get("sira", 1))), g.get("pencere", ""), bekle=4)
                if not o:
                    raise RuntimeError(f"“{g.get('ad')}” bulunamadı")
                bildir({"tip": "left_click", "x": o["x"], "y": o["y"], "fiziksel": True})
                enj.touch()
                try:
                    hizli_tik((o["x"], o["y"]), "left", 2 if g.get("cift") else 1)
                finally:
                    time.sleep(0.1)
                    enj.unlink(missing_ok=True)
            elif ad == "yaz":
                bildir({"tip": "type", "metin": g.get("metin", "")})
                ajan.uygula("type", {"text": g.get("metin", "")})
            elif ad == "tus":
                bildir({"tip": "key", "metin": g.get("tus", "")})
                ajan.uygula("key", {"text": g.get("tus", ""), "repeat": max(1, min(int(g.get("tekrar", 1)), 100))})
            elif ad == "bekle":
                ajan.uygula("wait", {"duration": min(float(g.get("saniye", 1)), 10)})
            log(f"⚡ {ad} {json.dumps(g, ensure_ascii=False)[:80]}")
        except Durdur:
            return False
        except Exception as e:
            log(f"⚠ Makro tutmadı ({e}); DeepDive'a devrediliyor")
            sil(gorev)
            return False
    with _kilit:
        d = _oku()
        if (m := d.get(anahtar(gorev))):
            m["kullanim"] = m.get("kullanim", 0) + 1
            _yaz(d)
    return True
