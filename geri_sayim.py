"""Riskli adım geri sayımı. Kullanım: geri_sayim.py "açıklama" [saniye]  → çıkış 0 = yap, 1 = iptal."""
import sys
import tkinter as tk


def sor(aciklama: str, sure: int = 5) -> bool:
    sonuc = {"ok": False}
    w = tk.Tk()
    w.overrideredirect(True)
    w.attributes("-topmost", True)
    w.configure(bg="#2a1d10", highlightbackground="#f0a030", highlightthickness=2)
    w.geometry(f"460x150+{w.winfo_screenwidth() // 2 - 230}+60")
    tk.Label(w, text="Riskli adım", bg="#2a1d10", fg="#f0a030", font=("Segoe UI", 10, "bold")).pack(pady=(10, 0))
    tk.Label(w, text=aciklama, bg="#2a1d10", fg="white", wraplength=430, font=("Segoe UI", 11)).pack(padx=10, pady=4)
    sayac = tk.Label(w, bg="#2a1d10", fg="#f0a030", font=("Segoe UI", 10))
    sayac.pack()

    def bitir(ok):
        sonuc["ok"] = ok
        w.destroy()

    tk.Button(w, text="İptal (Esc)", command=lambda: bitir(False), bg="#c0392b", fg="white",
              relief="flat", padx=14).pack(pady=6)
    try:
        import keyboard
        keyboard.on_press_key("esc", lambda e: w.after(0, lambda: bitir(False)))
    except Exception:
        w.bind("<Escape>", lambda e: bitir(False))
    kalan = [sure]

    def tik():
        if kalan[0] <= 0:
            return bitir(True)
        sayac.config(text=f"{kalan[0]} sn sonra yapılacak")
        kalan[0] -= 1
        w.after(1000, tik)

    tik()
    w.focus_force()
    w.mainloop()
    return sonuc["ok"]


if __name__ == "__main__":
    sys.exit(0 if sor(sys.argv[1] if len(sys.argv) > 1 else "?", int(sys.argv[2]) if len(sys.argv) > 2 else 5) else 1)
