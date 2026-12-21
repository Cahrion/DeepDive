"""Ses: konuşmayı kendisi algılar, sessizlikte durur, yerel Whisper ile Türkçe yazıya çevirir.
Ses bilgisayardan çıkmaz."""
from __future__ import annotations

import collections
import re
import threading
import time
from pathlib import Path
from typing import Callable

import numpy as np
import sounddevice as sd

KOK = Path(__file__).parent
ORNEK = 16000
KARE = 480  # 30 ms
import os
MODEL_ADI = os.environ.get("SKYDIVE_SES_MODELI", "large-v3-turbo")  # ~1,6 GB, Türkçede small'dan çok daha iyi
def _varsayilan_arka_uc() -> str:
    """Ekran kartı modeli indirilmişse ve DirectML varsa ekran kartı, yoksa işlemci."""
    if not (KOK / "modeller" / "onnx-turbo" / "decoder_with_past_model_fp16.onnx").exists():
        return "cpu"
    try:
        import onnxruntime
        return "dml" if "DmlExecutionProvider" in onnxruntime.get_available_providers() else "cpu"
    except Exception:
        return "cpu"


ARKA_UC = os.environ.get("SKYDIVE_STT") or _varsayilan_arka_uc()  # cpu | cpu1 (greedy) | dml (ekran kartı)
SESSIZLIK_SN = float(os.environ.get("SKYDIVE_SESSIZLIK", "0.6"))  # konuşma bitti demek için sessizlik
KAYDET = os.environ.get("SKYDIVE_SES_KAYDET") == "1"  # her cümleyi kayitlar/ses'e yaz (ölçüm için, yerelde kalır)
KELIMELER = "DeepDive, Chrome, Not Defteri, sekme, pencere, masaüstü, dosya, klasör, kaydet, kapat, aç, yaz, tıkla, gönder, YouTube, WhatsApp, Excel, Word, resimler, belgeler, indirilenler, Hesap Makinesi, Dosya Gezgini, Ayarlar, Spotify, Gmail"
ISTEM = ("DeepDive, ekrandaki Chrome sekmelerini kapat. Not Defteri'ni aç ve masaüstüne kaydet. "
         "DeepDive, masaüstündeki resimler klasörünü aç. Hesap Makinesi'ni ve Dosya Gezgini'ni aç.")

# Uyandırma sözü ("DeepDive"; eski alışkanlıkla "Claude" da) Whisper'da çok farklı yazılabiliyor
UYANDIRMA = re.compile(r"^\W*(hey\s+|hay\s+|hi\s+)?(claude|claud|klod|kılod|klot|clod|cloud|klaud|kloud|clode|kolod|(deep|dip|dib|tip|d[iı]p)\s*-?\s*(dive|dayv|dayf|daiv|five|faiv|day)|sky\s*-?\s*(life|dive|dayv|lay)|skay\s*(dive|dayv)|skylife|skydive)\b[\s,.!:;-]*", re.I)

try:  # kurulumda kullanıcının sesinden öğrenilenler (ayarlar.json)
    import ayarlar as _ayarlar
    _AYAR = _ayarlar.oku()
except Exception:
    _AYAR = {}
_EKLER = [e for e in _AYAR.get("uyandirma_ekleri", []) if e]
UYANDIRMA_EK = (re.compile(r"^\W*(" + "|".join(re.escape(e) for e in _EKLER) + r")\b[\s,.!:;-]*", re.I)
                if _EKLER else None)


