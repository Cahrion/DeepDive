"""Gecikme ölçümleri. Her ölçüm tekrarlanır; medyan ve p95 yazılır, ham sonuçlar olcumler/*.json'a gider.

  python olcum.py ekran 30            ekran görüntüsü (yakala+ölçekle+JPEG)
  python olcum.py refleks 20          ekran değişikliği → tık (yerel refleks yolu, GERÇEK tık, test penceresine)
  python olcum.py model 5             model: görev gönder → ilk metin / ilk araç / ilk eylem (kuru mod)
  python olcum.py ekran_eylem 5       ekran değişikliği → tık, model yolu (görüntü yakalanır, model karar verir; kuru mod)
  python olcum.py stt <klasör> [arka uçlar]   wav'lar üzerinde STT süresi (+ .txt varsa doğruluk)
  python olcum.py onden <klasör> [dml|cpu] [n]   eski yol vs konuşurken önden gönderim (söz sonu → ilk eylem)
  python olcum.py sonlanma <klasör>   konuşma sonu algılama gecikmesi (wav'lar Dinleyici'den geçirilir)
"""
from __future__ import annotations

import os
os.environ.setdefault("SKYDIVE_BAGLAM_SN", "0")  # ölçümde her görev temiz oturumda başlasın
os.environ.setdefault("SKYDIVE_HAVUZ", "1")
import json
import random
import socket
import sys
import threading
import time
from pathlib import Path

import numpy as np

KOK = Path(__file__).parent
CIKTI = KOK / "olcumler"
sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def ozet(ad: str, degerler: list[float], birim="ms") -> dict:
    a = np.array([v for v in degerler if v is not None], dtype=float)
    if not len(a):
        print(f"{ad:42s} veri yok")
        return {}
    k = 1000 if birim == "ms" else 1
    r = {"n": len(a), "medyan": float(np.median(a) * k), "p95": float(np.percentile(a, 95) * k),
         "min": float(a.min() * k), "max": float(a.max() * k)}
    print(f"{ad:42s} n={r['n']:<3d} medyan {r['medyan']:8.0f} {birim}   p95 {r['p95']:8.0f}   "
          f"(min {r['min']:.0f}, max {r['max']:.0f})")
    return r


def kaydet(ad: str, veri):
    CIKTI.mkdir(exist_ok=True)
    (CIKTI / f"{ad}-{time.strftime('%Y%m%d-%H%M%S')}.json").write_text(
        json.dumps(veri, ensure_ascii=False, indent=1), encoding="utf-8")


# ---------------- ekran ----------------
def ekran(n=30):
    from ajan import Ajan
    a = Ajan(log=lambda m: None, kuru=True, api=False)
    a.jpeg = True
    a.ekran()
    import mss
    yak, tum = [], []
    with mss.MSS() as s:
        mon = next(m for m in s.monitors[1:] if m["left"] <= 0 < m["left"] + m["width"] and m["top"] <= 0 < m["top"] + m["height"])
        for _ in range(n):
            t = time.perf_counter(); s.grab(mon); yak.append(time.perf_counter() - t)
    for _ in range(n):
        t = time.perf_counter(); b = a.ekran(); tum.append(time.perf_counter() - t)
    print(f"JPEG boyutu ≈ {len(b) * 3 // 4 // 1024} KB")
    r = {"yalniz_yakalama": ozet("yalnız yakalama (mss)", yak), "yakala_olcekle_jpeg": ozet("yakala+ölçekle+JPEG", tum)}
    kaydet("ekran", r)


