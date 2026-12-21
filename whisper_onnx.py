"""large-v3-turbo'yu ekran kartında (ONNX Runtime + DirectML, AMD dahil her DX12 kartı) çalıştırır.

CUDA gerekmez. Kodlayıcı (asıl yük, 30 sn pencere) ekran kartında; kod çözücü (4 katman) de orada, açgözlü (greedy).
Model: modeller/onnx-turbo (onnx-community/whisper-large-v3-turbo, fp16)."""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

import numpy as np

KOK = Path(__file__).parent
DIZIN = KOK / "modeller" / "onnx-turbo"
SAGLAYICI = os.environ.get("SKYDIVE_DML_SAGLAYICI", "DmlExecutionProvider")
ISTEM = ("DeepDive, ekrandaki Chrome sekmelerini kapat. DeepDive, Not Defteri'ni aç ve masaüstüne kaydet. "
         "DeepDive, masaüstündeki resimler klasörünü aç. Hesap Makinesi'ni, Dosya Gezgini'ni ve Ayarlar'ı aç. "
         "YouTube'da müzik aç, WhatsApp'ta mesaj yaz, Excel tablosunu indir.")


class OnnxCevirici:
    def __init__(self, dizin: Path = DIZIN, kod_cozucu_saglayici: str | None = None):
        self.dizin = dizin
        self.kc_saglayici = kod_cozucu_saglayici or SAGLAYICI
        self._kilit = threading.Lock()
        self._calisma = threading.Lock()
        self.hazir = threading.Event()
        self.hata = None
        self.enc = None
        self.son_sure = 0.0

    def yukle(self):
        with self._kilit:
            if self.enc is not None:
                return
            try:
                import onnxruntime as ort
                from faster_whisper.feature_extractor import FeatureExtractor
                from tokenizers import Tokenizer
                so = ort.SessionOptions()
                so.log_severity_level = 3
                sag = [SAGLAYICI, "CPUExecutionProvider"]
                if SAGLAYICI == "DmlExecutionProvider":
                    so.enable_mem_pattern = False
                    so.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
                self.enc = ort.InferenceSession(str(self.dizin / "encoder_model_fp16.onnx"), so, providers=sag)
                kcs = [self.kc_saglayici, "CPUExecutionProvider"]
                self.dec = ort.InferenceSession(str(self.dizin / "decoder_model_fp16.onnx"), so, providers=kcs)
                self.decp = ort.InferenceSession(str(self.dizin / "decoder_with_past_model_fp16.onnx"), so, providers=kcs)
                self.fe = FeatureExtractor(feature_size=128)
                self.tok = Tokenizer.from_file(str(self.dizin / "tokenizer.json"))
                gc = json.loads((self.dizin / "generation_config.json").read_text(encoding="utf-8"))
                t = self.tok.token_to_id
                self.bas = [gc.get("decoder_start_token_id", t("<|startoftranscript|>")), t("<|tr|>"),
                            t("<|transcribe|>"), t("<|notimestamps|>")]
                self.onceki = t("<|startofprev|>")
                self.eot = t("<|endoftext|>")
                self.bastir = set(gc.get("suppress_tokens", [])) | {t("<|startoftranscript|>"), t("<|startofprev|>"),
                                                                     t("<|nocaptions|>") or -1}
                self.ilk_bastir = set(gc.get("begin_suppress_tokens", []))
                self.zaman_bas = t("<|0.00|>") or 50365
                self.tip = {i.name: i.type for i in self.enc.get_inputs()}
                self.dec_in = {i.name: i.type for i in self.dec.get_inputs()}
                self.decp_in = {i.name: i.type for i in self.decp.get_inputs()}
                self.dec_out = [o.name for o in self.dec.get_outputs()]
                self.decp_out = [o.name for o in self.decp.get_outputs()]
            except Exception as e:
                self.hata = f"{type(e).__name__}: {e}"
                self.enc = None
            finally:
                self.hazir.set()

    def arka_planda_yukle(self):
        threading.Thread(target=self.yukle, daemon=True).start()

    @staticmethod
    def _dt(tip: str):
        return np.float16 if "float16" in tip else (np.int64 if "int64" in tip else np.float32)

    def ozellik(self, ses: np.ndarray) -> np.ndarray:
        ses = ses[: 16000 * 30]
        ses = np.concatenate([ses, np.zeros(16000 * 30 - len(ses), np.float32)])
        f = self.fe(ses, padding=0)[:, :3000]
        if f.shape[1] < 3000:
            f = np.pad(f, ((0, 0), (0, 3000 - f.shape[1])))
        return f[None]

    def cevir(self, ses: np.ndarray, onceki: str = "", istem: str | None = ISTEM) -> str:
        """DirectML + IO bağlama eşzamanlı çalıştırmada çöker: çağrılar sıraya girer."""
        if len(ses) < 16000 * 0.3:
            return ""
        self.yukle()
        with self._calisma:
            return self._cevir(ses, onceki, istem)

    def _cevir(self, ses: np.ndarray, onceki: str, istem: str | None) -> str:
        if self.enc is None:
            raise RuntimeError(f"ONNX modeli yüklenemedi: {self.hata}")
        t0 = time.perf_counter()
        ses = ses / max(1e-4, float(np.abs(ses).max())) * 0.9
        f = self.ozellik(ses.astype(np.float32))
        ad = next(iter(self.tip))
        cihaz = "dml" if self.enc.get_providers()[0] == "DmlExecutionProvider" else "cpu"
        # IO bağlama: kodlayıcı çıktısı ve KV önbelleği ekran kartında kalır, her adımda işlemciye taşınmaz
        be = self.enc.io_binding()
        be.bind_cpu_input(ad, f.astype(self._dt(self.tip[ad])))
        be.bind_output(self.enc.get_outputs()[0].name, cihaz)
        self.enc.run_with_iobinding(be)
        gizli = be.get_outputs()[0]
        self.kodlayici_sure = time.perf_counter() - t0

        istem_id = []
        p = onceki or istem
        if p:
            istem_id = [self.onceki] + self.tok.encode(" " + p.strip(), add_special_tokens=False).ids[-200:]
        dizi = istem_id + self.bas
        b = self.dec.io_binding()
        b.bind_cpu_input("input_ids", np.array([dizi], dtype=np.int64))
        if "encoder_hidden_states" in self.dec_in:
            b.bind_ortvalue_input("encoder_hidden_states", gizli)
        for n in self.dec_out:
            b.bind_output(n, "cpu" if n == "logits" else cihaz)
        self.dec.run_with_iobinding(b)
        cikti = dict(zip(self.dec_out, b.get_outputs()))
        gecmis = {n.replace("present", "past_key_values"): v for n, v in cikti.items() if n.startswith("present")}
        uret: list[int] = []
        logit = cikti["logits"].numpy()[0, -1].astype(np.float32)
        for adim in range(200):
            logit[list(self.bastir)] = -np.inf
            logit[self.zaman_bas:] = -np.inf
            if adim == 0:
                logit[list(self.ilk_bastir)] = -np.inf
            sonraki = int(np.argmax(logit))
            if sonraki == self.eot:
                break
            uret.append(sonraki)
            if len(uret) > 24 and uret[-8:] == uret[-16:-8]:  # tekrar döngüsü
                break
            b = self.decp.io_binding()
            b.bind_cpu_input("input_ids", np.array([[sonraki]], dtype=np.int64))
            for n in self.decp_in:
                if n.startswith("past_key_values"):
                    b.bind_ortvalue_input(n, gecmis[n])
                elif n == "encoder_hidden_states":
                    b.bind_ortvalue_input(n, gizli)
                elif n == "use_cache_branch":
                    b.bind_cpu_input(n, np.array([True]))
            for n in self.decp_out:
                b.bind_output(n, "cpu" if n == "logits" else cihaz)
            self.decp.run_with_iobinding(b)
            cikti = dict(zip(self.decp_out, b.get_outputs()))
            for n, v in cikti.items():
                if n.startswith("present") and ".decoder." in n:
                    gecmis[n.replace("present", "past_key_values")] = v
            logit = cikti["logits"].numpy()[0, -1].astype(np.float32)
        metin = self.tok.decode(uret, skip_special_tokens=True).strip()
        self.son_sure = time.perf_counter() - t0
        return metin
