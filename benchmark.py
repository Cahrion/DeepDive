"""Latency benchmarks. Each one repeats; the median and p95 are printed, raw results go to benchmarks/*.json.

  python benchmark.py screen 30                screenshot (capture + scale + JPEG)
  python benchmark.py reflex 20                screen change → click (local reflex path, REAL click, into a test window)
  python benchmark.py model 5                  model: send task → first text / first tool / first action (dry mode)
  python benchmark.py screen_action 5 [real]   screen change → click via the model (screen captured, model decides)
  python benchmark.py stt <folder> [backends]  STT time on wav files (+ accuracy if a matching .txt exists)
  python benchmark.py e2e <folder> [dml|cpu] [n]           end to end: speech end → first action (dry mode)
  python benchmark.py speculative <folder> [dml|cpu] [n]   classic path vs sending while still speaking
  python benchmark.py endpoint <folder>        speech-end detection delay (wav files fed through the Listener)
"""
from __future__ import annotations

import os
os.environ.setdefault("SKYDIVE_CONTEXT_S", "0")  # every benchmark task starts in a clean session
os.environ.setdefault("SKYDIVE_POOL", "1")
import json  # noqa: E402
import random  # noqa: E402
import socket  # noqa: E402
import sys  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402
from pathlib import Path  # noqa: E402

import numpy as np  # noqa: E402

ROOT = Path(__file__).parent
OUT = ROOT / "benchmarks"
TASK = "Open the Start menu."
sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def summary(name: str, values: list[float], unit="ms") -> dict:
    a = np.array([v for v in values if v is not None], dtype=float)
    if not len(a):
        print(f"{name:42s} no data")
        return {}
    k = 1000 if unit == "ms" else 1
    r = {"n": len(a), "median": float(np.median(a) * k), "p95": float(np.percentile(a, 95) * k),
         "min": float(a.min() * k), "max": float(a.max() * k)}
    print(f"{name:42s} n={r['n']:<3d} median {r['median']:8.0f} {unit}   p95 {r['p95']:8.0f}   "
          f"(min {r['min']:.0f}, max {r['max']:.0f})")
    return r


