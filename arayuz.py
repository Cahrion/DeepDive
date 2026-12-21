"""DeepDive — ekranın ortasında küçük komut kutusu; sesli modda canlı logo.
Ctrl+Space aç/kapa · Ctrl+Shift+Space sesli mod · Esc Esc durdur · Esc gizle. Görevler claude -p ile (API anahtarı ya da Claude Code girişi) çalışır."""
from __future__ import annotations

import os
import queue
import sys
import threading
import time
import tkinter as tk
import tkinter.font as tkfont

import keyboard

import json
import socket

import claude_kopru as kopru
import makro
import mudahale
import logo
import simgeler
import uia
from katman import Katman, ctypes, KIRMIZI as K_KIRMIZI, YESIL as K_YESIL, SARI as K_SARI

import ayarlar
import kurulum

try:
    import ses
except Exception as _e:  # ses paketleri yoksa sesli komut kapalı
    ses = None
    SES_HATA = str(_e)

import re
_EK_ON = "".join("|" + re.escape(e[:3]) for e in ayarlar.oku().get("uyandirma_ekleri", []) if len(e) >= 3)
UYAN = re.compile(r"^\W*(hey\s+)?(cl|kl|kıl|kol|gl|dip|deep|dib|tip|sky|skay" + _EK_ON + ")", re.I)  # Vosk ara yazısında uyandırma sözü
DUR = re.compile(r"\b(dur|durdur|dursun|yeter|iptal|bırak|stop)\b", re.I)
# sesli sohbetten çıkış sözleri (uia.katla ile Türkçe karakter/noktalama farkı yok sayılır)
CIKIS = re.compile(r"^(cikis( yap)?|cik|yaziya gec|yazili moda gec|sesli (moddan|sohbetten) cik|sohbeti (bitir|kapat)|"
                   r"sohbetten cik|bu kadar|gorusuruz|tamam bitti)$")
mudahale_EYLEM = {"left_click", "double_click", "triple_click", "right_click", "middle_click", "type", "key",
                  "scroll", "mouse_move", "left_click_drag"}
KISAYOL = "ctrl+space"
SES_KISAYOL = "ctrl+shift+space"  # bas ve konuş, susunca kendisi gönderir ("DeepDive" demeye gerek yok)
KATMAN_PORT = 47711
ENJEKTE = kopru.KOK / "enjekte.flag"
KAPI = kopru.KOK / "kapi.flag"
KESIN = kopru.KOK / "kesin-metin.txt"
SESLI = kopru.KOK / "sesli.flag"
ONDEN = os.environ.get("SKYDIVE_ONDEN", "0") == "1"        # önden gönderim (kısa pencereli Whisper ile kazancı kalmadı)

# ---- palet ----
SAYDAM = "#010203"
ZEMIN = "#131316"
KENAR = "#2a2a30"
ALAN = "#1b1b1f"
ALAN_ODAK = "#202025"
YAZI = "#ededf0"
SOLUK = "#8a8a94"
VURGU = "#7c9cff"
YESIL = "#7fd48b"
SARI = "#e8b86a"
KIRMIZI = "#ff7a8a"
MAVI = "#86b4ff"

GEN, YUK_KUCUK, YUK_BUYUK, R = 480, 56, 380, 27
VURGU = logo.TURUNCU


def font(aile_list, boy, kalin=False):
    mevcut = set(tkfont.families())
    aile = next((a for a in aile_list if a in mevcut), "Segoe UI")
    return (aile, boy, "bold" if kalin else "normal")


def yuvarlak(c: tk.Canvas, x0, y0, x1, y1, r, **kw):
    p = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1, x1 - r, y1,
         x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0]
    return c.create_polygon(p, smooth=True, splinesteps=24, **kw)