class Dinleyici:
    """Mikrofonu sürekli dinler; konuşma başlayınca kaydeder, sessizlik gelince kaydı bitirir.

    on_basla()            konuşma algılandı
    on_seviye(0..1)       anlık ses seviyesi (her kare)
    on_bitti(np.ndarray)  bir cümle bitti (sessizlik)
    """

    def __init__(self, on_basla: Callable[[], None], on_seviye: Callable[[float], None],
                 on_bitti: Callable[[np.ndarray], None],
                 on_parca: Callable[[np.ndarray], None] | None = None,
                 sessizlik_sn: float | None = None, en_uzun_sn: float = 25.0,
                 on_kare: Callable[[np.ndarray | None], None] | None = None,
                 on_erken: Callable[[np.ndarray, int], None] | None = None, erken_sn: float = 0.3):
        """on_kare(kare): konuşma sürerken her 30 ms kare (akışlı ara transkript için); None = cümle bitti."""
        self.on_basla, self.on_seviye, self.on_bitti, self.on_parca = on_basla, on_seviye, on_bitti, on_parca
        self.on_kare = on_kare
        # erken çeviri: kısa sessizlikte o ana kadarki cümle çevrilmeye başlar; konuşma sürerse sonuç atılır
        self.on_erken = on_erken
        self.erken_kare = int(erken_sn * 1000 / 30)
        self._erken_no = 0
        self.erken_gecerli: int | None = None
        sessizlik_sn = SESSIZLIK_SN if sessizlik_sn is None else sessizlik_sn
        self.son_kare_t = 0.0  # son konuşma karesinin zamanı (perf_counter)
        self.bitis_t = 0.0     # 'bitti' kararının zamanı
        self._parca_bas = 0
        self.sessiz_kare = int(sessizlik_sn * 1000 / 30)
        self.en_uzun_kare = int(en_uzun_sn * 1000 / 30)
        self.taban = float(_AYAR.get("ses_taban") or 0.004)  # gürültü tabanı, kendini ayarlar
        self.acik = threading.Event()  # dinleme açık/kapalı
        self.zorla = False  # kısayolla başlatılan tek seferlik dinleme
        self._on = collections.deque(maxlen=10)  # 300 ms ön kayıt
        self._kayit: list[np.ndarray] = []
        self._konusuyor = False
        self._yuksek = 0
        self._sessiz = 0
        self._akis = None
        self._kilit = threading.Lock()

    def baslat(self):
        if self._akis:
            return
        self._akis = sd.InputStream(samplerate=ORNEK, channels=1, dtype="float32", blocksize=KARE,
                                    callback=self._geri)
        self._akis.start()

    def kapat(self):
        if self._akis:
            self._akis.stop()
            self._akis.close()
            self._akis = None

    @property
    def konusuyor(self) -> bool:
        return self._konusuyor

    def simdi_dinle(self):
        """Kısayol: eşik beklemeden kaydı hemen başlat, sessizlikte bitir."""
        with self._kilit:
            self.zorla = True
            if not self._konusuyor:
                self._basla()

    def _basla(self):
        self._konusuyor = True
        self._kayit = list(self._on)
        self._sessiz = 0
        self.erken_gecerli = None
        self._parca_bas = 0
        if self.on_kare:
            for k in self._kayit:
                self.on_kare(k)
        threading.Thread(target=self.on_basla, daemon=True).start()

    def _geri(self, veri, _n, _z, _d):
        kare = veri[:, 0].copy()
        rms = float(np.sqrt(np.mean(kare ** 2)))
        esik = max(self.taban * 4.0, 0.005)
        self.on_seviye(min(1.0, rms / max(esik * 4, 1e-6)))
        with self._kilit:
            if not self._konusuyor:
                self._on.append(kare)
                if not (self.acik.is_set() or self.zorla):
                    self._yuksek = 0
                    return
                if rms > esik:
                    self._yuksek += 1
                    if self._yuksek >= 4:  # ~120 ms sürekli ses
                        self._basla()
                else:
                    self._yuksek = 0
                    self.taban = 0.97 * self.taban + 0.03 * rms  # yalnız sessizken öğren
                return
            self._kayit.append(kare)
            if self.on_kare:
                self.on_kare(kare)
            self._sessiz = self._sessiz + 1 if rms < esik * 0.75 else 0
            if not self._sessiz:
                self.son_kare_t = time.perf_counter()
                self.erken_gecerli = None  # konuşma sürdü, erken çeviri geçersiz
            elif self.on_erken and self._sessiz == self.erken_kare and self.erken_kare < self.sessiz_kare:
                self._erken_no += 1
                self.erken_gecerli = self._erken_no
                threading.Thread(target=self.on_erken, args=(np.concatenate(self._kayit), self._erken_no),
                                 daemon=True).start()
            # cümle içi kısa duraklama: o ana kadarki parçayı şimdiden çevirmeye gönder
            if (self.on_parca and self._sessiz == 9 and len(self._kayit) - self._parca_bas >= 45):
                parca = np.concatenate(self._kayit[self._parca_bas:])
                self._parca_bas = len(self._kayit)
                threading.Thread(target=self.on_parca, args=(parca,), daemon=True).start()
            uzun = len(self._kayit) >= self.en_uzun_kare
            if self._sessiz >= self.sessiz_kare or uzun:
                ses = (np.concatenate(self._kayit[self._parca_bas:]) if self._parca_bas < len(self._kayit)
                       else np.zeros(0, dtype="float32"))
                self._konusuyor = False
                self.zorla = False
                self._yuksek = 0
                self._on.clear()
                self.bitis_t = time.perf_counter()
                if self.on_kare:
                    self.on_kare(None)
                if KAYDET:
                    threading.Thread(target=kaydet_wav, args=(ses,), daemon=True).start()
                threading.Thread(target=self.on_bitti, args=(ses,), daemon=True).start()


