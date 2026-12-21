"""Claude Code'a ekran/fare/klavye araçları veren MCP sunucusu (stdio)."""
from __future__ import annotations

import base64
import json
import os
import re
import socket
import subprocess
import sys
import time as _t
from datetime import datetime
from pathlib import Path

from mcp.server.mcpserver import Image, MCPServer

import uia
from ajan import Ajan, Durdur

KOK = Path(__file__).parent
DURDUR = KOK / "durdur.flag"
KAPI = KOK / "kapi.flag"          # varsa eylemler bekler (konuşma bitmeden önden gönderilen görev)
KESIN = KOK / "kesin-metin.txt"   # kapı açılınca kesin komut metni (önden gönderilenden farklı olabilir)
SESLI = KOK / "sesli.flag"        # görev sesli komuttan geldiyse: onay açıkça "evet" ister
KURU = os.environ.get("SKYDIVE_KURU") == "1"
DUR_MESAJ = "DURDURULDU: kullanıcı görevi durdurdu. Başka hiçbir araç çağırma, bitir."

ajan = Ajan(log=lambda m: print(m, file=sys.stderr), kuru=KURU, api=False)
ajan.jpeg = True
ajan.ekran()  # ölçek hazır olsun
uia.onden_yukle()  # Başlat menüsü uygulama listesi

_udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
KATMAN_PORT = 47711
_son_onay = [0.0]
ONAY_GECERLI_SN = 30  # onay_iste'den sonra bu süre içinde riskli düğmeye tıklanabilir


def katmana(**olay):
    olay.setdefault("t", _t.time())
    try:
        _udp.sendto(json.dumps(olay, ensure_ascii=False).encode("utf-8"), ("127.0.0.1", KATMAN_PORT))
    except Exception:
        pass


def _bildirim(ad, pos, g):
    katmana(tip=ad, x=pos[0] if pos else None, y=pos[1] if pos else None,
            metin=g.get("text") if ad in ("type", "key") else None)
    if pos and ad not in ("type", "key") and IMLEC_GECIKME:
        _t.sleep(IMLEC_GECIKME)  # katmandaki imleç hedefe varsın, sonra tıkla


IMLEC_GECIKME = float(os.environ.get("SKYDIVE_IMLEC_GECIKME", "0.06"))  # eskiden 0.35; katman imleci için
ajan.bildirim = _bildirim

sunucu = MCPServer(
    "masaustu",
    instructions="Kullanıcının Windows ekranını görme ve fare/klavye ile kullanma araçları. "
    "Koordinatlar her zaman son ekran_goruntusu'nün piksel uzayındadır (sol üst 0,0). "
    "Uygulama açmak için uygulama_ac, web adresi/arama için url_ac, düğme/menü/alan için önce ogeye_tikla "
    "(adla, koordinatsız) kullan; bunlar işe yaramazsa piksel koordinatıyla tikla.",
)


def _kaydet(**k):
    k["t"] = datetime.now().isoformat(timespec="seconds")
    with ajan.kayit.open("a", encoding="utf-8") as f:
        f.write(json.dumps(k, ensure_ascii=False) + "\n")


def _kapi() -> str | None:
    """Önden gönderilen görevde kullanıcı konuşmayı bitirene kadar eylem yapılmaz.
    Dönüş: None = durduruldu; "" = not yok; aksi halde modele iletilecek not.
    Kesin metin (KESIN) kapı beklenmeden de gelmiş olabilir: ilk eylem aracı onu okur ve tüketir."""
    if KAPI.exists():
        katmana(tip="bakiyor")
        while KAPI.exists():
            if DURDUR.exists():
                ajan.dur.set()
                return None
            _t.sleep(0.02)
    if DURDUR.exists():
        ajan.dur.set()
        return None
    if not KESIN.exists():
        return ""
    try:
        d = json.loads(KESIN.read_text(encoding="utf-8"))
        KESIN.unlink(missing_ok=True)
    except (OSError, ValueError):
        return ""
    if d.get("degisti"):
        return (f"!Komut değişti: kullanıcı konuşmayı bitirdi, kesin komut: “{d.get('metin')}”. "
                "Bu adımı YAPMADIM. Kesin komuta göre yeniden planla.")
    return f"\n(Not: konuşma bitti, kesin komut: “{d.get('metin')}”.)"


