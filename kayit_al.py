"""Doğruluk ölçümü için kendi sesinle test kaydı: ekrandaki cümleyi oku, susunca kaydedilir, sıradakine geçer.
Kayıtlar yalnız bu bilgisayarda kalır: kayitlar/test-ses/NN.wav + NN.txt (okunan cümle).
Sonra:  python olcum.py stt kayitlar/test-ses cpu cpu1 dml   ve   python olcum.py sonlanma kayitlar/test-ses"""
from __future__ import annotations

import sys
import threading
import tkinter as tk
from pathlib import Path

import numpy as np

import ses

CUMLELER = [
    "DeepDive, Not Defteri'ni aç ve selamlar yaz.",
    "DeepDive, Chrome'daki bütün sekmeleri kapat.",
    "DeepDive, masaüstündeki rapor dosyasını aç.",
    "DeepDive, YouTube'da Barış Manço şarkılarını ara.",
    "DeepDive, bu pencereyi küçült.",
    "DeepDive, Excel'de yeni bir sayfa oluştur ve başlığa satış tablosu yaz.",
    "DeepDive, indirilenler klasörünü aç.",
    "DeepDive, sesi biraz kıs.",
    "DeepDive, WhatsApp'ta annemin mesajını aç ama cevap yazma.",
    "DeepDive, ekrandaki kırmızı düğmeye tıkla.",
    "DeepDive, dosyayı masaüstüne kaydet ve kapat.",
    "DeepDive, Word belgesindeki ilk paragrafı kalın yap.",
    "DeepDive, hava durumunu Google'da ara.",
    "DeepDive, sayfayı aşağı kaydır.",
    "Dur.",
    "DeepDive, dur.",
    "DeepDive, son açtığım dosyayı bul ve göster.",
    "DeepDive, takvime yarın saat üçte toplantı ekle ama kaydetmeden önce bana sor.",
    "DeepDive, şu yazıyı İngilizceye çevirip altına yaz.",
    "DeepDive, ekran parlaklığını artır.",
]

HEDEF = ses.KOK / "kayitlar" / "test-ses"


def main():
    HEDEF.mkdir(parents=True, exist_ok=True)
    r = tk.Tk()
    r.title("DeepDive · test kaydı")
    r.geometry("760x260+200+200")
    r.attributes("-topmost", True)
    r.configure(bg="#15171c")
    bilgi = tk.Label(r, fg="#7d8492", bg="#15171c", font=("Segoe UI", 11))
    bilgi.pack(pady=(24, 6))
    cumle = tk.Label(r, fg="#e6e8ee", bg="#15171c", font=("Segoe UI", 18, "bold"), wraplength=700)
    cumle.pack(pady=10)
    durum = tk.Label(r, fg="#7fd48b", bg="#15171c", font=("Segoe UI", 11))
    durum.pack(pady=6)
    i = [int(sys.argv[1]) if len(sys.argv) > 1 else 0]
    import queue
    q: queue.Queue = queue.Queue()  # ses iş parçacığından Tk'ye güvenli geçiş

    def pompa():
        while not q.empty():
            q.get()()
        r.after(40, pompa)

    def goster():
        if i[0] >= len(CUMLELER):
            cumle.config(text="Bitti, teşekkürler! Pencereyi kapatabilirsin.")
            bilgi.config(text=f"{len(CUMLELER)} kayıt: {HEDEF}")
            d.acik.clear()
            return
        bilgi.config(text=f"{i[0] + 1}/{len(CUMLELER)} — normal hızında oku; susunca kaydedilir")
        cumle.config(text=CUMLELER[i[0]])
        durum.config(text="Dinliyorum…", fg="#7fd48b")
        d.acik.set()

    def bitti(kayit: np.ndarray):
        if len(kayit) < 16000 * 0.3:
            return
        d.acik.clear()
        n = i[0]
        ses.kaydet_wav(kayit, f"{n + 1:02d}")
        (HEDEF / f"{n + 1:02d}.txt").write_text(CUMLELER[n], encoding="utf-8")
        i[0] += 1
        q.put(lambda: durum.config(text="Kaydedildi ✓", fg="#86b4ff"))
        q.put(lambda: r.after(700, goster))

    global d
    d = ses.Dinleyici(on_basla=lambda: q.put(lambda: durum.config(text="Kaydediyor…", fg="#ff7a8a")),
                      on_seviye=lambda v: None, on_bitti=bitti, sessizlik_sn=1.0)
    # test kayıtları ayrı klasöre gitsin
    def kaydet(s, ad=None):
        import wave
        p = HEDEF / f"{ad}.wav"
        with wave.open(str(p), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
            w.writeframes((np.clip(s, -1, 1) * 32767).astype(np.int16).tobytes())
        return p
    ses.kaydet_wav = kaydet
    d.baslat()
    r.after(300, goster)
    pompa()
    r.protocol("WM_DELETE_WINDOW", lambda: (d.kapat(), r.destroy()))
    r.mainloop()


if __name__ == "__main__":
    main()
