"""Record test utterances with your own voice for accuracy benchmarks: read the sentence on screen, it is saved
when you stop talking and the next one appears. Recordings stay on this computer: logs/test-audio/NN.wav + NN.txt.
Then:  python benchmark.py stt logs/test-audio cpu cpu1 dml   and   python benchmark.py endpoint logs/test-audio
Sentences come from the current locale (_words.test_sentences), English otherwise."""
from __future__ import annotations

import queue
import sys
import tkinter as tk

import numpy as np

import i18n
import voice

SENTENCES = i18n.words("test_sentences", with_english=False) or [
    "DeepDive, open Notepad and type hello.",
    "DeepDive, close all tabs in Chrome.",
    "DeepDive, open the report file on the desktop.",
    "DeepDive, search YouTube for relaxing music.",
    "DeepDive, minimize this window.",
    "DeepDive, open the downloads folder.",
    "DeepDive, turn the volume down a bit.",
    "DeepDive, scroll down the page.",
    "Stop.",
    "DeepDive, stop.",
]

TARGET = voice.ROOT / "logs" / "test-audio"


def main():
    TARGET.mkdir(parents=True, exist_ok=True)
    r = tk.Tk()
    r.title("DeepDive · test recording")
    r.geometry("760x260+200+200")
    r.attributes("-topmost", True)
    r.configure(bg="#131316")
    info = tk.Label(r, fg="#8a8a94", bg="#131316", font=("Segoe UI", 11))
    info.pack(pady=(24, 6))
    sentence = tk.Label(r, fg="#ededf0", bg="#131316", font=("Segoe UI", 18, "bold"), wraplength=700)
    sentence.pack(pady=10)
    status = tk.Label(r, fg="#7fd48b", bg="#131316", font=("Segoe UI", 11))
    status.pack(pady=6)
    i = [int(sys.argv[1]) if len(sys.argv) > 1 else 0]
    q: queue.Queue = queue.Queue()  # thread-safe hand-off from the audio thread to Tk

    def pump():
        while not q.empty():
            q.get()()
        r.after(40, pump)

    def show():
        if i[0] >= len(SENTENCES):
            sentence.config(text="Done, thank you! You can close the window.")
            info.config(text=f"{len(SENTENCES)} recordings: {TARGET}")
            listener.enabled.clear()
            return
        info.config(text=f"{i[0] + 1}/{len(SENTENCES)} — read at normal speed; saved when you stop")
        sentence.config(text=SENTENCES[i[0]])
        status.config(text=i18n.t("listening"), fg="#7fd48b")
        listener.enabled.set()

    def done(rec: np.ndarray):
        if len(rec) < 16000 * 0.3:
            return
        listener.enabled.clear()
        n = i[0]
        save(rec, f"{n + 1:02d}")
        (TARGET / f"{n + 1:02d}.txt").write_text(SENTENCES[n], encoding="utf-8")
        i[0] += 1
        q.put(lambda: status.config(text="Saved ✓", fg="#86b4ff"))
        q.put(lambda: r.after(700, show))

    def save(s, name):
        import wave
        p = TARGET / f"{name}.wav"
        with wave.open(str(p), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
            w.writeframes((np.clip(s, -1, 1) * 32767).astype(np.int16).tobytes())
        return p

    listener = voice.Listener(on_start=lambda: q.put(lambda: status.config(text=i18n.t("recording"), fg="#ff7a8a")),
                              on_level=lambda v: None, on_done=done, silence_s=1.0)
    listener.start()
    r.after(300, show)
    pump()
    r.protocol("WM_DELETE_WINDOW", lambda: (listener.close(), r.destroy()))
    r.mainloop()


if __name__ == "__main__":
    main()
