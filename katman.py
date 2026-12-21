"""Ekran katmanı: sesli modda ekran ortasında canlı DeepDive logosu, tepede durum hapı ve DeepDive imleci + yazı balonu.
Tıklamaları geçirir, ekran görüntüsüne girmez (Claude kendi imlecini görmez)."""
from __future__ import annotations

import ctypes
import math
import time
import tkinter as tk

import logo

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass

ANAHTAR = "#010102"
HAP_ZEMIN = "#0d0e12"
HAP_KENAR = "#2c3140"
YAZI = "#eef0f5"
SOLUK = "#8b92a3"
VURGU = "#7c9cff"
VURGU2 = "#b48cff"
KIRMIZI = "#ff6b81"
YESIL = "#7fd48b"
SARI = "#e8b86a"
ISARET = "#e0703f"   # işaret/etiket rengi (logo turuncusu)
ISARET_SN = 25.0

GWL_EXSTYLE = -20
WS_EX_LAYERED, WS_EX_TRANSPARENT, WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE = 0x80000, 0x20, 0x80, 0x08000000
WDA_EXCLUDEFROMCAPTURE = 0x11
import os
ONIZLEME = os.environ.get("DEEPDIVE_ONIZLEME") == "1"  # yalnız görünüm denemesi: ekran görüntüsüne girsin


def pencere_ayarla(w: tk.Misc, tikla_gec: bool):
    """Pencereyi ekran görüntüsünden çıkar; istenirse tıklamaları arkaya geçir."""
    w.update_idletasks()
    u = ctypes.windll.user32
    hwnd = u.GetParent(w.winfo_id()) or w.winfo_id()
    stil = u.GetWindowLongW(hwnd, GWL_EXSTYLE) | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
    if tikla_gec:
        stil |= WS_EX_LAYERED | WS_EX_TRANSPARENT
    u.SetWindowLongW(hwnd, GWL_EXSTYLE, stil)
    if not ONIZLEME:
        u.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE)


def karistir(a: str, b: str, t: float) -> str:
    a, b = [tuple(int(x[i:i + 2], 16) for i in (1, 3, 5)) for x in (a, b)]
    return "#%02x%02x%02x" % tuple(round(p + (q - p) * t) for p, q in zip(a, b))


def yuvarlak(c, x0, y0, x1, y1, r, **kw):
    p = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1, x1 - r, y1,
         x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0]
    return c.create_polygon(p, smooth=True, splinesteps=20, **kw)


