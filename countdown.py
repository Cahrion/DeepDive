"""Countdown before a risky step. Usage: countdown.py "description" [seconds]  -> exit 0 = go ahead, 1 = cancelled."""
import sys
import tkinter as tk

import i18n

t = i18n.t


def ask(description: str, seconds: int = 5) -> bool:
    result = {"ok": False}
    w = tk.Tk()
    w.overrideredirect(True)
    w.attributes("-topmost", True)
    w.configure(bg="#2a1d10", highlightbackground="#f0a030", highlightthickness=2)
    w.geometry(f"460x150+{w.winfo_screenwidth() // 2 - 230}+60")
    tk.Label(w, text=t("risky_step"), bg="#2a1d10", fg="#f0a030", font=("Segoe UI", 10, "bold")).pack(pady=(10, 0))
    tk.Label(w, text=description, bg="#2a1d10", fg="white", wraplength=430, font=("Segoe UI", 11)).pack(padx=10, pady=4)
    counter = tk.Label(w, bg="#2a1d10", fg="#f0a030", font=("Segoe UI", 10))
    counter.pack()

    def finish(ok):
        result["ok"] = ok
        w.destroy()

    tk.Button(w, text=t("cancel_esc"), command=lambda: finish(False), bg="#c0392b", fg="white",
              relief="flat", padx=14).pack(pady=6)
    try:
        import keyboard
        keyboard.on_press_key("esc", lambda e: w.after(0, lambda: finish(False)))
    except Exception:
        w.bind("<Escape>", lambda e: finish(False))
    left = [seconds]

    def tick():
        if left[0] <= 0:
            return finish(True)
        counter.config(text=t("runs_in", n=left[0]))
        left[0] -= 1
        w.after(1000, tick)

    tick()
    w.focus_force()
    w.mainloop()
    return result["ok"]


if __name__ == "__main__":
    sys.exit(0 if ask(sys.argv[1] if len(sys.argv) > 1 else "?", int(sys.argv[2]) if len(sys.argv) > 2 else 5) else 1)