def _kapi_gec() -> tuple[str | None, str]:
    """(engel, not): engel None değilse aracı çalıştırma, engeli döndür."""
    n = _kapi()
    if n is None:
        return DUR_MESAJ, ""
    if n.startswith("!"):
        return n[1:], ""
    return None, n


def _yap(ad: str, g: dict) -> str:
    engel, not_ = _kapi_gec()
    if engel:
        return engel
    if DURDUR.exists():
        ajan.dur.set()
    _kaydet(eylem=ad, girdi=g)
    try:
        tur, veri = ajan.uygula(ad, g)
    except Durdur:
        return DUR_MESAJ
    return veri + not_


def _resim(b64: str) -> Image:
    return Image(data=base64.b64decode(b64), format="jpeg")


def _risk_denetle(x: int, y: int) -> str | None:
    """Tıklanacak yer 'Gönder/Sil/Öde…' gibi bir düğmeyse ve yakında onay alınmadıysa tıklamayı engeller."""
    if KURU or _t.time() - _son_onay[0] < ONAY_GECERLI_SN:
        return None
    ad = uia.noktadaki_ad(*ajan.gercek([x, y]))
    if uia.riskli_mi(ad):
        _kaydet(engellendi=ad, x=x, y=y)
        return (f"RİSKLİ: tıklanacak öğe “{ad}” geri alınamaz bir iş gibi görünüyor. Tıklamadım. "
                "Önce onay_iste çağır; 'onaylandi' gelirse aynı tıklamayı tekrar yap.")
    return None


@sunucu.tool(description="Ekranın görüntüsünü alır. Her eylemden sonra sonucu görmek için çağır.")
def ekran_goruntusu() -> Image:
    if DURDUR.exists():
        ajan.dur.set()
    _kaydet(eylem="screenshot")
    katmana(tip="bakiyor")
    return _resim(ajan.ekran())


@sunucu.tool(description="Ekranın bir bölgesini büyütüp gösterir (küçük yazılar için). Koordinatlar tam ekran görüntüsüne göredir.")
def yakinlastir(x0: int, y0: int, x1: int, y1: int) -> Image:
    if DURDUR.exists():
        ajan.dur.set()
    _kaydet(eylem="zoom", girdi=[x0, y0, x1, y1])
    return _resim(ajan.ekran([x0, y0, x1, y1]))


@sunucu.tool(description="Hangi monitörün görüleceğini/kullanılacağını seçer. no=0: ana ekran, 1..: monitör sırası. "
             "Seçimden sonra yeni ekran görüntüsünü döndürür; koordinatlar artık o monitöre göredir.")
def ekran_sec(no: int = 0) -> list:
    sayi = len(ajan._sct.monitors) - 1 if ajan._sct else 1
    if no < 0 or no > sayi:
        return [f"HATA: {sayi} monitör var; 0 (ana) ile {sayi} arası seç."]
    ajan.ekran_no = no or None
    _kaydet(eylem="ekran_sec", girdi=no)
    return [f"Monitör {no or 'ana'} seçildi ({sayi} monitör var).", _resim(ajan.ekran())]


@sunucu.tool(description="Tıklar. dugme: left/right/middle. adet: 1, 2 (çift) veya 3. mod: ör. 'ctrl' veya 'ctrl+shift' basılıyken tıklar.")
def tikla(x: int, y: int, dugme: str = "left", adet: int = 1, mod: str | None = None) -> str:
    engel, not_ = _kapi_gec()
    if engel:
        return engel
    if (r := _risk_denetle(x, y)):
        return r
    ad = {"right": "right_click", "middle": "middle_click"}.get(dugme) or {2: "double_click", 3: "triple_click"}.get(adet, "left_click")
    g = {"coordinate": [x, y]}
    if mod:
        g["text"] = mod
    return _yap(ad, g) + not_