# ---------------- test penceresi ----------------
class Hedef:
    """Ana ekranda bir pencere: rastgele anda rastgele yerde kırmızı düğme belirir; tıklanma anını kaydeder."""

    def __init__(self):
        import tkinter as tk
        self.tk = tk
        self.r = tk.Tk()
        self.r.title("Skydive ölçüm hedefi")
        self.r.geometry("700x450+300+200")
        self.r.attributes("-topmost", True)
        self.c = tk.Canvas(self.r, bg="#202020", highlightthickness=0)
        self.c.pack(fill="both", expand=True)
        self.c.bind("<Button-1>", self._tik)
        self.goster_t = None
        self.tik_t = None
        self.kutu = None
        self.r.update()

    def _tik(self, e):
        if self.kutu and self.kutu[0] <= e.x <= self.kutu[2] and self.kutu[1] <= e.y <= self.kutu[3]:
            self.tik_t = time.perf_counter()

    def bolge(self):
        x, y = self.c.winfo_rootx(), self.c.winfo_rooty()
        return (x, y, x + self.c.winfo_width(), y + self.c.winfo_height())

    def temizle(self):
        self.c.delete("all")
        self.kutu = None
        self.goster_t = self.tik_t = None
        self.c.create_text(350, 20, text="Kırmızı düğme belirince tıklanacak", fill="#888")
        self.r.update()

    def goster(self):
        x, y = random.randint(40, 560), random.randint(60, 340)
        self.kutu = (x, y, x + 110, y + 50)
        self.c.create_rectangle(*self.kutu, fill="#e53935", outline="")
        self.c.create_text(x + 55, y + 25, text="TIKLA", fill="white", font=("Segoe UI", 12, "bold"))
        self.r.update()
        self.goster_t = time.perf_counter()

    def bekle(self, kosul, sn):
        son = time.perf_counter() + sn
        while time.perf_counter() < son and not kosul():
            self.r.update()
            time.sleep(0.002)


def refleks(n=20):
    import refleks as rf
    from ajan import hizli_tik
    h = Hedef()
    algila, tik, toplam, kacan = [], [], [], 0
    for i in range(n):
        h.temizle()
        h.bekle(lambda: False, 0.3)
        sonuc = {}
        bolge = h.bolge()

        def izle():
            r = rf.degisim_bekle(bolge, 5.0)
            if r:
                sonuc["algila"] = r["algilama_t"]
                hizli_tik(r["merkez"])
                sonuc["tik_gonder"] = time.perf_counter()

        th = threading.Thread(target=izle, daemon=True)
        th.start()
        h.bekle(lambda: False, random.uniform(0.3, 1.2))
        h.goster()
        h.bekle(lambda: h.tik_t is not None, 3)
        if h.tik_t is None:
            kacan += 1
            continue
        algila.append(sonuc["algila"] - h.goster_t)
        tik.append(h.tik_t - sonuc["algila"])
        toplam.append(h.tik_t - h.goster_t)
    h.r.destroy()
    print(f"isabet {n - kacan}/{n}")
    r = {"isabet": n - kacan, "n": n,
         "goster_algila": ozet("ekran değişti → algılandı", algila),
         "algila_tik": ozet("algılandı → tık pencereye ulaştı", tik),
         "toplam": ozet("EKRAN DEĞİŞİKLİĞİ → TIK (refleks)", toplam)}
    kaydet("refleks", r)


# ---------------- model ----------------
class UDPDinle:
    """MCP'nin katman olaylarını (zaman damgalı) toplar; arayüz kapalıyken çalıştır."""

    def __init__(self):
        self.s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.s.bind(("127.0.0.1", 47711))
        self.olaylar: list[dict] = []
        threading.Thread(target=self._d, daemon=True).start()

    def _d(self):
        while True:
            v, _ = self.s.recvfrom(65536)
            o = json.loads(v.decode("utf-8"))
            o["alindi"] = time.time()
            self.olaylar.append(o)


EYLEM = {"left_click", "double_click", "right_click", "triple_click", "middle_click", "type", "key", "scroll",
         "mouse_move", "left_click_drag", "yapiyor"}


def _model_tur(o, gorev, ekranli: bool, udp: UDPDinle, ajan):
    import claude_kopru as kopru
    udp.olaylar.clear()
    b64, t_yak = None, None
    if ekranli:
        t_yak = time.time()
        b64 = ajan.ekran()
    satirlar = []
    o.calistir(gorev, satirlar.append, ekran_jpeg_b64=b64)
    m = o.olcum
    g0 = m["gonder"]
    eylem = next((e for e in udp.olaylar if e.get("tip") in EYLEM), None)
    r = {k: (v - g0 if isinstance(v, float) and k not in ("gonder_duvar",) else v) for k, v in m.items()}
    r["ilk_eylem_uygulandi"] = (eylem["t"] - m["gonder_duvar"]) if eylem else None
    r["yakalamadan_eyleme"] = (eylem["t"] - t_yak) if (eylem and t_yak) else None
    r["satirlar"] = satirlar
    return r


