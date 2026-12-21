# DeepDive (desktop agent)

DeepDive sees your screen and uses the mouse and keyboard for you. The brain is **Claude Code** on your computer (`claude -p`).
You choose the connection on first launch: your own **Anthropic API key** or your own **Claude Code login**.

> **Notice:** DeepDive is an independent, unofficial project. It is not affiliated with, endorsed or supported by
> Anthropic. “Claude” and “Claude Code” are trademarks of Anthropic PBC and are used here only to name the software
> DeepDive works with.
>
> DeepDive controls your computer on your behalf: it clicks, types and opens apps. AI can make mistakes. Be careful on a
> computer with important data and stay with it while it works. You are responsible for the results of using it; the
> software is provided “as is”, without any warranty (see [LICENSE](LICENSE)).
>
> When using Anthropic services you must follow [Anthropic's terms](https://www.anthropic.com/legal). Using a Claude
> subscription (Free/Pro/Max) with third-party tools may be limited by those terms; if unsure, use the API key option.

## Languages
DeepDive works in every language Whisper supports (~60). Pick one in the first-run setup or any time with the **🌐**
button in the command box. The choice sets:
- the **interface** text (`locales/<code>.json`; languages without a file show the English interface),
- **speech recognition** (Whisper language token and example prompt; Vosk live-transcript model, downloaded on demand),
- **DeepDive's replies** (the system prompt tells Claude which language to answer in),
- voice **vocabulary**: stop / exit / yes / no words, app name aliases, risky button names (`_words` in the locale file).

Bundled interface translations: English, Turkish and several machine-generated ones. Add or refresh a language with
Claude Code:
```powershell
.venv\Scripts\python.exe tools\make_locale.py fr es
```
`--all` generates every missing language; keys and `{placeholders}` are checked before a file is written.

## Installation
1. Windows 10/11, Python 3.12.
2. Claude Code, in PowerShell: `irm https://claude.ai/install.ps1 | iex`
3. In the project folder:
   ```powershell
   py -3.12 -m venv .venv
   .venv\Scripts\pip install -r requirements.txt
   ```
4. Start with `start.bat`. **A setup window appears on first launch:**
   - **Language** (defaults to your Windows language).
   - **Connection**: an Anthropic API key (console.anthropic.com → API Keys; stored only on this computer with Windows
     encryption, usage billed to your account) or your own Claude Code login.
   - **Voice commands**: listen to the microphone? Optionally **calibrate your voice**: you read 3 short sentences; your
     microphone level and how “DeepDive” sounds in your voice are saved so it understands you better. Recordings are not kept.
5. Settings live in `settings.json` (not in git). Reopen setup with `start.bat --setup` or delete `settings.json`.

Speech models (Whisper, Vosk) are downloaded to `models/` on first use (~1.6 GB).
Coming from an older Turkish version? `ayarlar.json`, `modeller/` and `kayitlar/` are renamed automatically on first start.

## Starting
- `start.bat` → the command box opens. Type a task, press Enter.
- `start-dry.bat` → DeepDive decides but the mouse/keyboard **do not move**; actions are only logged (for testing).
- Command line: `.venv\Scripts\python.exe claude_bridge.py --dry "Open Notepad"`

## Using it
- **Tasks**: “open Notepad and type hello” — it does it and reports in one sentence.
- **Questions**: “what does this error mean?” — it answers without touching anything; the answer appears as a card at
  the bottom of the screen.
- **Where to click**: “where do I change the language?” — it **marks** the spot on screen (“Click here”) without clicking.
  Esc removes the card and the marks.

## Voice
- **Say “DeepDive, …”**: the microphone listens all the time; a sentence starting with “DeepDive” becomes a task and is
  sent when you stop talking. Say “DeepDive, stop” while it works to stop it.
- **Ctrl+Shift+Space**: press once and speak; no need to say “DeepDive”, it goes when you stop.
- **🎙** (green = auto-listening on): click for voice mode, right-click to toggle auto-listening.
- **Live text while speaking**: what you say appears every ~0.25 s (Vosk). This is a draft; the final text comes from
  Whisper when you finish.
- **Final transcription on the GPU** (Whisper `large-v3-turbo`, ONNX + DirectML): one sentence ≈ 0.56 s. Transcription
  starts **early** after 0.3 s of silence and is dropped if you keep talking. The trick is a **short window**: Whisper
  normally processes a 30 s window each time (encoder 1.7 s); `short_encoder.py` builds a fixed 10 s copy of the encoder
  (`encoder_model_fp16_1000.onnx`, automatically on first start, 0.33 s). Speech longer than 9.5 s loads the full encoder.
  Old behaviour: `set SKYDIVE_SHORT_FRAMES=0`. Without a GPU model it falls back to the CPU (≈ 10–12 s).
  Force a backend: `set SKYDIVE_STT=cpu` / `dml`.
- **Listens while working too**: stop words (“stop”, “cancel”, “enough”, or your language's) are caught from the live
  text immediately (no need to say “DeepDive”).
- **Voice conversation**: after one “DeepDive, …” the conversation stays open; later commands need no “DeepDive”.
  Say “exit” (or “switch to typing”, “that's all”), click 🎙, or type and press Enter to go back to typed mode.
- **Asks when unsure**: if a command is ambiguous a question appears; answer by voice (without “DeepDive”) or type it.
- Silence that ends an utterance: 0.6 s (`set SKYDIVE_SILENCE=0.8` to lengthen).
- **Speculative sending (off by default)**: at the first short pause a draft + screenshot go to the model, and actions
  wait until `gate.flag` is deleted (the final text arrives). No gain was measured: the short-window Whisper already
  gives the final text in ~0.9 s. Try it with `set SKYDIVE_SPECULATIVE=1`.
- **Voice approval**: in a voice task a risky step needs an explicit “yes”, not a countdown (cancelled after 30 s).
- **Privacy**: speech is transcribed on this computer and never sent anywhere. Only the transcribed command and a
  screenshot go to the model.

## Look
- A small command box at the top center. Click 🎙 (or Ctrl+Shift+Space): the box hides and the DeepDive logo with the
  status appears. ≡ opens the log, 🌐 picks the language.
- The logo and icon are rendered in Blender (`blender_logo.py`, then `python logo.py --blender <folder>`).
- A pill at the top: thinking dots, or what it is doing.
- The **DeepDive cursor** on screen glides to where it will click, ripples on click, and shows typed text in a bubble.
- The real mouse jumps to the target only at the moment of the click and returns. The overlay and the box never appear
  in screenshots.

## Intervention = stop
While a task runs, **moving the mouse, clicking or pressing a key** stops DeepDive at once and gives you control.
Its own clicks/keys do not count (Windows marks them as injected). Keys and buttons it was holding (Ctrl, Shift, left
button…) are released so nothing stays stuck.

## Speed
- **Pixel-free tools**: `open_app` (by Start-menu name, in your language too), `open_url` (address or Google search),
  `list_elements` / `click_element` (Windows UI Automation: click buttons/menus/tabs by name). Opening Notepad takes
  2–3 turns instead of 7.
- **Context**: after a task the session stays open for 90 s; a command like “now save it” knows the previous one
  (`SKYDIVE_CONTEXT_S`). Two warm Claude Code processes wait in the background (`SKYDIVE_POOL`).
- **Macros**: a task finished only with coordinate-free steps (open_app, open_url, click_element, type_text, press_key)
  is saved to `macros.json`; the same command later replays locally in ~1–2 s without waiting for the AI. If an element
  is missing the macro is deleted and the model takes over. Turn off with `set SKYDIVE_MACRO=0`.
- The **current screenshot** goes with the task (grabbed as soon as speech ends, alongside transcription), so no turn is
  spent asking for it.
- **Reflex tool** (`click_on_change`): the model plans “click when something appears here”; a local loop watches the
  region every ~20 ms and clicks without waiting for the model.
- After each task the log shows `⏱ silence · STT · first response · first action · speech end→action`; all of it also
  goes to `logs/live-metrics.jsonl`.
- Benchmarks: `benchmark.py` (screen, reflex, model, screen_action, stt, endpoint, e2e, speculative). Accuracy with your
  own voice: `record_voice.py`, then `benchmark.py stt logs/test-audio dml cpu`.

## Shortcuts
| Key | Action |
|---|---|
| Ctrl+Space | Show/hide the box |
| Ctrl+Shift+Space | Speak a command |
| Esc Esc (quickly) | Stop the running task |
| Esc | Hide the answer card and marks |
| Move the mouse / click / press a key | Stop the running task (intervention) |
| Esc (during the countdown) | Cancel the risky step |
| Throw the mouse to the top-left corner | Emergency stop |

## Safety
- Before sending, deleting, paying, submitting a form or changing a setting a 5 s countdown appears; unless cancelled the
  step runs (a voice task needs an explicit “yes”).
- **Local guard**: even if the model forgets to ask, a click on an element named “Send / Delete / Pay / Buy / Publish…”
  (read via UI Automation, in English and every bundled language) is blocked unless approved in the last 30 s.
- Text is typed with Unicode key events, not the clipboard: nothing lands in the Win+V history.
- It does not type passwords/cards/IDs and does not trade or transfer money (system prompt).
- Every step is stored as `.jsonl` in `logs/` (screenshots are not saved).
- By default it sees the main screen (the monitor containing 0,0); `select_screen` switches monitors.
- Network: DeepDive accepts no outside connections; its parts talk only over `127.0.0.1`. The only outgoing traffic is
  Claude Code's requests to Anthropic (and one-time model downloads).
- Because of the global keyboard hook and always-on microphone some antivirus tools may warn.

## Files
- `app.py` – command box, Ctrl+Space, double Esc, language menu
- `setup_wizard.py` – first run: language, connection, voice calibration
- `settings.py` – `settings.json` read/write, API key encryption (Windows DPAPI), migration from older versions
- `i18n.py`, `locales/` – languages, interface text and voice vocabulary
- `claude_bridge.py` – runs tasks with `claude -p`, writes steps to the log
- `desktop_mcp.py` – MCP server giving the model screen/mouse/keyboard tools
- `countdown.py` – risky-step countdown
- `voice.py` – continuous listening, silence detection, live transcript (Vosk), Whisper (CPU)
- `whisper_onnx.py` – Whisper on the GPU (DirectML)
- `short_encoder.py` – builds the short-window copy of the Whisper encoder
- `intervention.py` – detects user intervention, releases stuck keys
- `reflex.py` – instant local click when the screen changes
- `uia.py` – opening apps/addresses, finding window elements by name, risky button check
- `macro.py` – saving successful tasks and replaying them without AI
- `overlay.py` – top pill, DeepDive cursor, marks and the answer card
- `agent.py` – screenshot + mouse/keyboard executor (also runs alone with the API)
- `icons.py`, `logo.py`, `blender_logo.py` – icons, logo and cursor
- `benchmark.py`, `record_voice.py` – latency and accuracy measurements
- `tools/make_locale.py` – generates interface translations

## License
[MIT](LICENSE). Dependencies and downloaded models come with their own licenses (Whisper: MIT, Vosk: Apache-2.0).
