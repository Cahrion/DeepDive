"""Interface language.

UI text lives in locales/<code>.json (English is the base: locales/en.json). A language without a locale file still
works: the interface falls back to English, while speech recognition and DeepDive's replies use that language.
New locale files can be generated with tools/make_locale.py.

Each locale may also carry "_words": language-specific vocabulary used by voice control and safety checks
(stop/exit/yes/no words, risky button names, app name aliases)."""
from __future__ import annotations

import json
import locale as _locale
from pathlib import Path

import settings

LOCALES = Path(__file__).parent / "locales"

# code -> (native name, English name). The codes are Whisper's language codes.
LANGUAGES: dict[str, tuple[str, str]] = {
    "en": ("English", "English"), "tr": ("Türkçe", "Turkish"), "de": ("Deutsch", "German"),
    "fr": ("Français", "French"), "es": ("Español", "Spanish"), "it": ("Italiano", "Italian"),
    "pt": ("Português", "Portuguese"), "nl": ("Nederlands", "Dutch"), "pl": ("Polski", "Polish"),
    "ru": ("Русский", "Russian"), "uk": ("Українська", "Ukrainian"), "ar": ("العربية", "Arabic"),
    "fa": ("فارسی", "Persian"), "he": ("עברית", "Hebrew"), "hi": ("हिन्दी", "Hindi"), "bn": ("বাংলা", "Bengali"),
    "ur": ("اردو", "Urdu"), "zh": ("中文", "Chinese"), "ja": ("日本語", "Japanese"), "ko": ("한국어", "Korean"),
    "id": ("Bahasa Indonesia", "Indonesian"), "ms": ("Bahasa Melayu", "Malay"), "vi": ("Tiếng Việt", "Vietnamese"),
    "th": ("ไทย", "Thai"), "sv": ("Svenska", "Swedish"), "no": ("Norsk", "Norwegian"), "da": ("Dansk", "Danish"),
    "fi": ("Suomi", "Finnish"), "el": ("Ελληνικά", "Greek"), "cs": ("Čeština", "Czech"), "sk": ("Slovenčina", "Slovak"),
    "ro": ("Română", "Romanian"), "hu": ("Magyar", "Hungarian"), "bg": ("Български", "Bulgarian"),
    "sr": ("Српски", "Serbian"), "hr": ("Hrvatski", "Croatian"), "sl": ("Slovenščina", "Slovenian"),
    "lt": ("Lietuvių", "Lithuanian"), "lv": ("Latviešu", "Latvian"), "et": ("Eesti", "Estonian"),
    "az": ("Azərbaycan", "Azerbaijani"), "kk": ("Қазақ", "Kazakh"), "uz": ("Oʻzbek", "Uzbek"),
    "ka": ("ქართული", "Georgian"), "hy": ("Հայերեն", "Armenian"), "sw": ("Kiswahili", "Swahili"),
    "af": ("Afrikaans", "Afrikaans"), "ca": ("Català", "Catalan"), "gl": ("Galego", "Galician"),
    "eu": ("Euskara", "Basque"), "cy": ("Cymraeg", "Welsh"), "ta": ("தமிழ்", "Tamil"), "te": ("తెలుగు", "Telugu"),
    "mr": ("मराठी", "Marathi"), "gu": ("ગુજરાતી", "Gujarati"), "kn": ("ಕನ್ನಡ", "Kannada"), "ml": ("മലയാളം", "Malayalam"),
    "pa": ("ਪੰਜਾਬੀ", "Punjabi"), "ne": ("नेपाली", "Nepali"), "si": ("සිංහල", "Sinhala"), "tl": ("Tagalog", "Tagalog"),
}

_cache: dict[str, dict] = {}
_current: str | None = None


def _load(code: str) -> dict:
    if code not in _cache:
        try:
            _cache[code] = json.loads((LOCALES / f"{code}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _cache[code] = {}
    return _cache[code]


def available_ui() -> list[str]:
    """Languages that have a locale file (full interface translation)."""
    return sorted(p.stem for p in LOCALES.glob("*.json"))


def has_ui(code: str) -> bool:
    return (LOCALES / f"{code}.json").exists()


def system_language() -> str:
    """Windows display language, if we support it; otherwise English."""
    try:
        import ctypes
        name = _locale.windows_locale.get(ctypes.windll.kernel32.GetUserDefaultUILanguage(), "")
    except Exception:
        name = _locale.getlocale()[0] or ""
    code = name.split("_")[0].lower()
    return code if code in LANGUAGES else "en"


def current() -> str:
    global _current
    if _current is None:
        code = settings.read().get("language")
        _current = code if code in LANGUAGES else system_language()
    return _current


def set_language(code: str):
    global _current
    if code not in LANGUAGES:
        raise ValueError(code)
    _current = code
    settings.update(language=code)


def native_name(code: str | None = None) -> str:
    return LANGUAGES.get(code or current(), ("English", "English"))[0]


def language_name_en(code: str | None = None) -> str:
    return LANGUAGES.get(code or current(), ("English", "English"))[1]


def t(key: str, **kw) -> str:
    """Translated UI text; falls back to English, then to the key itself."""
    s = _load(current()).get(key) or _load("en").get(key) or key
    if kw:
        try:
            return s.format(**kw)
        except (KeyError, IndexError, ValueError):
            return _load("en").get(key, key).format(**kw)
    return s


def local(key: str) -> str:
    """A value from the current language's own file only (no English fallback)."""
    return _load(current()).get(key, "")


def words(kind: str, with_english: bool = True):
    """Vocabulary of the current language plus English (lists are merged; for "apps" a dict).
    with_english=False: the current language only, English only if it has none (e.g. sentences to read aloud)."""
    cur = _load(current()).get("_words", {}).get(kind)
    en = _load("en").get("_words", {}).get(kind)
    if not with_english:
        return cur or en or ([] if kind != "apps" else {})
    if kind == "apps":
        return {**(en or {}), **(cur or {})}
    return list(dict.fromkeys((cur or []) + (en or [])))


def all_words(kind: str):
    """Vocabulary from every locale file (e.g. risky button names: the screen language may differ from the UI's)."""
    out: dict | list = {} if kind == "apps" else []
    for code in available_ui():
        v = _load(code).get("_words", {}).get(kind)
        if not v:
            continue
        if kind == "apps":
            out.update(v)
        else:
            out += [w for w in v if w not in out]
    return out