def model(n=5):
    import claude_kopru as kopru
    from ajan import Ajan
    a = Ajan(log=lambda m: None, kuru=True, api=False)
    a.jpeg = True
    a.ekran()
    udp = UDPDinle()
    o = kopru.oturum(True)
    o.isit()
    time.sleep(8)  # ısınsın
    gorev = "Başlat menüsünü aç."
    sonuc = {}
    for ekranli in (False, True):
        tur = []
        for i in range(n):
            if o.p and o.p.poll() is None:
                pass
            time.sleep(6)  # bir önceki görevden sonra yeni oturum ısınsın
            tur.append(_model_tur(o, gorev, ekranli, udp, a))
            print(f"  {'ekranlı' if ekranli else 'ekransız'} {i + 1}/{n}: ilk eylem "
                  f"{(tur[-1]['ilk_eylem_uygulandi'] or 0) * 1000:.0f} ms, tur {tur[-1].get('tur')}")
        ad = "ekran ekli" if ekranli else "ekran yok (model ister)"
        print(f"-- {ad}")
        sonuc[ad] = {
            "ilk_olay": ozet("  gönder → ilk akış olayı", [t.get("ilk_olay") for t in tur]),
            "ilk_metin": ozet("  gönder → ilk metin (görünür yanıt)", [t.get("ilk_metin") for t in tur]),
            "ilk_arac": ozet("  gönder → ilk araç çağrısı başladı", [t.get("ilk_arac") for t in tur]),
            "ilk_eylem": ozet("  gönder → İLK EYLEM uygulandı", [t.get("ilk_eylem_uygulandi") for t in tur]),
            "bitti": ozet("  gönder → görev bitti", [t.get("bitti") for t in tur]),
            "ham": tur}
    o.kapat()
    kaydet("model", sonuc)


def ekran_eylem(n=5, gercek=False):
    """Model yolu: düğme belirir → görüntü yakalanır → modele gider → tıklama eylemi (kuru: MCP olay zamanı)."""
    import claude_kopru as kopru
    from ajan import Ajan
    a = Ajan(log=lambda m: None, kuru=True, api=False)
    a.jpeg = True
    a.ekran()
    udp = UDPDinle()
    o = kopru.oturum(not gercek)
    o.isit()
    h = Hedef()
    h.bekle(lambda: False, 8)
    tur = []
    for i in range(n):
        h.temizle()
        h.goster()
        h.bekle(lambda: False, 0.05)
        kutu = {}
        th = threading.Thread(target=lambda: kutu.setdefault("r", _model_tur(
            o, "Ekrandaki kırmızı TIKLA düğmesine tıkla. Başka bir şey yapma, kontrol için ekran alma.", True, udp, a)))
        th.start()
        h.bekle(lambda: not th.is_alive(), 60)  # Tk çalışmaya devam etsin ki tık anı doğru ölçülsün
        r = kutu["r"]
        r["goster_yakalama"] = 0.05
        h.bekle(lambda: h.tik_t is not None, 1.5)
        if gercek:  # gerçek tık pencereye ulaştı mı, ne zaman
            r["isabet"] = h.tik_t is not None
            r["goster_tik"] = (h.tik_t - h.goster_t) if h.tik_t else None
        tur.append(r)
        print(f"  {i + 1}/{n}: yakalama→eylem {(r['yakalamadan_eyleme'] or 0) * 1000:.0f} ms"
              + (f", gerçek tık {'İSABET' if r['isabet'] else 'KAÇTI'} {(r['goster_tik'] or 0) * 1000:.0f} ms" if gercek else ""))
        h.bekle(lambda: False, 6)
    h.r.destroy()
    o.kapat()
    r = {"yakalamadan_eyleme": ozet("EKRAN (yakalandı) → TIK, model yolu", [t["yakalamadan_eyleme"] for t in tur]),
         "ilk_arac": ozet("  gönder → ilk araç başladı", [t.get("ilk_arac") for t in tur]),
         "ham": tur}
    if gercek:
        r["isabet"] = sum(bool(t.get("isabet")) for t in tur)
        r["goster_tik"] = ozet("EKRAN DEĞİŞTİ → TIK PENCEREYE ULAŞTI (gerçek)", [t.get("goster_tik") for t in tur])
        print(f"isabet {r['isabet']}/{n}")
    kaydet("ekran_eylem" + ("_gercek" if gercek else ""), r)


