"""DeepDive logosu: imleç biçiminde, içinde ışınlı bir kıvılcım (Claude'un sıcak turuncusu).
Aynı geometri hem simge (PNG/ICO) hem ekrandaki hareketli imleç hem de sesli moddaki canlı logo için kullanılır."""
from __future__ import annotations

import math

TURUNCU = "#D97757"
KOYU = "#A8492B"
KREM = "#FBF3EA"
GOLGE = "#1a1210"

# ucu (0,0) olan ok imleç; birim ≈ yükseklik
OK = [(0.0, 0.0), (0.0, 0.98), (0.25, 0.77), (0.43, 1.14), (0.60, 1.06), (0.43, 0.70), (0.76, 0.70)]
KIVILCIM = (0.25, 0.52)  # ok gövdesinin içindeki kıvılcım merkezi


def ok(x: float, y: float, olcek: float, egim: float = 0.0) -> list[float]:
    """Ok çokgeni (düz liste). egim: radyan, ucun etrafında döndürür (dalış hareketi için)."""
    c, s = math.cos(egim), math.sin(egim)
    out = []
    for px, py in OK:
        px, py = px * olcek, py * olcek
        out += [x + px * c - py * s, y + px * s + py * c]
    return out


def kivilcim(x: float, y: float, olcek: float, faz: float = 0.0, canli: float = 0.0, egim: float = 0.0):
    """Işınlar: [(x0,y0,x1,y1,kalınlık)]. faz döndürür, canli (0..1) ışınları uzatır (ses seviyesi)."""
    c, s = math.cos(egim), math.sin(egim)
    kx, ky = KIVILCIM[0] * olcek, KIVILCIM[1] * olcek
    mx, my = x + kx * c - ky * s, y + kx * s + ky * c
    isinlar = []
    n = 8
    for i in range(n):
        a = faz + i * 2 * math.pi / n + 0.2
        uzun = (0.15 if i % 2 == 0 else 0.095) * (1 + 0.55 * canli * (0.6 + 0.4 * math.sin(faz * 3 + i)))
        ic = 0.035
        isinlar.append((mx + math.cos(a) * ic * olcek, my + math.sin(a) * ic * olcek,
                        mx + math.cos(a) * uzun * olcek, my + math.sin(a) * uzun * olcek,
                        max(1.0, olcek * (0.05 if i % 2 == 0 else 0.038))))
    return (mx, my), isinlar


def ciz_tk(c, x: float, y: float, olcek: float, faz: float = 0.0, canli: float = 0.0, egim: float = 0.0,
           golge: bool = True, tag: str | None = None, renk: str = TURUNCU, **kw):
    """tkinter Canvas'a logo/imleç çizer. (x, y) okun ucu."""
    kw = {"tags": tag} if tag else kw
    if golge:
        c.create_polygon(ok(x + olcek * 0.04, y + olcek * 0.05, olcek, egim), fill=GOLGE, outline="", **kw)
    c.create_polygon(ok(x, y, olcek, egim), fill=renk, outline=KREM, width=max(1.0, olcek * 0.045),
                     joinstyle="round", **kw)
    (mx, my), isinlar = kivilcim(x, y, olcek, faz, canli, egim)
    for x0, y0, x1, y1, k in isinlar:
        c.create_line(x0, y0, x1, y1, fill=KREM, width=k, capstyle="round", **kw)


# ---------------- V imleç: aşağıyı gösteren ok ucu (ucu tıklanan nokta) ----------------
V_ACIK = "#F2A86F"
V_KOYU = "#E2703F"


def v_imlec(x: float, y: float, olcek: float):
    """Ucu (x, y) olan V: sol kanat, sağ kanat çokgenleri ve üstteki çentik noktası."""
    sol_ust, sag_ust = (x - 0.5 * olcek, y - 0.79 * olcek), (x + 0.5 * olcek, y - 0.79 * olcek)
    centik = (x, y - 0.46 * olcek)  # oranlar logo görselindeki V'den
    return [(x, y), sol_ust, centik], [(x, y), centik, sag_ust], centik


def v_tk(c, x: float, y: float, olcek: float, **kw):
    sol, sag, _ = v_imlec(x, y, olcek)
    c.create_polygon([v for p in sol for v in p], fill=V_ACIK, outline="", **kw)
    c.create_polygon([v for p in sag for v in p], fill=V_KOYU, outline="", **kw)


# ---------------- logo görseli (kullanıcının verdiği paraşüt; beyaz zemini kaldırılmış) ----------------
from pathlib import Path as _P
LOGO_PNG = _P(__file__).parent / "deepdive-logo.png"


