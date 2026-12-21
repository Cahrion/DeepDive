"""Reflex: watches a screen region locally at high speed and (optionally) clicks where it changed.

The model plans ahead ("click when something appears in this region"); this loop, not the model, reacts.
So screen-change -> action latency depends on capture speed (~10-40 ms), not model latency (seconds)."""
from __future__ import annotations

import time
from typing import Callable

import mss
import numpy as np


def _gray(img) -> np.ndarray:
    a = np.frombuffer(img.bgra, dtype=np.uint8).reshape(img.height, img.width, 4)
    return a[:, :, :3].astype(np.int16).sum(axis=2)  # 0..765


def wait_for_change(region: tuple[int, int, int, int], timeout: float = 10.0, threshold: int = 60,
                    min_pixels: int = 30, stop: Callable[[], bool] = lambda: False) -> dict | None:
    """region: real screen coordinates (x0, y0, x1, y1). On change returns
    {'box': (x0,y0,x1,y1) real, 'center': (x,y), 'capture_t', 'detect_t', 'rounds': n}."""
    x0, y0, x1, y1 = region
    area = {"left": int(x0), "top": int(y0), "width": max(1, int(x1 - x0)), "height": max(1, int(y1 - y0))}
    with mss.MSS() as sct:
        base = _gray(sct.grab(area))
        end = time.perf_counter() + timeout
        n = 0
        while time.perf_counter() < end:
            if stop():
                return None
            t_cap = time.perf_counter()
            now = _gray(sct.grab(area))
            n += 1
            diff = np.abs(now - base) > threshold
            if int(diff.sum()) >= min_pixels:
                ys, xs = np.nonzero(diff)
                bx0, bx1 = int(np.percentile(xs, 2)), int(np.percentile(xs, 98))
                by0, by1 = int(np.percentile(ys, 2)), int(np.percentile(ys, 98))
                box = (x0 + bx0, y0 + by0, x0 + bx1, y0 + by1)
                return {"box": box, "center": ((box[0] + box[2]) // 2, (box[1] + box[3]) // 2),
                        "capture_t": t_cap, "detect_t": time.perf_counter(), "rounds": n}
    return None
