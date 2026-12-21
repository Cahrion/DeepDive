"""Refleks: ekranın bir bölgesini yerelde hızla izler, değişince (isterse) değişen yere tıklar.

Model "şu bölgede bir şey belirince tıkla" diye önceden planlar; tepkiyi model değil bu döngü verir.
Böylece ekran değişikliği → eylem süresi model gecikmesine (saniyeler) değil yakalama hızına (~10–40 ms) bağlı olur."""
from __future__ import annotations

import time
from typing import Callable

import mss
import numpy as np


def _gri(img) -> np.ndarray:
    a = np.frombuffer(img.bgra, dtype=np.uint8).reshape(img.height, img.width, 4)
    return a[:, :, :3].astype(np.int16).sum(axis=2)  # 0..765


def degisim_bekle(bolge: tuple[int, int, int, int], zaman_asimi: float = 10.0, esik: int = 60,
                  en_az_piksel: int = 30, dur: Callable[[], bool] = lambda: False) -> dict | None:
    """bolge: gerçek ekran koordinatı (x0, y0, x1, y1). Değişim olursa
    {'kutu': (x0,y0,x1,y1) gerçek, 'merkez': (x,y), 'algilama_s': yakalama başı→algılama, 'tur': n} döndürür."""
    x0, y0, x1, y1 = bolge
    alan = {"left": int(x0), "top": int(y0), "width": max(1, int(x1 - x0)), "height": max(1, int(y1 - y0))}
    with mss.MSS() as sct:
        taban = _gri(sct.grab(alan))
        son = time.perf_counter() + zaman_asimi
        n = 0
        while time.perf_counter() < son:
            if dur():
                return None
            t_yak = time.perf_counter()
            simdi = _gri(sct.grab(alan))
            n += 1
            fark = np.abs(simdi - taban) > esik
            if int(fark.sum()) >= en_az_piksel:
                ys, xs = np.nonzero(fark)
                kx0, kx1 = int(np.percentile(xs, 2)), int(np.percentile(xs, 98))
                ky0, ky1 = int(np.percentile(ys, 2)), int(np.percentile(ys, 98))
                kutu = (x0 + kx0, y0 + ky0, x0 + kx1, y0 + ky1)
                return {"kutu": kutu, "merkez": ((kutu[0] + kutu[2]) // 2, (kutu[1] + kutu[3]) // 2),
                        "yakalama_t": t_yak, "algilama_t": time.perf_counter(), "tur": n}
    return None
