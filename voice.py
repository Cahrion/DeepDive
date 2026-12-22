"""Voice: detects speech by itself, stops on silence, transcribes locally with Whisper in the chosen language.
Audio never leaves the computer."""
from __future__ import annotations

import collections
import re
import threading
import time
from pathlib import Path
import os
from typing import Callable

import numpy as np
import sounddevice as sd

import i18n
import memory
import settings

ROOT = Path(__file__).parent
MODELS = ROOT / "models"
RATE = 16000
FRAME = 480  # 30 ms
MODEL_NAME = os.environ.get("SKYDIVE_VOICE_MODEL", "large-v3-turbo")  # ~1.6 GB, far better than small for most languages


def _default_backend() -> str:
    """GPU if the GPU model was downloaded and DirectML is available, otherwise CPU."""
    if not (MODELS / "onnx-turbo" / "decoder_with_past_model_fp16.onnx").exists():
        return "cpu"
    try:
        import onnxruntime
        return "dml" if "DmlExecutionProvider" in onnxruntime.get_available_providers() else "cpu"
    except Exception:
        return "cpu"


BACKEND = os.environ.get("SKYDIVE_STT") or _default_backend()  # cpu | cpu1 (greedy) | dml (GPU)
# Silence that ends an utterance. On the GPU, transcription already starts after 0.3 s of silence and its text is ready
# at ~0.86 s, so waiting 0.75 s instead of 0.6 s costs nothing and cuts people off less often.
SILENCE_S = float(os.environ.get("SKYDIVE_SILENCE") or ("0.75" if BACKEND == "dml" else "0.6"))
SAVE = os.environ.get("SKYDIVE_SAVE_AUDIO") == "1"  # write every utterance to logs/audio (benchmarks; stays local)


def lang() -> str:
    """Whisper language code of the current interface language."""
    return i18n.current()


def hotwords() -> str:
    return ", ".join(["DeepDive"] + i18n.words("hotwords"))


def stt_prompt() -> str:
    """Example sentence in the chosen language: steers Whisper's spelling and punctuation."""
    names = memory.words()  # the user's own names, learned over time
    return (", ".join(["DeepDive"] + names) + ". " if names else "") + (i18n.local("_stt_prompt") or "DeepDive.")


# The wake word ("DeepDive"; "Claude" too, from old habit) comes out of Whisper in many spellings
WAKE = re.compile(r"^\W*(hey\s+|hay\s+|hi\s+)?(claude|claud|klod|kılod|klot|clod|cloud|klaud|kloud|clode|kolod|(deep|dip|dib|tip|d[iı]p)\s*-?\s*(dive|dayv|dayf|daiv|five|faiv|day)|sky\s*-?\s*(life|dive|dayv|lay)|skay\s*(dive|dayv)|skylife|skydive)\b[\s,.!:;-]*", re.I)

_SETTINGS = settings.read()  # learned from the user's voice during setup
_EXTRAS = [e for e in _SETTINGS.get("wake_extras", []) if e]
WAKE_EXTRA = (re.compile(r"^\W*(" + "|".join(re.escape(e) for e in _EXTRAS) + r")\b[\s,.!:;-]*", re.I)
              if _EXTRAS else None)