# ---------------- ses ----------------
def wavlar(klasor: str):
    import wave
    for p in sorted(Path(klasor).glob("*.wav")):
        with wave.open(str(p)) as w:
            ham = w.readframes(w.getnframes())
            ses = np.frombuffer(ham, dtype=np.int16).astype(np.float32) / 32768
            if w.getnchannels() > 1:
                ses = ses.reshape(-1, w.getnchannels()).mean(axis=1)
            if w.getframerate() != 16000:
                x = np.arange(0, len(ses), w.getframerate() / 16000)
                ses = np.interp(x, np.arange(len(ses)), ses).astype(np.float32)
        ref = p.with_suffix(".txt")
        yield p, ses, (ref.read_text(encoding="utf-8").strip() if ref.exists() else None)


def _norm(t: str) -> list[str]:
    import re
    t = t.replace("I", "ı").replace("İ", "i").lower()
    return re.sub(r"[^\wçğıöşü\s]", " ", t).split()


def wer(ref: str, hip: str) -> tuple[int, int]:
    r, h = _norm(ref), _norm(hip)
    d = list(range(len(h) + 1))
    for i in range(1, len(r) + 1):
        onceki, d[0] = d[0], i
        for j in range(1, len(h) + 1):
            onceki, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, onceki + (r[i - 1] != h[j - 1]))
    return d[len(h)], len(r)


def stt(klasor: str, arka: list[str]):
    import ses
    veriler = list(wavlar(klasor))
    print(f"{len(veriler)} kayıt, toplam {sum(len(s) for _, s, _ in veriler) / 16000:.0f} sn ses")
    sonuc = {}
    for ad in arka:
        c = ses.cevirici_yap(ad)
        t = time.perf_counter(); c.yukle(); yuk = time.perf_counter() - t
        c.cevir(veriler[0][1])  # ısınma
        sure, hata, kelime, ham = [], 0, 0, []
        for p, s, ref in veriler:
            t = time.perf_counter()
            metin = c.cevir(s)
            sure.append(time.perf_counter() - t)
            satir = {"dosya": p.name, "sn": len(s) / 16000, "sure": sure[-1], "metin": metin}
            if ref:
                e, n = wer(ref, metin)
                hata, kelime = hata + e, kelime + n
                satir.update(ref=ref, hata=e, kelime=n)
            ham.append(satir)
        print(f"-- {ad} (yükleme {yuk:.1f} sn)")
        r = {"sure": ozet(f"  {ad} çeviri süresi", sure), "ham": ham}
        if kelime:
            r["wer"] = hata / kelime
            print(f"  {ad} kelime hata oranı (WER): %{100 * hata / kelime:.1f}  ({hata}/{kelime})")
        sonuc[ad] = r
    kaydet("stt", sonuc)
    return sonuc


