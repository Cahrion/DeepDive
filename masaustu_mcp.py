"""Claude Code'a ekran/fare/klavye araçları veren MCP sunucusu (stdio)."""
from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from mcp.server.mcpserver import Image, MCPServer

from ajan import Ajan, Durdur

KOK = Path(__file__).parent
DURDUR = KOK / "durdur.flag"
KURU = os.environ.get("SKYDIVE_KURU") == "1"

ajan = Ajan(log=lambda m: print(m, file=sys.stderr), kuru=KURU, api=False)
ajan.jpeg = True
ajan.ekran()  # ölçek hazır olsun

import socket
import time as _t

_udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
KATMAN_PORT = 47711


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
    instructions="Kullanıcının Windows ana ekranını görme ve fare/klavye ile kullanma araçları. "
    "Koordinatlar her zaman son ekran_goruntusu'nün piksel uzayındadır (sol üst 0,0).",
)


def _kaydet(**k):
    k["t"] = datetime.now().isoformat(timespec="seconds")
    with ajan.kayit.open("a", encoding="utf-8") as f:
        f.write(json.dumps(k, ensure_ascii=False) + "\n")


def _yap(ad: str, g: dict) -> str:
    if DURDUR.exists():
        ajan.dur.set()
    _kaydet(eylem=ad, girdi=g)
    try:
        tur, veri = ajan.uygula(ad, g)
    except Durdur:
        return "DURDURULDU: kullanıcı görevi durdurdu. Başka hiçbir araç çağırma, bitir."
    return veri


def _resim(b64: str) -> Image:
    return Image(data=base64.b64decode(b64), format="jpeg")


@sunucu.tool(description="Ana ekranın görüntüsünü alır. Her eylemden sonra sonucu görmek için çağır.")
def ekran_goruntusu() -> Image:
    if DURDUR.exists():
        ajan.dur.set()
    _kaydet(eylem="screenshot")
    katmana(tip="bakiyor")
    return _resim(ajan.ekran())


@sunucu.tool(description="Ekranın bir bölgesini büyütüp gösterir (küçük yazılar için). Koordinatlar tam ekran görüntüsüne göredir.")
def yakinlastir(x0: int, y0: int, x1: int, y1: int) -> Image:
    _kaydet(eylem="zoom", girdi=[x0, y0, x1, y1])
    return _resim(ajan.ekran([x0, y0, x1, y1]))


@sunucu.tool(description="Tıklar. dugme: left/right/middle. adet: 1, 2 (çift) veya 3. mod: ör. 'ctrl' veya 'ctrl+shift' basılıyken tıklar.")
def tikla(x: int, y: int, dugme: str = "left", adet: int = 1, mod: str | None = None) -> str:
    ad = {"right": "right_click", "middle": "middle_click"}.get(dugme) or {2: "double_click", 3: "triple_click"}.get(adet, "left_click")
    g = {"coordinate": [x, y]}
    if mod:
        g["text"] = mod
    return _yap(ad, g)


@sunucu.tool(description="Fareyi (x1,y1)'den (x2,y2)'ye basılı sürükler.")
def surukle(x1: int, y1: int, x2: int, y2: int) -> str:
    return _yap("left_click_drag", {"start_coordinate": [x1, y1], "coordinate": [x2, y2]})


@sunucu.tool(description="Fareyi tıklamadan taşır.")
def fare_tasi(x: int, y: int) -> str:
    return _yap("mouse_move", {"coordinate": [x, y]})


@sunucu.tool(description="Kaydırır. yon: up/down/left/right, miktar: tekerlek tık sayısı.")
def kaydir(x: int, y: int, yon: str = "down", miktar: int = 3) -> str:
    return _yap("scroll", {"coordinate": [x, y], "scroll_direction": yon, "scroll_amount": miktar})


@sunucu.tool(description="Odaktaki alana metin yazar (Türkçe karakter destekli).")
def yaz(metin: str) -> str:
    return _yap("type", {"text": metin})