@sunucu.tool(description="Fareyi (x1,y1)'den (x2,y2)'ye basılı sürükler.")
def surukle(x1: int, y1: int, x2: int, y2: int) -> str:
    return _yap("left_click_drag", {"start_coordinate": [x1, y1], "coordinate": [x2, y2]})


@sunucu.tool(description="Fareyi tıklamadan taşır.")
def fare_tasi(x: int, y: int) -> str:
    return _yap("mouse_move", {"coordinate": [x, y]})


@sunucu.tool(description="Kaydırır. yon: up/down/left/right, miktar: tekerlek tık sayısı.")
def kaydir(x: int, y: int, yon: str = "down", miktar: int = 3) -> str:
    return _yap("scroll", {"coordinate": [x, y], "scroll_direction": yon, "scroll_amount": miktar})


@sunucu.tool(description="Odaktaki alana metin yazar (Türkçe karakter destekli, panoyu kullanmaz). \\n Enter olarak basılır.")
def yaz(metin: str) -> str:
    return _yap("type", {"text": metin})


@sunucu.tool(description="Tuş veya kombinasyon basar: 'Return', 'Tab', 'Escape', 'ctrl+s', 'alt+Tab', 'super'. tekrar: 1-100.")
def tus(tus: str, tekrar: int = 1) -> str:
    return _yap("key", {"text": tus, "repeat": max(1, min(tekrar, 100))})


@sunucu.tool(description="Saniye cinsinden bekler (en çok 60).")
def bekle(saniye: float = 1.0) -> str:
    return _yap("wait", {"duration": min(saniye, 60)})


@sunucu.tool(description="Bir uygulamayı adıyla açar (ör. 'Not Defteri', 'Chrome', 'Hesap Makinesi', 'Ayarlar', 'Excel'). "
             "Başlat menüsünden aramaktan çok daha hızlı. Yeni pencere öne gelince ekran görüntüsünü döndürür.")
def uygulama_ac(ad: str) -> list:
    engel, not_ = _kapi_gec()
    if engel:
        return [engel]
    _kaydet(eylem="uygulama_ac", girdi=ad)
    katmana(tip="yapiyor", metin=f"{ad} açılıyor")
    if KURU:
        return [f"OK (kuru mod: '{ad}' açılmadı)"]
    sonuc = uia.uygulama_ac(ad)
    return [sonuc + not_, _resim(ajan.ekran())]


@sunucu.tool(description="Varsayılan tarayıcıda bir web adresi açar (ör. 'youtube.com', 'https://…'). Adres değilse Google'da arar "
             "(ör. 'istanbul hava durumu'). Ekran görüntüsünü döndürür.")
def url_ac(adres: str) -> list:
    engel, not_ = _kapi_gec()
    if engel:
        return [engel]
    _kaydet(eylem="url_ac", girdi=adres)
    katmana(tip="yapiyor", metin="Tarayıcı açılıyor")
    if KURU:
        return [f"OK (kuru mod: '{adres}' açılmadı)"]
    sonuc = uia.url_ac(adres)
    return [sonuc + not_, _resim(ajan.ekran())]


@sunucu.tool(description="Öndeki pencerenin (ya da başlığında 'pencere' geçen pencerenin) tıklanabilir öğelerini listeler: "
             "tür, ad ve ekran görüntüsü koordinatı. Küçük/kalabalık arayüzde hedefi tahmin etmek yerine kullan.")
def ogeleri_listele(pencere: str = "") -> str:
    _kaydet(eylem="ogeleri_listele", girdi=pencere)
    baslik, liste = uia.ogeler(pencere)
    if not liste:
        return f"HATA: “{baslik or pencere or 'ön pencere'}” içinde öğe okunamadı; ekran görüntüsüyle devam et."
    satir = [f"Pencere: “{baslik}” ({len(liste)} öğe)"]
    for o in liste:
        x, y = ajan.goruntu((o["x"], o["y"]))
        satir.append(f"- {o['tur']}: “{o['ad']}” @ {x},{y}" + ("" if o["etkin"] else " (pasif)"))
    return "\n".join(satir)