class Uygulama:
    def __init__(self, kuru: bool = False):
        self.kuru = kuru
        self.surec = None
        self.calisiyor = False
        self.q: queue.Queue = queue.Queue()
        self._son_esc = 0.0
        self._acik = False
        self._satir_var = False
        self.otomatik = True  # "DeepDive, ..." diye başlayan konuşmayı kendisi yakalar
        self.sohbet = False   # bir kez "DeepDive" denince açılır: "çıkış" denene kadar her cümle komut sayılır
        self._zorla = False
        self.cevirici = ses.cevirici_yap() if ses else None
        self.on_cevirici = ses.OnCevirici() if (ses and ONDEN) else None  # önden gönderim için hızlı taslak
        self.dinleyici = None
        self.ara = None             # akışlı ara transkript (Vosk)
        self.soru_port = None       # DeepDive bir soru sorduysa cevabın gideceği port
        self.olc: dict = {}         # bu görevin aşama süreleri
        self._ajan = None
        self.spek = None            # önden gönderilmiş (konuşma bitmeden) görev
        self._spek_kilit = threading.Lock()
        self._sesli_calisiyor = False
        self.bekci = mudahale.Bekci(lambda neden: self.q.put(("mudahale", neden)))

        r = self.root = tk.Tk()
        r.withdraw()
        r.overrideredirect(True)
        r.attributes("-topmost", True)
        r.configure(bg=SAYDAM)
        r.wm_attributes("-transparentcolor", SAYDAM)

        self.F_BASLIK = font(["Segoe UI Variable Display", "Segoe UI Semibold", "Segoe UI"], 11, True)
        self.F_GIRIS = font(["Segoe UI Variable Text", "Segoe UI"], 12)
        self.F_KUCUK = font(["Segoe UI Variable Text", "Segoe UI"], 9)
        self.F_GUNLUK = font(["Segoe UI Variable Text", "Segoe UI"], 10)
        self.F_MONO = font(["Cascadia Mono", "Cascadia Code", "Consolas"], 9)

        self.c = tk.Canvas(r, bg=SAYDAM, highlightthickness=0, bd=0)
        self.c.pack(fill="both", expand=True)

        # küçük kutu: [logo] [giriş] [● 🎙 ≡ ✕]
        self.giris_cerceve = tk.Frame(self.c, bg=ALAN)
        self.logo_c = tk.Canvas(self.giris_cerceve, width=36, height=40, bg=ALAN, highlightthickness=0, bd=0, cursor="fleur")
        self.logo_c.pack(side="left", padx=(2, 6))
        self._logo_res = logo.logo_resmi(34)
        self.logo_c.create_image(18, 20, image=self._logo_res)
        for w in (self.logo_c,):
            w.bind("<ButtonPress-1>", self._surukle_basla)
            w.bind("<B1-Motion>", self._surukle)
        self.giris = tk.Entry(self.giris_cerceve, font=self.F_GIRIS, bg=ALAN, fg=YAZI, relief="flat",
                              insertbackground=VURGU, insertwidth=2, highlightthickness=0, bd=0)
        self.giris.pack(side="left", fill="x", expand=True, ipady=4)

        def dugme(ad, ipucu_renk, komut, boy=18):
            d = simgeler.IkonDugme(self.giris_cerceve, ad, boy, SOLUK, bg=ALAN, cursor="hand2")
            d.pack(side="right", padx=(5, 5))
            d.bind("<Button-1>", lambda e: komut())
            d.bind("<Enter>", lambda e: d.config(fg=ipucu_renk))
            d.bind("<Leave>", lambda e: (d.config(fg=SOLUK), self._mik_renk()))
            return d
        self.kapat_d = dugme("kapat", KIRMIZI, self.kapat, 16)
        self.gunluk_d = dugme("liste", YAZI, self._gunluk_ac_kapa)
        self.mik = dugme("mik", VURGU, lambda: self.q.put(("mik", None)))  # sohbetteyken tıklamak sohbetten çıkarır
        self.mik.bind("<Button-3>", lambda e: self.q.put(("oto_ac_kapa", None)))  # sağ tık: “DeepDive, …” otomatik dinleme
        self.durum_nokta = simgeler.IkonDugme(self.giris_cerceve, "nokta", 12, YESIL, bg=ALAN)
        self.durum_nokta.pack(side="right", padx=(6, 2))
        self.durum_yazi = tk.Label(self.giris_cerceve, text="", bg=ALAN)  # yer tutucu (eski arayüz uyumu)
        self.ipucu = self.durum_yazi
        if kuru:
            tk.Label(self.giris_cerceve, text="KURU", bg="#3a2f1a", fg=SARI,
                     font=(self.F_KUCUK[0], 8, "bold")).pack(side="right", padx=(6, 2))
        self._yer_tutucu = "Ne yapayım?"
        self._yer_tutucu_goster()
        self.giris.bind("<FocusIn>", lambda e: self._odak(True))
        self.giris.bind("<FocusOut>", lambda e: self._odak(False))
        self.giris.bind("<Return>", lambda e: self.baslat())
        self.giris.bind("<Escape>", lambda e: self.gizle())

        # günlük (≡ ile açılır; hata ve soru gelince kendiliğinden açılır)
        self.gunluk = tk.Text(self.c, bg=ZEMIN, fg=YAZI, font=self.F_GUNLUK, relief="flat", bd=0,
                              wrap="word", state="disabled", highlightthickness=0, padx=4, pady=2,
                              spacing1=3, spacing3=3, cursor="arrow")
        g = self.gunluk
        g.tag_config("gorev", foreground=YAZI, font=(self.F_GUNLUK[0], 10, "bold"), spacing1=10)
        g.tag_config("soz", foreground="#cfd3dc", lmargin1=18, lmargin2=18)
        g.tag_config("eylem", foreground=MAVI, font=self.F_MONO, lmargin1=18, lmargin2=34)
        g.tag_config("onay", foreground=SARI, lmargin1=18, lmargin2=18)
        g.tag_config("tamam", foreground=YESIL, lmargin1=18)
        g.tag_config("hata", foreground=KIRMIZI, lmargin1=18, lmargin2=18)
        g.tag_config("soluk", foreground=SOLUK, font=self.F_MONO)
        self.alt = tk.Label(self.c, bg=ZEMIN, fg=SOLUK, font=self.F_KUCUK,
                            text="🎙 sesli mod · sağ tık 🎙: “DeepDive, …” dinleme · Esc Esc durdur")

        # tepede hap + DeepDive imleci
        self.katman = Katman(r, self.F_GIRIS[0])

        self._ciz(YUK_KUCUK)
        keyboard.add_hotkey(KISAYOL, lambda: self.q.put(("toggle", None)), suppress=True)
        if ses:
            keyboard.add_hotkey(SES_KISAYOL, lambda: self.q.put(("ses_simdi", None)), suppress=True)
            self.cevirici.arka_planda_yukle()
            if self.on_cevirici:
                self.on_cevirici.arka_planda_yukle()
            try:
                self.ara = ses.AraTanima(lambda m: self.q.put(("ara", m)))
            except Exception as e:
                self.root.after(600, lambda h=str(e): self.yaz(f"⚠ Ara transkript kapalı: {h}"))
            try:
                self.akis = ses.AkisCevirici(self.cevirici)
                self.dinleyici = ses.Dinleyici(
                    on_kare=self.ara.kare if self.ara else None,
                    on_erken=self._erken,  # önden gönderim + (ekran kartında) erken çeviri
                    on_basla=self._ses_basladi,
                    on_seviye=self.katman.seviye,
                    on_parca=None,  # parça parça çevirme Whisper'da yavaşlatıyor (her çağrı 30 sn pencere)
                    on_bitti=self._ses_bitti)
                self.dinleyici.baslat()
                if self.otomatik:
                    self.dinleyici.acik.set()
            except Exception as e:
                self.dinleyici = None
                self.root.after(500, lambda h=str(e): self.yaz(f"⚠ Mikrofon açılamadı: {h}"))
        threading.Thread(target=self._udp_dinle, daemon=True).start()
        kopru.isit(kuru)  # Claude Code oturumlarını önceden hazırla
        keyboard.on_press_key("esc", self._esc, suppress=False)
        r.after(40, self._isle)
        self.goster()
        self._mik_renk()
        if os.environ.get("DEEPDIVE_ONIZLEME") != "1":
            r.after(200, lambda: ctypes.windll.user32.SetWindowDisplayAffinity(
                ctypes.windll.user32.GetParent(r.winfo_id()) or r.winfo_id(), 0x11))  # ekran görüntüsüne girmesin

    # ---------- çizim ----------
    def _ciz(self, yuk: int):
        self.yuk = yuk
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        if not hasattr(self, "_konum"):
            self._konum = (sw // 2 - GEN // 2, 12)  # tepede, ortada
        self.root.geometry(f"{GEN}x{yuk}+{self._konum[0]}+{self._konum[1]}")
        c = self.c
        c.delete("zemin")
        if yuk > YUK_KUCUK:
            yuvarlak(c, 6, 30, GEN - 7, yuk - 2, 18, fill=ZEMIN, outline=KENAR, width=1, tags="zemin")
        self._giris_zemin = yuvarlak(c, 1, 1, GEN - 2, YUK_KUCUK - 2, R, fill=ALAN, outline=KENAR, width=1, tags="zemin")
        c.tag_lower("zemin")
        c.delete("pencere")
        c.create_window(14, 7, anchor="nw", window=self.giris_cerceve, width=GEN - 28, height=YUK_KUCUK - 14, tags="pencere")
        if yuk > YUK_KUCUK:
            c.create_window(22, YUK_KUCUK + 10, anchor="nw", window=self.gunluk, width=GEN - 44,
                            height=yuk - YUK_KUCUK - 10 - 30, tags="pencere")
            c.create_window(GEN // 2, yuk - 16, anchor="center", window=self.alt, tags="pencere")

    def _gunluk_ac_kapa(self, ac: bool | None = None):
        ac = (self.yuk == YUK_KUCUK) if ac is None else ac
        self._ciz(YUK_BUYUK if ac else YUK_KUCUK)

    def _odak(self, var: bool):
        renk = ALAN_ODAK if var else ALAN
        self.c.itemconfig(self._giris_zemin, fill=renk, outline=VURGU if var else KENAR)
        for w in (self.giris_cerceve, self.giris, *self.giris_cerceve.winfo_children()):
            if w.cget("bg") != "#3a2f1a":
                w.configure(bg=renk)
        if var and self.giris.get() == self._yer_tutucu:
            self.giris.delete(0, "end")
            self.giris.config(fg=YAZI)
        elif not var and not self.giris.get():
            self._yer_tutucu_goster()

    def _yer_tutucu_goster(self):
        self.giris.delete(0, "end")
        self.giris.insert(0, self._yer_tutucu)
        self.giris.config(fg=SOLUK)

    def _surukle_basla(self, e):
        self._dx, self._dy = e.x_root - self.root.winfo_x(), e.y_root - self.root.winfo_y()

    def _surukle(self, e):
        self._konum = (e.x_root - self._dx, e.y_root - self._dy)
        self.root.geometry(f"+{self._konum[0]}+{self._konum[1]}")

    def _durum(self, yazi: str, renk: str):
        self.durum_yazi.config(text=yazi)
        self.durum_nokta.config(fg=renk)

    # ---------- ses ----------
    def _mik_renk(self):
        if not ses or not self.dinleyici:
            self.mik.config(fg="#45454d")
        else:
            self.mik.config(fg=YESIL if self.otomatik else SOLUK)

    def _sohbet_ac(self):
        if not self.sohbet:
            self.sohbet = True
            if self.dinleyici:
                self.dinleyici.acik.set()
            self.yaz("• 🎙 Sesli sohbet açık: artık “DeepDive” demene gerek yok. Çıkmak için “çıkış” de ya da yazıp Enter'a bas")

    def _sohbet_bitir(self, sessiz: bool = False):
        """Sesli sohbetten çık, yazılı kutuya dön."""
        if not self.sohbet:
            return
        self.sohbet = False
        if self.dinleyici and not self.otomatik and not self.calisiyor:
            self.dinleyici.acik.clear()
        if not sessiz:
            self.katman.gizle()
            self.katman.bilgi("Yazılı moda geçildi — yazıp Enter'a bas", 2.5)
            self.yaz("• ⌨ Sesli sohbet kapandı, yazılı moddasın")
            self.goster()

    def _ses_simdi(self):
        if not self.dinleyici:
            return self.yaz(f"⚠ Sesli komut kapalı: {globals().get('SES_HATA', 'mikrofon yok')}")
        self._zorla = True
        self.dinleyici.simdi_dinle()
        self.gizle()  # kutu kaybolur, ortada canlı logo
        self.katman.dinliyor()

    def _ses_basladi(self):
        self.akis.basla()
        self.q.put(("ses_basladi", None))
        if not self.calisiyor:
            self._ekran_hazirla()  # konuşma başlar başlamaz ekran: önden gönderimde kullanılır

    def _erken(self, kayit, no):
        if not self.calisiyor and not self.soru_port and self.on_cevirici:
            # ilk duraklama: küçük Whisper (işlemci) taslağıyla görevi önden gönder; büyük Whisper (ekran kartı) paralel
            threading.Thread(target=self._on_metin, args=(kayit, no), daemon=True).start()
        if ses.ARKA_UC != "dml":
            return  # erken çeviri işlemcide yük olur, yalnız ekran kartında
        if (self.calisiyor and not self.soru_port) or getattr(self, "_erken_mesgul", False):
            return  # önceki erken çeviri sürüyorsa yenisini kuyruğa yığma
        self._erken_mesgul = True
        ol = threading.Event()
        self._erken_sonuc = (no, ol, [None])
        try:
            self._erken_sonuc[2][0] = self.cevirici.cevir(kayit)
        except Exception:
            pass
        finally:
            self._erken_mesgul = False
            ol.set()

    def _ses_bitti(self, kayit):
        zorla, self._zorla = self._zorla, False
        if self.calisiyor and not self.soru_port:
            return  # görev sürerken yalnız ara transkriptte "dur" aranır; Whisper CPU'yu yormasın
        d = self.dinleyici
        if not self.calisiyor:
            self.olc = {"konusma_son": d.son_kare_t, "bitti_karari": d.bitis_t, "ses_sn": len(kayit) / 16000}
        self.q.put(("cevriliyor", None))
        if not self.calisiyor:
            threading.Thread(target=self._ekran_hazirla, daemon=True).start()  # STT ile paralel
        try:
            e = getattr(self, "_erken_sonuc", None)
            if e and d.erken_gecerli == e[0] and e[1].wait(30) and e[2][0] is not None:
                metin = e[2][0]  # sessizlik sürerken başlamış çeviri: aynı cümle
                self.olc["erken"] = True
            else:
                metin = self.akis.bitir(kayit)
            if not self.calisiyor:
                self.olc["stt_bitti"] = time.perf_counter()
        except Exception as e:
            self.q.put(("log", f"⚠ {e}"))
            metin = ""
        self.q.put(("ses_metin", (metin, zorla)))

    def _ekran_hazirla(self):
        """Konuşma biter bitmez (STT ile aynı anda) ekranı yakala; görevle birlikte gönderilir."""
        try:
            if self._ajan is None:
                from ajan import Ajan
                self._ajan = Ajan(log=lambda m: None, kuru=True, api=False)
                self._ajan.jpeg = True
            t = time.perf_counter()
            self._hazir_ekran = (t, self._ajan.ekran())
            self.olc["ekran_sure"] = time.perf_counter() - t
        except Exception as e:
            self._hazir_ekran = None
            self.q.put(("log", f"⚠ ekran yakalanamadı: {e}"))

    # ---------- önden gönderim ----------
    def _on_metin(self, kayit, no):
        """İlk duraklamada (0,3 sn) küçük Whisper ile taslak metin; konuşma o arada sürdüyse kullanılmaz."""
        try:
            metin = self.on_cevirici.cevir(kayit)
        except Exception as e:
            return self.q.put(("log", f"⚠ ön çeviri: {e}"))
        if metin and self.dinleyici and self.dinleyici.erken_gecerli == no:
            self.q.put(("spek", metin))

    def _spek_baslat(self, taslak: str):
        """Küçük Whisper taslağıyla görevi DeepDive'a önden gönderir (büyük Whisper kesin metni çıkarırken).
        DeepDive düşünmeye ve planlamaya başlar; eylemler kapi.flag silinene (kesin metin gelene) kadar MCP'de bekler."""
        if not ONDEN or self.calisiyor or self.soru_port or self.spek:
            return
        uyandi, gorev = ses.uyandirma_ayir(taslak)
        if not uyandi and not self._zorla:
            return
        gorev = gorev if uyandi else taslak.strip()
        if len(gorev.split()) < 2 or DUR.search(gorev) or makro.bul(gorev):
            return
        o = kopru.sec(self.kuru)
        if not o.canli():  # hazır süreç yoksa önden göndermenin anlamı yok
            o.mesgul = False
            return
        ekran = getattr(self, "_hazir_ekran", None)
        s = self.spek = {"gorev": gorev, "onay": False, "iptal": False, "tampon": [], "oturum": o,
                         "bitti": False, "surec": None, "gonder": time.perf_counter(), "gonder_duvar": time.time()}
        metin = (f"{gorev}\n\n(Bu görev KONUŞMA SÜRERKEN ara tanıyıcıdan alındı; kaba bir taslak, kelimeler yanlış "
                 "duyulmuş olabilir. Kesin metin ilk eylem aracının sonucunda bildirilecek; eylemler o ana kadar bekletilir. "
                 "Hemen ilk adımı planlayıp çağır.)")

        def is_():
            try:
                o.calistir(metin, lambda m: self._spek_log(s, ("log", m)), lambda p: s.__setitem__("surec", p),
                           ekran_jpeg_b64=ekran[1] if ekran else None, on_ilk=lambda m: self._spek_log(s, ("ilk", m)),
                           kapi=True, makro_anahtar=gorev)
            except Exception as e:
                self._spek_log(s, ("log", f"⚠ {e}"))
            finally:
                with self._spek_kilit:
                    s["bitti"] = True
                    if s["onay"] and not s["iptal"]:
                        self.olc["model"] = dict(o.olcum)
                        self.q.put(("bitti", None))

        threading.Thread(target=is_, daemon=True).start()

    def _spek_log(self, s, olay):
        with self._spek_kilit:
            if s["iptal"]:
                return
            if s["onay"]:
                self.q.put(olay)
            else:
                s["tampon"].append(olay)

    def _spek_iptal(self, s):
        with self._spek_kilit:
            s["iptal"] = True
        KAPI.unlink(missing_ok=True)
        kopru.durdur(s["surec"] or s["oturum"].p)

    def _spek_onayla(self, s, gorev: str, zorla: bool):
        degisti = uia.benzerlik(s["gorev"], gorev) < 0.9
        KESIN.write_text(json.dumps({"metin": gorev, "degisti": degisti}, ensure_ascii=False), encoding="utf-8")
        self._gorev_hazirla(sesli=True)
        self.surec = s["surec"]
        self.olc.update(gonder=s["gonder"], gonder_duvar=s["gonder_duvar"], onden=True)
        with self._spek_kilit:
            s["onay"] = True
            tampon, s["tampon"] = s["tampon"], []
            bitti = s["bitti"]
        for olay in tampon:
            self.q.put(olay)
        KAPI.unlink(missing_ok=True)  # eylemler serbest
        self.yaz(f"• ⚡ Konuşma sürerken önden gönderildi" + (f" (ara yazı: “{s['gorev'][:40]}”, düzeltildi)" if degisti else ""))
        if bitti:
            self.olc["model"] = dict(s["oturum"].olcum)
            self.q.put(("bitti", None))

    def _ses_geldi(self, metin: str, zorla: bool):
        s = self.spek
        if s and not s["onay"]:
            self.spek = None
            uyandi, gorev = ses.uyandirma_ayir(metin)
            gorev = gorev if uyandi else metin.strip()
            gecerli = (not ses.anlamsiz(metin) and (uyandi or zorla) and gorev and not DUR.search(gorev)
                       and not makro.bul(gorev))
            if gecerli and not (s["bitti"] and uia.benzerlik(s["gorev"], gorev) < 0.9):
                return self._spek_onayla(s, gorev, zorla)
            self._spek_iptal(s)  # geçersiz/çok farklı: önden gönderilen atılır, aşağıda normal yol
        if self.soru_port:  # DeepDive'ın sorusuna sesli cevap ("DeepDive" demeye gerek yok)
            return self._soruya_cevap(metin if not ses.anlamsiz(metin) else "")
        if ses.anlamsiz(metin):
            if zorla:
                self.katman.bilgi("Anlayamadım, tekrar söyle", 2.5, K_SARI)
            else:
                self.katman.gizle() if not self.calisiyor else None
            return
        uyandi, gorev = ses.uyandirma_ayir(metin)
        if self.calisiyor:
            if (uyandi or self.sohbet) and DUR.search(gorev):
                self._durdur("■ Sesle durduruldu")
            return
        if (uyandi or zorla or self.sohbet) and CIKIS.match(uia.katla(gorev or metin)):
            if self.sohbet:
                return self._sohbet_bitir()
            return self.katman.bilgi("Zaten yazılı moddasın", 2)
        if self.sohbet and not uyandi:
            gorev = metin.strip()  # sohbetteyken uyandırma sözü gerekmez
        elif not (zorla or uyandi):
            # "DeepDive" denmeden konuşulmuş: görmezden gel, ama ne duyduğunu kısaca göster
            self.katman.bilgi(f"Duydum: “{metin[:50]}” — komut için “DeepDive, …” de", 2.5)
            return
        if not gorev:  # yalnız "DeepDive": sohbet açılır, komutu bekler
            self._sohbet_ac()
            self.katman.bilgi("Evet? Ne yapayım?", 2.0)
            return self.root.after(300, self._ses_simdi)
        self._sohbet_ac()
        self.katman.bilgi(f"“{gorev}”", 1.2, K_YESIL)
        self.giris.delete(0, "end")
        self.giris.config(fg=YAZI)
        self.giris.insert(0, gorev)
        self._ses_gorevi = True
        self.baslat()  # eskiden 0,7 sn bekliyordu

    def _udp_dinle(self):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.bind(("127.0.0.1", KATMAN_PORT))
        except OSError as e:
            return self.q.put(("log", f"⚠ Katman bağlantısı açılamadı: {e}"))
        while True:
            veri, _ = s.recvfrom(65536)
            try:
                self.q.put(("katman", json.loads(veri.decode("utf-8"))))
            except Exception:
                pass

    def _katman_olay(self, o: dict):
        k, tip, x, y, metin = self.katman, o.get("tip"), o.get("x"), o.get("y"), o.get("metin")
        if tip == "bakiyor":
            k.dusunuyor("Ekrana bakıyor")
        elif tip == "yapiyor":
            k.yapiyor(metin or "Çalışıyor")
        elif tip in ("left_click", "double_click", "triple_click", "right_click", "middle_click"):
            k.yapiyor({"double_click": "Çift tıklıyor", "right_click": "Sağ tıklıyor"}.get(tip, "Tıklıyor"))
            if x is not None:
                k.imlec(x, y, tik=True)
        elif tip in ("mouse_move", "left_click_drag"):
            k.yapiyor("Sürüklüyor" if tip == "left_click_drag" else "İmleci taşıyor")
            if x is not None:
                k.imlec(x, y)
        elif tip == "scroll":
            k.yapiyor("Kaydırıyor")
            if x is not None:
                k.imlec(x, y)
        elif tip == "type":
            k.yapiyor("Yazıyor")
            k.yaziyor(metin or "")
        elif tip == "key":
            k.yapiyor(f"Tuş  {metin}")
        elif tip == "onay":
            k.bilgi(f"Onay: {metin}", 6, K_SARI)
        elif tip == "isaret" and x is not None:
            k.isaretle(x, y, metin or "Buraya bas", o.get("kutu"), bool(o.get("temizle")))
        elif tip == "soru":
            self.soru_port = o.get("port")
            self.bekci.bitir()  # cevap yazarken/söylerken müdahale sayılmasın
            k.bilgi(f"❓ {metin}", 90, K_SARI)  # günlüğe zaten araç satırı olarak yazıldı
            self.yaz("💬 Sesle ya da yazıp Enter ile cevapla")
            self.goster()
            if self.dinleyici:
                self._zorla = True
                self.dinleyici.simdi_dinle()
        if tip in mudahale_EYLEM and "eylem" not in self.olc and o.get("t") and self.olc.get("gonder_duvar"):
            self.olc["eylem"] = o["t"] - self.olc["gonder_duvar"]

    # ---------- günlük ----------
    def yaz(self, m: str):
        tag, metin = "soz", m
        for on, t in (("▶", "gorev"), ("💬", "soz"), ("🖱", "eylem"), ("⌨", "eylem"), ("…", "eylem"),
                      ("•", "eylem"), ("⏳", "onay"), ("✔", "tamam"), ("⚠", "hata"), ("■", "hata")):
            if m.startswith(on):
                tag, metin = t, m[len(on):].strip()
                break
        isaret = {"gorev": "", "soz": "", "eylem": "→ ", "onay": "⏳ ", "tamam": "✓ ", "hata": "! "}[tag]
        if tag == "hata" or m.startswith("❓"):
            self._gunluk_ac_kapa(True)
        g = self.gunluk
        g.config(state="normal")
        if tag == "gorev":
            g.insert("end", time.strftime("%H:%M  "), "soluk")
        g.insert("end", isaret + metin + "\n", tag)
        g.see("end")
        g.config(state="disabled")
        if self.calisiyor and tag == "soz":
            self.katman.dusunuyor(metin.replace("\n", " ")[:90])

    # ---------- olaylar ----------
    def _soruya_cevap(self, cevap: str):
        port, self.soru_port = self.soru_port, None
        if not port:
            return
        socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(cevap.encode("utf-8"), ("127.0.0.1", port))
        self.yaz(f"▶ Cevap: {cevap or '(boş)'}")
        self.katman.dusunuyor("Devam ediyor")
        self.gizle()
        self.root.after(400, self.bekci.baslat)

    def _durdur(self, mesaj: str):
        if getattr(self, "_makro_dur", None):
            self._makro_dur.set()
        kopru.durdur(self.surec)
        self.bekci.bitir()
        birakilan = self.bekci.serbest_birak()
        self.yaz(mesaj + (f" · bırakıldı: {', '.join(birakilan)}" if birakilan else ""))

    def _esc(self, _e):
        if ENJEKTE.exists():  # ajanın kendi bastığı Esc
            return
        t = time.time()
        if t - self._son_esc < 0.45:
            self.q.put(("durdur", None))
        else:
            self.q.put(("esc", None))  # boştayken: cevap kartını ve işaretleri kaldır
        self._son_esc = t

    def _isle(self):
        try:
            while True:
                tur, veri = self.q.get_nowait()
                if tur == "log":
                    self.yaz(veri)
                elif tur == "toggle":
                    if not self.calisiyor:
                        self.gizle() if self._acik else self.goster()
                elif tur == "durdur" and self.calisiyor:
                    self._durdur("■ Durduruldu (Esc Esc)")
                elif tur == "mudahale" and self.calisiyor and not self.soru_port:
                    self._durdur(f"■ Müdahale algılandı ({veri}) — durdu, kontrol sende")
                elif tur == "ara":
                    if self.calisiyor:
                        if DUR.search(veri) and not self.soru_port:
                            self._durdur(f"■ Sesle durduruldu (“{veri[-30:]}”)")
                    elif self.dinleyici and self.dinleyici.konusuyor:
                        if not self.katman.merkez_mod and (self._zorla or self.sohbet or UYAN.match(veri)):
                            self.katman.dinliyor()
                        self.katman.ara_yazi(veri)
                elif tur == "cevap":
                    self.katman.cevap(veri)
                elif tur == "esc":
                    if not self.calisiyor:
                        self.katman.temizle()
                elif tur == "ilk":
                    self.olc.setdefault("ilk_yanit", time.perf_counter())
                    self.katman.dusunuyor(veri[:90] or "Yanıtlıyor")
                elif tur == "mik":
                    if self.sohbet and not self.calisiyor:
                        self._sohbet_bitir()
                    elif not self.calisiyor:
                        self._ses_simdi()
                elif tur == "ses_simdi":
                    if not self.calisiyor:
                        self._ses_simdi()
                elif tur == "oto_ac_kapa" and self.dinleyici:
                    self.otomatik = not self.otomatik
                    (self.dinleyici.acik.set if self.otomatik else self.dinleyici.acik.clear)()
                    self._mik_renk()
                    self.katman.bilgi("Otomatik dinleme açık — “DeepDive, …” de" if self.otomatik
                                      else "Otomatik dinleme kapalı", 2)
                elif tur == "ses_basladi":
                    if not self.calisiyor and self._zorla:
                        self.katman.dinliyor()
                elif tur == "cevriliyor":
                    if not self.calisiyor and self.katman.merkez_mod:
                        self.katman.anliyor("")
                elif tur == "ses_metin":
                    self._ses_geldi(*veri)
                elif tur == "spek":
                    self._spek_baslat(veri)
                elif tur == "katman":
                    if self.calisiyor:
                        self._katman_olay(veri)
                elif tur == "bitti":
                    self.calisiyor = False
                    SESLI.unlink(missing_ok=True)
                    KAPI.unlink(missing_ok=True)
                    self._sesli_calisiyor = False
                    self.bekci.bitir()
                    self.bekci.serbest_birak()
                    self.soru_port = None
                    self._olcum_yaz()
                    if self.dinleyici and not self.otomatik and not self.sohbet:
                        self.dinleyici.acik.clear()
                    self._durum("Hazır", YESIL)
                    self.katman.gizle()
                    if self.sohbet:  # sesli sohbet sürüyor: kutu açılmaz, dinlemeye devam
                        self.katman.bilgi("✓ Bitti — dinliyorum (çıkmak için “çıkış” de)", 3, K_YESIL)
                    else:
                        self.katman.bilgi("✓ Bitti", 2.5, K_YESIL)
                        self.goster()
        except queue.Empty:
            pass
        self.root.after(40, self._isle)

    def goster(self):
        self._acik = True
        self.root.deiconify()
        self.root.lift()
        self.root.after(30, lambda: (self.root.focus_force(), self.giris.focus_set()))

    def gizle(self):
        self._acik = False
        self.root.withdraw()

    def baslat(self):
        gorev = self.giris.get().strip()
        if self.calisiyor and self.soru_port and gorev and gorev != self._yer_tutucu:
            self.giris.delete(0, "end")
            return self._soruya_cevap(gorev)
        if not gorev or gorev == self._yer_tutucu or self.calisiyor:
            return
        self.giris.delete(0, "end")
        temiz = gorev
        sesli = getattr(self, "_ses_gorevi", False)
        if not sesli:
            self._sohbet_bitir(sessiz=True)  # kutuya yazıp Enter: yazılı moda geç
        if sesli:
            self._ses_gorevi = False
            gorev = f"{gorev}\n\n(Bu görev sesli komuttan yazıya çevrildi; duyma hataları olabilir. Küçük yazım hatalarını "
            gorev += "düzelt; ama ne istendiği belirsizse ekrandan tahmin edip uygulama, kullaniciya_sor ile sor.)"
            vosk = (self.ara.metin if self.ara else "") or ""
            if vosk and uia.benzerlik(vosk, temiz) < 0.85:
                gorev += f"\n(İkinci tanıyıcı şöyle duydu: “{vosk}”.)"
        else:
            self.olc = {}
        ekran = getattr(self, "_hazir_ekran", None)
        self._hazir_ekran = None
        self._gorev_hazirla(sesli)

        adimlar = None if self.kuru else makro.bul(temiz)
        if adimlar:
            return self._makro_oynat(temiz, adimlar, gorev, ekran)

        def is_parcacigi():
            try:
                b64 = None
                if ekran and time.perf_counter() - ekran[0] < 3:
                    b64 = ekran[1]  # konuşma bitince STT ile paralel yakalanan ekran
                else:
                    self._ekran_hazirla()
                    b64 = self._hazir_ekran[1] if self._hazir_ekran else None
                    self._hazir_ekran = None
                o = kopru.sec(self.kuru)
                self.olc["gonder"] = time.perf_counter()
                self.olc["gonder_duvar"] = time.time()
                o.calistir(gorev, lambda m: self.q.put(("log", m)), lambda p: setattr(self, "surec", p),
                           ekran_jpeg_b64=b64, on_ilk=lambda m: self.q.put(("ilk", m)), makro_anahtar=temiz,
                           on_cevap=lambda m: self.q.put(("cevap", m)))
                self.olc["model"] = dict(o.olcum)
            except Exception as e:
                self.q.put(("log", f"⚠ {e}"))
            finally:
                self.q.put(("bitti", None))

        threading.Thread(target=is_parcacigi, daemon=True).start()

    def _gorev_hazirla(self, sesli: bool):
        self.calisiyor = True
        self._sesli_calisiyor = sesli
        if sesli:
            SESLI.write_text("1")
        else:
            SESLI.unlink(missing_ok=True)
        self._durum("Çalışıyor", VURGU)
        self.gizle()
        self.katman.temizle()
        self.katman.dusunuyor("Ekrana bakıyor")
        self.bekci.baslat()
        if self.dinleyici:
            self.dinleyici.acik.set()  # çalışırken "dur" için hep dinle

    def _makro_oynat(self, temiz: str, adimlar: list, gorev: str, ekran):
        """Kayıtlı makroyu yapay zekâsız oynat; tutmazsa aynı görevi DeepDive'a ver."""
        dur = threading.Event()
        self._makro_dur = dur
        self.yaz(f"▶ {temiz}  ⚡ makro")
        t0 = time.perf_counter()

        def is_():
            try:
                ok = makro.oynat(temiz, adimlar, lambda m: self.q.put(("log", m)), dur,
                                 bildir=lambda o: self.q.put(("katman", {**o, "t": time.time()})))
                if ok:
                    self.q.put(("log", f"✔ Bitti (makro, {time.perf_counter() - t0:.1f} sn, yapay zekâ kullanılmadı)"))
                elif not dur.is_set():
                    o = kopru.sec(self.kuru)
                    self.olc["gonder"] = time.perf_counter()
                    self.olc["gonder_duvar"] = time.time()
                    o.calistir(gorev + "\n\n(Kayıtlı makro yarıda kaldı; ekranın şimdiki haline bak ve görevi tamamla.)",
                               lambda m: self.q.put(("log", m)), lambda p: setattr(self, "surec", p),
                               on_ilk=lambda m: self.q.put(("ilk", m)), makro_anahtar=temiz)
                    self.olc["model"] = dict(o.olcum)
            except Exception as e:
                self.q.put(("log", f"⚠ {e}"))
            finally:
                self._makro_dur = None
                self.q.put(("bitti", None))

        threading.Thread(target=is_, daemon=True).start()

    def _olcum_yaz(self):
        """Bu görevin aşama sürelerini günlüğe ve kayitlar/olcum-canli.jsonl'e yazar."""
        o, m = self.olc, self.olc.get("model", {})
        g = o.get("gonder")
        if not g:
            return
        r = {}
        if o.get("konusma_son") and o.get("bitti_karari"):
            r["sonlanma"] = o["bitti_karari"] - o["konusma_son"]
            r["stt"] = o.get("stt_bitti", g) - o["bitti_karari"]
            r["stt_gonder_arasi"] = g - o.get("stt_bitti", g)
        r["ekran"] = o.get("ekran_sure")
        for k in ("ilk_metin", "ilk_arac", "ilk_eylem_hazir"):
            if m.get(k):
                r[k] = m[k] - m["gonder"]
        r["ilk_eylem"] = o.get("eylem")
        if o.get("konusma_son") and o.get("ilk_yanit"):
            r["konusma_sonu_ilk_yanit"] = o["ilk_yanit"] - o["konusma_son"]
        if o.get("konusma_son") and o.get("eylem") is not None:
            r["konusma_sonu_ilk_eylem"] = g - o["konusma_son"] + o["eylem"]
        parca = [("sessizlik", "sonlanma"), ("STT", "stt"), ("ilk yanıt", "ilk_metin"), ("ilk eylem", "ilk_eylem"),
                 ("söz sonu→eylem", "konusma_sonu_ilk_eylem")]
        satir = " · ".join(f"{a} {r[k]:.2f}" for a, k in parca if r.get(k) is not None)
        if satir:
            self.yaz(f"• ⏱ {satir} sn")
        try:
            with (kopru.KOK / "kayitlar" / "olcum-canli.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps({"t": time.strftime("%Y-%m-%d %H:%M:%S"), "stt": ses.ARKA_UC if ses else None,
                                    **{k: (round(v, 3) if isinstance(v, float) else v) for k, v in r.items()}}) + "\n")
        except OSError:
            pass

    def kapat(self):
        self.bekci.kapat()
        if self.spek:
            self._spek_iptal(self.spek)
        kopru.kapat_hepsi()
        if self.dinleyici:
            self.dinleyici.kapat()
        keyboard.unhook_all()
        self.root.destroy()

    def calistir(self):
        self.root.mainloop()


if __name__ == "__main__":
    if (kurulum.gerekli() or "--kurulum" in sys.argv) and not kurulum.calistir():
        sys.exit(0)  # kurulum yarıda kapatıldı
    if ses and ayarlar.oku().get("ses") is False:
        ses = None
    Uygulama(kuru="--kuru" in sys.argv).calistir()