@sunucu.tool(description="Tuş veya kombinasyon basar: 'Return', 'Tab', 'Escape', 'ctrl+s', 'alt+Tab', 'super'. tekrar: 1-100.")
def tus(tus: str, tekrar: int = 1) -> str:
    return _yap("key", {"text": tus, "repeat": max(1, min(tekrar, 100))})


@sunucu.tool(description="Saniye cinsinden bekler (en çok 60).")
def bekle(saniye: float = 1.0) -> str:
    return _yap("wait", {"duration": min(saniye, 60)})


@sunucu.tool(description="Geri alınamaz bir adımdan ÖNCE çağır (gönderme, silme, satın alma, ödeme, form gönderme, yayınlama, ayar değiştirme). "
             "Kullanıcıya iptal edilebilir 5 sn geri sayım gösterir. Sonuç 'onaylandi' ya da 'iptal'.")
def onay_iste(aciklama: str) -> str:
    katmana(tip="onay", metin=aciklama)
    r = subprocess.run([sys.executable, str(KOK / "geri_sayim.py"), aciklama, "5"])
    ok = r.returncode == 0 and not DURDUR.exists()
    _kaydet(onay=aciklama, sonuc=ok)
    return "onaylandi" if ok else "iptal: bu adımı YAPMA"


@sunucu.tool(description="Refleks: ekranın bir bölgesini yerelde ~20 ms aralıkla izler; orada bir şey değişince/belirince "
             "beklemeden (model beklenmez) değişen alanın ortasına tıklar ve yeni ekranı döndürür. "
             "Bir düğme/pencere/sonuç belirmesini beklerken bekle+ekran_goruntusu yerine bunu kullan. "
             "tikla=false: yalnız değişimi bekler, tıklamaz. Koordinatlar ekran görüntüsü uzayında.")
def degisince_tikla(x0: int, y0: int, x1: int, y1: int, zaman_asimi: float = 10.0, tikla: bool = True) -> list:
    import refleks
    from ajan import hizli_tik
    _kaydet(eylem="refleks", girdi=[x0, y0, x1, y1, tikla])
    a, b = ajan.gercek([x0, y0]), ajan.gercek([x1, y1])
    katmana(tip="bakiyor")
    r = refleks.degisim_bekle((a[0], a[1], b[0], b[1]), min(zaman_asimi, 60), dur=DURDUR.exists)
    if DURDUR.exists():
        return ["DURDURULDU: kullanıcı görevi durdurdu. Başka hiçbir araç çağırma, bitir."]
    if not r:
        return [f"{zaman_asimi} sn içinde bölgede değişim olmadı."]
    mx, my = r["merkez"]
    sx, sy = round((mx - ajan.ofset[0]) * ajan.olcek), round((my - ajan.ofset[1]) * ajan.olcek)
    if tikla and not KURU:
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


SORU_PORT = 47712


@sunucu.tool(description="Komut belirsizse ya da birden çok anlama gelebiliyorsa, ekrandan tahmin edip uygulamak yerine bunu çağır: "
             "kullanıcıya kısa bir soru sorar (ekranda gösterilir, sesle ya da yazıyla cevaplar) ve cevabı döndürür.")
def kullaniciya_sor(soru: str) -> str:
    _kaydet(soru=soru)
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))
    katmana(tip="soru", metin=soru, port=s.getsockname()[1])
    s.settimeout(1.0)
    son = _t.time() + 90
    while _t.time() < son:
        if DURDUR.exists():
            return "DURDURULDU: kullanıcı görevi durdurdu. Başka hiçbir araç çağırma, bitir."
        try:
            veri, _ = s.recvfrom(65536)
        except socket.timeout:
            continue
        cevap = veri.decode("utf-8").strip()
        _kaydet(cevap=cevap)
        return f"Kullanıcının cevabı: {cevap}" if cevap else "Kullanıcı cevap vermedi; görevi yapmadan bitir."
    return "90 sn içinde cevap gelmedi; görevi yapmadan bitir ve ne sorduğunu söyle."


if __name__ == "__main__":
    sunucu.run("stdio")
