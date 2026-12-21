"""User settings: settings.json (this computer only, never committed).
The API key is encrypted with Windows DPAPI: another user or computer cannot decrypt it."""
from __future__ import annotations

import base64
import json
from pathlib import Path

ROOT = Path(__file__).parent
FILE = ROOT / "settings.json"

# files/folders from older (Turkish-named) versions -> new names
_LEGACY_PATHS = {"ayarlar.json": "settings.json", "modeller": "models", "kayitlar": "logs", "araclar": "tools-cache"}
_LEGACY_KEYS = {"baglanti": "connection", "api_anahtari": "api_key", "ses": "voice", "ses_taban": "noise_floor",
                "uyandirma_ekleri": "wake_extras", "kurulum_tamam": "setup_done"}
_LEGACY_VALUES = {"abonelik": "subscription"}


def migrate_legacy():
    """Renames data left by older versions so nothing has to be downloaded or set up again."""
    for old, new in _LEGACY_PATHS.items():
        o, n = ROOT / old, ROOT / new
        if o.exists() and n.is_dir() and not any(n.iterdir()):
            n.rmdir()  # an empty folder made before migration must not block it
        if o.exists() and not n.exists():
            try:
                o.rename(n)
            except OSError:
                pass
    d = read()
    if any(k in d for k in _LEGACY_KEYS):
        d = {_LEGACY_KEYS.get(k, k): _LEGACY_VALUES.get(v, v) if isinstance(v, str) else v for k, v in d.items()}
        d.setdefault("language", "tr")  # older versions were Turkish-only
        write(d)


def exists() -> bool:
    """True once setup has finished (settings.json may already hold just the chosen language)."""
    d = read()
    return bool(d.get("setup_done") or d.get("connection"))


def read() -> dict:
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def write(d: dict):
    FILE.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")


def update(**k):
    write({**read(), **k})


def encrypt(text: str) -> str:
    import win32crypt
    return base64.b64encode(win32crypt.CryptProtectData(text.encode("utf-8"), "DeepDive", None, None, None, 0)).decode()


def decrypt(data: str) -> str:
    import win32crypt
    return win32crypt.CryptUnprotectData(base64.b64decode(data), None, None, None, 0)[1].decode("utf-8")


def api_key() -> str | None:
    v = read().get("api_key")
    if not v:
        return None
    try:
        return decrypt(v)
    except Exception:
        return None