def save(name: str, data):
    OUT.mkdir(exist_ok=True)
    (OUT / f"{name}-{time.strftime('%Y%m%d-%H%M%S')}.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def _agent():
    from agent import Agent
    a = Agent(log=lambda m: None, dry=True, api=False)
    a.jpeg = True
    a.screen()  # warm up
    return a


# ---------------- screen ----------------
def screen(n=30):
    a = _agent()
    import mss
    grab, full = [], []
    with mss.MSS() as s:
        mon = next(m for m in s.monitors[1:] if m["left"] <= 0 < m["left"] + m["width"] and m["top"] <= 0 < m["top"] + m["height"])
        for _ in range(n):
            t = time.perf_counter(); s.grab(mon); grab.append(time.perf_counter() - t)
    for _ in range(n):
        t = time.perf_counter(); b = a.screen(); full.append(time.perf_counter() - t)
    print(f"JPEG size ≈ {len(b) * 3 // 4 // 1024} KB")
    r = {"capture_only": summary("capture only (mss)", grab), "capture_scale_jpeg": summary("capture+scale+JPEG", full)}
    save("screen", r)


# ---------------- test window ----------------
class Target:
    """A window on the main screen: a red button appears at a random time and place; records when it is clicked."""

    def __init__(self):
        import tkinter as tk
        self.tk = tk
        self.r = tk.Tk()
        self.r.title("DeepDive benchmark target")
        self.r.geometry("700x450+300+200")
        self.r.attributes("-topmost", True)
        self.c = tk.Canvas(self.r, bg="#202020", highlightthickness=0)
        self.c.pack(fill="both", expand=True)
        self.c.bind("<Button-1>", self._click)
        self.shown_t = None
        self.click_t = None
        self.box = None
        self.r.update()

    def _click(self, e):
        if self.box and self.box[0] <= e.x <= self.box[2] and self.box[1] <= e.y <= self.box[3]:
            self.click_t = time.perf_counter()

    def region(self):
        x, y = self.c.winfo_rootx(), self.c.winfo_rooty()
        return (x, y, x + self.c.winfo_width(), y + self.c.winfo_height())

    def reset(self):
        self.c.delete("all")
        self.box = None
        self.shown_t = self.click_t = None
        self.c.create_text(350, 20, text="Will be clicked when the red button appears", fill="#888")
        self.r.update()

    def show(self):
        x, y = random.randint(40, 560), random.randint(60, 340)
        self.box = (x, y, x + 110, y + 50)
        self.c.create_rectangle(*self.box, fill="#e53935", outline="")
        self.c.create_text(x + 55, y + 25, text="CLICK", fill="white", font=("Segoe UI", 12, "bold"))
        self.r.update()
        self.shown_t = time.perf_counter()

    def wait(self, cond, seconds):
        end = time.perf_counter() + seconds
        while time.perf_counter() < end and not cond():
            self.r.update()
            time.sleep(0.002)


def reflex(n=20):
    import reflex as rf
    from agent import fast_click
    h = Target()
    detect, click, total, missed = [], [], [], 0
    for _ in range(n):
        h.reset()
        h.wait(lambda: False, 0.3)
        res = {}
        region = h.region()

        def watch():
            r = rf.wait_for_change(region, 5.0)
            if r:
                res["detect"] = r["detect_t"]
                fast_click(r["center"])
                res["click_sent"] = time.perf_counter()

        th = threading.Thread(target=watch, daemon=True)
        th.start()
        h.wait(lambda: False, random.uniform(0.3, 1.2))
        h.show()
        h.wait(lambda: h.click_t is not None, 3)
        if h.click_t is None:
            missed += 1
            continue
        detect.append(res["detect"] - h.shown_t)
        click.append(h.click_t - res["detect"])
        total.append(h.click_t - h.shown_t)
    h.r.destroy()
    print(f"hits {n - missed}/{n}")
    r = {"hits": n - missed, "n": n,
         "shown_detected": summary("screen changed → detected", detect),
         "detected_click": summary("detected → click reached the window", click),
         "total": summary("SCREEN CHANGE → CLICK (reflex)", total)}
    save("reflex", r)


# ---------------- model ----------------
class UDPListen:
    """Collects the MCP overlay events (timestamped); run it while the app is closed."""

    def __init__(self):
        self.s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.s.bind(("127.0.0.1", 47711))
        self.events: list[dict] = []
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        while True:
            v, _ = self.s.recvfrom(65536)
            o = json.loads(v.decode("utf-8"))
            o["received"] = time.time()
            self.events.append(o)


ACTION = {"left_click", "double_click", "right_click", "triple_click", "middle_click", "type", "key", "scroll",
          "mouse_move", "left_click_drag", "working"}


def _model_round(o, task, with_screen: bool, udp: UDPListen, agent):
    udp.events.clear()
    b64, t_cap = None, None
    if with_screen:
        t_cap = time.time()
        b64 = agent.screen()
    lines = []
    o.run(task, lines.append, screen_jpeg_b64=b64)
    m = o.metrics
    g0 = m["send"]
    action = next((e for e in udp.events if e.get("type") in ACTION), None)
    r = {k: (v - g0 if isinstance(v, float) and k != "send_wall" else v) for k, v in m.items()}
    r["first_action_applied"] = (action["t"] - m["send_wall"]) if action else None
    r["capture_to_action"] = (action["t"] - t_cap) if (action and t_cap) else None
    r["lines"] = lines
    return r


def model(n=5):
    import claude_bridge as bridge
    a = _agent()
    udp = UDPListen()
    o = bridge.pool(True)[0]
    o.warm()
    time.sleep(8)  # let it warm up
    result = {}
    for with_screen in (False, True):
        rounds = []
        for i in range(n):
            time.sleep(6)  # let the new session warm up after the previous task
            rounds.append(_model_round(o, TASK, with_screen, udp, a))
            print(f"  {'with screen' if with_screen else 'no screen'} {i + 1}/{n}: first action "
                  f"{(rounds[-1]['first_action_applied'] or 0) * 1000:.0f} ms, turns {rounds[-1].get('turns')}")
        name = "screen attached" if with_screen else "no screen (model asks)"
        print(f"-- {name}")
        result[name] = {
            "first_event": summary("  send → first stream event", [t.get("first_event") for t in rounds]),
            "first_text": summary("  send → first text (visible response)", [t.get("first_text") for t in rounds]),
            "first_tool": summary("  send → first tool call started", [t.get("first_tool") for t in rounds]),
            "first_action": summary("  send → FIRST ACTION applied", [t.get("first_action_applied") for t in rounds]),
            "end": summary("  send → task finished", [t.get("end") for t in rounds]),
            "raw": rounds}
    o.close()
    save("model", result)


def screen_action(n=5, real=False):
    """Model path: button appears → screen captured → sent to the model → click action (dry: MCP event time)."""
    import claude_bridge as bridge
    a = _agent()
    udp = UDPListen()
    o = bridge.pool(not real)[0]
    o.warm()
    h = Target()
    h.wait(lambda: False, 8)
    rounds = []
    for i in range(n):
        h.reset()
        h.show()
        h.wait(lambda: False, 0.05)
        box = {}
        th = threading.Thread(target=lambda: box.setdefault("r", _model_round(
            o, "Click the red CLICK button on the screen. Do nothing else and take no screenshot to check.", True, udp, a)))
        th.start()
        h.wait(lambda: not th.is_alive(), 60)  # keep Tk running so the click time is measured correctly
        r = box["r"]
        r["shown_to_capture"] = 0.05
        h.wait(lambda: h.click_t is not None, 1.5)
        if real:  # did the real click reach the window, and when
            r["hit"] = h.click_t is not None
            r["shown_to_click"] = (h.click_t - h.shown_t) if h.click_t else None
        rounds.append(r)
        print(f"  {i + 1}/{n}: capture→action {(r['capture_to_action'] or 0) * 1000:.0f} ms"
              + (f", real click {'HIT' if r['hit'] else 'MISSED'} {(r['shown_to_click'] or 0) * 1000:.0f} ms" if real else ""))
        h.wait(lambda: False, 6)
    h.r.destroy()
    o.close()
    r = {"capture_to_action": summary("SCREEN (captured) → CLICK, model path", [t["capture_to_action"] for t in rounds]),
         "first_tool": summary("  send → first tool started", [t.get("first_tool") for t in rounds]),
         "raw": rounds}
    if real:
        r["hits"] = sum(bool(t.get("hit")) for t in rounds)
        r["shown_to_click"] = summary("SCREEN CHANGED → CLICK REACHED THE WINDOW (real)", [t.get("shown_to_click") for t in rounds])
        print(f"hits {r['hits']}/{n}")
    save("screen_action" + ("_real" if real else ""), r)


# ---------------- voice ----------------
def wavs(folder: str):
    import wave
    for p in sorted(Path(folder).glob("*.wav")):
        with wave.open(str(p)) as w:
            raw = w.readframes(w.getnframes())
            audio = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768
            if w.getnchannels() > 1:
                audio = audio.reshape(-1, w.getnchannels()).mean(axis=1)
            if w.getframerate() != 16000:
                x = np.arange(0, len(audio), w.getframerate() / 16000)
                audio = np.interp(x, np.arange(len(audio)), audio).astype(np.float32)
        ref = p.with_suffix(".txt")
        yield p, audio, (ref.read_text(encoding="utf-8").strip() if ref.exists() else None)


def _norm(text: str) -> list[str]:
    import re
    import uia
    return re.sub(r"[^\w\s]", " ", uia.fold(text)).split()


def wer(ref: str, hyp: str) -> tuple[int, int]:
    r, h = _norm(ref), _norm(hyp)
    d = list(range(len(h) + 1))
    for i in range(1, len(r) + 1):
        prev, d[0] = d[0], i
        for j in range(1, len(h) + 1):
            prev, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, prev + (r[i - 1] != h[j - 1]))
    return d[len(h)], len(r)


