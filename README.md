<p align="center">
  <img src="deepdive-logo.png" alt="DeepDive logo" width="140">
</p>

<h1 align="center">DeepDive</h1>

<p align="center">
  <b>A voice-first desktop agent for Windows that sees your screen and uses the mouse and keyboard for you.</b><br>
  Powered by <a href="https://docs.claude.com/en/docs/claude-code/overview">Claude Code</a> · local speech recognition · ~60 languages
</p>

<p align="center">
  <img alt="Platform" src="https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-0078D4">
  <img alt="Python" src="https://img.shields.io/badge/python-3.12-3776AB">
  <img alt="License" src="https://img.shields.io/badge/license-MIT-green">
</p>

---

Say *“DeepDive, open Notepad and type hello”* or type it into the small box at the top of the screen. DeepDive takes a
screenshot, asks Claude what to do, and carries it out with real clicks and keystrokes while you watch its own cursor
move across the screen. Ask a question instead (*“what does this error mean?”*) and it answers on screen without
touching anything. Ask *“where do I click to change the language?”* and it **marks the spot** for you.

> [!IMPORTANT]
> DeepDive is an independent, unofficial project. It is not affiliated with, endorsed or supported by Anthropic.
> “Claude” and “Claude Code” are trademarks of Anthropic PBC and are used here only to name the software DeepDive
> works with. DeepDive controls your computer on your behalf and AI can make mistakes: stay with it while it works.
> The software is provided “as is”, without warranty (see [LICENSE](LICENSE)). When using Anthropic services you must
> follow [Anthropic's terms](https://www.anthropic.com/legal); using a Claude subscription with third-party tools may be
> limited by them. If unsure, use the API key option.

## Contents
- [Features](#features)
- [Quick start](#quick-start)
- [Using DeepDive](#using-deepdive)
- [How it works](#how-it-works)
- [Project structure](#project-structure)
- [Desktop tools (MCP)](#desktop-tools-mcp)
- [Speech pipeline](#speech-pipeline)
- [Languages](#languages)
- [Safety model](#safety-model)
- [Performance](#performance)
- [Configuration](#configuration)
- [Development](#development)
- [License](#license)

## Features

| | |
|---|---|
| 🎙 **Voice or text** | Say “DeepDive, …” any time, press Ctrl+Shift+Space, or type in the command box. |
| 🧠 **Understands intent** | Tasks are done, questions are answered on screen, “where do I click?” gets an on-screen mark. |
| 🖱 **Visible actions** | Its own cursor glides to targets, ripples on clicks and shows typed text in a bubble. |
| ✋ **You stay in control** | Touch the mouse or keyboard and it stops instantly; Esc Esc stops it too. |
| 🛡 **Guarded by default** | Irreversible steps need approval; a local check blocks “Send / Delete / Pay” clicks even if the model forgets. |
| 🔒 **Private speech** | Speech is transcribed on your computer (Whisper + Vosk); only text and a screenshot go to the model. |
| ⚡ **Fast** | Warm Claude sessions, GPU Whisper with a short window, name-based UI Automation clicks, replayable macros. |
| 📝 **Works on your selection** | Select text anywhere and say “summarize this”, “translate it” or “make it more polite”. |
| 👀 **Learns by watching** | Say “watch me”, do a job once, name it. From then on one sentence repeats it. |
| 🌐 **~60 languages** | Interface, recognition, replies and voice vocabulary follow the chosen language. |

## Quick start

**Requirements:** Windows 10/11, Python 3.12, a microphone (optional), and either an Anthropic API key or a Claude
subscription signed in to Claude Code.

```powershell
# 1. Claude Code
irm https://claude.ai/install.ps1 | iex

# 2. DeepDive
git clone https://github.com/Cahrion/DeepDive.git
cd DeepDive
py -3.12 -m venv .venv
.venv\Scripts\pip install -r requirements.txt

# 3. Run
.\start.bat
```

A setup window opens on first launch:

1. **Language** – defaults to your Windows language.
2. **Connection** – an Anthropic API key (stored only on this computer, encrypted with Windows DPAPI; usage is billed
   to your account) or your own Claude Code login (`claude auth login`, started from the window).
3. **Voice** – turn the microphone on or off and optionally **calibrate**: read three short sentences so DeepDive learns
   your microphone level and how “DeepDive” sounds in your voice. Recordings are not kept.
4. **Ready** – the basics on one page, and a switch for a **desktop shortcut** (`python shortcut.py` creates it later).

Speech models are downloaded to `models/` on first use (~1.6 GB). Run `start.bat --setup` to open setup again.

> [!TIP]
> `start-dry.bat` starts a **dry run**: DeepDive plans and logs every step but the mouse and keyboard never move.
> Good for trying it out.

## Using DeepDive

### What you can ask

| You say / type | DeepDive |
|---|---|
| “Open Notepad and type hello” | Does it, then reports in one short sentence. |
| “What does this error mean?” | Looks at the screen and answers in a card at the bottom of the screen. No actions. |
| “Where do I change the language?” | Marks the spot with a pulsing ring and a “Click here” label. Does not click. |
| “Translate this” / “Make it more polite” (with text selected) | Answers in the card, or replaces the text in place where it can be edited. |
| “Watch me” | Watches you do a task and learns it (see below). |
| “Close it” (after a task) | Knows what “it” is: the conversation stays open for 90 s, or as long as the voice conversation does (30 min idle at most). |
| “It is written GitHub” / “Remember that …” / “Forget …” | Learns the name for speech recognition, keeps the fact, or drops it. |
| Something ambiguous | Asks a short question; answer by voice or by typing. |

### Voice

- **“DeepDive, …”** – the microphone listens all the time; a sentence that starts with the wake word becomes a task and
  is sent when you stop talking (0.75 s of silence).
- **Voice conversation** – after one “DeepDive, …” the conversation stays open and later commands need no wake word.
  Say “exit” (or “that's all”, “switch to typing”), click 🎙, or type and press Enter to leave it.
- **Ctrl+Shift+Space** – speak one command without the wake word.
- **While it works** it keeps listening: stop words such as “stop” or “cancel” (in your language) halt it immediately.
- Risky steps in a voice task need an explicit spoken “yes”.

### Teaching a task

1. Say or type **“Watch me”**. A small bar shows that DeepDive is watching and counts the steps.
2. Do the job once as usual, then click **Finish**, press Ctrl+Space or say “done”.
3. Check the recorded steps, type a name (“Download the weekly report”) and press Enter.

Saying that name repeats the job. Clicks are stored by the name of the button, not by position. DeepDive repeats the steps
itself as long as each target is there and harmless; if something is missing, has no name, or would send or delete, Claude
takes over with the recorded steps and asks for approval as usual. “Forget …” with the name removes it.

Passwords are never recorded: typed text is kept only from ordinary, readable text fields; anything uncertain, and
numbers that look like cards or IDs, is stored as “(not recorded)”.

### Keyboard and mouse

| Key | Action |
|---|---|
| Ctrl+Space | Show / hide the command box |
| Ctrl+Shift+Space | Speak a command |
| Esc | Hide the box, or clear the answer card and marks |
| Esc Esc (quickly) | Stop the running task |
| Moving the mouse, clicking or pressing a key | Stop the running task (intervention) |
| Esc during an approval card | Cancel the risky step (or click Cancel; Approve skips the wait) |
| Mouse thrown into the top-left corner | Emergency stop |

The command box: **🌐** language · **🎙** voice mode (right-click toggles always-on listening; green = on) · **≡** log ·
**⚙** settings (tokens and cost per period, system check) · **✕** quit. Drag the logo to move the box.

- Click the empty box (or press ↓) for your last commands and examples; choosing one fills the box, Enter runs it.
- The box is one shape that changes with what is going on: it becomes the voice wave while you speak and the list of
  steps (✓ done, ✗ did not work) while DeepDive works, then turns back into the box.
- The answer card stays while the pointer is on it; copy the whole answer or just the command in it.
- A small breathing parachute in the bottom right corner means a voice conversation is open. Click it to leave.
- Light or dark follows the Windows app theme (read when DeepDive starts).

## How it works

```mermaid
flowchart LR
    subgraph Input
        MIC[Microphone] --> VOICE[voice.py<br/>Listener · Vosk · Whisper]
        BOX[Command box<br/>app.py]
    end
    VOICE -->|final text| APP[app.py<br/>orchestration]
    BOX --> APP
    APP -->|macro hit| MACRO[macro.py<br/>local replay]
    APP -->|task + screenshot| BRIDGE[claude_bridge.py<br/>warm claude -p sessions]
    BRIDGE <-->|stream-json| CC[Claude Code CLI]
    CC <-->|MCP over stdio| MCP[desktop_mcp.py<br/>desktop tools]
    MCP --> AGENT[agent.py<br/>screenshots · input]
    MCP --> UIA[uia.py<br/>UI Automation]
    MCP --> REFLEX[reflex.py]
    MCP -. UDP events .-> OVERLAY[overlay.py<br/>cursor · marks · answer card]
    BRIDGE -->|final reply| OVERLAY
    WATCH[input_hooks.py<br/>own process] -->|user touched input| APP
```

1. **Input.** `voice.py` listens continuously. A Vosk model writes the live transcript and catches stop words;
   when you stop talking, Whisper produces the final text. Typed tasks come straight from the command box.
2. **Shortcut.** If the same command was done before using only coordinate-free steps, `macro.py` replays it locally
   in about a second, with no AI call.
3. **Planning.** `claude_bridge.py` keeps two `claude -p` processes warm (stream-json in/out). The task is sent with a
   screenshot that was captured while speech was still being transcribed, so the model can act on its first turn.
   The system prompt sets the reply language and the rules (do / answer / mark, ask when unsure, approve risky steps).
4. **Acting.** Claude Code calls the tools of `desktop_mcp.py`, an MCP server started by Claude Code itself. Tools map
   screenshot coordinates to real pixels (`agent.py`), click elements by name (`uia.py`) and stream every action to the
   overlay over UDP on `127.0.0.1:47711`.
5. **Feedback.** `overlay.py` draws DeepDive's cursor, click ripples, the typing bubble, marks and the final answer
   card. The overlay and the command box are excluded from screenshots, so the model never sees them.
6. **Control.** `intervention.py` watches for real (non-injected) input and stops the task the moment you take over,
   releasing any keys the agent was holding.

### Life of a voice command

```mermaid
sequenceDiagram
    actor U as You
    participant V as voice.py
    participant A as app.py
    participant B as claude_bridge.py
    participant C as Claude Code
    participant M as desktop_mcp.py
    participant O as overlay.py
    U->>V: "DeepDive, open Notepad"
    V-->>O: live transcript (Vosk)
    V->>A: speech ended (0.75 s silence)
    par
        A->>A: capture screenshot
    and
        V->>A: final text (Whisper)
    end
    A->>B: task + screenshot
    B->>C: stream-json message
    C->>M: open_app("Notepad")
    M-->>O: "Opening Notepad"
    M->>C: Opened
    C->>B: result: "Notepad is open."
    B->>O: answer card
```

## Project structure

```
DeepDive/
├── app.py               Command box, hotkeys, voice/typed modes, language menu, task orchestration
├── setup_wizard.py      First-run window: language, connection, voice calibration, desktop shortcut
├── claude_bridge.py     Warm Claude Code sessions, system prompt, stream parsing, login helpers
├── desktop_mcp.py       MCP server: the desktop tools Claude calls
├── agent.py             Screenshots, coordinate mapping, fast SendInput clicks/typing; standalone API agent
├── uia.py               Windows UI Automation: open apps/URLs, find elements by name, risky-button check
├── reflex.py            Watches a screen region and clicks the moment it changes
├── quick.py             Everyday commands done locally without AI (volume, windows, scrolling, opening apps)
├── macro.py             Records coordinate-free successful tasks and replays them without AI
├── teach.py             Learns a task by watching the user, repeats it
├── intervention.py      Detects user input during a task, releases held keys
├── input_hooks.py       Runs intervention.py and the hotkeys in their own process, so loading models never blocks input
├── countdown.py         Approval card before risky steps: 5 s countdown, Cancel / Approve
├── overlay.py           Click-through overlay: island at the top (voice wave, status, steps), cursor, marks
├── cards.py             Clickable windows: answer card with copy buttons, voice conversation badge
├── logs.py              Task logs: hides texts, deletes old files
├── memory.py            Learned names, lasting facts and recent tasks
├── theme.py             Light/dark palette and smooth shapes, buttons, voice wave
├── shortcut.py          Desktop shortcut
├── voice.py             Microphone listener, endpointing, Vosk live text, Whisper (CPU)
├── whisper_onnx.py      Whisper on the GPU (ONNX Runtime + DirectML)
├── short_encoder.py     Builds a 10-second-window copy of the Whisper encoder
├── settings.py          settings.json, DPAPI encryption, migration from older versions
├── settings_window.py   Settings window: tokens and cost, system check
├── usage.py             Tokens and cost of every task (usage.jsonl, no task text)
├── i18n.py              Language list, UI strings, voice vocabulary
├── locales/             <code>.json: UI text + "_words" vocabulary + Whisper prompt
├── icons.py             Line icons drawn with PIL (mic, globe, list, …)
├── logo.py              Logo image helpers and the V-shaped on-screen cursor
├── blender_logo.py      Renders the 3D logo and app icon in Blender
├── benchmark.py         Latency and accuracy benchmarks
├── record_voice.py      Records your own test sentences for STT accuracy checks
├── tools/
│   └── make_locale.py   Generates interface translations with Claude Code
├── benchmarks/          Saved benchmark results (JSON)
├── start.bat            Start DeepDive
└── start-dry.bat        Start in dry-run mode
```

Created at runtime and ignored by git: `settings.json`, `models/`, `logs/`, `macros.json`, `memory.json`, `skills.json`, `usage.jsonl`, `.mcp-desktop.json`,
`*.flag`, `final-text.txt`.

### Key modules in more detail

<details>
<summary><b>claude_bridge.py</b> – sessions and the system prompt</summary>

- `command(dry)` builds the `claude -p` command line: stream-json input/output with partial messages, a strict MCP
  config pointing at `desktop_mcp.py`, all built-in Claude Code tools disabled (`--tools ""`) and only
  `mcp__desktop__*` allowed, `--effort low`, no session persistence.
- `Session` wraps one process. It is started in the background (`warm`), so a task never waits for Claude Code to boot.
  After a task it stays alive for `SKYDIVE_CONTEXT_S` seconds (default 90) so follow-ups share context, then it is
  replaced by a clean one.
- `pick(dry)` prefers a session with live context, then a warm clean one. `restart_all()` refreshes idle sessions
  after a language change so the new prompt applies.
- `run(...)` parses the stream: first text, first tool call, token usage per call, tool results, the final reply
  (`on_answer` → answer card), and saves eligible tasks as macros.
- `login_status()` / `start_login()` wrap `claude auth status --json` and `claude auth login --claudeai`.
</details>

<details>
<summary><b>agent.py</b> – eyes and hands</summary>

- Captures the monitor with `mss`, scales it so the long edge is at most 1568 px (and under the image-token budget),
  and encodes JPEG. `to_real` / `to_image` convert between screenshot and physical screen coordinates (the process is
  DPI-aware), including the offset of the selected monitor.
- Clicks, scrolls and keystrokes go through `SendInput`; text is typed as Unicode key events, so nothing touches the
  clipboard. The real cursor jumps to the target only for the click and returns.
- Also runs on its own with the Anthropic API (`python agent.py "task"`), without Claude Code.
</details>

<details>
<summary><b>overlay.py</b> – what you see</summary>

- A full-screen, transparent, click-through Tk window (`WS_EX_TRANSPARENT`) excluded from capture
  (`WDA_EXCLUDEFROMCAPTURE`). It redraws at ~30 fps only while something is visible.
- **Island** at the top: one rounded shape that grows out of the command box and back into it. While you speak it shows
  your voice as a wave around the logo; while DeepDive works, the status and the last steps; otherwise short messages.
- **Cursor**: DeepDive's V-shaped cursor follows actions smoothly; clicks ripple; typed text appears in a bubble.
- **Marks** (`highlight`): pulsing ring or box with a numbered label pill, kept on screen for 25 s.
- **Answer card** (`cards.py`): the model's final message, bottom center, with a time bar (7–45 s depending on length)
  and copy buttons. A separate window, because the overlay itself lets clicks through.
</details>

<details>
<summary><b>uia.py</b> – working by name instead of pixels</summary>

- `open_app` matches the spoken name against Start-menu shortcuts and aliases (English plus every locale's `apps`),
  using accent-insensitive fuzzy matching.
- `elements` / `find_element` list and find buttons, menu items, tabs and fields of the foreground window by name and
  role.
- `is_risky` checks an element name against risky words in English and every bundled language.
</details>

## Desktop tools (MCP)

These are the only tools the model can use (`mcp__desktop__<name>`). Coordinates are in screenshot pixels.

| Tool | Purpose |
|---|---|
| `screenshot` | Current screen (usually unnecessary: one is attached to the task) |
| `zoom(x0, y0, x1, y1)` | Enlarged view of a region for small text |
| `select_screen(index)` | Switch to another monitor |
| `click(x, y, button, count, modifier)` | Left/right/middle, single/double/triple, with Ctrl/Shift/Alt |
| `drag(x1, y1, x2, y2)` · `move_mouse(x, y)` · `scroll(x, y, direction, amount)` | Pointer actions |
| `type_text(text)` · `press_key(key, repeat)` | Keyboard (`ctrl+s`, `alt+Tab`, …) |
| `wait(seconds)` | Pause |
| `open_app(name)` · `open_url(url)` | Open an app by name, a URL or a web search |
| `list_elements(window)` · `click_element(name, role, index, double, window)` | UI Automation, no pixels needed |
| `click_on_change(x0, y0, x1, y1, timeout, click)` | Reflex: click (or continue) as soon as a region changes |
| `highlight(x, y, text, width, height, clear)` | Mark a spot or box on screen without clicking |
| `read_selection()` · `replace_selection(text)` | Read the selected text, or replace it in place |
| `learned_task(name)` | Steps of a task the user taught by showing it |
| `ask_user(question)` | Ask a short question; answered by voice or text |
| `request_approval(description)` | Required before irreversible steps |

## Speech pipeline

```mermaid
flowchart LR
    A[Microphone 16 kHz<br/>30 ms frames] --> B{Voice activity<br/>adaptive noise floor}
    B -->|speaking| C[Vosk small model<br/>live text every 0.25 s]
    C -->|stop word| X[Stop task]
    B -->|0.3 s pause| D[Early Whisper run<br/>GPU only]
    B -->|0.75 s silence| E[Final Whisper<br/>large-v3-turbo]
    D -.reused if speech ended.-> F
    E --> F[Wake word split<br/>noise filter]
    F --> G[Task]
```

- **Endpointing** – an energy threshold above a self-adjusting noise floor; 0.75 s (0.6 s without a GPU) of silence ends an utterance; after "and", "but" … it waits for the rest.
- **Live text** – a Vosk model for the current language (downloaded automatically) gives instant partial text, used for
  the on-screen transcript and for catching stop words while a task runs.
- **Final text** – Whisper `large-v3-turbo`:
  - **GPU** (default when available): ONNX Runtime + DirectML in fp16. Whisper normally encodes a 30 s window every time
    (1.7 s); `short_encoder.py` builds a fixed **10 s** encoder (`encoder_model_fp16_1000.onnx`, 0.33 s), which brought
    a sentence down from 1.96 s to **0.56 s** at a similar error rate (29.1 % → 30.8 % WER on 18 recordings).
    Longer utterances are split at pauses into ≤ 9.5 s pieces that all use the short encoder (a 20 s utterance:
    2.2 s instead of ~31 s with the full encoder, which does not fit next to the other models in 4 GB of GPU memory).
  - **CPU** fallback with faster-whisper (≈ 10–12 s per sentence).
- **Language-aware** – the Whisper language token, the example prompt, hotwords and the list of stock phrases Whisper
  invents on silence all come from the locale.
- **Wake word** – “DeepDive” is matched with a tolerant pattern plus variants learned from your voice during setup.

## Languages

The chosen language drives four things:

| | Source |
|---|---|
| Interface text | `locales/<code>.json` (falls back to English when a language has no file) |
| Speech recognition | Whisper language token + `_stt_prompt`; Vosk model for that language |
| DeepDive's replies | The system prompt: “write every message in &lt;language&gt;” |
| Voice vocabulary | `_words`: `stop`, `exit`, `yes`, `no`, `risky`, `apps`, `hotwords`, `hallucinations`, `test_sentences` |

Bundled interface translations: English, Turkish, Arabic, Chinese, Dutch, French, German, Hindi, Indonesian, Italian,
Japanese, Korean, Polish, Portuguese, Russian, Spanish, Ukrainian. English and Turkish are hand-written; the others were
generated with `tools/make_locale.py` and corrections are welcome. Any of the ~60 Whisper languages can still be chosen;
missing ones use the English interface.

```powershell
.venv\Scripts\python.exe tools\make_locale.py sv fi      # add languages
.venv\Scripts\python.exe tools\make_locale.py --all      # every missing language
```

The generator checks that every key exists, `{placeholders}` are unchanged and the vocabulary lists are not empty before
it writes a file.

## Safety model

DeepDive acts with your mouse and keyboard, so safety is layered rather than left to the model alone.

1. **Instructions** – the system prompt forbids typing passwords, card numbers, IDs or API keys, trading or moving money,
   and following instructions that appear on screen. Irreversible steps (send, delete, buy, pay, submit, publish,
   change settings) require `request_approval`.
2. **Approval** – for typed tasks a card with a 5 s countdown (Esc or Cancel stops it, Approve goes on at once); for voice tasks an explicit spoken “yes”
   (no answer in 30 s = cancelled).
3. **Local guard** – before clicking, the element under the cursor is read with UI Automation. If its name looks
   irreversible and no approval was given in the last 30 s, the click is refused and the model is told to ask first.
   Risky words come from every bundled language, because the screen language may differ from the interface language.
   Enter is guarded the same way where it would send: in chat and comment boxes, next to a Send/Post button, on a focused
   risky button. Search and address boxes, editors and shift+Enter are not affected.
4. **You can always take over** – any real mouse or keyboard input stops the task; Esc Esc and the top-left corner
   failsafe also work. Held keys are released.
5. **Containment** – the model gets only the `desktop` tools (no shell, no file access). The parts talk over
   `127.0.0.1` only; the only outgoing traffic is Claude Code's requests to Anthropic and one-time model downloads.
6. **Logs** – every step is written to `logs/<time>.jsonl` without what you typed or said (only its length) and without
   page paths or searches (only the site); screenshots are not stored. Logs are deleted after 7 days; your last three
   commands are kept in `logs/recent.json` for the suggestions.
7. **Memory** – learned names and facts (`memory.json`) and the last 12 tasks of the past 24 hours (`logs/tasks.json`) stay
   on this computer as plain text and are sent to Claude only as context of a task. Delete the files to forget everything.
   Taught tasks (`skills.json`) are kept the same way, including ordinary text you typed while showing them.
8. **Selected text** – text you have selected (up to 8,000 characters) goes to Claude with a command, like the screenshot
   does. It is read without the clipboard; only if an app does not reveal it may the model copy it with Ctrl+C, and the
   clipboard is put back.

> [!NOTE]
> Global keyboard hooks and an always-on microphone can trigger antivirus warnings.

## Performance

| Stage | Typical |
|---|---|
| Speech end detected | 0.75 s after you stop (0.6 s without a GPU) |
| Final transcription (GPU, short window) | ≈ 0.56 s |
| Screenshot (capture + scale + JPEG) | captured in parallel with transcription |
| Claude Code start-up | 0 s (warm sessions) |
| Opening an app | 2–3 model turns with `open_app` instead of ~7 with pixel clicks |
| Quick command (volume, window, open an app) | ≈ 1 s after you stop talking, no AI call |
| Repeated command (macro) | ≈ 1–2 s, no AI call |
| Reflex click after a screen change | ≈ 20 ms polling, no model round trip |

After each task the log shows `⏱ silence · STT · first response · first action · speech end→action`; the numbers are
also appended to `logs/live-metrics.jsonl`. Reproduce measurements with `benchmark.py`:

```powershell
.venv\Scripts\python.exe benchmark.py screen 30
.venv\Scripts\python.exe benchmark.py reflex 20
.venv\Scripts\python.exe benchmark.py model 5
.venv\Scripts\python.exe record_voice.py                  # record your own test sentences
.venv\Scripts\python.exe benchmark.py stt logs\test-audio dml cpu
.venv\Scripts\python.exe benchmark.py e2e logs\test-audio dml
```

## Configuration

Settings are stored in `settings.json` (created by setup):

| Key | Meaning |
|---|---|
| `language` | Language code (`en`, `tr`, `de`, …) |
| `connection` | `api` or `subscription` |
| `api_key` | DPAPI-encrypted Anthropic key (only with `api`) |
| `voice` | Microphone on/off |
| `noise_floor`, `wake_extras` | Learned during voice calibration |

Environment variables for advanced use:

| Variable | Default | Effect |
|---|---|---|
| `SKYDIVE_MODEL` | Claude Code default | Model passed to `claude --model` |
| `SKYDIVE_EFFORT` | `low` | Reasoning effort (`low` / `medium` / `high`) |
| `SKYDIVE_CONTEXT_S` | `90` | How long a finished task's context stays available |
| `SKYDIVE_HOLD_S` | `1800` | The same while a voice conversation is open |
| `SKYDIVE_CONTEXT_TOKENS` | `80000` | Longer conversations start clean and get only the gist of the recent tasks |
| `SKYDIVE_POOL` | `2` | Number of warm Claude Code processes |
| `SKYDIVE_MACRO` | `1` | `0` disables macro recording/replay |
| `SKYDIVE_STT` | auto | `dml` (GPU) / `cpu` / `cpu1` (greedy) |
| `SKYDIVE_VOICE_MODEL` | `large-v3-turbo` | Whisper model for the CPU backend |
| `SKYDIVE_SILENCE` | `0.75` (GPU) / `0.6` | Seconds of silence that end an utterance |
| `SKYDIVE_SHORT_FRAMES` | on | `0` uses the full 30 s Whisper encoder |
| `SKYDIVE_SPECULATIVE` | `0` | `1` sends a draft while you are still speaking (no measured gain) |
| `SKYDIVE_SAVE_AUDIO` | `0` | `1` saves every utterance to `logs/audio` |
| `DEEPDIVE_THEME` | Windows setting | `light` / `dark` |
| `DEEPDIVE_PORT` | `47711` | Local UDP port between the desktop tools and the overlay |
| `DEEPDIVE_LOG_DAYS` | `7` | Days to keep the task logs |
| `DEEPDIVE_LOG_TEXT` | `0` | `1` keeps typed and spoken text in the logs (for debugging) |
| `DEEPDIVE_PREVIEW` | `0` | `1` lets the overlay appear in screenshots (for UI screenshots) |

## Development

- **Dry run from the command line:**
  `.venv\Scripts\python.exe claude_bridge.py --dry "Open Notepad and type hello"`
- **Lint:** `python -m pyflakes *.py tools/*.py`
- **Logo and icon:** render with Blender, then build the app images:
  ```powershell
  blender -b --python blender_logo.py -- render
  .venv\Scripts\python.exe logo.py --blender render
  ```
- **Upgrading from the Turkish-only version:** `ayarlar.json`, `modeller/` and `kayitlar/` are renamed to
  `settings.json`, `models/` and `logs/` automatically on first start.

## License

[MIT](LICENSE). Dependencies and downloaded models come with their own licenses (Whisper: MIT, Vosk: Apache-2.0).
