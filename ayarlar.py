"""Kullanıcı ayarları: ayarlar.json (yalnız bu bilgisayarda, git'e girmez).
API anahtarı Windows DPAPI ile şifrelenir: başka kullanıcı/bilgisayar çözemez."""
from __future__ import annotations

import base64
import json
from pathlib import Path

DOSYA = Path(__file__).parent / "ayarlar.json"


def var() -> bool:
    return DOSYA.exists()


def oku() -> dict:
    try:
        return json.loads(DOSYA.read_text(encoding="utf-8"))
    except Exception:
        return {}


def yaz(d: dict):
    DOSYA.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")


def sifrele(metin: str) -> str:
    import win32crypt
    return base64.b64encode(win32crypt.CryptProtectData(metin.encode("utf-8"), "DeepDive", None, None, None, 0)).decode()


def coz(veri: str) -> str:
    import win32crypt
    return win32crypt.CryptUnprotectData(base64.b64decode(veri), None, None, None, 0)[1].decode("utf-8")


def api_anahtari() -> str | None:
    v = oku().get("api_anahtari")
    if not v:
        return None
    try:
        return coz(v)
    except Exception:
        return None
