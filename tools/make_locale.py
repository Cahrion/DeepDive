"""Generates locales/<code>.json from locales/en.json with Claude Code (the same login DeepDive uses).

    python tools/make_locale.py de fr es          # specific languages
    python tools/make_locale.py --all             # every language in i18n.LANGUAGES that has no file yet
    python tools/make_locale.py de --force        # overwrite an existing file

Placeholders ({name}, {n}, …) and keys are checked; a file that fails the check is not written."""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import claude_bridge as bridge  # noqa: E402
import i18n  # noqa: E402

PROMPT = """Translate this JSON locale file of a Windows desktop assistant called DeepDive from English to {lang} ({code}).
Rules:
- Return ONLY the JSON object, no markdown fence, no comments.
- Keep every key exactly as is. Translate the values. Keep placeholders like {{name}} or {{n}} unchanged.
- Keep the product names DeepDive, Claude, Claude Code, Anthropic, Windows, PowerShell, Esc and Enter untranslated.
- Short, natural UI wording; use the informal "you" form where the language distinguishes it.
- "_words" is vocabulary for voice control, not a translation of English words one by one:
  stop: words a speaker says to stop the agent; exit: phrases to leave voice conversation; yes / no: ways to answer
  an approval question; risky: button labels for irreversible actions (send, delete, buy, pay, publish…) as they
  appear on screen in {lang}; send: labels of send/post/reply buttons; compose: words in the hint of message and
  comment boxes; search: words in the hint of search and address boxes; mail_body: name of the body field of an e-mail;
  watch: phrases that ask the agent to watch and learn a task; watch_done: ways to say the demonstration is finished;
  apps: common {lang} names of Windows apps mapped to the same commands as in English
  examples (notepad, calc, mspaint, cmd, explorer, ms-settings:, control, taskmgr, ms-screenclip:, outlookcal:);
  hotwords: frequent {lang} words for desktop commands; hallucinations: stock phrases Whisper invents on silence in
  {lang} (lowercase, with final punctuation); test_sentences: 12 natural spoken commands that start with "DeepDive,".
- "_stt_prompt": two or three natural {lang} example commands starting with "DeepDive,".

{data}"""


def placeholders(s: str) -> set[str]:
    return set(re.findall(r"\{(\w+)\}", s))


def check(en: dict, out: dict) -> list[str]:
    errors = [f"missing key {k}" for k in en if k not in out]
    for k, v in en.items():
        if isinstance(v, str) and isinstance(out.get(k), str) and placeholders(v) != placeholders(out[k]):
            errors.append(f"placeholders differ in {k}")
    words = out.get("_words", {})
    for k in ("stop", "exit", "yes", "no", "risky", "send", "compose", "search", "watch", "watch_done", "hotwords", "test_sentences"):
        if not isinstance(words.get(k), list) or not words[k]:
            errors.append(f"_words.{k} empty")
    if not isinstance(words.get("apps"), dict):
        errors.append("_words.apps is not an object")
    return errors


def make(code: str, force: bool = False) -> bool:
    target = i18n.LOCALES / f"{code}.json"
    if target.exists() and not force:
        print(f"{code}: exists (use --force)")
        return True
    en = json.loads((i18n.LOCALES / "en.json").read_text(encoding="utf-8"))
    lang = i18n.LANGUAGES[code][1]
    prompt = PROMPT.format(lang=lang, code=code, data=json.dumps(en, ensure_ascii=False, indent=1))
    r = subprocess.run([bridge.claude_path(), "-p", "--tools", "", "--no-session-persistence", "--output-format", "text"],
                       input=prompt, capture_output=True, text=True, encoding="utf-8", timeout=600)
    text = r.stdout.strip()
    text = text[text.find("{"): text.rfind("}") + 1]
    try:
        out = json.loads(text)
    except ValueError:
        print(f"{code}: not JSON — {r.stderr.strip()[:200] or text[:200]}")
        return False
    out = {k: out[k] for k in en if k in out}  # same key order as English, nothing extra
    errors = check(en, out)
    if errors:
        print(f"{code}: rejected — " + "; ".join(errors[:6]))
        return False
    target.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{code}: wrote {target.name}")
    return True


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    force = "--force" in sys.argv
    if "--all" in sys.argv:
        args = [c for c in i18n.LANGUAGES if not i18n.has_ui(c)]
    bad = [c for c in args if c not in i18n.LANGUAGES]
    if bad or not args:
        sys.exit(__doc__ if not args else f"unknown language codes: {', '.join(bad)}")
    ok = [make(c, force) for c in args]
    sys.exit(0 if all(ok) else 1)
