"""Installs ChronIQ, uses it, and uninstalls it. Only meant for a test machine."""

import os
import subprocess
import sys
import time
import winreg
from pathlib import Path

import win32gui
from PIL import ImageGrab

from chroniq import startup
from chroniq.database import Database

ROOT = Path(__file__).resolve().parent.parent
APP = Path(os.environ["LOCALAPPDATA"]) / "Programs" / "ChronIQ"
DATA = Path(os.environ["LOCALAPPDATA"]) / "Chroniq"
SHORTCUT = Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/ChronIQ.lnk"
SILENT = ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"]


def wait_for(what: str, check, seconds: int = 60):
    for _ in range(seconds * 5):
        if result := check():
            return result
        time.sleep(0.2)
    titles = []
    win32gui.EnumWindows(lambda window, _: titles.append(win32gui.GetWindowText(window)), None)
    print("Open windows:", sorted({title for title in titles if title}))
    sys.exit(f"Failed: {what}")


def main() -> None:
    [installer] = (ROOT / "dist").glob("ChronIQ-Setup-*.exe")
    subprocess.run([installer, *SILENT], check=True, timeout=180)
    assert SHORTCUT.exists(), "no Start menu shortcut"

    # Hide this machine's Python, because other PCs don't have it.
    windows = os.environ["SystemRoot"]
    clean = {name: value for name, value in os.environ.items() if "PYTHON" not in name.upper()}
    clean["PATH"] = rf"{windows}\System32;{windows}"
    program = subprocess.Popen([APP / "ChronIQ.exe"], env=clean, cwd=windows)
    wait_for("the window opens", lambda: win32gui.FindWindow(None, "ChronIQ"))
    time.sleep(15)
    assert program.poll() is None, "it closed by itself"
    ImageGrab.grab().save(ROOT / "dist" / "installed.png")

    blocked = subprocess.run([installer, *SILENT], timeout=180).returncode
    assert blocked != 0, "it installed over a running copy"
    program.kill()
    program.wait()
    log = DATA / "chroniq.log"
    assert not log.exists() or not log.read_text(), log.read_text()
    database = Database(DATA / "chroniq.db")
    print("Recorded:", [app.name for app in database.apps()])
    database.close()

    subprocess.run([installer, *SILENT], check=True, timeout=180)  # like an update
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, startup.RUN_KEY) as key:
        winreg.SetValueEx(key, startup.VALUE, 0, winreg.REG_SZ, "test")
    subprocess.run([APP / "unins000.exe", *SILENT], check=True, timeout=180)
    wait_for("the program is removed", lambda: not (APP / "ChronIQ.exe").exists())
    wait_for("the shortcut is removed", lambda: not SHORTCUT.exists())
    wait_for("start with Windows is turned off", lambda: not startup.is_on())
    assert (DATA / "chroniq.db").exists(), "uninstalling deleted the recorded time"
    print("Installing, opening, updating and uninstalling all work.")


if __name__ == "__main__":
    main()