@sunucu.tool(description="Öndeki penceredeki bir düğme/menü/sekme/bağlantı/metin kutusunu ADIYLA bulup tıklar (koordinat gerekmez). "
             "tur: 'düğme', 'menü', 'sekme', 'metin kutusu', 'bağlantı', 'liste öğesi' (isteğe bağlı). "
             "sira: aynı adlı birden çok öğe varsa kaçıncısı. Öğe belirene kadar 3 sn bekler.")
def ogeye_tikla(ad: str, tur: str = "", sira: int = 1, cift: bool = False, pencere: str = "") -> str:
    engel, not_ = _kapi_gec()
    if engel:
        return engel
    o = uia.oge_bul(ad, tur, max(1, sira), pencere)
    if not o:
        _kaydet(eylem="ogeye_tikla", girdi=ad, sonuc="bulunamadi")
        return f"HATA: “{ad}” adlı öğe bulunamadı. ogeleri_listele ile adlara bak ya da ekran görüntüsünden tıkla."
    x, y = ajan.goruntu((o["x"], o["y"]))
    if (r := _risk_denetle(x, y)) or (_t.time() - _son_onay[0] >= ONAY_GECERLI_SN and not KURU and uia.riskli_mi(o["ad"])
                                      and (r := f"RİSKLİ: “{o['ad']}” geri alınamaz görünüyor. Tıklamadım; önce onay_iste çağır.")):
        return r
    sonuc = _yap("double_click" if cift else "left_click", {"coordinate": [x, y]})
    return f"{o['tur']} “{o['ad']}” ({x},{y}): {sonuc}" + not_