def stt(folder: str, backends: list[str]):
    import voice
    data = list(wavs(folder))
    print(f"{len(data)} recordings, {sum(len(s) for _, s, _ in data) / 16000:.0f} s of audio in total")
    result = {}
    for name in backends:
        c = voice.make_transcriber(name)
        t = time.perf_counter(); c.load(); load_s = time.perf_counter() - t
        c.transcribe(data[0][1])  # warm up
        times, errors, words, raw = [], 0, 0, []
        for p, s, ref in data:
            t = time.perf_counter()
            text = c.transcribe(s)
            times.append(time.perf_counter() - t)
            row = {"file": p.name, "s": len(s) / 16000, "time": times[-1], "text": text}
            if ref:
                e, n = wer(ref, text)
                errors, words = errors + e, words + n
                row.update(ref=ref, errors=e, words=n)
            raw.append(row)
        print(f"-- {name} (load {load_s:.1f} s)")
        r = {"time": summary(f"  {name} transcription time", times), "raw": raw}
        if words:
            r["wer"] = errors / words
            print(f"  {name} word error rate (WER): {100 * errors / words:.1f}%  ({errors}/{words})")
        result[name] = r
    save("stt", result)
    return result


def _frames(audio: np.ndarray, frame: int) -> np.ndarray:
    return audio[: len(audio) // frame * frame].reshape(-1, frame)


def endpoint(folder: str):
    """Feeds each wav to the Listener frame by frame and measures the gap between the real end of speech (energy) and
    the moment the Listener says 'done' (counted in frames, without waiting in real time)."""
    import voice
    result = []
    for p, s, _ in wavs(folder):
        s = np.concatenate([np.zeros(16000, np.float32), s, np.zeros(int(16000 * 2.5), np.float32)])
        ended = {}
        frame_no = 0
        d = voice.Listener(lambda: None, lambda v: None, lambda a: ended.setdefault("k", frame_no))
        d.enabled.set()
        frames = _frames(s, voice.FRAME)
        rms = np.sqrt((frames ** 2).mean(axis=1))
        for frame_no, k in enumerate(frames):
            d._callback(k[:, None], None, None, None)
            if "k" in ended:
                break
        threshold = max(d.noise_floor * 4.0, 0.005)
        speech = np.nonzero(rms > threshold)[0]
        if "k" not in ended or not len(speech):
            continue
        real_end = speech[speech < ended["k"]].max() + 1
        result.append((ended["k"] + 1 - real_end) * voice.FRAME / 16000)
    r = summary(f"speech end → detected (silence {voice.SILENCE_S} s)", result)
    save("endpoint", r)


def e2e(folder: str, backend: str = "dml", n: int = 0, fixed_task: str | None = TASK):
    """End to end (dry mode): wav streams into the Listener in real time → speech end → (early) STT ∥ screen capture
    → task to a warm session → first text / first action. The task text is fixed so model times stay comparable."""
    import voice
    import claude_bridge as bridge
    ag = _agent()
    c = voice.make_transcriber(backend); c.load()
    udp = UDPListen()
    o = bridge.pool(True)[0]; o.warm()
    data = list(wavs(folder))
    if n:
        data = (data * (n // len(data) + 1))[:n]
    time.sleep(8)
    result = []
    for p, audio, ref in data:
        ev = {}
        done = threading.Event()
        early = {}

        def on_early(k, no):
            e = threading.Event(); early[no] = (e, [None])
            early[no][1][0] = c.transcribe(k); e.set()

        def on_done(k):
            ev["decided"] = time.perf_counter()
            scr = {}
            th = threading.Thread(target=lambda: scr.setdefault("b", ag.screen())); th.start()
            e = early.get(d.early_valid) if d.early_valid else None
            if e and e[0].wait(30):
                ev["text"], ev["early"] = e[1][0], True
            else:
                ev["text"] = c.transcribe(k)
            ev["stt"] = time.perf_counter()
            th.join()
            ev["screen_ready"] = time.perf_counter()
            udp.events.clear()
            o.run(fixed_task or ev["text"], lambda m: None, screen_jpeg_b64=scr["b"])
            ev["model"] = dict(o.metrics)
            a = next((x for x in udp.events if x.get("type") in ACTION), None)
            ev["action_wall"] = a["t"] if a else None
            done.set()

        d = voice.Listener(lambda: None, lambda v: None, on_done, on_early=on_early if backend == "dml" else None)
        d.enabled.set()
        stream = np.concatenate([np.zeros(8000, np.float32), audio, np.zeros(16000 * 3, np.float32)])
        t0 = time.perf_counter()
        for i, k in enumerate(_frames(stream, voice.FRAME)):  # real time
            while time.perf_counter() < t0 + i * 0.03:
                time.sleep(0.001)
            d._callback(k[:, None], None, None, None)
            if "decided" in ev:
                break
        done.wait(120)
        m = ev["model"]
        end = d.last_voice_t
        action = (ev["action_wall"] - m["send_wall"] + m["send"]) if ev.get("action_wall") else None
        r = {"file": p.name, "text": ev.get("text"), "early": ev.get("early", False),
             "endpoint": ev["decided"] - end, "stt": ev["stt"] - ev["decided"],
             "screen_wait": ev["screen_ready"] - ev["stt"],
             "model_first_tool": m["first_tool"] - m["send"] if m.get("first_tool") else None,
             "model_first_text": m["first_text"] - m["send"] if m.get("first_text") else None,
             "model_first_action": (action - m["send"]) if action else None,
             "end_to_final_text": ev["stt"] - end,
             "end_to_first_visible": min(x for x in (m.get("first_text"), m.get("first_tool"), action) if x) - end,
             "end_to_first_action": (action - end) if action else None}
        result.append(r)
        print(f"  {p.name}: endpoint {r['endpoint']:.2f}  stt {r['stt']:.2f}{' (early)' if r['early'] else ''}  "
              f"model→action {r['model_first_action'] or 0:.2f} (first event {(m.get('first_event') or m['send']) - m['send']:.2f}, "
              f"{m.get('first_tool_name')}, {len(m.get('calls', []))} calls)  SPEECH END→ACTION "
              f"{r['end_to_first_action'] or 0:.2f} s  “{(r['text'] or '')[:40]}”")
        time.sleep(7)
    o.close()
    col = lambda k: [x[k] for x in result]
    print(f"-- end to end, STT={backend}")
    rr = {"backend": backend,
          "endpoint": summary("speech end → done decision", col("endpoint")),
          "stt": summary("done decision → final text (STT)", col("stt")),
          "end_to_final_text": summary("SPEECH END → FINAL TEXT", col("end_to_final_text")),
          "screen_wait": summary("wait for the screen after STT", col("screen_wait")),
          "model_first_tool": summary("send → first tool (model)", col("model_first_tool")),
          "model_first_action": summary("send → first action (model+MCP)", col("model_first_action")),
          "end_to_first_visible": summary("SPEECH END → FIRST VISIBLE RESPONSE", col("end_to_first_visible")),
          "end_to_first_action": summary("SPEECH END → FIRST ACTION", col("end_to_first_action")),
          "raw": result}
    save(f"e2e-{backend}", rr)


SPEC_NOTE = ("\n\n(This task was taken from the live recognizer WHILE THE USER WAS SPEAKING; it is a rough draft and words may "
             "be misheard. The final text will be reported in the result of the first action tool; actions are held until "
             "then. Plan and call the first step right away.)")
VOICE_NOTE = ("\n\n(This task was transcribed from a voice command; there may be mishearings. Fix small transcription errors, "
              "but if what is wanted is unclear do not guess from the screen: ask with ask_user.)")


def _speculative_run(audio, spec: bool, backend: str, c, live, ag, udp, bridge, draft_tr=None):
    """Streams one recording in real time. spec=False: classic path (send when the final text arrives).
    spec=True: send early with the draft at the first pause, open the gate on the final text."""
    import voice
    import uia
    ev, st, early, scr = {}, {"spec": None}, {}, {}
    done = threading.Event()
    o = bridge.pick(True)

    def send(text, gate):
        udp.events.clear()
        ev["send"], ev["send_wall"] = time.perf_counter(), time.time()
        th = threading.Thread(target=lambda: o.run(text, lambda m: ev.setdefault("log", []).append(m),
                                                   screen_jpeg_b64=scr.get("b"), gate=gate), daemon=True)
        th.start()
        ev["th"] = th

    def on_start():
        scr["b"] = ag.screen()  # screen when speech starts

    def draft(k, no):
        t = time.perf_counter()
        v = draft_tr.transcribe(k) if draft_tr else (live.text or "").strip()
        ev["draft_s"] = time.perf_counter() - t
        if d.early_valid != no or "final_first" in ev or st["spec"] is not None:
            return  # speech continued or the final text came first
        woke, g = voice.split_wake(v)
        g = g if woke else v
        if len(g.split()) >= 2:
            st["spec"] = g
            ev["spec_draft"] = v
            ev["spec_t"] = time.perf_counter()
            send(g + SPEC_NOTE, True)

    def on_early(k, no):
        if spec and st["spec"] is None:
            threading.Thread(target=draft, args=(k, no), daemon=True).start()
        if backend == "dml":
            e = threading.Event(); early[no] = (e, [None])
            early[no][1][0] = c.transcribe(k); e.set()

    def on_done(k):
        ev["decided"] = time.perf_counter()
        e = early.get(d.early_valid) if d.early_valid else None
        text = e[1][0] if (e and e[0].wait(30)) else c.transcribe(k)
        ev["stt"] = time.perf_counter()
        ev["final_first"] = True
        woke, g = voice.split_wake(text)
        g = g if woke else text.strip()
        ev["task"] = g
        if st["spec"]:
            ev["changed"] = uia.similarity(st["spec"], g) < 0.9
            bridge.FINAL.write_text(json.dumps({"text": g, "changed": ev["changed"]}, ensure_ascii=False), encoding="utf-8")
            bridge.GATE.unlink(missing_ok=True)
        else:
            send(g + VOICE_NOTE, False)
        done.set()

    d = voice.Listener(on_start, lambda v: None, on_done, on_frame=live.frame, on_early=on_early)
    d.enabled.set()
    stream = np.concatenate([np.zeros(8000, np.float32), audio, np.zeros(16000 * 3, np.float32)])
    t0 = time.perf_counter()
    for i, k in enumerate(_frames(stream, voice.FRAME)):  # real time
        while time.perf_counter() < t0 + i * 0.03:
            time.sleep(0.001)
        d._callback(k[:, None], None, None, None)
        if "decided" in ev:
            break
    done.wait(120)
    deadline = time.time() + 45
    a = None
    while time.time() < deadline and ev.get("th") and ev["th"].is_alive():
        for x in list(udp.events):
            if x.get("type") == "question" and x.get("port") and not x.get("_answered"):  # empty answer: the task ends
                x["_answered"] = True
                socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(b"", ("127.0.0.1", x["port"]))
        a = next((x for x in udp.events if x.get("type") in ACTION), None)
        if a:
            break
        time.sleep(0.02)
    bridge.stop(o.p)  # first action seen: the rest is not measured, do not spend the limit
    if ev.get("th"):
        ev["th"].join(30)
    bridge.GATE.unlink(missing_ok=True)
    end = d.last_voice_t
    action = (a["t"] - ev["send_wall"] + ev["send"]) if (a and ev.get("send")) else None
    return {"spec": spec, "task": ev.get("task"), "draft": ev.get("spec_draft"), "sent_early": bool(st["spec"]),
            "changed": ev.get("changed"), "stt": ev["stt"] - end, "draft_s": ev.get("draft_s"),
            "send_vs_end": (ev["send"] - end) if ev.get("send") else None,
            "first_action_name": (a or {}).get("type"), "end_to_first_action": (action - end) if action else None,
            "log": ev.get("log", [])[:6]}


def speculative(folder: str, backend: str = "dml", n: int = 0, draft: str = "whisper"):
    """Compares the classic path with sending while still speaking on the same recordings (dry mode, real task text)."""
    import voice
    import claude_bridge as bridge
    bridge.POOL = 2
    bridge.warm(True)
    ag = _agent()
    c = voice.make_transcriber(backend); c.load()
    live = voice.LiveTranscriber(lambda m: None)
    draft_tr = voice.DraftTranscriber() if draft == "whisper" else None
    if draft_tr:
        draft_tr.transcribe(next(wavs(folder))[1])  # load + warm up
    udp = UDPListen()
    data = [v for v in wavs(folder) if not (v[2] and len(_norm(v[2])) <= 2)]  # skip non-tasks like "Stop."
    if n:
        data = data[:n]
    c.transcribe(data[0][1])  # warm up
    time.sleep(12)
    result = []
    for i, (p, audio, ref) in enumerate(data):
        for spec in ((False, True) if i % 2 == 0 else (True, False)):
            r = _speculative_run(audio, spec, backend, c, live, ag, udp, bridge, draft_tr)
            r["file"] = p.name
            result.append(r)
            print(f"  {p.name} {'EARLY  ' if spec else 'classic'}: speech end→action "
                  f"{r['end_to_first_action'] if r['end_to_first_action'] is not None else float('nan'):5.2f} s  "
                  f"(stt {r['stt']:.2f}, send {r['send_vs_end'] or 0:+.2f}, {r['first_action_name']})"
                  + (f"  draft {r['draft_s'] or 0:.2f}s “{(r['draft'] or '')[:30]}” {'CORRECTED' if r['changed'] else 'same'}"
                     if r["sent_early"] else "")
                  + f"  “{(r['task'] or '')[:35]}”", flush=True)
            time.sleep(6)
    bridge.close_all()
    print(f"-- classic path vs speculative sending, STT={backend}")
    rr = {}
    for name, f in (("classic", lambda r: not r["spec"]), ("early", lambda r: r["spec"] and r["sent_early"])):
        rr[name] = summary(f"{name:7} SPEECH END → FIRST ACTION", [r["end_to_first_action"] for r in result if f(r)])
    sp = [r for r in result if r["spec"]]
    rr["early_rate"] = sum(r["sent_early"] for r in sp) / max(1, len(sp))
    rr["correction_rate"] = sum(bool(r["changed"]) for r in sp if r["sent_early"]) / max(1, sum(r["sent_early"] for r in sp))
    print(f"sent early: {100 * rr['early_rate']:.0f}%   corrected by the final text: {100 * rr['correction_rate']:.0f}%")
    rr["raw"] = result
    save(f"speculative-{draft}-{backend}", rr)


if __name__ == "__main__":
    a = sys.argv[1:]
    k = a[0] if a else ""
    if k == "screen":
        screen(int(a[1]) if len(a) > 1 else 30)
    elif k == "reflex":
        reflex(int(a[1]) if len(a) > 1 else 20)
    elif k == "model":
        model(int(a[1]) if len(a) > 1 else 5)
    elif k == "screen_action":
        screen_action(int(a[1]) if len(a) > 1 else 5, real="real" in a)
    elif k == "stt":
        stt(a[1], a[2:] or ["cpu"])
    elif k == "e2e":
        e2e(a[1], a[2] if len(a) > 2 else "dml", int(a[3]) if len(a) > 3 else 0)
    elif k == "speculative":
        speculative(a[1], a[2] if len(a) > 2 else "dml", int(a[3]) if len(a) > 3 else 0, a[4] if len(a) > 4 else "whisper")
    elif k == "endpoint":
        endpoint(a[1])
    else:
        print(__doc__)