class Listener:
    """Listens to the microphone continuously; records when speech starts, ends the recording on silence.

    on_start()           speech detected
    on_level(0..1)       instantaneous audio level (every frame)
    on_done(np.ndarray)  an utterance ended (silence)
    """

    def __init__(self, on_start: Callable[[], None], on_level: Callable[[float], None],
                 on_done: Callable[[np.ndarray], None],
                 on_chunk: Callable[[np.ndarray], None] | None = None,
                 silence_s: float | None = None, max_s: float = 25.0,
                 on_frame: Callable[[np.ndarray | None], None] | None = None,
                 on_early: Callable[[np.ndarray, int], None] | None = None, early_s: float = 0.3):
        """on_frame(frame): every 30 ms frame while speaking (for the live transcript); None = utterance ended."""
        self.on_start, self.on_level, self.on_done, self.on_chunk = on_start, on_level, on_done, on_chunk
        self.on_frame = on_frame
        # early transcription: on a short pause the utterance so far is transcribed; discarded if speech continues
        self.on_early = on_early
        self.early_frames = int(early_s * 1000 / 30)
        self._early_no = 0
        self.early_valid: int | None = None
        silence_s = SILENCE_S if silence_s is None else silence_s
        self.last_voice_t = 0.0  # time of the last voiced frame (perf_counter)
        self.end_t = 0.0     # time the utterance was declared finished
        self._chunk_start = 0
        self.silence_frames = int(silence_s * 1000 / 30)
        self.max_frames = int(max_s * 1000 / 30)
        self.wait_frames = int(8.0 * 1000 / 30)  # forced listening: how long to wait for speech to start
        self._voiced = 0  # voiced frames in the current utterance
        self.noise_floor = float(_SETTINGS.get("noise_floor") or 0.004)  # noise floor, self-adjusting
        self.enabled = threading.Event()  # listening on/off
        self.forced = False  # one-shot listening started by the hotkey
        self._on = collections.deque(maxlen=10)  # 300 ms pre-roll
        self._rec: list[np.ndarray] = []
        self._speaking = False
        self._loud = 0
        self._quiet = 0
        self._stream = None
        self._lock = threading.Lock()

    def start(self):
        if self._stream:
            return
        self._stream = sd.InputStream(samplerate=RATE, channels=1, dtype="float32", blocksize=FRAME,
                                    callback=self._callback)
        self._stream.start()

    def close(self):
        if self._stream:
            self._stream.stop()
            self._stream.close()
            self._stream = None

    @property
    def speaking(self) -> bool:
        return self._speaking

    def listen_now(self):
        """Hotkey: start recording right away without waiting for the threshold, finish on silence."""
        with self._lock:
            self.forced = True
            if not self._speaking:
                self._begin()

    def _begin(self):
        self._speaking = True
        self._rec = list(self._on)
        self._quiet = 0
        self._voiced = 0
        self.early_valid = None
        self._chunk_start = 0
        if self.on_frame:
            for k in self._rec:
                self.on_frame(k)
        threading.Thread(target=self.on_start, daemon=True).start()

    def _callback(self, data, _n, _z, _d):
        frame = data[:, 0].copy()
        rms = float(np.sqrt(np.mean(frame ** 2)))
        threshold = max(self.noise_floor * 4.0, 0.005)
        self.on_level(min(1.0, rms / max(threshold * 4, 1e-6)))
        with self._lock:
            if not self._speaking:
                self._on.append(frame)
                if not (self.enabled.is_set() or self.forced):
                    self._loud = 0
                    return
                if rms > threshold:
                    self._loud += 1
                    if self._loud >= 4:  # ~120 ms of continuous sound
                        self._begin()
                else:
                    self._loud = 0
                    self.noise_floor = 0.97 * self.noise_floor + 0.03 * rms  # learn only while quiet
                return
            self._rec.append(frame)
            if self.on_frame:
                self.on_frame(frame)
            self._quiet = self._quiet + 1 if rms < threshold * 0.75 else 0
            if rms > threshold:
                self._voiced += 1
            if not self._quiet:
                self.last_voice_t = time.perf_counter()
                self.early_valid = None  # speech continued, early transcription is void
            elif self.on_early and self._quiet == self.early_frames and self.early_frames < self.silence_frames:
                self._early_no += 1
                self.early_valid = self._early_no
                threading.Thread(target=self.on_early, args=(np.concatenate(self._rec), self._early_no),
                                 daemon=True).start()
            # short pause mid-utterance: send the chunk so far for transcription now
            if (self.on_chunk and self._quiet == 9 and len(self._rec) - self._chunk_start >= 45):
                chunk = np.concatenate(self._rec[self._chunk_start:])
                self._chunk_start = len(self._rec)
                threading.Thread(target=self.on_chunk, args=(chunk,), daemon=True).start()
            too_long = len(self._rec) >= self.max_frames
            heard = self._voiced >= 4  # ~120 ms of real sound
            # forced listening starts before the user speaks: wait for speech instead of ending on the first silence
            limit = self.silence_frames if heard else (self.wait_frames if self.forced else self.silence_frames)
            if self._quiet >= limit or too_long:
                audio = (np.concatenate(self._rec[self._chunk_start:]) if self._chunk_start < len(self._rec) and heard
                         else np.zeros(0, dtype="float32"))  # no speech: nothing for Whisper to hallucinate on
                self._speaking = False
                self.forced = False
                self._loud = 0
                self._on.clear()
                self.end_t = time.perf_counter()
                if self.on_frame:
                    self.on_frame(None)
                if SAVE:
                    threading.Thread(target=save_wav, args=(audio,), daemon=True).start()
                threading.Thread(target=self.on_done, args=(audio,), daemon=True).start()