def _soru_sor(soru: str, sure: float = 90) -> str | None:
    """Katmanda soru gösterir, sesli/yazılı cevabı bekler. None = durduruldu, '' = cevap yok."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))
    katmana(tip="soru", metin=soru, port=s.getsockname()[1])
    s.settimeout(0.5)
    son = _t.time() + sure
    while _t.time() < son:
        if DURDUR.exists():
            return None
        try:
            veri, _ = s.recvfrom(65536)
        except socket.timeout:
            continue
        return veri.decode("utf-8").strip()
    return ""


EVET = re.compile(r"\b(evet|onayl[ıi]yorum|onayla|onay|tamam|yap|olur|devam|g[oö]nder|kabul)\b", re.I)
HAYIR = re.compile(r"\b(hay[ıi]r|yapma|iptal|vazge[cç]|dur)\b", re.I)


@sunucu.tool(description="Geri alınamaz bir adımdan ÖNCE çağır (gönderme, silme, satın alma, ödeme, form gönderme, yayınlama, ayar değiştirme). "
             "Yazılı görevde iptal edilebilir 5 sn geri sayım; sesli görevde kullanıcı açıkça 'evet' demeden onaylanmaz. "
             "Sonuç 'onaylandi' ya da 'iptal'.")
def onay_iste(aciklama: str) -> str:
    if (engel := _kapi_gec()[0]):
        return engel
    if SESLI.exists():
        cevap = _soru_sor(f"Onay: {aciklama} — “evet” ya da “hayır”?", 30)
        ok = bool(cevap) and bool(EVET.search(cevap)) and not HAYIR.search(cevap) and not DURDUR.exists()
    else:
        katmana(tip="onay", metin=aciklama)
        r = subprocess.run([sys.executable, str(KOK / "geri_sayim.py"), aciklama, "5"])
        ok = r.returncode == 0 and not DURDUR.exists()
    _kaydet(onay=aciklama, sonuc=ok)
    if ok:
        _son_onay[0] = _t.time()
    return "onaylandi" if ok else "iptal: bu adımı YAPMA"


@sunucu.tool(description="Refleks: ekranın bir bölgesini yerelde ~20 ms aralıkla izler; orada bir şey değişince/belirince "
             "beklemeden (model beklenmez) değişen alanın ortasına tıklar ve yeni ekranı döndürür. "
             "Bir düğme/pencere/sonuç belirmesini beklerken bekle+ekran_goruntusu yerine bunu kullan. "
             "tikla=false: yalnız değişimi bekler, tıklamaz. Koordinatlar ekran görüntüsü uzayında.")
def degisince_tikla(x0: int, y0: int, x1: int, y1: int, zaman_asimi: float = 10.0, tikla: bool = True) -> list:
    import refleks
    from ajan import hizli_tik
    if (engel := _kapi_gec()[0]):
        return [engel]
    _kaydet(eylem="refleks", girdi=[x0, y0, x1, y1, tikla])
    a, b = ajan.gercek([x0, y0]), ajan.gercek([x1, y1])
    katmana(tip="bakiyor")
    r = refleks.degisim_bekle((a[0], a[1], b[0], b[1]), min(zaman_asimi, 60), dur=DURDUR.exists)
    if DURDUR.exists():
        return [DUR_MESAJ]
    if not r:
        return [f"{zaman_asimi} sn içinde bölgede değişim olmadı."]
    mx, my = r["merkez"]
    sx, sy = ajan.goruntu((mx, my))
    if tikla and not KURU:
        if (risk := _risk_denetle(sx, sy)):
            return [risk, _resim(ajan.ekran())]
        ENJ = KOK / "enjekte.flag"
        ENJ.touch()
        try:
            hizli_tik((mx, my))
        finally:
            ENJ.unlink(missing_ok=True)
    t_tik = _t.perf_counter()
    katmana(tip="left_click" if tikla else "bakiyor", x=sx, y=sy)
    ms = lambda d: round(d * 1000)
    ozet = (f"Değişim {sx},{sy} civarında algılandı ({r['tur']} yoklama); "
            f"algılama {ms(r['algilama_t'] - r['yakalama_t'])} ms"
            + (f", algılama→tık {ms(t_tik - r['algilama_t'])} ms, tıklandı." if tikla else "."))
    _kaydet(refleks=ozet)
    return [ozet, _resim(ajan.ekran())]


@sunucu.tool(description="Komut belirsizse ya da birden çok anlama gelebiliyorsa, ekrandan tahmin edip uygulamak yerine bunu çağır: "
             "kullanıcıya kısa bir soru sorar (ekranda gösterilir, sesle ya da yazıyla cevaplar) ve cevabı döndürür.")
def kullaniciya_sor(soru: str) -> str:
    if (engel := _kapi_gec()[0]):
        return engel
    _kaydet(soru=soru)
    cevap = _soru_sor(soru, 90)
    if cevap is None:
        return DUR_MESAJ
    _kaydet(cevap=cevap)
    return f"Kullanıcının cevabı: {cevap}" if cevap else "Kullanıcı cevap vermedi; görevi yapmadan bitir ve ne sorduğunu söyle."


@sunucu.tool(description="Ekranda bir yeri TIKLAMADAN işaretler (parlayan halka/çerçeve + kısa yazı), kullanıcıya göstermek için: "
             "'nereye basayım', 'göster', 'hangisi' gibi isteklerde kullan. (x, y) son ekran_goruntusu uzayında hedefin ortası; "
             "bir alanı çevrelemek için gen/yuk (piksel) ver. metin kısa olsun (ör. 'Buraya bas', '1. Dosya'). "
             "Yeni işaret öncekileri silmez; temizle=true önce eski işaretleri kaldırır. İşaretler ~25 sn ya da yeni görev gelene kadar kalır.")
def isaretle(x: int, y: int, metin: str = "Buraya bas", gen: int = 0, yuk: int = 0, temizle: bool = False) -> str:
    if (engel := _kapi_gec()[0]):
        return engel
    gx, gy = ajan.gercek((x, y))
    if gen and yuk:
        x0, y0 = ajan.gercek((x - gen / 2, y - yuk / 2))
        x1, y1 = ajan.gercek((x + gen / 2, y + yuk / 2))
        kutu = [x0, y0, x1, y1]
    else:
        kutu = None
    _kaydet(isaret=metin, x=x, y=y)
    katmana(tip="isaret", x=gx, y=gy, kutu=kutu, metin=metin[:60], temizle=temizle)
    return f"İşaretlendi ({x},{y}): {metin}. Kullanıcı görüyor; tıklama yapılmadı."


if __name__ == "__main__":
    sunucu.run("stdio")