def kaydet_wav(ses: np.ndarray, ad: str | None = None) -> Path:
    import wave
    d = KOK / "kayitlar" / "ses"
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{ad or time.strftime('%Y%m%d-%H%M%S')}.wav"
    with wave.open(str(p), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(ORNEK)
        w.writeframes((np.clip(ses, -1, 1) * 32767).astype(np.int16).tobytes())
    return p


class AraTanima:
    """Gerçekten akışlı ara transkript (Vosk, küçük Türkçe model, CPU): her kare eklenir, ~250 ms'de bir
    on_ara(metin) çağrılır. Doğruluğu Whisper kadar değildir; ekranda canlı yazı ve 'dur' algılamak için."""

    def __init__(self, on_ara: Callable[[str], None], aralik_sn: float = 0.25):
        import queue
        from vosk import KaldiRecognizer, Model, SetLogLevel
        SetLogLevel(-1)
        self.on_ara = on_ara
        self.aralik = aralik_sn
        self.model = Model(str(next((KOK / "modeller" / "vosk").glob("vosk-model-*tr*"))))
        self._yeni = lambda: KaldiRecognizer(self.model, ORNEK)
        self.rec = self._yeni()
        self.q: "queue.Queue" = queue.Queue()
        self.metin = ""
        self._parcalar: list[str] = []
        threading.Thread(target=self._isci, daemon=True).start()

    def kare(self, k: np.ndarray | None):
        self.q.put(k)

    def _isci(self):
        import json
        son = 0.0
        tampon = []
        while True:
            k = self.q.get()
            if k is None:  # cümle bitti
                if tampon:
                    self.rec.AcceptWaveform(b"".join(tampon)); tampon = []
                t = json.loads(self.rec.FinalResult()).get("text", "")
                self.metin = " ".join(self._parcalar + ([t] if t else [])).strip()
                self.on_ara(self.metin)
                self._parcalar = []
                self.rec = self._yeni()
                continue
            tampon.append((np.clip(k, -1, 1) * 32767).astype(np.int16).tobytes())
            if time.perf_counter() - son < self.aralik:
                continue
            son = time.perf_counter()
            if self.rec.AcceptWaveform(b"".join(tampon)):
                t = json.loads(self.rec.Result()).get("text", "")
                if t:
                    self._parcalar.append(t)
                kismi = ""
            else:
                kismi = json.loads(self.rec.PartialResult()).get("partial", "")
            tampon = []
            self.metin = " ".join(self._parcalar + ([kismi] if kismi else [])).strip()
            self.on_ara(self.metin)


def cevirici_yap(ad: str | None = None):
    ad = ad or ARKA_UC
    if ad == "dml":
        import whisper_onnx
        return whisper_onnx.OnnxCevirici()
    return Cevirici(beam=1 if ad == "cpu1" else 5)


class Cevirici:
    def __init__(self, beam: int = 5):
        self.beam = beam
        self._model = None
        self._kilit = threading.Lock()
        self.hazir = threading.Event()
        self.hata: str | None = None

    def yukle(self):
        with self._kilit:
            if self._model is not None:
                return
            try:
                from faster_whisper import WhisperModel
                self._model = WhisperModel(MODEL_ADI, device="cpu", compute_type="int8",
                                           cpu_threads=os.cpu_count() or 4,
                                           download_root=str(KOK / "modeller"))
            except Exception as e:
                self.hata = str(e)
            finally:
                self.hazir.set()

    def arka_planda_yukle(self):
        threading.Thread(target=self.yukle, daemon=True).start()

    def cevir(self, ses: np.ndarray, onceki: str = "") -> str:
        if len(ses) < ORNEK * 0.3:
            return ""
        self.yukle()
        if self._model is None:
            raise RuntimeError(f"Ses modeli yüklenemedi: {self.hata}")
        t = time.time()
        ses = ses / max(1e-4, float(np.abs(ses).max())) * 0.9  # sesi normalize et
        parcalar, _ = self._model.transcribe(
            ses, language="tr", beam_size=self.beam, temperature=0.0, vad_filter=True,
            condition_on_previous_text=False, without_timestamps=True,
            initial_prompt=onceki or ISTEM,
            hotwords=KELIMELER,
        )
        metin = " ".join(p.text.strip() for p in parcalar).strip()
        self.son_sure = time.time() - t
        return metin


class OnCevirici:
    """Önden gönderim için hızlı ön metin: küçük Whisper (small, int8) işlemcide, büyük Whisper ekran kartındayken
    paralel çalışır. Kesin metin yine büyük modelden gelir; bu yalnız Claude'a erken başlamak için taslaktır."""

    def __init__(self, model: str = os.environ.get("SKYDIVE_ON_MODEL", "small"),
                 is_parcacigi: int = int(os.environ.get("SKYDIVE_ON_IS", "4"))):
        self.model_adi, self.is_parcacigi = model, is_parcacigi
        self._model = None
        self._kilit = threading.Lock()
        self.son_sure = 0.0

    def yukle(self):
        with self._kilit:
            if self._model is None:
                from faster_whisper import WhisperModel
                self._model = WhisperModel(self.model_adi, device="cpu", compute_type="int8",
                                           cpu_threads=self.is_parcacigi, download_root=str(KOK / "modeller"))

    def arka_planda_yukle(self):
        threading.Thread(target=self.yukle, daemon=True).start()

    def cevir(self, ses: np.ndarray) -> str:
        if len(ses) < ORNEK * 0.3:
            return ""
        self.yukle()
        t = time.perf_counter()
        ses = ses / max(1e-4, float(np.abs(ses).max())) * 0.9
        with self._kilit:
            parcalar, _ = self._model.transcribe(
                ses, language="tr", beam_size=1, temperature=0.0, vad_filter=False,
                condition_on_previous_text=False, without_timestamps=True, initial_prompt=ISTEM, hotwords=KELIMELER)
            metin = " ".join(p.text.strip() for p in parcalar).strip()
        self.son_sure = time.perf_counter() - t
        return "" if anlamsiz(metin) else metin


class AkisCevirici:
    """Konuşma sürerken parçaları sırayla çevirir; sonunda yalnız son parça beklenir."""

    def __init__(self, cevirici: Cevirici):
        import queue
        self.c = cevirici
        self.q: "queue.Queue" = queue.Queue()
        self.metinler: list[str] = []
        self._bos = threading.Event()
        self._bos.set()
        threading.Thread(target=self._isci, daemon=True).start()

    def basla(self):
        self.metinler = []

    def ekle(self, parca: np.ndarray):
        self._bos.clear()
        self.q.put(parca)

    def _isci(self):
        while True:
            parca = self.q.get()
            try:
                onceki = " ".join(self.metinler)[-200:]
                t = self.c.cevir(parca, onceki) if len(parca) >= ORNEK * 0.3 else ""
                if t and not anlamsiz(t):
                    self.metinler.append(t)
            except Exception:
                pass
            if self.q.empty():
                self._bos.set()

    def bitir(self, kalan: np.ndarray) -> str:
        if len(kalan) >= ORNEK * 0.3:
            self.ekle(kalan)
        self._bos.wait(60)
        return " ".join(self.metinler).strip()


def uyandirma_ayir(metin: str) -> tuple[bool, str]:
    """'DeepDive, Not Defteri'ni aç' -> (True, "Not Defteri'ni aç")."""
    m = UYANDIRMA.match(metin) or (UYANDIRMA_EK.match(metin) if UYANDIRMA_EK else None)
    if not m:
        return False, metin.strip()
    kalan = metin[m.end():].strip()
    while (m2 := UYANDIRMA.match(kalan)) and m2.end() > 0:  # "DeepDive. DeepDive, ..." tekrarı
        kalan = kalan[m2.end():].strip()
    return True, kalan[:1].upper() + kalan[1:] if kalan else ""


SAHTE = {"", "altyazı m.k.", "izlediğiniz için teşekkürler.", "abone olmayı unutmayın.", "teşekkürler."}


def anlamsiz(metin: str) -> bool:
    """Whisper'ın sessizlikte uydurduğu kalıp cümleler."""
    m = metin.strip().lower()
    return m in SAHTE or len(re.sub(r"\W", "", m)) < 2
