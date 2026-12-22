"""Desktop shortcut with DeepDive's icon. Run directly to create it: python shortcut.py"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).parent


def path() -> Path:
    import win32com.client
    # asked from Windows, because the desktop may be moved (e.g. into OneDrive)
    return Path(win32com.client.Dispatch("WScript.Shell").SpecialFolders("Desktop")) / "DeepDive.lnk"


def create() -> Path:
    import win32com.client
    p = path()
    s = win32com.client.Dispatch("WScript.Shell").CreateShortcut(str(p))
    s.TargetPath = str(ROOT / ".venv" / "Scripts" / "pythonw.exe")
    s.Arguments = f'"{ROOT / "app.py"}"'
    s.WorkingDirectory = str(ROOT)
    s.IconLocation = str(ROOT / "deepdive.ico")
    s.Description = "DeepDive"
    s.Save()
    return p


if __name__ == "__main__":
    print(create())
