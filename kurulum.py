"""İlk açılış kurulumu: bağlantı (Anthropic API anahtarı ya da Claude Code girişi) ve isteğe bağlı ses tanıtma.
ayarlar.json yoksa (ya da --kurulum verilirse) açılır. Sonuç ayarlar.json'a yazılır."""
from __future__ import annotations

import re
import subprocess
import threading
import tkinter as tk
from pathlib import Path

import ayarlar
import claude_kopru as kopru

try:
    import ses
except Exception:  # ses paketleri yoksa ses adımı atlanır
    ses = None

ZEMIN, KUTU, YAZI, SOLUK, YESIL, KIRMIZI, MAVI = "#131316", "#202025", "#ededf0", "#8a8a94", "#7fd48b", "#ff7a8a", "#e0703f"
KUTU_ACIK = "#2a2a30"
CUMLELER = ["DeepDive, Not Defteri'ni aç.", "DeepDive, sesi biraz kıs.", "DeepDive, dur."]
KURULUM_KOMUTU = "irm https://claude.ai/install.ps1 | iex"


def gerekli() -> bool:
    return not ayarlar.var()


def _claude_var() -> bool:
    return Path(kopru.claude_yolu()).exists()


class Sihirbaz:
    def __init__(self):
        self.tamam = False
        self.sonuc: dict = {"ses": ses is not None}
        r = self.r = tk.Tk()
        r.title("DeepDive · kurulum")
        r.geometry("660x520+300+160")
        r.configure(bg=ZEMIN)
        r.resizable(False, False)
        try:
            r.iconbitmap(str(Path(__file__).parent / "deepdive.ico"))
        except Exception:
            pass
        self.F = ("Segoe UI", 11)
        self.FB = ("Segoe UI Semibold", 17)
        self.sayfa = tk.Frame(r, bg=ZEMIN)
        self.sayfa.pack(fill="both", expand=True, padx=28, pady=22)
        self._baglanti_sayfasi()

    # ---------- yardımcılar ----------
    def _temizle(self):
        for w in self.sayfa.winfo_children():
            w.destroy()

    def _etiket(self, metin, renk=YAZI, font=None, **k):
        l = tk.Label(self.sayfa, text=metin, fg=renk, bg=ZEMIN, font=font or self.F, justify="left",
                     wraplength=580, anchor="w")
        l.pack(fill="x", **k)
        return l

    def _dugme(self, ebeveyn, metin, komut, ana=False):
        b = tk.Button(ebeveyn, text=metin, command=komut, font=("Segoe UI Semibold", 10), relief="flat", bd=0,
                      cursor="hand2", bg=MAVI if ana else KUTU, fg="#ffffff" if ana else YAZI,
                      activebackground="#f08550" if ana else KUTU_ACIK, activeforeground="#ffffff" if ana else YAZI,
                      disabledforeground=SOLUK, padx=18, pady=7)
        normal = b.cget("bg")
        b.bind("<Enter>", lambda e: b.config(bg="#f08550" if ana else KUTU_ACIK))
        b.bind("<Leave>", lambda e: b.config(bg=normal))
        return b

    def _sonra(self, fn):  # iş parçacığından Tk'ye güvenli geçiş
        self.r.after(0, fn)

    # ---------- 1. bağlantı ----------
    def _baglanti_sayfasi(self):
        self._temizle()
        bas = tk.Frame(self.sayfa, bg=ZEMIN)
        bas.pack(fill="x", pady=(0, 10))
        try:
            import logo
            self._logo = logo.logo_resmi(48)
            tk.Label(bas, image=self._logo, bg=ZEMIN).pack(side="left", padx=(0, 12))
        except Exception:
            pass
        tk.Label(bas, text="DeepDive'a hoş geldin", fg=YAZI, bg=ZEMIN, font=("Segoe UI Semibold", 18)).pack(side="left")
        self._etiket("DeepDive, ekranını görüp senin yerine fare ve klavyeyi kullanır. Çalışması için "
                     "bilgisayarında Claude Code kurulu olmalı ve bir yapay zekâ bağlantısı seçmelisin.", SOLUK, pady=(0, 14))
        self.secim = tk.StringVar(value="api")
        ortak = dict(variable=self.secim, bg=ZEMIN, fg=YAZI, selectcolor=KUTU, activebackground=ZEMIN,
                     activeforeground=YAZI, font=("Segoe UI", 11, "bold"), anchor="w")
        tk.Radiobutton(self.sayfa, text="Anthropic API anahtarı (önerilen)", value="api", **ortak).pack(fill="x")
        self.anahtar = tk.Entry(self.sayfa, show="•", font=self.F, bg=KUTU, fg=YAZI, insertbackground=MAVI, relief="flat",
                               highlightthickness=1, highlightbackground=KUTU_ACIK, highlightcolor=MAVI)
        self.anahtar.pack(fill="x", padx=(26, 0), pady=6, ipady=7)
        self.anahtar.bind("<FocusIn>", lambda e: self.secim.set("api"))
        self._etiket("console.anthropic.com → API Keys. Anahtar bu bilgisayarda Windows şifrelemesiyle saklanır; "
                     "kullanım ücreti senin hesabına yazılır.", SOLUK, font=("Segoe UI", 9), padx=(26, 0), pady=(0, 12))
        tk.Radiobutton(self.sayfa, text="Claude Code girişim (kendi Claude aboneliğim)", value="abonelik",
                       **ortak).pack(fill="x")
        self._etiket("Claude Code'a kendi hesabınla giriş yapmış olmalısın. Aboneliğin bu tür araçlarla kullanımı "
                     "Anthropic koşullarına tabidir; koşullara uymak senin sorumluluğundadır.", SOLUK,
                     font=("Segoe UI", 9), padx=(26, 0))
        satir = tk.Frame(self.sayfa, bg=ZEMIN)
        satir.pack(fill="x", padx=(26, 0), pady=(4, 0))
        self.giris_d = self._dugme(satir, "Claude ile giriş yap", self._giris_ac)
        self.giris_d.pack(side="left")
        self.giris_etiket = tk.Label(satir, text="Giriş durumu denetleniyor…", fg=SOLUK, bg=ZEMIN, font=("Segoe UI", 9))
        self.giris_etiket.pack(side="left", padx=12)
        self.durum = self._etiket("", SOLUK, pady=(14, 0))
        self._giris_kontrol(lambda d: d.get("loggedIn") and not self.anahtar.get() and self.secim.set("abonelik"))
        alt = tk.Frame(self.sayfa, bg=ZEMIN)
        alt.pack(side="bottom", fill="x")
        self.devam = self._dugme(alt, "Devam", self._baglanti_dene, ana=True)
        self.devam.pack(side="right")
        self.anahtar.focus_set()
        self.r.bind("<Return>", lambda e: self._baglanti_dene())

    # ---------- Claude Code girişi (claude auth login / status) ----------
    def _giris_yazisi(self, d: dict) -> tuple[str, str]:
        if d.get("loggedIn"):
            plan = d.get("subscriptionType") or d.get("planTier") or d.get("authMethod") or ""
            kim = d.get("email") or "hesabın"
            return f"✓ Giriş yapıldı: {kim}" + (f" · {plan}" if plan else ""), YESIL
        return "Henüz giriş yapılmadı.", SOLUK

    def _giris_kontrol(self, sonra=None):
        """Arka planda `claude auth status` sorar, sonucu etikete yazar."""
        def is_():
            d = kopru.giris_durumu() if _claude_var() else {"loggedIn": False}
            self._sonra(lambda: self._giris_goster(d, sonra))
        threading.Thread(target=is_, daemon=True).start()

    def _giris_goster(self, d, sonra=None):
        self.giris = d
        if getattr(self, "giris_etiket", None) and self.giris_etiket.winfo_exists():
            metin, renk = self._giris_yazisi(d)
            self.giris_etiket.config(text=metin, fg=renk)
            if d.get("loggedIn") and getattr(self, "giris_d", None):
                self.giris_d.config(text="Başka hesapla giriş yap")
        if sonra:
            sonra(d)

    def _giris_ac(self):
        self.secim.set("abonelik")
        if not _claude_var():
            return self._claude_yok()
        try:
            p = kopru.giris_baslat()
        except Exception as e:
            return self.durum.config(text=f"Giriş başlatılamadı: {e}", fg=KIRMIZI)
        self.giris_d.config(state="disabled")
        self.durum.config(text="Tarayıcıda Anthropic giriş sayfası açıldı. Girişi onayla; burası kendiliğinden güncellenir.",
                          fg=SOLUK)

        def bekle():
            try:
                p.wait(timeout=600)
            except Exception:
                p.kill()
            d = kopru.giris_durumu()
            self._sonra(lambda: self._giris_bitti(d))
        threading.Thread(target=bekle, daemon=True).start()

    def _giris_bitti(self, d):
        self.giris_d.config(state="normal")
        self._giris_goster(d)
        if d.get("loggedIn"):
            self.durum.config(text="Hazır. Devam'a bas.", fg=YESIL)
        else:
            self.durum.config(text="Giriş tamamlanmadı. Tekrar dene.", fg=KIRMIZI)

    def _claude_yok(self):
        self.durum.config(fg=KIRMIZI, text="Claude Code bulunamadı. PowerShell'de şunu çalıştırıp DeepDive'ı yeniden aç:\n"
                                           + KURULUM_KOMUTU)

    def _baglanti_dene(self):
        if not _claude_var():
            return self._claude_yok()
        if self.secim.get() == "abonelik":
            def karar(d):
                if not d.get("loggedIn"):
                    return self.durum.config(text="Önce “Claude ile giriş yap” ile giriş yapmalısın.", fg=KIRMIZI)
                self.sonuc.update(baglanti="abonelik", api_anahtari=None)
                self._ses_sayfasi()
            self.durum.config(text="Giriş durumu denetleniyor…", fg=SOLUK)
            return self._giris_kontrol(karar)
        k = self.anahtar.get().strip()
        if not k.startswith("sk-"):
            return self.durum.config(text="Geçerli bir API anahtarı yapıştır (sk-ant-… ile başlar).", fg=KIRMIZI)
        self.devam.config(state="disabled")
        self.durum.config(text="Anahtar deneniyor…", fg=SOLUK)

        def dene():
            try:
                import anthropic
                anthropic.Anthropic(api_key=k, max_retries=0, timeout=15).models.list(limit=1)
                hata = None
            except Exception as e:
                hata = str(e)[:160]
            self._sonra(lambda: self._anahtar_sonucu(k, hata))

        threading.Thread(target=dene, daemon=True).start()

    def _anahtar_sonucu(self, k, hata):
        self.devam.config(state="normal")
        if hata:
            return self.durum.config(text=f"Anahtar doğrulanamadı: {hata}", fg=KIRMIZI)
        self.sonuc.update(baglanti="api", api_anahtari=ayarlar.sifrele(k))
        self._ses_sayfasi()

    # ---------- 2. ses ----------
    def _ses_sayfasi(self):
        self._temizle()
        self.r.unbind("<Return>")
        self._etiket("Sesli komut", font=self.FB, pady=(0, 6))
        if ses is None:
            self._etiket("Ses paketleri kurulu olmadığı için sesli komut kapalı. Yazarak kullanabilirsin.", SOLUK)
            self.sonuc["ses"] = False
            return self._alt_dugmeler(kaydet=False)
        self.ses_acik = tk.BooleanVar(value=True)
        tk.Checkbutton(self.sayfa, text="Mikrofonu dinle: “DeepDive, …” dediğimde komut al", variable=self.ses_acik,
                       bg=ZEMIN, fg=YAZI, selectcolor=KUTU, activebackground=ZEMIN, activeforeground=YAZI,
                       font=("Segoe UI", 11, "bold"), anchor="w").pack(fill="x")
        self._etiket("Ses yalnız bu bilgisayarda yazıya çevrilir, hiçbir yere gönderilmez. "
                     "Sağ tık 🎙 ile istediğin zaman kapatabilirsin.", SOLUK, font=("Segoe UI", 9), padx=(26, 0), pady=(0, 16))
        self._etiket("Sesini tanıt (önerilir, ~30 sn)", font=("Segoe UI", 12, "bold"))
        self._etiket("3 kısa cümle okursun. Mikrofon seviyen ve “DeepDive” sözünü senin sesinden nasıl duyduğu "
                     "kaydedilir; böylece seni daha iyi anlar. Kayıtlar saklanmaz, yalnız bu ayarlar kalır.", SOLUK)
        self.cumle = self._etiket("", YAZI, font=("Segoe UI", 17, "bold"), pady=(16, 4))
        self.durum = self._etiket("", SOLUK)
        self._alt_dugmeler(kaydet=True)

    def _alt_dugmeler(self, kaydet: bool):
        alt = tk.Frame(self.sayfa, bg=ZEMIN)
        alt.pack(side="bottom", fill="x")
        self.bitir_d = self._dugme(alt, "Bitir", self._bitir, ana=not kaydet)
        self.bitir_d.pack(side="right")
        if kaydet:
            self.kaydet_d = self._dugme(alt, "Sesimi kaydet", self._kayit_basla, ana=True)
            self.kaydet_d.pack(side="right", padx=8)

    def _kayit_basla(self):
        self.kaydet_d.config(state="disabled")
        self.bitir_d.config(text="Atla")
        self.kayitlar: list = []
        self.cevirici = ses.cevirici_yap()
        self.cevirici.arka_planda_yukle()  # model kayıt sürerken yüklensin
        try:
            self.dinleyici = ses.Dinleyici(on_basla=lambda: self._sonra(lambda: self.durum.config(text="Kaydediyor…", fg=KIRMIZI)),
                                           on_seviye=lambda v: None, on_bitti=self._cumle_bitti, sessizlik_sn=0.9)
            self.dinleyici.baslat()
        except Exception as e:
            self.durum.config(text=f"Mikrofon açılamadı: {e}", fg=KIRMIZI)
            return
        self._siradaki()

    def _siradaki(self):
        n = len(self.kayitlar)
        if n >= len(CUMLELER):
            self.dinleyici.acik.clear()
            self.cumle.config(text="")
            self.durum.config(text="Yazıya çevriliyor… (ilk seferde ses modeli indirilir, birkaç dakika sürebilir)", fg=SOLUK)
            return threading.Thread(target=self._cozumle, daemon=True).start()
        self.cumle.config(text=CUMLELER[n])
        self.durum.config(text=f"{n + 1}/{len(CUMLELER)} — normal sesinle oku, susunca geçer", fg=YESIL)
        self.dinleyici.acik.set()

    def _cumle_bitti(self, kayit):
        if len(kayit) < 16000 * 0.4:
            return
        self.dinleyici.acik.clear()
        self.kayitlar.append(kayit)
        self._sonra(lambda: self.r.after(500, self._siradaki))

    def _cozumle(self):
        taban = float(self.dinleyici.taban)
        self.dinleyici.kapat()
        self.cevirici.hazir.wait()
        ekler, duyulan = [], []
        for k in self.kayitlar:
            try:
                metin = self.cevirici.cevir(k)
            except Exception:
                continue
            duyulan.append(metin)
            if ses.uyandirma_ayir(metin)[0]:
                continue
            m = re.match(r"^\W*([^,.!?:;]{2,25}?)\s*[,.!?:;]", metin) or re.match(r"^\W*(\S+(?:\s+\S+)?)", metin)
            if m and (e := m.group(1).strip().lower()) not in ekler:
                ekler.append(e)
        self.sonuc.update(ses_taban=round(taban, 5), uyandirma_ekleri=ekler)
        self._sonra(lambda: self._kayit_sonucu(duyulan, ekler))

    def _kayit_sonucu(self, duyulan, ekler):
        self.cumle.config(text="Tamam ✓", fg=YESIL)
        satirlar = "\n".join(f"• {d}" for d in duyulan) or "(hiçbir şey anlaşılamadı)"
        not_ = (f"\nSesinden öğrenilen uyandırma sözleri: {', '.join(ekler)}" if ekler
                else "\n“DeepDive” sözünü zaten doğru duyuyor.")
        self.durum.config(text=f"Duyduklarım:\n{satirlar}{not_}", fg=SOLUK)
        self.bitir_d.config(text="Bitir", bg=MAVI, fg=ZEMIN)

    def _bitir(self):
        if getattr(self, "dinleyici", None):
            self.dinleyici.kapat()
        if ses is not None and hasattr(self, "ses_acik"):
            self.sonuc["ses"] = bool(self.ses_acik.get())
        ayarlar.yaz({**ayarlar.oku(), **self.sonuc, "kurulum_tamam": True})
        self.tamam = True
        self.r.destroy()


def calistir() -> bool:
    """Kurulumu gösterir; tamamlanırsa True."""
    s = Sihirbaz()
    s.r.mainloop()
    return s.tamam


if __name__ == "__main__":
    calistir()