def sonlanma(klasor: str):
    """Her wav'ı gerçek zamanlı karelerle Dinleyici'ye verir; konuşmanın gerçek sonu (enerji) ile
    Dinleyici'nin 'bitti' dediği an arasındaki farkı ölçer (gerçek zaman beklenmeden, kare sayısıyla)."""
    import ses
    sonuc = []
    for p, s, _ in wavlar(klasor):
        s = np.concatenate([np.zeros(16000, np.float32), s, np.zeros(int(16000 * 2.5), np.float32)])
        biten = {}
        d = ses.Dinleyici(lambda: None, lambda v: None, lambda a: biten.setdefault("k", kare_no))
        d.acik.set()
        d.on_basla = lambda: None
        kare_no = 0
        kareler = s[: len(s) // ses.KARE * ses.KARE].reshape(-1, ses.KARE)
        rms = np.sqrt((kareler ** 2).mean(axis=1))
        for kare_no, k in enumerate(kareler):
            d._geri(k[:, None], None, None, None)
            if "k" in biten:
                break
        esik = max(d.taban * 4.0, 0.005)
        konusma = np.nonzero(rms > esik)[0]
        if "k" not in biten or not len(konusma):
            continue
        gercek_son = konusma[konusma < biten["k"]].max() + 1
        sonuc.append((biten["k"] + 1 - gercek_son) * ses.KARE / 16000)
    r = ozet(f"konuşma sonu → algılandı (sessizlik {ses.SESSIZLIK_SN} sn)", sonuc)
    kaydet("sonlanma", r)


def uctan(klasor: str, arka: str = "dml", n: int = 0, gorev_sabit: str | None = "Başlat menüsünü aç."):
    """Uçtan uca (kuru mod): wav gerçek zamanlı Dinleyici'ye akar → konuşma sonu → (erken) STT ∥ ekran yakalama
    → hazır oturuma görev → ilk metin / ilk eylem. Görev metni sabit tutulur ki model süresi karşılaştırılabilsin."""
    import ses
    import claude_kopru as kopru
    from ajan import Ajan
    aj = Ajan(log=lambda m: None, kuru=True, api=False); aj.jpeg = True; aj.ekran()
    c = ses.cevirici_yap(arka); c.yukle()
    udp = UDPDinle()
    o = kopru.oturum(True); o.isit()
    veriler = list(wavlar(klasor))
    if n:
        veriler = (veriler * (n // len(veriler) + 1))[:n]
    time.sleep(8)
    sonuc = []
    for p, sesv, ref in veriler:
        olay = {}
        bitti = threading.Event()
        erken = {}

        def on_erken(k, no):
            ev = threading.Event(); erken[no] = (ev, [None])
            erken[no][1][0] = c.cevir(k); ev.set()

        def on_bitti(k):
            olay["karar"] = time.perf_counter()
            ekr = {}
            th = threading.Thread(target=lambda: ekr.setdefault("b", aj.ekran())); th.start()
            e = erken.get(d.erken_gecerli) if d.erken_gecerli else None
            if e and e[0].wait(30):
                olay["metin"], olay["erken"] = e[1][0], True
            else:
                olay["metin"] = c.cevir(k)
            olay["stt"] = time.perf_counter()
            th.join()
            olay["ekran_hazir"] = time.perf_counter()
            udp.olaylar.clear()
            o.calistir(gorev_sabit or olay["metin"], lambda m: None, ekran_jpeg_b64=ekr["b"])
            olay["model"] = dict(o.olcum)
            ey = next((x for x in udp.olaylar if x.get("tip") in EYLEM), None)
            olay["eylem_duvar"] = ey["t"] if ey else None
            bitti.set()

        d = ses.Dinleyici(lambda: None, lambda v: None, on_bitti, on_erken=on_erken if arka == "dml" else None)
        d.acik.set()
        akis = np.concatenate([np.zeros(8000, np.float32), sesv, np.zeros(16000 * 3, np.float32)])
        kareler = akis[: len(akis) // ses.KARE * ses.KARE].reshape(-1, ses.KARE)
        t0 = time.perf_counter()
        for i, k in enumerate(kareler):  # gerçek zaman
            hedef = t0 + i * 0.03
            while time.perf_counter() < hedef:
                time.sleep(0.001)
            d._geri(k[:, None], None, None, None)
            if "karar" in olay:
                break
        bitti.wait(120)
        m = olay["model"]
        son = d.son_kare_t
        eylem = (olay["eylem_duvar"] - m["gonder_duvar"] + m["gonder"]) if olay.get("eylem_duvar") else None
        r = {"dosya": p.name, "metin": olay.get("metin"), "erken": olay.get("erken", False),
             "sonlanma": olay["karar"] - son, "stt": olay["stt"] - olay["karar"],
             "ekran_bekleme": olay["ekran_hazir"] - olay["stt"],
             "model_ilk_arac": m.get("ilk_arac", m["gonder"]) - m["gonder"] if m.get("ilk_arac") else None,
             "model_ilk_metin": m["ilk_metin"] - m["gonder"] if m.get("ilk_metin") else None,
             "model_ilk_eylem": (eylem - m["gonder"]) if eylem else None,
             "son_kararli_metin": olay["stt"] - son,
             "son_ilk_gorunur": min(x for x in (m.get("ilk_metin"), m.get("ilk_arac"), eylem) if x) - son,
             "son_ilk_eylem": (eylem - son) if eylem else None}
        sonuc.append(r)
        print(f"  {p.name}: sonlanma {r['sonlanma']:.2f}  stt {r['stt']:.2f}{' (erken)' if r['erken'] else ''}  "
              f"model→eylem {r['model_ilk_eylem'] or 0:.2f} (ilk olay {(m.get('ilk_olay') or m['gonder']) - m['gonder']:.2f}, {m.get('ilk_arac_adi')}, {len(m.get('cagrilar', []))} çağrı)  SÖZ SONU→EYLEM {r['son_ilk_eylem'] or 0:.2f} sn  “{(r['metin'] or '')[:40]}”")
        time.sleep(7)
    o.kapat()
    ad = lambda k: [x[k] for x in sonuc]
    print(f"-- uçtan uca, STT={arka}")
    rr = {"arka": arka,
          "sonlanma": ozet("konuşma sonu → bitti kararı", ad("sonlanma")),
          "stt": ozet("bitti kararı → kararlı metin (STT)", ad("stt")),
          "son_kararli_metin": ozet("KONUŞMA SONU → KARARLI METİN", ad("son_kararli_metin")),
          "ekran_bekleme": ozet("STT sonrası ekran için bekleme", ad("ekran_bekleme")),
          "model_ilk_arac": ozet("gönder → ilk araç (model)", ad("model_ilk_arac")),
          "model_ilk_eylem": ozet("gönder → ilk eylem (model+MCP)", ad("model_ilk_eylem")),
          "son_ilk_gorunur": ozet("KONUŞMA SONU → İLK GÖRÜNÜR YANIT", ad("son_ilk_gorunur")),
          "son_ilk_eylem": ozet("KONUŞMA SONU → İLK EYLEM", ad("son_ilk_eylem")),
          "ham": sonuc}
    kaydet(f"uctan-{arka}", rr)


SPEK_NOT = ("\n\n(Bu görev KONUŞMA SÜRERKEN ara tanıyıcıdan alındı; kaba bir taslak, kelimeler yanlış duyulmuş olabilir. "
            "Kesin metin ilk eylem aracının sonucunda bildirilecek; eylemler o ana kadar bekletilir. Hemen ilk adımı planlayıp çağır.)")
SES_NOT = ("\n\n(Bu görev sesli komuttan yazıya çevrildi; duyma hataları olabilir. Küçük yazım hatalarını düzelt; ama ne "
           "istendiği belirsizse ekrandan tahmin edip uygulama, kullaniciya_sor ile sor.)")


def _onden_kos(sesv, spek: bool, arka: str, c, ara, aj, udp, kopru, on=None):
    """Bir kaydı gerçek zamanlı akıtır. spek=False: eski yol (kesin metin gelince gönder).
    spek=True: ilk duraklamada Vosk ara yazısıyla önden gönder, kesin metinde kapıyı aç."""
    import ses
    import uia
    olay, st, erken, ekr = {}, {"spek": None}, {}, {}
    bitti = threading.Event()
    o = kopru.sec(True)

    def gonder(metin, kapi):
        udp.olaylar.clear()
        olay["gonder"], olay["gonder_duvar"] = time.perf_counter(), time.time()
        th = threading.Thread(target=lambda: o.calistir(metin, lambda m: olay.setdefault("log", []).append(m),
                                                        ekran_jpeg_b64=ekr.get("b"), kapi=kapi), daemon=True)
        th.start()
        olay["th"] = th

    def on_basla():
        ekr["b"] = aj.ekran()  # konuşma başlarken ekran

    def taslak(k, no):
        t = time.perf_counter()
        v = on.cevir(k) if on else (ara.metin or "").strip()
        olay["taslak_sure"] = time.perf_counter() - t
        if d.erken_gecerli != no or "karar_once" in olay or st["spek"] is not None:
            return  # konuşma sürdü ya da kesin metin önce geldi
        uy, g = ses.uyandirma_ayir(v)
        g = g if uy else v
        if len(g.split()) >= 2:
            st["spek"] = g
            olay["spek_ara"] = v
            olay["spek_t"] = time.perf_counter()
            gonder(g + SPEK_NOT, True)

    def on_erken(k, no):
        if spek and st["spek"] is None:
            threading.Thread(target=taslak, args=(k, no), daemon=True).start()
        if arka == "dml":
            ev = threading.Event(); erken[no] = (ev, [None])
            erken[no][1][0] = c.cevir(k); ev.set()

    def on_bitti(k):
        olay["karar"] = time.perf_counter()
        e = erken.get(d.erken_gecerli) if d.erken_gecerli else None
        if e and e[0].wait(30):
            metin = e[1][0]
        else:
            metin = c.cevir(k)
        olay["stt"] = time.perf_counter()
        olay["karar_once"] = True
        uy, g = ses.uyandirma_ayir(metin)
        g = g if uy else metin.strip()
        olay["gorev"] = g
        if st["spek"]:
            olay["degisti"] = uia.benzerlik(st["spek"], g) < 0.9
            kopru.KESIN.write_text(json.dumps({"metin": g, "degisti": olay["degisti"]}, ensure_ascii=False), encoding="utf-8")
            kopru.KAPI.unlink(missing_ok=True)
        else:
            gonder(g + SES_NOT, False)
        bitti.set()

    d = ses.Dinleyici(on_basla, lambda v: None, on_bitti, on_kare=ara.kare, on_erken=on_erken)
    d.acik.set()
    akis = np.concatenate([np.zeros(8000, np.float32), sesv, np.zeros(16000 * 3, np.float32)])
    kareler = akis[: len(akis) // ses.KARE * ses.KARE].reshape(-1, ses.KARE)
    t0 = time.perf_counter()
    for i, k in enumerate(kareler):  # gerçek zaman
        while time.perf_counter() < t0 + i * 0.03:
            time.sleep(0.001)
        d._geri(k[:, None], None, None, None)
        if "karar" in olay:
            break
    bitti.wait(120)
    son_t = time.time() + 45
    ey = None
    while time.time() < son_t and olay.get("th") and olay["th"].is_alive():
        for x in list(udp.olaylar):
            if x.get("tip") == "soru" and x.get("port") and not x.get("_cvp"):  # soruya boş cevap: görev biter
                x["_cvp"] = True
                socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(b"", ("127.0.0.1", x["port"]))
        ey = next((x for x in udp.olaylar if x.get("tip") in EYLEM), None)
        if ey:
            break
        time.sleep(0.02)
    kopru.durdur(o.p)  # ilk eylem görüldü: gerisi ölçülmüyor, limit harcanmasın
    if olay.get("th"):
        olay["th"].join(30)
    kopru.KAPI.unlink(missing_ok=True)
    son = d.son_kare_t
    eylem = (ey["t"] - olay["gonder_duvar"] + olay["gonder"]) if (ey and olay.get("gonder")) else None
    return {"spek": spek, "gorev": olay.get("gorev"), "ara": olay.get("spek_ara"), "onden": bool(st["spek"]),
            "degisti": olay.get("degisti"), "stt": olay["stt"] - son, "taslak_sure": olay.get("taslak_sure"),
            "gonder_onceki": (olay["gonder"] - son) if olay.get("gonder") else None,
            "ilk_eylem_adi": (ey or {}).get("tip"), "son_ilk_eylem": (eylem - son) if eylem else None,
            "log": olay.get("log", [])[:6]}


def onden(klasor: str, arka: str = "dml", n: int = 0, taslak: str = "whisper"):
    """Eski yol ile konuşurken önden gönderimi aynı kayıtlarda karşılaştırır (kuru mod, gerçek görev metni)."""
    import ses
    import claude_kopru as kopru
    from ajan import Ajan
    kopru.HAVUZ = 2
    kopru.isit(True)
    aj = Ajan(log=lambda m: None, kuru=True, api=False); aj.jpeg = True; aj.ekran()
    c = ses.cevirici_yap(arka); c.yukle()
    ara = ses.AraTanima(lambda m: None)
    on = ses.OnCevirici() if taslak == "whisper" else None
    if on:
        on.cevir(next(wavlar(klasor))[1])  # yükle + ısın
    udp = UDPDinle()
    veriler = [v for v in wavlar(klasor) if not (v[2] and len(_norm(v[2])) <= 2)]  # "Dur." gibi görev olmayanlar hariç
    if n:
        veriler = veriler[:n]
    c.cevir(veriler[0][1])  # ısınma
    time.sleep(12)
    sonuc = []
    for i, (p, sesv, ref) in enumerate(veriler):
        for spek in ((False, True) if i % 2 == 0 else (True, False)):
            r = _onden_kos(sesv, spek, arka, c, ara, aj, udp, kopru, on)
            r["dosya"] = p.name
            sonuc.append(r)
            print(f"  {p.name} {'ÖNDEN' if spek else 'eski '}: söz sonu→eylem "
                  f"{r['son_ilk_eylem'] if r['son_ilk_eylem'] is not None else float('nan'):5.2f} sn  "
                  f"(stt {r['stt']:.2f}, gönderim {r['gonder_onceki'] or 0:+.2f}, {r['ilk_eylem_adi']})"
                  + (f"  taslak {r['taslak_sure'] or 0:.2f}s “{(r['ara'] or '')[:30]}” {'DÜZELTİLDİ' if r['degisti'] else 'aynı'}" if r["onden"] else "")
                  + f"  “{(r['gorev'] or '')[:35]}”", flush=True)
            time.sleep(6)
    kopru.kapat_hepsi()
    print(f"-- eski yol vs önden gönderim, STT={arka}")
    rr = {}
    for ad_, f in (("eski", lambda r: not r["spek"]), ("onden", lambda r: r["spek"] and r["onden"])):
        rr[ad_] = ozet(f"{ad_:6} KONUŞMA SONU → İLK EYLEM", [r["son_ilk_eylem"] for r in sonuc if f(r)])
    on = [r for r in sonuc if r["spek"]]
    rr["onden_oran"] = sum(r["onden"] for r in on) / max(1, len(on))
    rr["duzeltme_oran"] = sum(bool(r["degisti"]) for r in on if r["onden"]) / max(1, sum(r["onden"] for r in on))
    print(f"önden gönderilebilen: %{100 * rr['onden_oran']:.0f}   kesin metinle düzeltilen: %{100 * rr['duzeltme_oran']:.0f}")
    rr["ham"] = sonuc
    kaydet(f"onden-{taslak}-{arka}", rr)


if __name__ == "__main__":
    a = sys.argv[1:]
    k = a[0] if a else ""
    if k == "ekran":
        ekran(int(a[1]) if len(a) > 1 else 30)
    elif k == "refleks":
        refleks(int(a[1]) if len(a) > 1 else 20)
    elif k == "model":
        model(int(a[1]) if len(a) > 1 else 5)
    elif k == "ekran_eylem":
        ekran_eylem(int(a[1]) if len(a) > 1 else 5, gercek="gercek" in a)
    elif k == "stt":
        stt(a[1], a[2:] or ["cpu"])
    elif k == "uctan":
        uctan(a[1], a[2] if len(a) > 2 else "dml", int(a[3]) if len(a) > 3 else 0)
    elif k == "onden":
        onden(a[1], a[2] if len(a) > 2 else "dml", int(a[3]) if len(a) > 3 else 0, a[4] if len(a) > 4 else "whisper")
    elif k == "sonlanma":
        sonlanma(a[1])
    else:
        print(__doc__)