class Katman:
    def __init__(self, root: tk.Tk, aile: str = "Segoe UI"):
        self.root = root
        self.aile = aile
        w = self.w = tk.Toplevel(root)
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        w.configure(bg=ANAHTAR)
        w.wm_attributes("-transparentcolor", ANAHTAR)
        self.sw, self.sh = root.winfo_screenwidth(), root.winfo_screenheight()
        w.geometry(f"{self.sw}x{self.sh}+0+0")
        self.c = tk.Canvas(w, bg=ANAHTAR, highlightthickness=0, bd=0)
        self.c.pack(fill="both", expand=True)
        pencere_ayarla(w, tikla_gec=True)

        # durum
        self.hap_mod = "gizli"  # gizli | dinliyor | dusunuyor | yapiyor | bilgi
        self.hap_yazi = ""
        self.hap_gen = 0.0  # animasyonlu genişlik
        self.hap_hedef = 0.0
        self.hap_saydam = 0.0
        self.seviyeler = [0.0] * 18
        self.merkez_mod = None   # None | "dinliyor" | "anliyor": sesli modda ortadaki canlı logo
        self.merkez_yazi = ""
        self.merkez_saydam = 0.0
        self._bos_cizildi = False
        self._duzgun_seviye = 0.0
        self.bilgi_bitis = 0.0

        self.imlec_gorunur = False
        self.ix, self.iy = self.sw / 2, self.sh / 2
        self.hx, self.hy = self.ix, self.iy
        self.balon = ""
        self.balon_hedef = ""
        self.balon_bitis = 0.0
        self.dalgalar: list[tuple[float, float, float]] = []  # x, y, başlangıç
        self.isaretler: list[dict] = []   # isaretle aracı: {x, y, kutu, metin, bas, no}
        self.cevap_metin = ""             # modelin son mesajı: altta ortada kart
        self.cevap_bas = self.cevap_bitis = 0.0
        self.t0 = time.time()
        self._tik()

    # ---------- dışarıdan çağrılanlar ----------
    def dinliyor(self, seviye: float = 0.0):
        """Sesli mod: tepedeki hap yerine ekranın ortasında logo canlanır."""
        self.hap_mod = "gizli"
        self.merkez_mod, self.merkez_yazi = "dinliyor", "Dinliyorum…"
        self.seviyeler = self.seviyeler[1:] + [seviye]

    def anliyor(self, yazi: str = "Anlıyor…"):
        self.hap_mod = "gizli"
        self.merkez_mod = "anliyor"
        if yazi:
            self.merkez_yazi = yazi

    def ara_yazi(self, metin: str):
        """Konuşurken akışlı ara transkript (logonun altında)."""
        if self.merkez_mod:
            metin = metin.strip()
            self.merkez_yazi = ("…" + metin[-60:]) if len(metin) > 60 else (metin or "Dinliyorum…")

    def seviye(self, s: float):
        self.seviyeler = self.seviyeler[1:] + [s]

    def dusunuyor(self, yazi: str = "Düşünüyor"):
        self.hap_mod, self.hap_yazi = "dusunuyor", yazi
        self.merkez_mod = None

    def yapiyor(self, yazi: str):
        self.hap_mod, self.hap_yazi = "yapiyor", yazi
        self.merkez_mod = None

    def bilgi(self, yazi: str, sure: float = 3.0, renk: str = SOLUK):
        self.hap_mod, self.hap_yazi, self.bilgi_renk = "bilgi", yazi, renk
        self.bilgi_bitis = time.time() + sure

    def isaretle(self, x: float, y: float, metin: str = "Buraya bas", kutu: list | None = None, temizle: bool = False):
        if temizle:
            self.isaretler = []
        self.isaretler.append({"x": x, "y": y, "kutu": kutu, "metin": metin or "Burası", "bas": time.time(),
                               "no": len(self.isaretler) + 1})

    def cevap(self, metin: str):
        metin = " ".join(metin.replace("**", "").split())
        if len(metin) > 600:
            metin = metin[:599] + "…"
        self.cevap_metin = metin
        self.cevap_bas = time.time()
        self.cevap_bitis = self.cevap_bas + min(45.0, 7.0 + len(metin) * 0.07)
        for i in self.isaretler:  # işaretler cevap okunurken de dursun
            i["bas"] = max(i["bas"], time.time() - 5)

    def temizle(self):
        """Yeni görev ya da Esc: cevap kartı ve işaretler kalkar."""
        self.cevap_metin = ""
        self.isaretler = []

    def gizle(self):
        self.hap_mod = "gizli"
        self.merkez_mod = None
        self.imlec_gorunur = False

    def imlec(self, x: float, y: float, balon: str | None = None, tik: bool = False):
        if not self.imlec_gorunur:
            self.ix, self.iy = (x, y) if self.ix == self.sw / 2 else (self.ix, self.iy)
        self.imlec_gorunur = True
        self.hx, self.hy = x, y
        if balon is not None:
            self.yazi_balonu(balon)
        if tik:
            self.root.after(240, lambda: self.dalgalar.append((x, y, time.time())))

    def yazi_balonu(self, metin: str, sure: float = 4.0):
        self.balon_hedef = metin
        self.balon = ""
        self.balon_bitis = time.time() + sure + len(metin) * 0.03
        self.imlec_gorunur = True

    def yaziyor(self, metin: str):
        self.yazi_balonu(metin)

    # ---------- çizim döngüsü ----------
    def _tik(self):
        c = self.c
        t = time.time() - self.t0
        simdi = time.time()
        if self.hap_mod == "bilgi" and simdi > self.bilgi_bitis:
            self.hap_mod = "gizli"
        if self.cevap_metin and simdi > self.cevap_bitis:
            self.cevap_metin = ""
        self.isaretler = [i for i in self.isaretler if simdi - i["bas"] < ISARET_SN]
        bos = (not self.merkez_mod and self.hap_mod == "gizli" and self.hap_saydam < 0.03
               and not self.imlec_gorunur and not self.dalgalar and not self.cevap_metin and not self.isaretler)
        if bos:  # boştayken tam ekranı yeniden çizme: sistemi yormasın
            if not self._bos_cizildi:
                c.delete("all")
                self._bos_cizildi = True
            self.root.after(120, self._tik)
            return
        self._bos_cizildi = False
        c.delete("all")
        self._merkez(c, t)
        self._hap(c, t)
        self._isaretler(c, t, simdi)
        self._imlec(c, t, simdi)
        self._cevap(c, simdi)
        self.root.after(33, self._tik)  # ~30 kare/sn yeter

    def _isaretler(self, c, t, simdi):
        coklu = len(self.isaretler) > 1
        for i in self.isaretler:
            yas = simdi - i["bas"]
            a = min(1.0, yas / 0.25) * min(1.0, (ISARET_SN - yas) / 1.0)
            nabiz = 0.5 + 0.5 * math.sin(t * 5)
            renk = karistir(ANAHTAR, ISARET, max(0.05, a))
            x, y = i["x"], i["y"]
            if i["kutu"]:
                x0, y0, x1, y1 = i["kutu"]
                p = 4 + 3 * nabiz
                yuvarlak(c, x0 - p - 3, y0 - p - 3, x1 + p + 3, y1 + p + 3, 12, fill="",
                         outline=karistir(ANAHTAR, ISARET, a * 0.35), width=2)
                yuvarlak(c, x0 - p, y0 - p, x1 + p, y1 + p, 10, fill="", outline=renk, width=3)
                ex, ey = (x0 + x1) / 2, y0 - p - 8  # etiket üstte
            else:
                # hedef halkası: dışa yayılan dalga + sabit halka + nokta
                d = (t * 0.9) % 1.0
                r = 18 + d * 26
                c.create_oval(x - r, y - r, x + r, y + r, outline=karistir(ANAHTAR, ISARET, a * (1 - d)), width=2)
                r = 16 + 2 * nabiz
                c.create_oval(x - r, y - r, x + r, y + r, outline=renk, width=3)
                c.create_oval(x - 4, y - 4, x + 4, y + 4, fill=renk, outline="")
                ex, ey = x, y - 30
            # etiket hapı (ekrandan taşmasın; üstte yer yoksa alta)
            metin = (f"{i['no']}. " if coklu else "") + i["metin"]
            font = (self.aile, 11, "bold")
            gen, yuk = len(metin) * 7.8 + 28, 30
            if ey - yuk < 6:
                ey = (i["kutu"][3] + 14 if i["kutu"] else y + 30) + yuk
            bx = min(max(8, ex - gen / 2), self.sw - 8 - gen)
            yuvarlak(c, bx, ey - yuk, bx + gen, ey, yuk / 2, fill=renk, outline="")
            uc = min(max(bx + 14, ex), bx + gen - 14)  # küçük ok ucu hedefe baksın
            if ey <= y:
                c.create_polygon(uc - 7, ey - 1, uc + 7, ey - 1, uc, ey + 7, fill=renk, outline="")
            c.create_text(bx + gen / 2, ey - yuk / 2, text=metin, fill=karistir(ANAHTAR, "#ffffff", a), font=font)

    def _cevap(self, c, simdi):
        """Modelin son mesajı: altta ortada, alt yazı gibi bir kart."""
        if not self.cevap_metin:
            return
        a = min(1.0, (simdi - self.cevap_bas) / 0.3) * min(1.0, (self.cevap_bitis - simdi) / 0.8)
        a = max(0.05, a)
        gen = min(680, max(320, self.sw * 0.42))
        font = (self.aile, 13)
        tid = c.create_text(0, 0, text=self.cevap_metin, width=gen - 48, font=font, anchor="nw")
        bx0, by0, bx1, by1 = c.bbox(tid)
        c.delete(tid)
        yuk = (by1 - by0) + 66
        x0 = self.sw / 2 - gen / 2
        y1 = self.sh - 96 - (1 - min(1.0, (simdi - self.cevap_bas) / 0.3)) * -14
        y0 = y1 - yuk
        zemin = karistir(ANAHTAR, HAP_ZEMIN, min(1, a * 1.1))
        yuvarlak(c, x0 - 1, y0 - 1, x0 + gen + 1, y1 + 1, 19, fill="", outline=karistir(ANAHTAR, HAP_KENAR, a), width=1)
        yuvarlak(c, x0, y0, x0 + gen, y1, 18, fill=zemin, outline="")
        if not hasattr(self, "_cevap_logo"):
            self._cevap_logo = logo.logo_resmi(20)
        c.create_image(x0 + 34, y0 + 24, image=self._cevap_logo)
        c.create_text(x0 + 50, y0 + 24, text="DeepDive", anchor="w", fill=karistir(ANAHTAR, ISARET, a),
                      font=(self.aile, 10, "bold"))
        # kalan süre çizgisi
        oran = max(0.0, (self.cevap_bitis - simdi) / max(1e-3, self.cevap_bitis - self.cevap_bas))
        c.create_line(x0 + 24, y1 - 8, x0 + 24 + (gen - 48) * oran, y1 - 8, fill=karistir(ANAHTAR, HAP_KENAR, a), width=2,
                      capstyle="round")
        c.create_text(x0 + 24, y0 + 44, text=self.cevap_metin, width=gen - 48, anchor="nw",
                      fill=karistir(ANAHTAR, YAZI, a), font=font)

    def _merkez(self, c, t):
        """Sesli mod: tepede ortada logo kendi küçük yuvarlak karesinde; altında ayrı kapsülde yalnız durum."""
        if not self.merkez_mod:
            return
        cx = self.sw / 2
        kare, ust = 84, 12
        c.create_oval(cx - kare / 2, ust, cx + kare / 2, ust + kare, fill=HAP_ZEMIN, outline="")  # tam daire
        if not hasattr(self, "_logo_res"):
            self._logo_res = logo.logo_resmi(kare - 18)
        c.create_image(cx, ust + kare / 2, image=self._logo_res)
        # durum noktası: dinliyor kırmızı, anlıyor sarı
        nokta = KIRMIZI if self.merkez_mod == "dinliyor" else SARI
        c.create_oval(cx + kare * 0.30, ust + kare * 0.08, cx + kare * 0.30 + 9, ust + kare * 0.08 + 9, fill=nokta, outline="")
        metin = "Dinliyorum…" if self.merkez_mod == "dinliyor" else "Anlıyor…"  # söylenenler yazılmaz
        font = (self.aile, 12)
        gen = min(760, max(140, len(metin) * 8.2 + 44))
        y0 = ust + kare + 10
        yuk = 38
        yuvarlak(c, cx - gen / 2, y0, cx + gen / 2, y0 + yuk, yuk / 2, fill=HAP_ZEMIN, outline="")
        maks = int((gen - 36) / 8.0)
        if len(metin) > maks:
            metin = "…" + metin[-(maks - 1):]
        c.create_text(cx, y0 + yuk / 2, text=metin, fill=YAZI, font=font)

    def _hap(self, c, t):
        gorunur = self.hap_mod != "gizli"
        self.hap_saydam += ((1.0 if gorunur else 0.0) - self.hap_saydam) * 0.2
        if self.hap_saydam < 0.03:
            self.hap_gen = 0
            return
        font = (self.aile, 11)
        yazi_gen = len(self.hap_yazi) * 7.4
        ek = {"dinliyor": 150, "dusunuyor": 60, "yapiyor": 46, "bilgi": 40}.get(self.hap_mod, 40)
        self.hap_hedef = min(680, max(170, yazi_gen + ek))
        self.hap_gen += (self.hap_hedef - self.hap_gen) * 0.22
        g, y0, yuk = self.hap_gen, 62, 42
        x0 = self.sw / 2 - g / 2
        a = self.hap_saydam
        zemin = karistir(ANAHTAR, HAP_ZEMIN, min(1, a * 1.1))
        # dış parıltı
        renk = {"dinliyor": KIRMIZI, "dusunuyor": VURGU2, "yapiyor": VURGU, "bilgi": SOLUK}.get(self.hap_mod, SOLUK)
        if self.hap_mod == "bilgi":
            renk = getattr(self, "bilgi_renk", SOLUK)
        nabiz = 0.5 + 0.5 * math.sin(t * 4)
        yuvarlak(c, x0 - 2, y0 - 2, x0 + g + 2, y0 + yuk + 2, 22,
                 fill="", outline=karistir(HAP_KENAR, renk, 0.35 + 0.4 * nabiz * a), width=2)
        yuvarlak(c, x0, y0, x0 + g, y0 + yuk, 21, fill=zemin, outline="")
        cx, cy = x0 + 22, y0 + yuk / 2
        yazi_x = cx + 16
        if self.hap_mod == "dinliyor":
            # canlı ses dalgası
            r = 6 + 3 * self.seviyeler[-1]
            c.create_oval(cx - r, cy - r, cx + r, cy + r, fill=KIRMIZI, outline="")
            bx = cx + 18
            for i, s in enumerate(self.seviyeler):
                h = 3 + s * 24 * (0.6 + 0.4 * math.sin(t * 9 + i))
                c.create_line(bx + i * 6, cy - h / 2, bx + i * 6, cy + h / 2,
                              fill=karistir(KIRMIZI, YAZI, i / len(self.seviyeler) * 0.5), width=3, capstyle="round")
            yazi_x = bx + len(self.seviyeler) * 6 + 10
        elif self.hap_mod == "dusunuyor":
            for i in range(3):
                d = 0.5 + 0.5 * math.sin(t * 6 - i * 0.9)
                c.create_oval(cx - 8 + i * 9 - 3, cy - 3 - d * 3, cx - 8 + i * 9 + 3, cy + 3 - d * 3,
                              fill=karistir(HAP_ZEMIN, VURGU2, 0.4 + 0.6 * d), outline="")
            yazi_x = cx + 24
        elif self.hap_mod == "yapiyor":
            a0 = (t * 360) % 360
            c.create_arc(cx - 8, cy - 8, cx + 8, cy + 8, start=a0, extent=270, style="arc", outline=VURGU, width=2)
        else:
            c.create_oval(cx - 4, cy - 4, cx + 4, cy + 4, fill=renk, outline="")
        maks = int((x0 + g - 18 - yazi_x) / 7.2)
        metin = self.hap_yazi if len(self.hap_yazi) <= maks else self.hap_yazi[:max(0, maks - 1)] + "…"
        c.create_text(yazi_x, cy, text=metin, anchor="w", fill=karistir(HAP_ZEMIN, YAZI, a), font=font)

    def _imlec(self, c, t, simdi):
        if not self.imlec_gorunur:
            return
        # yumuşak takip
        self.ix += (self.hx - self.ix) * 0.18
        self.iy += (self.hy - self.iy) * 0.18
        x, y = self.ix, self.iy
        # tık dalgaları
        kalan = []
        for (dx, dy, b) in self.dalgalar:
            p = (simdi - b) / 0.6
            if p < 1:
                kalan.append((dx, dy, b))
                r = 8 + p * 34
                c.create_oval(dx - r, dy - r, dx + r, dy + r, outline=karistir(logo.TURUNCU, ANAHTAR, p), width=3)
        self.dalgalar = kalan
        # DeepDive imleci: V, ucu tıklanan noktada (etiketsiz)
        logo.v_tk(c, x, y, 26)
        lx, ly = x + 16, y + 4
        # yazı balonu (daktilo efekti)
        if self.balon_hedef and simdi < self.balon_bitis:
            if len(self.balon) < len(self.balon_hedef):
                self.balon = self.balon_hedef[:len(self.balon) + 2]
            metin = self.balon + ("▍" if int(t * 2.5) % 2 == 0 else " ")
            gen = min(520, 22 + len(metin) * 7.6)
            bx, by = lx, ly + 26
            if bx + gen > self.sw - 10:
                bx = self.sw - 10 - gen
            yuvarlak(c, bx, by, bx + gen, by + 32, 12, fill=HAP_ZEMIN, outline=HAP_KENAR, width=1)
            c.create_text(bx + 12, by + 16, text=metin, anchor="w", fill=YAZI, font=(self.aile, 11))
        elif self.balon_hedef and simdi >= self.balon_bitis:
            self.balon_hedef = ""