def logo_hazirla(kaynak: str):
    """Beyaz zemini saydamlaştırır (renkleri beyazdan ayrıştırarak, parıltı yumuşak kalır), kırpar, kaydeder."""
    from PIL import Image
    import numpy as np
    a = np.asarray(Image.open(kaynak).convert("RGB")).astype(np.float32) / 255
    alfa = np.clip((1 - a.min(axis=2)) * 1.6, 0, 1) ** 0.7   # beyaza uzaklık; koyu zeminde de dolgun görünsün
    alfa[alfa < 0.12] = 0  # JPEG gürültüsü
    alfa = np.where(alfa < 0.5, alfa * 0.35, alfa)  # zayıf parıltı koyu zeminde çamurlu durmasın
    renk = np.where(alfa[..., None] > 0, (a - (1 - alfa[..., None])) / np.maximum(alfa[..., None], 1e-3), 0)
    rgba = np.dstack([np.clip(renk, 0, 1), alfa])
    im = Image.fromarray((rgba * 255).astype(np.uint8), "RGBA")
    kutu = im.getchannel("A").point(lambda v: 255 if v > 60 else 0).getbbox()
    pay = 20
    im = im.crop((max(0, kutu[0] - pay), max(0, kutu[1] - pay), min(im.width, kutu[2] + pay), min(im.height, kutu[3] + pay)))
    kenar = max(im.size)
    kare = Image.new("RGBA", (kenar, kenar), (0, 0, 0, 0))
    kare.paste(im, ((kenar - im.width) // 2, (kenar - im.height) // 2))
    kare.save(LOGO_PNG)
    return kare


def logo_resmi(boy: int):
    """tkinter için saydam logo (PhotoImage). Referansı çağıran saklamalı."""
    from PIL import Image, ImageTk
    im = Image.open(LOGO_PNG).resize((boy, boy), Image.LANCZOS)
    return ImageTk.PhotoImage(im)


# ---------------- paraşüt logosu (çizim; eski): kubbe + ipler, ipler bizim imlecin ucunda birleşir ----------------
KUBBE_RENK = ["#C9643F", "#E08355", "#F0A273", "#E08355", "#C9643F"]
IP_RENK = "#E89466"
PANEL = 5


def _kubbe_ust(x: float) -> float:
    """Kubbenin üst eğrisi (birim genişlik, -0.5..0.5); y aşağı doğru artar."""
    return 0.33 - 0.33 * math.sqrt(max(0.0, 1 - (x / 0.5) ** 2))


def parasut_geometri(cx: float, ust: float, gen: float):
    """Paneller (çokgen noktaları), iplerin başları, imleç ucu. gen: kubbe genişliği (piksel)."""
    P = lambda x, y: (cx + x * gen, ust + y * gen)
    paneller, eklemler = [], []
    def dikis(xj, ters=False):  # tepeden (0,0) eklem noktasına kıvrılan dikiş
        aralik = range(10, -1, -1) if ters else range(11)
        return [P(xj * math.sin(math.pi / 2 * k / 10), 0.33 - 0.33 * math.cos(math.pi / 2 * k / 10)) for k in aralik]
    for i in range(PANEL):
        x0, x1 = -0.5 + i / PANEL, -0.5 + (i + 1) / PANEL
        nokta = dikis(x0)
        for k in range(11):  # alt kenar: yukarı kavisli etek dilimi
            x = x0 + (x1 - x0) * k / 10
            nokta.append(P(x, 0.33 - 0.06 * math.sin(math.pi * k / 10)))
        nokta += dikis(x1, ters=True)
        paneller.append(nokta)
    for i in range(PANEL + 1):
        eklemler.append(P(-0.5 + i / PANEL, 0.33))
    uc = P(0.0, 0.74)
    return paneller, eklemler, uc


def parasut_tk(c, cx: float, ust: float, gen: float, tag: str | None = None):
    """tkinter Canvas'a paraşüt logosu (animasyonsuz)."""
    kw = {"tags": tag} if tag else {}
    paneller, eklemler, uc = parasut_geometri(cx, ust, gen)
    for x, y in eklemler:
        c.create_line(x, y, uc[0], uc[1], fill=IP_RENK, width=max(1.0, gen * 0.012), **kw)
    for i, nokta in enumerate(paneller):
        c.create_polygon([v for p in nokta for v in p], fill=KUBBE_RENK[i % len(KUBBE_RENK)],
                         outline=KREM, width=max(1.0, gen * 0.01), smooth=False, **kw)
    olcek = gen * 0.30
    v_tk(c, uc[0], uc[1] + 0.58 * olcek, olcek, **kw)  # ipler V'nin çentiğinde birleşir


def parasut_png(yol: str, boyut: int = 512, zemin: bool = True):
    """Uygulama simgesi: siyah yuvarlak kare, ortada paraşüt ve altında imleç (yazısız)."""
    from PIL import Image, ImageDraw, ImageFilter
    k = 4
    B = boyut * k
    im = Image.new("RGBA", (B, B), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    if zemin:
        d.rounded_rectangle([B * 0.04, B * 0.04, B * 0.96, B * 0.96], radius=B * 0.2, fill=(20, 18, 17, 255),
                            outline=(70, 62, 58, 255), width=int(B * 0.006))
    gen = B * 0.58
    cx, ust = B * 0.5, B * 0.17
    # sıcak parıltı
    parilti = Image.new("RGBA", (B, B), (0, 0, 0, 0))
    ImageDraw.Draw(parilti).ellipse([cx - gen * 0.55, ust - gen * 0.05, cx + gen * 0.55, ust + gen * 0.55],
                                    fill=(217, 119, 87, 90))
    im = Image.alpha_composite(im, parilti.filter(ImageFilter.GaussianBlur(B * 0.05)))
    d = ImageDraw.Draw(im)
    paneller, eklemler, uc = parasut_geometri(cx, ust, gen)
    for x, y in eklemler:
        d.line([(x, y), uc], fill=IP_RENK, width=int(gen * 0.012))
    for i, nokta in enumerate(paneller):
        d.polygon(nokta, fill=KUBBE_RENK[i % len(KUBBE_RENK)])
        d.line(nokta + [nokta[0]], fill=KREM, width=int(gen * 0.01), joint="curve")
    # V imleç: ipler çentiğinde birleşir
    olcek = gen * 0.30
    sol, sag, _ = v_imlec(uc[0], uc[1] + 0.58 * olcek, olcek)
    d.polygon(sol, fill=V_ACIK)
    d.polygon(sag, fill=V_KOYU)
    im = im.resize((boyut, boyut), Image.LANCZOS)
    im.save(yol)
    return im


def png(yol: str, boyut: int = 256, zemin: tuple | None = None):
    """Simge dosyası üretir (PIL, 4x örnekleme ile yumuşak kenar)."""
    from PIL import Image, ImageDraw
    k = 4
    B = boyut * k
    im = Image.new("RGBA", (B, B), zemin or (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    olcek = B * 0.80
    x, y = B * 0.20, B * 0.06
    nokta = lambda l: list(zip(l[::2], l[1::2]))
    d.polygon(nokta(ok(x + olcek * 0.03, y + olcek * 0.04, olcek)), fill=(26, 18, 16, 120))
    d.polygon(nokta(ok(x, y, olcek)), fill=TURUNCU)
    d.line(nokta(ok(x, y, olcek)) + [nokta(ok(x, y, olcek))[0]], fill=KREM, width=int(olcek * 0.04), joint="curve")
    _, isinlar = kivilcim(x, y, olcek, 0.0, 0.0)
    for x0, y0, x1, y1, kal in isinlar:
        d.line([(x0, y0), (x1, y1)], fill=KREM, width=int(kal))
        for px, py in ((x0, y0), (x1, y1)):
            r = kal / 2
            d.ellipse([px - r, py - r, px + r, py + r], fill=KREM)
    im = im.resize((boyut, boyut), Image.LANCZOS)
    im.save(yol)
    return im


def _kirp_kare(im, pay: float = 0.04):
    """Saydam kenarları atar, kare tuvale ortalar."""
    from PIL import Image
    kutu = im.getchannel("A").point(lambda v: 255 if v > 8 else 0).getbbox()
    im = im.crop(kutu)
    kenar = int(max(im.size) * (1 + 2 * pay))
    kare = Image.new("RGBA", (kenar, kenar), (0, 0, 0, 0))
    kare.paste(im, ((kenar - im.width) // 2, (kenar - im.height) // 2))
    return kare


def blenderdan(klasor: str):
    """blender_logo.py çıktılarından (logo-3b.png, simge-3b.png) uygulama görsellerini üretir."""
    from PIL import Image
    k = _P(__file__).parent
    logo = _kirp_kare(Image.open(_P(klasor) / "logo-3b.png").convert("RGBA"))
    logo.resize((768, 768), Image.LANCZOS).save(LOGO_PNG)
    simge = _kirp_kare(Image.open(_P(klasor) / "simge-3b.png").convert("RGBA"), pay=0.0)
    simge.resize((256, 256), Image.LANCZOS).save(str(k / "deepdive.png"))
    simge.save(str(k / "deepdive.ico"), sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    return logo


if __name__ == "__main__":
    import sys
    from PIL import Image, ImageDraw
    k = _P(__file__).parent
    if len(sys.argv) > 2 and sys.argv[1] == "--blender":
        im = blenderdan(sys.argv[2])
    else:
        im = logo_hazirla(sys.argv[1] if len(sys.argv) > 1 else str(k / "logo-kaynak.jpg"))
        im.resize((256, 256), Image.LANCZOS).save(str(k / "deepdive.png"))
        im.save(str(k / "deepdive.ico"), sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    im2 = Image.new("RGBA", (1024, 1024), (0, 0, 0, 0))
    sol, sag, _ = v_imlec(512, 900, 1000)
    ImageDraw.Draw(im2).polygon(sol, fill=V_ACIK); ImageDraw.Draw(im2).polygon(sag, fill=V_KOYU)
    im2.resize((256, 256), Image.LANCZOS).save(str(k / "deepdive-imlec.png"))
    # kontrol: koyu ve açık zeminde
    on = Image.new("RGBA", (520, 260), (20, 18, 17, 255))
    on.paste(Image.new("RGBA", (260, 260), (245, 245, 245, 255)), (260, 0))
    kucuk = im.resize((240, 240), Image.LANCZOS)
    on.alpha_composite(kucuk, (10, 10)); on.alpha_composite(kucuk, (270, 10))
    on.save(str(k / "deepdive-onizleme.png"))
    print("deepdive-logo.png, deepdive.png, deepdive.ico, deepdive-imlec.png yazıldı")