def save_wav(audio: np.ndarray, name: str | None = None) -> Path:
    import wave
    d = ROOT / "logs" / "audio"
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{name or time.strftime('%Y%m%d-%H%M%S')}.wav"
    with wave.open(str(p), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(RATE)
        w.writeframes((np.clip(audio, -1, 1) * 32767).astype(np.int16).tobytes())
    return p


class LiveTranscriber:
    """Truly streaming live transcript (Vosk small model for the current language, CPU): every frame is fed in,
    on_partial(text) is called every ~250 ms. Less accurate than Whisper; used for live text and catching "stop".
    Uses models/vosk/vosk-model-*-<lang>* if present, otherwise Vosk downloads its small model for the language."""

    def __init__(self, on_partial: Callable[[str], None], interval_s: float = 0.25):
        import queue
        from vosk import KaldiRecognizer, Model, SetLogLevel
        SetLogLevel(-1)
        self.on_partial = on_partial
        self.interval = interval_s
        code = lang()
        local = next((MODELS / "vosk").glob(f"vosk-model-*-{code}-*"), None) or next((MODELS / "vosk").glob(f"vosk-model-*{code}*"), None)
        if local:
            self.model = Model(str(local))
        else:
            vlang = {"zh": "cn", "kk": "kz"}.get(code, code)
            try:
                self.model = Model(lang=vlang)
            except Exception:  # an interrupted earlier download leaves a broken zip: drop it and download again
                for z in (Path.home() / ".cache" / "vosk").glob(f"vosk-model-*{vlang}*.zip"):
                    z.unlink(missing_ok=True)
                self.model = Model(lang=vlang)
        self._new = lambda: KaldiRecognizer(self.model, RATE)
        self.rec = self._new()
        self.q: "queue.Queue" = queue.Queue()
        self.text = ""
        self._parts: list[str] = []
        threading.Thread(target=self._worker, daemon=True).start()

    def frame(self, k: np.ndarray | None):
        self.q.put(k)

    def _worker(self):
        import json
        last = 0.0
        buf = []
        while True:
            k = self.q.get()
            if k is None:  # utterance ended
                if buf:
                    self.rec.AcceptWaveform(b"".join(buf)); buf = []
                t = json.loads(self.rec.FinalResult()).get("text", "")
                self.text = " ".join(self._parts + ([t] if t else [])).strip()
                self.on_partial(self.text)
                self._parts = []
                self.rec = self._new()
                continue
            buf.append((np.clip(k, -1, 1) * 32767).astype(np.int16).tobytes())
            if time.perf_counter() - last < self.interval:
                continue
            last = time.perf_counter()
            if self.rec.AcceptWaveform(b"".join(buf)):
                t = json.loads(self.rec.Result()).get("text", "")
                if t:
                    self._parts.append(t)
                partial = ""
            else:
                partial = json.loads(self.rec.PartialResult()).get("partial", "")
            buf = []
            self.text = " ".join(self._parts + ([partial] if partial else [])).strip()
            self.on_partial(self.text)


def make_transcriber(name: str | None = None):
    name = name or BACKEND
    if name == "dml":
        import whisper_onnx
        return whisper_onnx.OnnxTranscriber()
    return Transcriber(beam=1 if name == "cpu1" else 5)


class Transcriber:
    def __init__(self, beam: int = 5):
        self.beam = beam
        self._model = None
        self._lock = threading.Lock()
        self.ready = threading.Event()
        self.error: str | None = None

    def load(self):
        with self._lock:
            if self._model is not None:
                return
            try:
                from faster_whisper import WhisperModel
                self._model = WhisperModel(MODEL_NAME, device="cpu", compute_type="int8",
                                           cpu_threads=os.cpu_count() or 4,
                                           download_root=str(MODELS))
            except Exception as e:
                self.error = str(e)
            finally:
                self.ready.set()

    def load_in_background(self):
        threading.Thread(target=self.load, daemon=True).start()

    def transcribe(self, audio: np.ndarray, previous: str = "") -> str:
        if len(audio) < RATE * 0.3:
            return ""
        self.load()
        if self._model is None:
            raise RuntimeError(f"Could not load the speech model: {self.error}")
        t = time.time()
        audio = audio / max(1e-4, float(np.abs(audio).max())) * 0.9  # normalize the level
        segments, _ = self._model.transcribe(
            audio, language=lang(), beam_size=self.beam, temperature=0.0, vad_filter=True,
            condition_on_previous_text=False, without_timestamps=True,
            initial_prompt=previous or stt_prompt(),
            hotwords=hotwords(),
        )
        segments = [p for p in segments if p.avg_logprob >= MIN_LOGPROB]
        text = clean_tail(" ".join(p.text.strip() for p in segments))
        if text and from_prompt(text) and min(p.avg_logprob for p in segments) < -0.35:
            text = ""  # an echo of the prompt; a second pass to verify it would take too long on the CPU
        self.last_duration = time.time() - t
        return text


class DraftTranscriber:
    """Fast draft text for speculative sending: small Whisper (int8) on the CPU, running in parallel with the large
    Whisper on the GPU. The final text still comes from the large model; this is only a draft to start Claude early."""

    def __init__(self, model: str = os.environ.get("SKYDIVE_DRAFT_MODEL", "small"),
                 threads: int = int(os.environ.get("SKYDIVE_DRAFT_THREADS", "4"))):
        self.model_name, self.threads = model, threads
        self._model = None
        self._lock = threading.Lock()
        self.last_duration = 0.0

    def load(self):
        with self._lock:
            if self._model is None:
                from faster_whisper import WhisperModel
                self._model = WhisperModel(self.model_name, device="cpu", compute_type="int8",
                                           cpu_threads=self.threads, download_root=str(MODELS))

    def load_in_background(self):
        threading.Thread(target=self.load, daemon=True).start()

    def transcribe(self, audio: np.ndarray) -> str:
        if len(audio) < RATE * 0.3:
            return ""
        self.load()
        t = time.perf_counter()
        audio = audio / max(1e-4, float(np.abs(audio).max())) * 0.9
        with self._lock:
            segments, _ = self._model.transcribe(
                audio, language=lang(), beam_size=1, temperature=0.0, vad_filter=False,
                condition_on_previous_text=False, without_timestamps=True, initial_prompt=stt_prompt(),
                hotwords=hotwords())
            text = " ".join(p.text.strip() for p in segments).strip()
        self.last_duration = time.perf_counter() - t
        return "" if is_noise(text) else text


class StreamTranscriber:
    """Transcribes chunks in order while the user is still speaking; at the end only the last chunk is awaited."""

    def __init__(self, transcriber: Transcriber):
        import queue
        self.c = transcriber
        self.q: "queue.Queue" = queue.Queue()
        self.texts: list[str] = []
        self._idle = threading.Event()
        self._idle.set()
        threading.Thread(target=self._worker, daemon=True).start()

    def begin(self):
        self.texts = []

    def add(self, chunk: np.ndarray):
        self._idle.clear()
        self.q.put(chunk)

    def _worker(self):
        while True:
            chunk = self.q.get()
            try:
                previous = " ".join(self.texts)[-200:]
                t = self.c.transcribe(chunk, previous) if len(chunk) >= RATE * 0.3 else ""
                if t and not is_noise(t):
                    self.texts.append(t)
            except Exception:
                pass
            if self.q.empty():
                self._idle.set()

    def finish(self, rest: np.ndarray) -> str:
        if len(rest) >= RATE * 0.3:
            self.add(rest)
        self._idle.wait(60)
        return " ".join(self.texts).strip()


def split_wake(text: str) -> tuple[bool, str]:
    """'DeepDive, open Notepad' -> (True, "Open Notepad")."""
    m = WAKE.match(text) or (WAKE_EXTRA.match(text) if WAKE_EXTRA else None)
    if not m:
        return False, text.strip()
    rest = text[m.end():].strip()
    while (m2 := WAKE.match(rest)) and m2.end() > 0:  # repeated "DeepDive. DeepDive, ..."
        rest = rest[m2.end():].strip()
    return True, rest[:1].upper() + rest[1:] if rest else ""


HALLUCINATIONS = {"", "thank you.", "thanks for watching!", "thank you for watching.", "please subscribe."}


MIN_LOGPROB = float(os.environ.get("SKYDIVE_MIN_LOGPROB", "-1.2"))  # real speech: -0.03..-0.9, room noise: -1.3..-2.3


def _folded_stock() -> set[str]:
    import uia
    return {uia.fold(h) for h in HALLUCINATIONS | set(i18n.words("hallucinations"))}


def from_prompt(text: str) -> bool:
    """Every word also appears in the example prompt. On noise Whisper "hears" pieces of it ("open Calculator"), but the
    same words can be a real command, so the caller has to verify them against the audio."""
    import uia
    words = uia.fold(split_wake(text)[1] or text).split()
    return bool(words) and set(words) <= set(uia.fold(stt_prompt()).split())


def clean_tail(text: str) -> str:
    """Drops stock phrases Whisper appends when an utterance ends in silence, and sentences repeated in a loop."""
    import uia
    stock = _folded_stock()
    parts = [x for x in re.split(r"(?<=[.!?…])\s+", text.strip()) if x]
    while parts and (uia.fold(parts[-1]) in stock
                     or (len(parts) > 2 and uia.fold(parts[-1]) == uia.fold(parts[-2]) == uia.fold(parts[-3]))):
        parts.pop()
    return " ".join(parts)


def is_noise(text: str) -> bool:
    """Stock phrases Whisper invents on silence (per language: locale _words.hallucinations), "AAAAAA!" or nothing."""
    import uia
    m = uia.fold(text)
    return (m in _folded_stock() or len(re.sub(r"\W", "", m)) < 2 or bool(re.fullmatch(r"(\w)\1{3,}", m)))


def unfinished(text: str) -> bool:
    """The sentence stops at a word that needs a continuation ("open Notepad and"): the user is still thinking."""
    import uia
    words = uia.fold(text).split()
    return len(words) > 1 and words[-1] in {uia.fold(w) for w in i18n.words("unfinished")}
