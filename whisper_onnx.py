"""Runs large-v3-turbo on the GPU (ONNX Runtime + DirectML: any DX12 card, AMD included).

No CUDA needed. The encoder (the real load, 30 s window) runs on the GPU; the decoder (4 layers) too, greedy.
Model: models/onnx-turbo (onnx-community/whisper-large-v3-turbo, fp16)."""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

import numpy as np

import voice

ROOT = Path(__file__).parent
DIR = ROOT / "models" / "onnx-turbo"
PROVIDER = os.environ.get("SKYDIVE_DML_PROVIDER", "DmlExecutionProvider")
# Short window: the encoder processes SHORT_FRAMES/100 s instead of 30 s (built by short_encoder.py). 1000 frames: 1.7 s -> 0.33 s.
SHORT_FRAMES = int(os.environ.get("SKYDIVE_SHORT_FRAMES", "1000"))


NO_PROMPT = "\0"  # transcribe without the example sentence (checks whether a text is only an echo of it)


def _repeat(seq: list[int], min_len: int = 3) -> int:
    """If the end of the sequence repeats itself (…ABCABC) returns the period, else 0."""
    n = len(seq)
    for d in range(min_len, n // 2 + 1):
        if seq[-d:] == seq[-2 * d:-d]:
            return d
    return 0


def _log_softmax(x: np.ndarray) -> np.ndarray:
    m = float(x.max())
    return x - m - np.log(np.exp(x - m).sum())


class OnnxTranscriber:
    def __init__(self, dir: Path = DIR, decoder_provider: str | None = None):
        self.dir = dir
        self.dec_provider = decoder_provider or PROVIDER
        self._lock = threading.Lock()
        self._running = threading.Lock()
        self.ready = threading.Event()
        self.error = None
        self.enc = None
        self.last_duration = 0.0
        self.last_logprob = 0.0  # mean log probability of the last piece's tokens
        self.last_no_speech = 0.0

    def load(self):
        with self._lock:
            if self.enc is not None:
                return
            try:
                import onnxruntime as ort
                from faster_whisper.feature_extractor import FeatureExtractor
                from tokenizers import Tokenizer
                so = ort.SessionOptions()
                so.log_severity_level = 3
                providers = [PROVIDER, "CPUExecutionProvider"]
                if PROVIDER == "DmlExecutionProvider":
                    so.enable_mem_pattern = False
                    so.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
                self._so, self._providers = so, providers
                short = self.dir / f"encoder_model_fp16_{SHORT_FRAMES}.onnx"
                if SHORT_FRAMES and SHORT_FRAMES < 3000 and not short.exists():
                    try:
                        import short_encoder
                        short_encoder.build(SHORT_FRAMES)
                    except Exception:
                        pass
                if SHORT_FRAMES and SHORT_FRAMES < 3000 and short.exists():
                    self.enc_short = ort.InferenceSession(str(short), so, providers=providers)
                    self.enc_full = None  # loaded on demand for long utterances (GPU memory is 4 GB)
                    self.enc = self.enc_short
                else:
                    self.enc_short = None
                    self.enc = self.enc_full = ort.InferenceSession(str(self.dir / "encoder_model_fp16.onnx"), so, providers=providers)
                dec_providers = [self.dec_provider, "CPUExecutionProvider"]
                self.dec = ort.InferenceSession(str(self.dir / "decoder_model_fp16.onnx"), so, providers=dec_providers)
                self.decp = ort.InferenceSession(str(self.dir / "decoder_with_past_model_fp16.onnx"), so, providers=dec_providers)
                self.fe = FeatureExtractor(feature_size=128)
                self.tok = Tokenizer.from_file(str(self.dir / "tokenizer.json"))
                gc = json.loads((self.dir / "generation_config.json").read_text(encoding="utf-8"))
                t = self.tok.token_to_id
                self.prefix = [gc.get("decoder_start_token_id", t("<|startoftranscript|>")), t(f"<|{voice.lang()}|>") or t("<|en|>"),
                            t("<|transcribe|>"), t("<|notimestamps|>")]
                self.prev = t("<|startofprev|>")
                self.eot = t("<|endoftext|>")
                self.suppress = set(gc.get("suppress_tokens", [])) | {t("<|startoftranscript|>"), t("<|startofprev|>"),
                                                                     t("<|nocaptions|>") or -1}
                self.no_speech_id = t("<|nospeech|>") or t("<|nocaptions|>")
                self.begin_suppress = set(gc.get("begin_suppress_tokens", []))
                self.ts_begin = t("<|0.00|>") or 50365
                self.in_types = {i.name: i.type for i in self.enc.get_inputs()}
                self.dec_in = {i.name: i.type for i in self.dec.get_inputs()}
                self.decp_in = {i.name: i.type for i in self.decp.get_inputs()}
                self.dec_out = [o.name for o in self.dec.get_outputs()]
                self.decp_out = [o.name for o in self.decp.get_outputs()]
            except Exception as e:
                self.error = f"{type(e).__name__}: {e}"
                self.enc = None
            finally:
                self.ready.set()

    def load_in_background(self):
        threading.Thread(target=self.load, daemon=True).start()

    @staticmethod
    def _dt(in_types: str):
        return np.float16 if "float16" in in_types else (np.int64 if "int64" in in_types else np.float32)

    def features(self, audio: np.ndarray, frames: int = 3000) -> np.ndarray:
        audio = audio[: 16000 * 30]
        audio = np.concatenate([audio, np.zeros(16000 * 30 - len(audio), np.float32)])
        f = self.fe(audio, padding=0)[:, :3000]
        if f.shape[1] < 3000:
            f = np.pad(f, ((0, 0), (0, 3000 - f.shape[1])))
        return np.ascontiguousarray(f[None, :, :frames])

    def _encoder(self, n_samples: int):
        """Short encoder if the audio fits the short window (with 0.5 s margin), else the full (30 s) encoder."""
        if self.enc_short is not None and n_samples / 16000 + 0.5 <= SHORT_FRAMES / 100:
            return self.enc_short, SHORT_FRAMES
        if self.enc_full is None:
            import onnxruntime as ort
            self.enc_full = ort.InferenceSession(str(self.dir / "encoder_model_fp16.onnx"), self._so, providers=self._providers)
        return self.enc_full, 3000

    def transcribe(self, audio: np.ndarray, prev: str = "", prompt: str | None = None) -> str:
        """DirectML + IO binding crashes when run concurrently: calls are serialized.
        Audio longer than the short window is split at pauses and every piece goes through the short encoder:
        the full 30 s encoder does not fit next to the others in 4 GB of GPU memory and took 30-60 s per sentence."""
        if len(audio) < 16000 * 0.3:
            return ""
        self.load()
        with self._running:
            parts = []
            for piece in self._split(audio):
                text = self._transcribe(piece, " ".join(parts)[-200:] or prev, prompt)
                if text and self._real(piece, text):
                    parts.append(text)
            return voice.clean_tail(" ".join(parts))

    def _real(self, piece: np.ndarray, text: str) -> bool:
        """False if the text was invented on noise."""
        if self.last_logprob < voice.MIN_LOGPROB or voice.is_noise(text):
            return False
        if self.last_logprob < -0.2 and voice.from_prompt(text):  # an echo of the prompt? decode again without it
            import uia
            return uia.similarity(self._transcribe(piece, "", NO_PROMPT, reuse=True), text) >= 0.5
        return True

    def _split(self, audio: np.ndarray) -> list[np.ndarray]:
        """Pieces that fit the short window, cut at the quietest 30 ms frame in the last part of each window."""
        if self.enc_short is None:
            return [audio]
        limit = int((SHORT_FRAMES / 100 - 0.5) * 16000)
        pieces, frame = [], 480
        while len(audio) > limit:
            lo, hi = int(limit * 0.55) // frame, limit // frame
            energy = [float(np.mean(audio[i * frame:(i + 1) * frame] ** 2)) for i in range(lo, hi)]
            cut = (lo + int(np.argmin(energy))) * frame + frame // 2
            pieces.append(audio[:cut])
            audio = audio[cut:]
        if len(audio) >= 16000 * 0.3:
            pieces.append(audio)
        return pieces

    def _encode(self, audio: np.ndarray):
        audio = audio / max(1e-4, float(np.abs(audio).max())) * 0.9
        enc, frames = self._encoder(len(audio))
        self.last_frames = frames
        f = self.features(audio.astype(np.float32), frames)
        name = next(iter(self.in_types))
        device = "dml" if enc.get_providers()[0] == "DmlExecutionProvider" else "cpu"
        # IO binding: encoder output and KV cache stay on the GPU, not copied to the CPU every step
        be = enc.io_binding()
        be.bind_cpu_input(name, f.astype(self._dt(self.in_types[name])))
        be.bind_output(enc.get_outputs()[0].name, device)
        enc.run_with_iobinding(be)
        self._hidden = be.get_outputs()[0], device

    def _transcribe(self, audio: np.ndarray, prev: str, prompt: str | None, reuse: bool = False) -> str:
        """reuse=True: same audio as the previous call, keep its encoder output."""
        if self.enc is None:
            raise RuntimeError(f"Could not load the ONNX model: {self.error}")
        t0 = time.perf_counter()
        if not reuse:
            self._encode(audio)
        hidden, device = self._hidden
        self.encoder_duration = time.perf_counter() - t0

        prompt_ids = []
        p = "" if prompt == NO_PROMPT else prev or prompt or voice.stt_prompt()
        if p:
            prompt_ids = [self.prev] + self.tok.encode(" " + p.strip(), add_special_tokens=False).ids[-200:]
        seq = prompt_ids + self.prefix
        b = self.dec.io_binding()
        b.bind_cpu_input("input_ids", np.array([seq], dtype=np.int64))
        if "encoder_hidden_states" in self.dec_in:
            b.bind_ortvalue_input("encoder_hidden_states", hidden)
        for n in self.dec_out:
            b.bind_output(n, "cpu" if n == "logits" else device)
        self.dec.run_with_iobinding(b)
        out = dict(zip(self.dec_out, b.get_outputs()))
        past = {n.replace("present", "past_key_values"): v for n, v in out.items() if n.startswith("present")}
        generated: list[int] = []
        first = out["logits"].numpy()[0].astype(np.float32)
        logit = first[-1]
        if self.no_speech_id is not None:  # probability that this piece holds no speech, read at <|startoftranscript|>
            self.last_no_speech = float(np.exp(_log_softmax(first[len(prompt_ids)])[self.no_speech_id]))
        logprobs: list[float] = []
        max_tokens = min(200, int(len(audio) / 16000 * 12) + 12)  # ~12 tokens/s: do not run on forever if the end token is missed
        for step in range(max_tokens):
            logit[list(self.suppress)] = -np.inf
            logit[self.ts_begin:] = -np.inf
            if step == 0:
                logit[list(self.begin_suppress)] = -np.inf
            nxt = int(np.argmax(logit))
            logprobs.append(float(_log_softmax(logit)[nxt]))
            if nxt == self.eot:
                break
            generated.append(nxt)
            if (d := _repeat(generated)):  # repetition loop: drop the last copy, finish
                del generated[-d:]
                break
            b = self.decp.io_binding()
            b.bind_cpu_input("input_ids", np.array([[nxt]], dtype=np.int64))
            for n in self.decp_in:
                if n.startswith("past_key_values"):
                    b.bind_ortvalue_input(n, past[n])
                elif n == "encoder_hidden_states":
                    b.bind_ortvalue_input(n, hidden)
                elif n == "use_cache_branch":
                    b.bind_cpu_input(n, np.array([True]))
            for n in self.decp_out:
                b.bind_output(n, "cpu" if n == "logits" else device)
            self.decp.run_with_iobinding(b)
            out = dict(zip(self.decp_out, b.get_outputs()))
            for n, v in out.items():
                if n.startswith("present") and ".decoder." in n:
                    past[n.replace("present", "past_key_values")] = v
            logit = out["logits"].numpy()[0, -1].astype(np.float32)
        text = self.tok.decode(generated, skip_special_tokens=True).strip()
        self.last_logprob = float(np.mean(logprobs)) if logprobs else 0.0
        self.last_duration = time.perf_counter() - t0
        return text
